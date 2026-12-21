"""Holds (D-127): money out with no date that counts first until it is spent, released or past its latest date."""
from __future__ import annotations

from dataclasses import replace

import pytest

from factories import D, budget, chain, row, rule
from hbudget.core import alerts
from hbudget.core import forecast as fc
from hbudget.core.ledger import add_row, make_hold, move_row, set_hold_by, unhold
from hbudget.core.models import Direction, Kind, RowState, is_late
from hbudget.core.paydays import periods
from hbudget.core.reconcile import apply, assignable, match, prepare

TODAY = D(2029, 3, 10)


def base(**kw):
    rows = (row('late', 'Phone', 5000, D(2029, 3, 1)),                 # open and late: a normal row
            row('pay', 'Pay', -200000, D(2029, 3, 10)),
            row('rent', 'Rent', 90000, D(2029, 3, 10), seq=1))
    return budget(100000, as_of=D(2029, 3, 10), rows=rows, **kw)


def test_a_hold_counts_first_before_late_rows_and_the_payday():
    b = add_row(base(), 'h', 'Vacation', Kind.SPENDING, 300000, D(2029, 1, 5), hold=True)
    f = fc.compute(b, today=TODAY)
    assert [p.row_id for p in f.points] == ['h', 'late', 'pay', 'rent']
    assert f.points[0].balance == 100000 - 300000 and f.points[0].order_date == b.as_of
    assert f.low == -200000 - 5000
    # later days: still first, without being moved
    later = replace(b, as_of=D(2029, 6, 1))
    assert fc.compute(later, today=D(2029, 6, 1)).points[0].row_id == 'h'


def test_a_hold_is_not_late_until_its_latest_date():
    b = add_row(base(), 'h', 'Vet', Kind.BILL, 80000, D(2029, 1, 5), hold=True, hold_by=D(2029, 3, 31))
    h = next(r for r in b.rows if r.id == 'h')
    assert not is_late(h, TODAY) and is_late(h, D(2029, 4, 1))
    assert all(r.id != 'h' for r in alerts.unscheduled(b, today=TODAY))
    f = fc.compute(b, today=TODAY)
    assert not [a for a in alerts.evaluate(b, f, today=TODAY) if a.row_id == 'h']
    late = [a for a in alerts.evaluate(b, f, today=D(2029, 4, 1)) if a.code == 'hold_late']
    assert [a.row_id for a in late] == ['h']
    # no date at all: never late
    b = set_hold_by(b, 'h', None)
    assert not is_late(next(r for r in b.rows if r.id == 'h'), D(2030, 1, 1))


def test_hold_rules():
    b = base()
    with pytest.raises(ValueError, match='money in'):
        add_row(b, 'h', 'X', Kind.INCOME, 100, TODAY, hold=True)
    with pytest.raises(ValueError, match='above 0'):
        add_row(b, 'h', 'X', Kind.BILL, 0, TODAY, hold=True)
    with pytest.raises(ValueError, match='Charge to card'):
        add_row(b, 'h', 'X', Kind.BILL, 100, TODAY, hold=True, card='bluecard')
    with pytest.raises(ValueError, match='before the day'):
        add_row(b, 'h', 'X', Kind.BILL, 100, TODAY, hold=True, hold_by=D(2029, 3, 1))
    with pytest.raises(ValueError, match='only a hold'):
        add_row(b, 'h', 'X', Kind.BILL, 100, TODAY, hold_by=D(2029, 4, 1))
    b = add_row(b, 'h', 'X', Kind.BILL, 100, TODAY, hold=True)
    with pytest.raises(ValueError, match='no date'):
        move_row(b, 'h', 'pay')
    with pytest.raises(ValueError, match='not a hold'):
        set_hold_by(b, 'rent', None)


def test_pay_now_makes_it_an_ordinary_row_due_today():
    b = add_row(base(), 'h', 'Vet', Kind.BILL, 80000, D(2029, 1, 5), hold=True, hold_by=D(2029, 2, 1))
    b = unhold(b, 'h', TODAY)
    h = next(r for r in b.rows if r.id == 'h')
    assert not h.hold and h.hold_by is None and h.due_date == h.order_date == TODAY
    assert [p.row_id for p in fc.compute(b, today=TODAY).points] == ['late', 'pay', 'rent', 'h']


def test_holds_are_in_the_first_pay_period():
    b = add_row(base(), 'h', 'Vacation', Kind.SPENDING, 300000, D(2029, 1, 5), hold=True)
    b = replace(b, rows=(*b.rows, row('pay2', 'Pay', -200000, D(2029, 3, 24))))
    p = periods(b, fc.compute(b, today=D(2029, 3, 9)), today=D(2029, 3, 9))
    assert 'h' in [r.id for r in p[0].rows]


def test_postings_of_any_date_use_up_a_hold():
    """A payee rule that names the hold matches it whatever its date: an allowance takes each posting off it."""
    hold_day = D(2029, 1, 5)
    b = budget(100000, as_of=D(2029, 2, 28), rules=(
        rule('trip', 'allowance', ('AIRLINE', 'HOTEL'), targets=('Vacation',), direction=Direction.OUT),))
    b = make_hold(b, 'h', 'Vacation', 300000, hold_day)
    res = match(b, prepare(chain(100000, [('a', D(2029, 3, 2), -80000, 'AIRLINE'),
                                          ('c', D(2029, 6, 20), -50000, 'HOTEL')]), b))
    assert [(m.row_id, m.amount) for m in res.auto] == [('h', 80000), ('h', 50000)]
    done = apply(b, res, {}, today=D(2029, 6, 21))
    h = next(r for r in done.budget.rows if r.id == 'h')
    assert h.state is RowState.OPEN and h.amount == 170000 and h.paid == 130000 and h.hold
    # a bill rule clears it when the posting is about the whole amount
    b2 = budget(100000, as_of=D(2029, 2, 28), rules=(rule('vet', 'bill', ('ANIMAL',), targets=('Vet',)),))
    b2 = add_row(b2, 'v', 'Vet', Kind.BILL, 80000, hold_day, hold=True)
    res = match(b2, prepare(chain(100000, [('a', D(2029, 5, 2), -80000, 'ANIMAL HOSPITAL')]), b2))
    assert [m.row_id for m in res.auto] == ['v']


def test_holds_are_offered_for_an_unmatched_posting_whatever_its_date():
    b = make_hold(budget(100000, as_of=D(2029, 2, 28)), 'h', 'Vet', 80000, D(2028, 6, 1))
    res = match(b, prepare(chain(100000, [('a', D(2029, 3, 2), -30000, 'ANIMAL HOSPITAL')]), b))
    assert assignable(b, res)['a'][0] == 'h'
