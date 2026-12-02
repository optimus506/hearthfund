"""Suggested amounts from payment history (D-108)."""
from dataclasses import replace
from datetime import timedelta

import pytest

from factories import D, budget, row, rule, schedule, series, txn
from hbudget.core import ledger
from hbudget.core.models import CardTxn, Direction, Horizon, RowState
from hbudget.core.suggest import apply, drifting, month_spec, payments, suggest

TODAY = D(2030, 1, 10)
WATER = series('water', 'bill', 15000, schedule('monthly', D(2029, 1, 1), day=5), name='Water')
RULES = (rule('w', 'bill', ('CITY WATER',), targets=('water',)),
         rule('p', 'pay', ('PAYROLL',), direction=Direction.IN, targets=('pay',)),
         rule('g', 'bill', ('GYM',), targets=('Gym',)))      # by name

# a year of made-up water bills: about $190 April to November, about $95 December to March
WATER_YEAR = {1: 9500, 2: 9000, 3: 10000, 4: 18500, 5: 19500, 6: 19000, 7: 19000, 8: 18500, 9: 19500,
              10: 19000, 11: 18500, 12: 9500}


def water_hist():
    out = []
    for m, amt in WATER_YEAR.items():
        y = 2029
        out.append(txn('w%02d' % m, D(y, m, 15), -amt, 'CITY WATER UTIL'))
    return out


def water_budget(**kw):
    b = budget(as_of=D(2030, 1, 1), series=(WATER,), rules=RULES, horizon=Horizon('fixed', end=D(2030, 12, 31)), **kw)
    return ledger.generate(b, D(2030, 12, 31))


def test_month_spec():
    assert month_spec([4, 5, 6]) == '4-6'
    assert month_spec([12, 1, 2]) == '12-2'
    assert month_spec([7]) == '7'


def test_flat_averages_round_up_to_five_dollars():
    s = suggest(water_budget(), water_hist(), [], 'water', today=TODAY)
    by = {x.id: x for x in s.suggestions}
    # last 3: Oct 190, Nov 185, Dec 95 -> 156.67 -> 160
    assert by['flat-3'].amount == 16000
    # last 6: Jul..Dec 190+185+195+190+185+95 = 1040 / 6 = 173.33 -> 175
    assert by['flat-6'].amount == 17500
    # all 12: 1895 / 12 = 157.92 -> 160, the same as the last 3: listed once
    assert 'flat-12' not in by
    assert len(s.payments) == 12 and s.payments[0].on == D(2029, 12, 15)
    assert [v for _, v in s.periods][:2] == [9500, 9000]


def test_seasonal_matches_a_hand_calculation_and_applies_like_set_series_seasonal():
    b = water_budget()
    s = suggest(b, water_hist(), [], 'water', today=TODAY)
    sea = next(x for x in s.suggestions if x.id == 'seasonal')
    # Apr-Nov: (185+195+190+190+185+195+190+185)/8 = 189.375 -> 190; Dec-Mar: (95+95+90+100)/4 = 95
    assert dict(sea.months) == {'4-11': 19000, '12-3': 9500}
    from_date = D(2030, 1, 1)
    mine, _ = apply(b, 'water', months=sea.months, from_date=from_date)
    theirs, _ = ledger.set_month_amounts(b, 'water', [(ledger.parse_months(k), v) for k, v in sea.months], from_date)
    assert sorted((r.id, r.amount) for r in mine.rows) == sorted((r.id, r.amount) for r in theirs.rows)
    assert mine.series_by_id()['water'].month_amounts == theirs.series_by_id()['water'].month_amounts
    assert sea.effect is not None and sea.effect.changes == 11      # Feb-Dec: from today (1/10) on


def test_last_year_uses_each_months_payment():
    s = suggest(water_budget(), water_hist(), [], 'water', today=TODAY)
    ly = next(x for x in s.suggestions if x.id == 'last-year')
    assert dict(ly.months) == {str(m): v for m, v in WATER_YEAR.items()}


def test_no_seasonal_when_amounts_hardly_change():
    h = [txn('w%d' % m, D(2029, m, 5), -(15000 + 100 * (m % 3)), 'CITY WATER') for m in range(1, 13)]
    s = suggest(water_budget(), h, [], 'water', today=TODAY)
    assert 'seasonal' not in {x.id for x in s.suggestions}
    assert 'hardly change' in s.why_not_seasonal


def test_few_payments_give_one_flat_suggestion():
    h = [txn('a', D(2029, 12, 5), -12000, 'CITY WATER'), txn('b', D(2029, 11, 5), -13000, 'CITY WATER')]
    s = suggest(water_budget(), h, [], 'water', today=TODAY)
    assert [(x.id, x.amount) for x in s.suggestions if x.kind == 'flat'] == [('flat-2', 12500)]
    assert 'at least 4' in s.why_not_seasonal


