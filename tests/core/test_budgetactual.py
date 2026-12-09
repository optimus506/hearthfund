"""D-123: budget vs actual per recurring item, month by month, from the ledger rows."""
from __future__ import annotations

from dataclasses import replace
from datetime import date as D

from factories import budget, row, schedule, series, txn
from hbudget.core import budgetactual as ba
from hbudget.core import cardbucket as cb
from hbudget.core import ledger
from hbudget.core.models import Account, AccountKind, Budget, Kind, RowState

TODAY = D(2029, 3, 10)
BLUE = Account('blue', 'Blue card', AccountKind.CREDIT_CARD, balance=0)


def cleared(r, txn_id, on):  # type: ignore[no-untyped-def]
    return replace(r, state=RowState.CLEARED, cleared_txn_id=txn_id, cleared_on=on)


def household() -> tuple[Budget, list]:
    power = series('power', 'bill', 12000, schedule('monthly', D(2029, 1, 1), day=5), name='Power')
    pay = series('pay', 'income', 300000, schedule('monthly', D(2029, 1, 1), day=1), name='Pay')
    food = series('food', 'spending', 40000, schedule('monthly', D(2029, 1, 1), day=1), name='Food')
    rows = (
        cleared(row('power:01', 'Power', 12000, D(2029, 1, 5), series_id='power'), 't1', D(2029, 1, 5)),
        cleared(row('power:02', 'Power', 12000, D(2029, 2, 5), series_id='power'), 't2', D(2029, 2, 5)),
        row('power:03', 'Power', 12000, D(2029, 3, 12), series_id='power', nominal_date=D(2029, 3, 5)),
        cleared(row('pay:02', 'Pay', -300000, D(2029, 2, 1), series_id='pay'), 'p2', D(2029, 2, 1)),
        row('food:03', 'Food', 40000, D(2029, 3, 1), series_id='food', kind='spending'),
        row('oneoff', 'Plumber', 9000, D(2029, 2, 20)),
    )
    hist = [txn('t1', D(2029, 1, 5), -11800, 'POWER CO'), txn('t2', D(2029, 2, 5), -16000, 'POWER CO'),
            txn('p2', D(2029, 2, 1), 295000, 'EMPLOYER')]
    return budget(as_of=D(2029, 3, 1), series=(pay, power, food), rows=rows, accounts=(BLUE,)), hist


def line(rep: ba.Report, sid: str) -> ba.Line:
    return next(x for x in rep.lines if x.series_id == sid)


def cell(rep: ba.Report, sid: str, month: D) -> ba.Cell:
    return next(c for c in line(rep, sid).cells if c.month == month)


def test_months_back_crosses_the_year() -> None:
    assert ba.months_back(D(2029, 2, 14), 3) == (D(2028, 12, 1), D(2029, 1, 1), D(2029, 2, 1))


def test_planned_and_actual_per_month_with_verdicts() -> None:
    b, hist = household()
    rep = ba.compute(b, hist, today=TODAY, months=3)
    assert rep.months == (D(2029, 1, 1), D(2029, 2, 1), D(2029, 3, 1))
    assert [x.series_id for x in rep.lines] == ['pay', 'power', 'food']          # pay, bills, spending
    jan, feb = cell(rep, 'power', D(2029, 1, 1)), cell(rep, 'power', D(2029, 2, 1))
    assert (jan.planned, jan.actual, jan.verdict) == (12000, 11800, 'ok')
    assert (feb.planned, feb.actual, feb.verdict) == (12000, 16000, 'over')
    mar = cell(rep, 'power', D(2029, 3, 1))                 # due the 12th after a shift, still March by nominal date
    assert (mar.planned, mar.actual, mar.flags, mar.verdict) == (12000, 0, ('open',), 'open')
    p = cell(rep, 'pay', D(2029, 2, 1))
    assert (p.planned, p.actual, p.verdict) == (300000, 295000, 'ok')
    assert cell(rep, 'pay', D(2029, 1, 1)).rows == 0 and cell(rep, 'pay', D(2029, 1, 1)).verdict == 'none'
    pw = line(rep, 'power')
    assert (pw.planned, pw.actual, pw.verdict) == (36000, 27800, 'over')         # 27800 vs 24000 over the done months
    assert all(x.series_id != 'oneoff' for x in rep.lines)                     # one-offs are not per-bill lines
    bills = dict(rep.totals)[Kind.BILL]
    assert bills[1] == (D(2029, 2, 1), 12000, 16000)


