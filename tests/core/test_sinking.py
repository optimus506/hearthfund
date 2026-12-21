"""D-125: sinking funds save monthly toward a yearly cost, and the forecast spreads the cost over the months."""
from __future__ import annotations

from dataclasses import replace
from datetime import date as D

from factories import budget, row, schedule, series
from hbudget.core import forecast as fc
from hbudget.core import sinking
from hbudget.core.models import Account, AccountKind, Budget, Fund, RowState

SAVINGS = Account('sav', 'Savings', AccountKind.SAVINGS, balance=0)


def gifts(fund: Fund | None, *rows_, **kw) -> Budget:  # type: ignore[no-untyped-def]
    s = series('gifts', 'spending', 60000, schedule('yearly', D(2028, 1, 1), month=12, day=1), name='Christmas',
               fund=fund)
    rows = rows_ or (row('gifts:2029', 'Christmas', 60000, D(2029, 12, 1), series_id='gifts', kind='spending'),)
    return budget(as_of=D(2029, 3, 1), series=(s,), rows=rows, accounts=(SAVINGS,),
                  horizon=None, **kw)


def paid_row(amount: int, txn: str = 't28') -> object:
    return replace(row('gifts:2028', 'Christmas', 60000, D(2028, 12, 1), series_id='gifts', kind='spending'),
                   state=RowState.CLEARED, cleared_txn_id=txn, cleared_on=D(2028, 12, 1))


NEXT = row('gifts:2029', 'Christmas', 60000, D(2029, 12, 1), series_id='gifts', kind='spending')


def test_only_costs_that_come_round_less_than_monthly() -> None:
    assert sinking.eligible(gifts(None).series[0])
    monthly = series('m', 'bill', 100, schedule('monthly', D(2029, 1, 1), day=5))
    quarterly = series('q', 'bill', 100, schedule('monthly', D(2029, 1, 1), day=5, interval=3))
    pay = series('p', 'income', 100, schedule('yearly', D(2029, 1, 1), month=1, day=1))
    assert not sinking.eligible(monthly) and sinking.eligible(quarterly) and not sinking.eligible(pay)


def test_spread_evenly_up_to_the_due_date() -> None:
    b = gifts(Fund(started=D(2029, 1, 15)))
    st = sinking.status(b, b.series[0], on=D(2029, 3, 10))
    sets = [m for m in st.movements if m.kind == 'set']
    assert [m.on for m in sets][:2] == [D(2029, 2, 1), D(2029, 3, 1)] and len(sets) == 10   # Feb..Nov
    assert {m.amount for m in sets} == {6000}
    assert (st.saved, st.target, st.monthly, st.next_on, st.left, st.pct) == (12000, 60000, 6000, D(2029, 4, 1), 8, 20)


def test_already_saved_and_a_late_start_catch_up() -> None:
    b = gifts(Fund(started=D(2029, 9, 20), opening=15000))
    st = sinking.status(b, b.series[0], on=D(2029, 9, 20))
    assert (st.saved, st.monthly, st.left) == (15000, 22500, 2)                   # Oct and Nov share 45000


def test_the_forecast_holds_back_what_is_saved_and_spreads_the_cost() -> None:
    plain = fc.compute(gifts(None), today=D(2029, 3, 10))
    b = gifts(Fund(started=D(2029, 1, 15)))
    f = fc.compute(b, today=D(2029, 3, 10))
    assert f.end == plain.end                                                    # the same money in the end
    labels = [(p.label, p.amount) for p in f.points]
    assert labels[0] == ('Set aside: Christmas', 12000)                          # Feb and Mar, held back
    assert ('Christmas fund', -60000) in labels
    i = [p.label for p in f.points].index('Christmas')
    assert f.points[i - 1].label == 'Christmas fund'                             # pays just before the row
    assert f.points[i].balance == f.points[i - 2].balance                        # December takes no hit
    assert f.low == f.points[i].balance                                          # and never dips by the cost


def test_a_fund_in_another_account_moves_money_there_each_month() -> None:
    b = gifts(Fund(started=D(2029, 1, 15), account='sav'))
    f = fc.compute(b, today=D(2029, 3, 10))
    labels = [p.label for p in f.points]
    assert 'Set aside: Christmas' not in labels                                  # already out of checking
    assert labels.count('Move to Savings: Christmas') == 8 and 'From Savings: Christmas' in labels
    assert sinking.reserved(sinking.statuses(b, on=D(2029, 3, 10))) == 0


def test_a_leftover_lowers_the_next_cycle() -> None:
    b = gifts(Fund(started=D(2028, 1, 10)), paid_row(60000), NEXT, txn_amounts={'t28': -55000})
    st = sinking.status(b, b.series[0], on=D(2029, 3, 10), paid=b.txn_amounts)
    assert (st.last_target, st.last_paid, st.last_over) == (60000, 55000, 0)
    assert st.saved == 5000 + 3 * 5000                                           # carry + Jan..Mar of 55000/11
    assert st.monthly == 5000


def test_costing_more_than_saved_is_over_and_starts_again_from_zero() -> None:
    b = gifts(Fund(started=D(2028, 1, 10)), paid_row(60000), NEXT, txn_amounts={'t28': -70000})
    st = sinking.status(b, b.series[0], on=D(2029, 1, 31), paid=b.txn_amounts)
    assert (st.last_paid, st.last_over, st.saved) == (70000, 10000, 5455)        # 60000/11 rounded up


def test_a_released_leftover_goes_back_to_spending() -> None:
    fund = Fund(started=D(2028, 1, 10), released=((D(2028, 12, 20), 3000),))
    b = gifts(fund, paid_row(60000), NEXT, txn_amounts={'t28': -55000})
    st = sinking.status(b, b.series[0], on=D(2028, 12, 31), paid=b.txn_amounts)
    assert st.saved == 2000
    assert [m.kind for m in st.movements if m.on == D(2028, 12, 20)] == ['release']


def test_a_removed_row_ends_no_cycle() -> None:
    gone = replace(NEXT, id='gifts:2029', state=RowState.REMOVED)
    later = row('gifts:2030', 'Christmas', 60000, D(2030, 12, 1), series_id='gifts', kind='spending')
    b = gifts(Fund(started=D(2029, 1, 15)), gone, later)
    st = sinking.status(b, b.series[0], on=D(2029, 3, 10))
    assert (st.due, st.left) == (D(2030, 12, 1), 20) and st.monthly in (2727, 2728)   # 60000 over 22 months