def test_cleared_rows_are_payments_and_a_shared_line_is_split():
    other = series('sewer', 'bill', 5000, schedule('monthly', D(2029, 1, 1), day=5))
    rows = (row('r1', 'Water', 15000, D(2029, 12, 5), series_id='water', state=RowState.CLEARED, cleared_txn_id='t1'),
            row('r2', 'Water', 15000, D(2029, 11, 5), series_id='water', state=RowState.CLEARED, cleared_txn_id='t2'),
            row('s2', 'Sewer', 5000, D(2029, 11, 5), series_id='sewer', state=RowState.CLEARED, cleared_txn_id='t2'))
    b = budget(as_of=D(2030, 1, 1), series=(WATER, other), rows=rows, rules=())
    h = [txn('t1', D(2029, 12, 6), -16000, 'ONLINE PMT'), txn('t2', D(2029, 11, 6), -24000, 'ONLINE PMT')]
    ps = payments(b, h, [], 'water', since=D(2029, 1, 1), through=TODAY)
    assert [(p.txn_id, p.amount, p.row_id) for p in ps] == [('t1', 16000, 'r1'), ('t2', 18000, 'r2')]


def test_a_linked_line_is_not_counted_again_by_its_rule():
    rows = (row('r1', 'Water', 15000, D(2029, 12, 5), series_id='water', state=RowState.CLEARED, cleared_txn_id='t1'),)
    b = budget(as_of=D(2030, 1, 1), series=(WATER,), rows=rows, rules=RULES)
    h = [txn('t1', D(2029, 12, 6), -16000, 'CITY WATER'), txn('t0', D(2029, 11, 6), -14000, 'CITY WATER'),
         txn('rf', D(2029, 10, 6), 3000, 'CITY WATER REFUND')]            # money in is not a bill payment
    ps = payments(b, h, [], 'water', since=D(2029, 1, 1), through=TODAY)
    assert [(p.txn_id, p.row_id) for p in ps] == [('t1', 'r1'), ('t0', None)]


def test_card_purchases_count_for_a_card_paid_item_by_rule_name():
    gym = series('gym', 'bill', 4000, schedule('monthly', D(2029, 1, 1), day=1), name='Gym', card='blue')
    b = budget(as_of=D(2030, 1, 1), series=(gym,), rules=RULES)
    cards = [CardTxn('c1', D(2029, 12, 1), D(2029, 12, 2), -4500, 'GYM CLUB', 'Other'),
             CardTxn('c2', D(2029, 11, 1), D(2029, 11, 2), 4500, 'GYM CLUB REFUND', 'Payment')]
    ps = payments(b, [], cards, 'gym', since=D(2029, 1, 1), through=TODAY)
    assert [(p.txn_id, p.source, p.amount) for p in ps] == [('c1', 'card', 4500)]
    assert payments(replace(b, series=(replace(gym, card=None),)), [], cards, 'gym', since=D(2029, 1, 1),
                    through=TODAY) == []


def test_income_gets_average_rounded_down_and_lowest():
    pay = series('pay', 'income', 19000, schedule('weekly', D(2029, 10, 5)), name='Pay')
    b = budget(as_of=D(2030, 1, 1), series=(pay,), rules=RULES)
    amounts = [25000, 26000, 24000, 25500, 23900, 26100]
    h = [txn('p%d' % i, D(2029, 11, 2) + timedelta(days=7 * i), a, 'PAYROLL') for i, a in enumerate(amounts)]
    s = suggest(b, h, [], 'pay', today=TODAY)
    by = {x.id: x.amount for x in s.suggestions}
    assert by['flat-3'] == 25000                    # (25500+23900+26100)/3 = 251.67 -> 250 (down)
    assert 'flat-6' not in by                       # 1505/6 = 250.83 -> 250 (down): the same amount, listed once
    assert by['lowest-3'] == 23900 and 'lowest-6' not in by     # same lowest is listed once
    assert 'not pay' in s.why_not_seasonal


def test_flat_dedupes_equal_amounts():
    pay = series('pay', 'income', 19000, schedule('weekly', D(2029, 10, 5)), name='Pay')
    b = budget(as_of=D(2030, 1, 1), series=(pay,), rules=RULES)
    h = [txn('p%d' % i, D(2029, 11, 2) + timedelta(days=7 * i), 25000, 'PAYROLL') for i in range(6)]
    s = suggest(b, h, [], 'pay', today=TODAY)
    assert [x.id for x in s.suggestions] == ['flat-3', 'lowest-3']


