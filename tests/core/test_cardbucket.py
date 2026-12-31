"""D-119: charging a row to a credit card puts it in that card's bucket until a card payment clears it."""
from __future__ import annotations

from dataclasses import replace
from datetime import date as D

import pytest

from factories import budget, row, schedule, series
from hbudget.core import cardbucket as cb
from hbudget.core import forecast as fc
from hbudget.core import ledger, paydays
from hbudget.core.models import Account, AccountKind, Budget, Charge, LedgerRow, RowState, Status

TODAY = D(2029, 3, 10)
BLUE = Account('blue', 'Blue card', AccountKind.CREDIT_CARD, balance=0)
STORE = Account('store', 'Store card', AccountKind.CREDIT_CARD, balance=0)


def household() -> Budget:
    club = series('club', 'bill', 9000, schedule('monthly', D(2029, 1, 1), day=8), status=Status.AUTOPAY,
                   card='blue')
    rows = (row('grocery', 'Grocery', 25000, D(2029, 3, 9), kind='spending'),
            row('lawn', 'Lawn care', 6000, D(2029, 3, 12)),
            row('club:2029-03-08', 'Widget club', 9000, D(2029, 3, 8), series_id='club', card='blue'),
            row('club:2029-04-08', 'Widget club', 9000, D(2029, 4, 8), series_id='club', card='blue'),
            row('pay', 'Pay', -300000, D(2029, 3, 15), kind='income'))
    return budget(as_of=D(2029, 3, 1), series=(club,), rows=rows, accounts=(BLUE, STORE))


def by(b: Budget) -> dict[str, LedgerRow]:
    return {r.id: r for r in b.rows}


def test_part_of_a_row_goes_to_the_bucket_and_the_rest_stays() -> None:
    b = cb.charge(household(), 'grocery', 'blue', 8740, on=TODAY, by='sam', item_id='c1')
    g, item = by(b)['grocery'], by(b)['c1']
    assert (g.amount, g.state, g.overridden) == (16260, RowState.OPEN, True)
    assert (item.amount, item.card, item.due_date, item.series_id, item.charge) == (
        8740, 'blue', TODAY, None, Charge('grocery', 'sam', 8740))
    b = cb.charge(b, 'grocery', 'blue', 16260, on=TODAY, by='alex', item_id='c2')    # the rest: used up
    assert by(b)['grocery'].state is RowState.CLEARED and by(b)['grocery'].amount == 0
    with pytest.raises(ValueError, match='not open any more'):
        cb.charge(b, 'grocery', 'blue', 1, on=TODAY, by='sam', item_id='c3')         # no charging it twice
    assert [r.id for r in cb.charged_from(b.rows, 'grocery')] == ['c1', 'c2']


def test_charging_more_than_the_row_puts_the_real_amount_in() -> None:
    b = cb.charge(household(), 'lawn', 'store', 7500, on=TODAY, by='sam', item_id='c1')
    assert by(b)['lawn'].amount == 0 and by(b)['c1'].amount == 7500
    assert by(b)['c1'].charge.took == 6000
    back = cb.uncharge(b, 'c1')                                                     # undo puts back what it took
    assert (by(back)['lawn'].amount, by(back)['lawn'].state, 'c1' in by(back)) == (
        6000, RowState.OPEN, False)


@pytest.mark.parametrize(('row_id', 'card', 'amount', 'says'), [
    ('pay', 'blue', 100, 'Only a bill or spending'),
    ('grocery', 'nope', 100, 'No credit card'),
    ('grocery', 'blue', 0, 'more than 0'),
])
def test_what_cannot_be_charged(row_id: str, card: str, amount: int, says: str) -> None:
    with pytest.raises(ValueError, match=says):
        cb.charge(household(), row_id, card, amount, on=TODAY, by='', item_id='c1')


def test_items_are_not_edited_like_rows_and_undo_waits_for_them() -> None:
    b = cb.charge(household(), 'grocery', 'blue', 8740, on=TODAY, by='', item_id='c1')
    with pytest.raises(ValueError, match='card charge'):
        cb.charge(b, 'c1', 'blue', 1, on=TODAY, by='', item_id='c2')
    for op in (lambda: ledger.change_amount(b, 'c1', 5), lambda: ledger.remove_row(b, 'c1')):
        with pytest.raises(ValueError, match='undo the charge'):
            op()
    with pytest.raises(ValueError, match='undo those charges first'):
        ledger.undo_change(b, 'grocery')
    with pytest.raises(ValueError, match='not a card charge'):
        cb.uncharge(b, 'grocery')
    with pytest.raises(ValueError, match='paid this charge already'):
        cb.uncharge(ledger.clear_row(b, 'c1', 'txn-1', TODAY), 'c1')
    gone = cb.uncharge(ledger.remove_row(b, 'grocery'), 'c1')                       # its row was skipped since
    assert by(gone)['grocery'].amount == 25000 and by(gone)['grocery'].state is RowState.REMOVED


