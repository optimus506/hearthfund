"""D-121: purchases a linked card shows join the bucket when they match a planned row; items waiting too long are
pointed out; a charged bill counts once in the plan and the check-up."""
from __future__ import annotations

from datetime import timedelta

from factories import D, budget, row, rule, txn
from hbudget.core import alerts, checkup, flow
from hbudget.core import cardbucket as cb
from hbudget.core import forecast as fc
from hbudget.core.models import Account, AccountKind, Budget, CardTxn, FlowGroup, RowState, Status

TODAY = D(2029, 3, 17)
CARD = Account('card-a', 'Card A', AccountKind.CREDIT_CARD, balance=0)


def household(*rows, **kw) -> Budget:  # type: ignore[no-untyped-def]
    return budget(start=100000, as_of=D(2029, 3, 10), accounts=(CARD,), rows=rows, **kw)


def buy(tid: str, day, cents: int, desc: str = 'SHOP') -> CardTxn:  # type: ignore[no-untyped-def]
    return CardTxn(tid, day, day, -cents, desc, 'Other')


def test_a_purchase_matching_a_planned_card_row_joins_the_bucket() -> None:
    b = household(row('stream', 'Streaming', 1599, D(2029, 3, 14), card='card-a'),
                  row('club', 'Widget club', 4000, D(2029, 3, 20), card='card-a'),
                  row('gas', 'Gas', 6000, D(2029, 3, 15), card='card-a', kind='spending'),
                  row('home', 'Phone', 5500, D(2029, 3, 15)),                      # not on the card
                  rules=(rule('club', 'bill', ('WIDGET CLUB',), targets=('Widget club',)),))
    got, ids = cb.from_purchases(b, [buy('p1', D(2029, 3, 13), 1599, 'STREAMING CO'),     # same amount
                                     buy('p2', D(2029, 3, 16), 4250, 'WIDGET CLUB 22'),   # its rule names it
                                     buy('p3', D(2029, 3, 15), 5500, 'PHONE CO'),         # row not on the card
                                     buy('p4', D(2029, 3, 15), 2311, 'GAS STATION'),      # no match: left alone
                                     buy('p5', D(2029, 2, 1), 1599, 'STREAMING CO'),      # too old
                                     CardTxn('p6', TODAY, TODAY, 1599, 'REFUND', 'Other')], 'card-a', today=TODAY)
    assert ids == ['card-p1', 'card-p2']
    (bk,) = cb.buckets(got, TODAY)
    assert (bk.auto_total, bk.hand_total) == (1599 + 4250, 0)
    rows = {r.id: r for r in got.rows}
    assert rows['card-p1'].charge is not None and rows['card-p1'].charge.auto and rows['card-p1'].charge.by == ''
    assert rows['stream'].state is RowState.CLEARED and rows['club'].state is RowState.CLEARED   # used up
    assert rows['gas'].amount == 6000 and rows['home'].amount == 5500
    # the same purchases again change nothing; another card or no card account: nothing
    assert cb.from_purchases(got, [buy('p1', D(2029, 3, 13), 1599)], 'card-a', today=TODAY) == (got, [])
    assert cb.from_purchases(b, [buy('p1', D(2029, 3, 13), 1599)], 'nope', today=TODAY) == (b, [])
    # a wrong match is undone like any charge
    back = cb.uncharge(got, 'card-p1')
    assert {r.id: r for r in back.rows}['stream'].state is RowState.OPEN


def test_autopay_rows_and_charge_items_are_not_matched() -> None:
    b = household(row('ins', 'Ins', 3000, D(2029, 3, 18), card='card-a', status_override=Status.AUTOPAY),
                  row('g', 'Grocery', 9000, D(2029, 3, 10), kind='spending'))
    b = cb.charge(b, 'g', 'card-a', 3000, on=D(2029, 3, 12), by='sam', item_id='i1')    # an item of 30.00
    assert cb.from_purchases(b, [buy('p1', D(2029, 3, 14), 3000)], 'card-a', today=TODAY)[1] == []


def test_items_waiting_two_paydays_are_pointed_out() -> None:
    pay = (row('pay1', 'Pay', -200000, D(2029, 3, 2)), row('pay2', 'Pay', -200000, D(2029, 3, 16)))
    b = household(row('g', 'Grocery', 25000, D(2029, 3, 1), kind='spending'), *pay)
    b = cb.charge(b, 'g', 'card-a', 8000, on=D(2029, 3, 1), by='sam', item_id='i1')
    b = cb.charge(b, 'g', 'card-a', 2000, on=D(2029, 3, 10), by='sam', item_id='i2')
    assert [r.id for r in cb.stale(b, TODAY)] == ['i1']                  # paid twice since; i2 only once
    al = [x for x in alerts.evaluate(b, fc.compute(b, today=TODAY), today=TODAY) if x.code == 'card_bucket_stale']
    assert len(al) == 1 and al[0].row_id == 'i1' and '1 card charge has been waiting to move to Card A' in al[0].message
    # no pay rows: older than STALE_DAYS
    c = household(row('g', 'Grocery', 25000, D(2029, 3, 1), kind='spending'))
    c = cb.charge(c, 'g', 'card-a', 8000, on=D(2029, 3, 1), by='sam', item_id='i1')
    assert cb.stale(c, D(2029, 3, 1) + timedelta(days=cb.STALE_DAYS)) == []
    assert [r.id for r in cb.stale(c, D(2029, 3, 1) + timedelta(days=cb.STALE_DAYS + 1))] == ['i1']


def test_a_charged_row_counts_once_under_its_line() -> None:
    b = household(row('g', 'Grocery', 25000, D(2029, 3, 20), kind='spending', series_id='food'),
                  flow_groups=(FlowGroup('Food', series_ids=('food',)),))
    before = flow.planned(b, today=TODAY - timedelta(days=1))
    c = cb.charge(b, 'g', 'card-a', 8740, on=TODAY, by='sam', item_id='i1')
    after = flow.planned(c, today=TODAY - timedelta(days=1))
    total = {g.name: g.total for g in after.groups}
    assert total == {g.name: g.total for g in before.groups} == {'Food': 25000}


def test_the_check_up_budget_ignores_charged_rows() -> None:
    rows = tuple(row('w%d' % i, 'Water', 6000, D(2029, 3 + i, 5), series_id='water') for i in range(2))
    b = household(*rows, rules=(rule('water', 'bill', ('CITY WATER',), targets=('water',)),))
    b = cb.charge(b, 'w0', 'card-a', 2000, on=TODAY, by='sam', item_id='i1')
    hist = [txn('t1', D(2029, 2, 5), -6000, 'CITY WATER'), txn('t2', D(2029, 1, 5), -6000, 'CITY WATER')]
    (bill,) = checkup.compute(hist, b).bills
    assert bill.budget == 6000
