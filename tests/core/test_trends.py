from factories import D, budget, rule, schedule, series, txn
from hbudget.core.models import AlertSettings, CapRule, CardCategory, CardTxn, Direction, Settings
from hbudget.core.trends import Cell, cap_for_month, compute

TODAY = D(2029, 4, 10)
CATS = (CardCategory('Grocery', ('GROCERY',), weekly_series=('grocery',)), CardCategory('Fuel', ('FUEL',)),
        CardCategory('Eating out', ('CAFE',)), CardCategory('Lawn care', ('LAWN',), has_own_rows=True))
SHOP = rule('shop', 'track', ('MARKETPLACE',), direction=Direction.OUT)
WEEKLY = CapRule('w', 'Online shopping', ('shop',), 'week', 5000)
MONTHLY = CapRule('m', 'Online, monthly', ('shop',), 'month', 20000)


def card(i, d, amount, cat):
    return CardTxn('k%d' % i, d, d, amount, 'X', cat)


def household():
    grocery = series('grocery', 'spending', 10000, schedule('weekly', D(2029, 1, 1)), name='Grocery')
    return budget(series=(grocery,), rules=(SHOP,), card_categories=CATS,
                  settings=Settings(week_starts=0, alerts=AlertSettings(caps=(WEEKLY, MONTHLY))))


CARD = [card(1, D(2029, 3, 3), -20000, 'Grocery'), card(2, D(2029, 3, 20), -25000, 'Grocery'),
        card(3, D(2029, 3, 21), -3000, 'Fuel'), card(4, D(2029, 3, 22), -5000, 'Lawn care'),
        card(5, D(2029, 4, 2), -10000, 'Grocery'), card(6, D(2029, 4, 3), -700, 'Mystery'),
        card(7, D(2029, 4, 4), 40000, 'Payment')]
BANK = [txn('x', D(2029, 2, 20), -500, 'COFFEE'), txn('a', D(2029, 3, 6), -3000, 'MARKETPLACE'),
        txn('b', D(2029, 3, 14), -4000, 'MARKETPLACE'), txn('c', D(2029, 3, 15), 9000, 'MARKETPLACE'),
        txn('d', D(2029, 4, 2), -25000, 'MARKETPLACE')]


def test_card_categories_against_their_weekly_budget():
    t = compute(household(), BANK, CARD, today=TODAY, months=3)
    assert t.months == (D(2029, 2, 1), D(2029, 3, 1), D(2029, 4, 1)) and t.current == D(2029, 4, 1)
    by = {x.name: x for x in t.lines}
    # Eating out has no budget and nothing spent: left out; Lawn care has its own rows: left out
    assert [x.name for x in t.lines if x.source == 'card'] == ['Grocery', 'Fuel', 'Other']
    g = by['Grocery']
    # no card history before March; Mondays: 4 in Feb and Mar, 5 in April (the whole month, spent so far)
    assert g.cells == (Cell(D(2029, 2, 1), None, 40000), Cell(D(2029, 3, 1), 45000, 40000),
                       Cell(D(2029, 4, 1), 10000, 50000))
    assert (g.basis, g.spent, g.months_over, g.average(t.current)) == ('budget', 55000, 1, 45000)
    assert by['Fuel'].basis == '' and [c.cap for c in by['Fuel'].cells] == [None, None, None]
    assert [c.spent for c in by['Fuel'].cells] == [None, 3000, 0] and by['Fuel'].months_over == 0
    assert [c.spent for c in by['Other'].cells] == [None, 0, 700]     # a category that no longer exists


def test_spending_caps_by_month():
    t = compute(household(), BANK, CARD, today=TODAY, months=3)
    w, m = (x for x in t.lines if x.source == 'cap')
    assert (w.name, w.basis, w.cap_amount) == ('Online shopping', 'week', 5000)
    # bank history starts Feb 20, so February counts (nothing spent); money coming back is not spending
    assert [(c.spent, c.cap) for c in w.cells] == [(0, 20000), (7000, 20000), (25000, 25000)]
    assert w.months_over == 0                       # at the cap is not over it
    assert [(c.spent, c.cap) for c in m.cells] == [(0, 20000), (7000, 20000), (25000, 20000)]
    assert m.months_over == 1 and m.average(t.current) == 3500


def test_no_history_and_no_caps():
    t = compute(budget(card_categories=CATS), [], [], today=TODAY, months=2)
    assert [x.name for x in t.lines] == ['Grocery']                # budgeted, so listed with no spending
    assert all(c.spent is None for x in t.lines for c in x.cells)
    assert all(x.average(t.current) is None for x in t.lines)


def test_weekly_cap_counts_the_weeks_starting_in_the_month():
    assert cap_for_month(WEEKLY, D(2029, 4, 1), 0) == 25000        # Mondays 2, 9, 16, 23, 30
    assert cap_for_month(WEEKLY, D(2029, 1, 1), 0) == 25000        # the 1st is a Monday: 1 .. 29
    assert cap_for_month(WEEKLY, D(2029, 2, 1), 0) == 20000
    assert cap_for_month(MONTHLY, D(2029, 2, 1), 0) == 20000