def test_buckets_hold_hand_charges_and_due_autopay_card_bills() -> None:
    b = cb.charge(household(), 'grocery', 'blue', 8740, on=TODAY, by='sam', item_id='c1')
    b = cb.charge(b, 'lawn', 'store', 6000, on=D(2029, 3, 9), by='alex', item_id='c2')
    got = cb.buckets(b, TODAY)
    assert [(x.card, [r.id for r in x.automatic], [r.id for r in x.by_hand], x.auto_total, x.hand_total, x.total)
            for x in got] == [('blue', ['club:2029-03-08'], ['c1'], 9000, 8740, 17740),
                              ('store', [], ['c2'], 0, 6000, 6000)]
    assert cb.buckets(b, D(2029, 3, 7))[0].automatic == ()                         # not due yet: not in it
    s = b.series_by_id()
    assert not cb.is_item(by(b)['club:2029-04-08'], s, TODAY)
    odd = replace(b, rows=(*b.rows, row('x', 'X', 100, TODAY, card='gone', charge=Charge('lawn'))))
    assert [x.card for x in cb.buckets(odd, TODAY)] == ['blue', 'store', 'gone']   # a card no longer listed


def test_the_forecast_counts_the_bucket_now_and_pay_periods_leave_it_out() -> None:
    before = fc.compute(household(), today=TODAY)
    b = cb.charge(household(), 'lawn', 'blue', 6000, on=TODAY, by='', item_id='c1')
    after = fc.compute(b, today=TODAY)
    assert after.end == before.end                                                  # the same money, just earlier
    assert after.now == before.now - 6000                                            # counted against checking now
    p0 = paydays.periods(b, after, today=TODAY)[0]
    assert {r.id for r in p0.rows} == {'grocery'}                                    # lawn is used up, c1 in a bucket
    assert p0.transfers == ()


def test_undo_of_a_change_counts_a_charge_taken_back_since() -> None:
    """The charge came off the row before Change kept its amount, so taking it back raises that amount too (D-142)."""
    b = cb.charge(household(), 'grocery', 'blue', 8000, on=TODAY, by='sam', item_id='c1')
    b = ledger.change_amount(b, 'grocery', 0)
    b = cb.uncharge(b, 'c1')
    r = by(b)['grocery']
    assert (r.amount, r.amount_was, r.charges_at_change) == (8000, 25000, ())
    assert by(ledger.undo_change(b, 'grocery')) == by(replace(household(), rows=tuple(
        replace(x, overridden=True) if x.id == 'grocery' else x for x in household().rows)))


def test_undo_of_a_change_leaves_out_a_charge_made_after_it() -> None:
    b = ledger.change_amount(household(), 'grocery', 15000)
    b = cb.uncharge(cb.charge(b, 'grocery', 'blue', 8000, on=TODAY, by='sam', item_id='c1'), 'c1')
    assert by(b)['grocery'].amount == 15000
    assert by(ledger.undo_change(b, 'grocery'))['grocery'].amount == 25000


@pytest.mark.parametrize('order', [('c1', 'c2'), ('c2', 'c1')])
def test_undo_of_a_change_with_a_charge_on_each_side(order: tuple[str, str]) -> None:
    b = cb.charge(household(), 'grocery', 'blue', 8000, on=TODAY, by='sam', item_id='c1')
    b = ledger.change_amount(b, 'grocery', 10000)
    b = ledger.change_amount(b, 'grocery', 9000)                    # a second Change keeps the first amount
    b = cb.charge(b, 'grocery', 'blue', 3000, on=TODAY, by='sam', item_id='c2')
    for i in order:
        b = cb.uncharge(b, i)
    assert by(b)['grocery'].amount == 17000
    r = by(ledger.undo_change(b, 'grocery'))['grocery']
    assert (r.amount, r.amount_was, r.charges_at_change) == (25000, None, None)


def with_credit(cents: int) -> Budget:
    return cb.add_credit(household(), 'blue', cents)


def test_undo_of_a_change_keeps_a_charge_the_credit_paid_since() -> None:
    b = ledger.change_amount(with_credit(8000), 'grocery', 15000)
    b = cb.charge(b, 'grocery', 'blue', 8000, on=TODAY, by='sam', item_id='c1')
    assert by(b)['c1'].state is RowState.CLEARED
    b = ledger.undo_change(b, 'grocery')
    assert by(b)['grocery'].amount == 17000                         # 250.00 less the 80.00 that is on the card
    b = cb.uncharge(b, 'c1')
    assert by(b)['grocery'].amount == 25000 and cb.credit_of(b, 'blue') == 8000


def test_undo_of_a_change_does_not_take_off_an_earlier_paid_charge_again() -> None:
    b = cb.charge(with_credit(8000), 'grocery', 'blue', 8000, on=TODAY, by='sam', item_id='c1')
    b = ledger.change_amount(b, 'grocery', 10000)
    assert by(ledger.undo_change(b, 'grocery'))['grocery'].amount == 17000
    old = replace(b, rows=tuple(replace(r, charges_at_change=None) for r in b.rows))      # changed before 0036
    assert by(ledger.undo_change(old, 'grocery'))['grocery'].amount == 17000


def test_undo_of_a_change_when_the_charge_used_up_the_earlier_amount() -> None:
    raised = ledger.change_amount(with_credit(40000), 'grocery', 50000)
    b = ledger.undo_change(cb.charge(raised, 'grocery', 'blue', 25000, on=TODAY, by='', item_id='c1'), 'grocery')
    r = by(b)['grocery']
    assert (r.amount, r.state, r.cleared_on) == (0, RowState.CLEARED, TODAY)
    r = by(cb.uncharge(b, 'c1'))['grocery']
    assert (r.amount, r.state) == (25000, RowState.OPEN)
    with pytest.raises(ValueError, match='more than the earlier amount'):
        ledger.undo_change(cb.charge(raised, 'grocery', 'blue', 40000, on=TODAY, by='', item_id='c1'), 'grocery')