def test_apply_flat_drops_seasonal_and_keeps_hand_changed_rows_unless_ticked():
    b = water_budget()
    b = ledger.set_month_amounts(b, 'water', [(frozenset({6, 7}), 30000)], D(2030, 1, 1))[0]
    june = next(r for r in b.rows if r.due_date == D(2030, 6, 5))
    march = next(r for r in b.rows if r.due_date == D(2030, 3, 5))
    b = ledger.change_amount(b, march.id, 9900)
    s = suggest(b, water_hist(), [], 'water', today=TODAY, from_date=D(2030, 2, 1))
    assert [r.id for r in s.hand_changed] == [march.id]
    new, changes = apply(b, 'water', amount=18000, from_date=D(2030, 2, 1))
    got = {r.id: r.amount for r in new.rows}
    assert got[june.id] == 18000 and got[march.id] == 9900
    assert new.series_by_id()['water'].month_amounts == () and new.series_by_id()['water'].amount == 18000
    assert all(c.due_date >= D(2030, 2, 1) for c in changes)
    jan = next(r for r in b.rows if r.due_date == D(2030, 1, 5))
    assert got[jan.id] == jan.amount                                 # before from_date: left alone
    new2, _ = apply(b, 'water', amount=18000, from_date=D(2030, 2, 1), include={march.id})
    assert {r.id: r.amount for r in new2.rows}[march.id] == 18000


def test_apply_checks_its_input():
    b = water_budget()
    with pytest.raises(ValueError, match='one amount'):
        apply(b, 'water', from_date=TODAY)
    with pytest.raises(ValueError, match='one amount'):
        apply(b, 'water', amount=1, months=(('1', 2),), from_date=TODAY)
    with pytest.raises(ValueError, match='magnitudes'):
        apply(b, 'water', amount=-1, from_date=TODAY)
    with pytest.raises(KeyError):
        apply(b, 'nope', amount=1, from_date=TODAY)
    cyc = replace(b, series=(replace(WATER, cycle_amounts=(1, 2)),))
    with pytest.raises(ValueError, match='list of amounts'):
        apply(cyc, 'water', amount=1, from_date=TODAY)
    s = suggest(cyc, water_hist(), [], 'water', today=TODAY)
    assert s.suggestions and all(x.effect is None for x in s.suggestions)


def test_effects_show_the_forecast_low_and_end():
    b = water_budget()
    s = suggest(b, water_hist(), [], 'water', today=TODAY)
    flat = next(x for x in s.suggestions if x.id == 'flat-3')
    assert flat.effect is not None
    # the 11 rows from today on go from 150 to 160: the end balance is 11 x 10 lower
    assert s.before.end - flat.effect.end == 11 * 1000
    assert flat.effect.changes == 11 and flat.effect.low <= s.before.low


def test_suggest_checks_its_input():
    with pytest.raises(ValueError):
        suggest(water_budget(), [], [], 'water', today=TODAY, months_back=0)
    with pytest.raises(KeyError):
        suggest(water_budget(), [], [], 'nope', today=TODAY)
    s = suggest(water_budget(), [], [], 'water', today=TODAY)
    assert s.suggestions == () and s.payments == ()


def test_weekly_payments_are_summed_per_week():
    groc = series('groc', 'bill', 10000, schedule('weekly', D(2029, 12, 3)), name='Groc')
    b = budget(as_of=D(2030, 1, 1), series=(groc,), rules=(rule('g', 'bill', ('MARKET',), targets=('groc',)),))
    h = [txn('a', D(2029, 12, 3), -4000, 'MARKET'), txn('b', D(2029, 12, 5), -5000, 'MARKET'),   # one week: 90
         txn('c', D(2029, 12, 10), -11000, 'MARKET')]
    s = suggest(b, h, [], 'groc', today=TODAY)
    assert [v for _, v in s.periods] == [9000, 11000]


def test_drifting_notes_bills_whose_last_three_payments_are_all_off():
    b = water_budget()
    h = [txn('a', D(2029, 10, 5), -23000, 'CITY WATER'), txn('b', D(2029, 11, 5), -22000, 'CITY WATER'),
         txn('c', D(2029, 12, 5), -24000, 'CITY WATER')]
    d = drifting(b, h, [], today=TODAY)
    assert [(x.series_id, x.row_amount, x.typical) for x in d] == [('water', 15000, 23000)]
    h[1] = txn('b', D(2029, 11, 5), -15500, 'CITY WATER')                # one close to the row: no note
    assert drifting(b, h, [], today=TODAY) == []
    seasonal = ledger.set_month_amounts(b, 'water', [(frozenset({10, 11, 12}), 23000)], D(2030, 1, 1))[0]
    h[1] = txn('b', D(2029, 11, 5), -22000, 'CITY WATER')
    assert drifting(seasonal, h, [], today=TODAY) == []                  # matches the seasonal amounts

