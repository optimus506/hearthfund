"""Trash (D-109): what a delete keeps, and restore puts back exactly."""
from dataclasses import replace

import pytest

from factories import D, budget, schedule, series
from hbudget.core import forecast as fc
from hbudget.core import ledger
from hbudget.core.models import Account, AccountKind, ExpectedItem, Horizon, PayeeRule, RowState, RuleKind, Status
from hbudget.core.trash import delete_account, delete_expected, delete_rule, delete_series, restore

TODAY = D(2029, 3, 10)
PAY = series('pay', 'income', 200000, schedule('semimonthly', D(2029, 1, 1), days=(1, 15)), name='Pay')
CARDBILL = series('gym', 'bill', 4000, schedule('monthly', D(2029, 1, 1), day=20), name='Gym', card='blue',
                  status=Status.AUTOPAY, labels=('blue card',), notes='call to cancel', funded_by='pay')
RENT = series('rent', 'bill', 100000, schedule('monthly', D(2029, 1, 1), day=1), name='Rent', funded_by='gym')


def base():
    b = budget(as_of=D(2029, 3, 1), series=(PAY, CARDBILL, RENT), horizon=Horizon('fixed', end=D(2029, 8, 31)))
    b = ledger.generate(b, D(2029, 8, 31))
    rows = sorted((r for r in b.rows if r.series_id == 'gym'), key=lambda r: r.due_date)
    b = ledger.clear_row(b, rows[0].id, 't1', D(2029, 3, 20))          # March: cleared
    b = ledger.change_amount(b, rows[1].id, 4500)                       # April: changed by hand
    b = ledger.mark_status(b, rows[2].id, Status.MANUAL)                 # May: its own status
    b = replace(b, rows=tuple(replace(r, note='paid by phone', labels=('x',)) if r.id == rows[3].id else r
                              for r in b.rows))
    return b


def key(b):
    return (sorted(b.rows, key=lambda r: r.id), b.series)


def test_delete_and_restore_a_series_gives_the_same_rows_and_forecast():
    b = base()
    gone, t = delete_series(b, 'gym', today=TODAY)
    assert 'gym' not in gone.series_by_id()
    assert gone.series_by_id()['rent'].funded_by is None
    left = [r for r in gone.rows if r.name == 'Gym']
    assert {r.state for r in left} >= {RowState.CLEARED} and all(r.series_id is None for r in left)
    assert len(left) == 2                                   # the cleared row and the one changed by hand
    assert t.kind == 'series' and t.name == 'Gym' and t.position == 1 and t.funded == ('rent',)
    back = restore(gone, t)
    assert key(back) == key(b)
    assert fc.compute(back, today=TODAY) == fc.compute(b, today=TODAY)


def test_restore_refuses_an_id_in_use_and_skips_rows_whose_id_is_taken():
    b = base()
    gone, t = delete_series(b, 'gym', today=TODAY)
    again = replace(gone, series=(*gone.series, CARDBILL))
    with pytest.raises(ValueError, match='exists again'):
        restore(again, t)
    first = t.rows[0]
    taken = replace(gone, rows=(*gone.rows, replace(first, name='Other')))
    back = restore(taken, t)
    assert [r.name for r in back.rows if r.id == first.id] == ['Other']


def test_restore_keeps_a_left_behind_row_linked_to_something_else():
    b = base()
    gone, t = delete_series(b, 'gym', today=TODAY)
    kept = t.detached[0]
    moved = replace(gone, rows=tuple(replace(r, series_id='rent') if r.id == kept else r for r in gone.rows))
    back = restore(moved, t)
    assert next(r for r in back.rows if r.id == kept).series_id == 'rent'


def test_expected_rule_and_debt_go_back_where_they_were():
    e1, e2 = ExpectedItem('a', 'A', 100, 'in', TODAY), ExpectedItem('b', 'B', 200, 'out', TODAY)
    r1, r2 = PayeeRule('r1', 'R1', RuleKind.BILL, ('X',)), PayeeRule('r2', 'R2', RuleKind.BILL, ('Y',))
    a1 = Account('blue', 'Blue card', AccountKind.CREDIT_CARD, 5000, history=((TODAY, 5000),))
    inv = Account('brokerage', 'Brokerage', AccountKind.INVESTMENT, 9000)
    b = budget(expected=(e1, e2), rules=(r1, r2), accounts=(a1, inv))
    for fn, what in ((delete_expected, 'a'), (delete_rule, 'r1'), (delete_account, 'blue')):
        gone, t = fn(b, what)
        assert t.item_id == what
        assert restore(gone, t) == b
        with pytest.raises(ValueError, match='exists again'):
            restore(b, t)
    with pytest.raises(KeyError):
        delete_account(b, 'brokerage')                     # investments have their own page
    with pytest.raises(KeyError):
        delete_rule(b, 'nope')


def test_reopen_row_puts_back_the_row_before_or_just_opens_it():
    b = base()
    cleared = next(r for r in b.rows if r.state is RowState.CLEARED)
    before = replace(cleared, state=RowState.OPEN, cleared_txn_id=None, cleared_on=None, amount=3900)
    back = ledger.reopen_row(b, cleared.id, before)
    assert next(r for r in back.rows if r.id == cleared.id) == before
    plain = next(r for r in ledger.reopen_row(b, cleared.id).rows if r.id == cleared.id)
    assert plain.state is RowState.OPEN and plain.cleared_txn_id is None and plain.amount == cleared.amount
    done = ledger.mark_done(b, next(r for r in b.rows if r.state is RowState.OPEN).id, TODAY)
    marked = next(r for r in done.rows if r.state is RowState.CLEARED and r.cleared_txn_id is None)
    with pytest.raises(ValueError, match='cleared against a bank line'):
        ledger.reopen_row(done, marked.id)