def test_a_hand_change_keeps_the_original_budget() -> None:
    b, hist = household()
    b = ledger.change_amount(b, 'power:03', 15000)
    b = ledger.clear_row(b, 'power:03', 't3', D(2029, 3, 12))
    hist = [*hist, txn('t3', D(2029, 3, 12), -15000, 'POWER CO')]
    c = cell(ba.compute(b, hist, today=TODAY, months=3), 'power', D(2029, 3, 1))
    assert (c.planned, c.actual, c.flags, c.verdict) == (12000, 15000, ('changed',), 'over')


def test_marked_done_has_no_bank_record_and_removed_counts_nothing() -> None:
    b, hist = household()
    b = ledger.mark_done(b, 'power:03', D(2029, 3, 5))
    b = ledger.remove_row(b, 'food:03')
    rep = ba.compute(b, hist, today=TODAY, months=3)
    c = cell(rep, 'power', D(2029, 3, 1))
    assert (c.actual, c.flags, c.verdict) == (None, ('no_record',), 'none')
    f = cell(rep, 'food', D(2029, 3, 1))
    assert (f.planned, f.actual, f.flags, f.verdict) == (40000, 0, ('removed',), 'under')
    assert dict(rep.totals)[Kind.BILL][2] == (D(2029, 3, 1), 12000, 0)        # planned counts, no actual


def test_partial_payments_and_card_charges_are_actual() -> None:
    b, hist = household()
    b = ledger.reduce_row(b, 'food:03', 6000, 'g1')
    b = cb.charge(b, 'food:03', 'blue', 8000, on=TODAY, by='sam', item_id='c1')
    hist = [*hist, txn('g1', D(2029, 3, 3), -6000, 'GROCER')]
    c = cell(ba.compute(b, hist, today=TODAY, months=3), 'food', D(2029, 3, 1))
    assert (c.planned, c.actual, c.flags) == (40000, 14000, ('open',))
    b = cb.charge(b, 'food:03', 'blue', 30000, on=TODAY, by='sam', item_id='c2')   # more than was left: real amount
    c = cell(ba.compute(b, hist, today=TODAY, months=3), 'food', D(2029, 3, 1))
    assert (c.planned, c.actual, c.flags, c.verdict) == (40000, 44000, (), 'ok')   # 10% over is within the band


def test_one_posting_for_several_rows_is_split_by_their_amounts() -> None:
    b, hist = household()
    water = series('water', 'bill', 3000, schedule('monthly', D(2029, 1, 1), day=5), name='Water')
    rows = (*b.rows, cleared(row('water:02', 'Water', 3000, D(2029, 2, 5), series_id='water'), 't2', D(2029, 2, 5)))
    b = replace(b, series=(*b.series, water), rows=rows)
    rep = ba.compute(b, hist, today=TODAY, months=3)
    p, w = cell(rep, 'power', D(2029, 2, 1)), cell(rep, 'water', D(2029, 2, 1))
    assert (p.actual, w.actual) == (12800, 3200)                               # 16000 split 12000 : 3000
    assert p.flags == w.flags == ('shared',)


def test_a_posting_gone_from_history_falls_back_to_the_row() -> None:
    b, hist = household()
    c = cell(ba.compute(b, hist[1:], today=TODAY, months=3), 'power', D(2029, 1, 1))
    assert (c.planned, c.actual) == (12000, 12000)
