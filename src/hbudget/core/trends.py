"""Category trends with caps (D-126): spending per card category and per spending cap, month by month, against
what was budgeted or capped for each month."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from .budgetactual import months_back
from .cards import OTHER, spending
from .dates import add_months, week_start
from .models import BankTxn, Budget, CapRule, CardTxn
from .money import Cents
from .rules import classify

__all__ = ['Cell', 'Line', 'Trends', 'cap_for_month', 'compute']


@dataclass(frozen=True, slots=True)
class Cell:
    month: date
    spent: Cents | None              # None: no history reaches this month (not the same as nothing spent)
    cap: Cents | None                # None: no budget or cap for this line

    @property
    def over(self) -> bool:
        return self.spent is not None and self.cap is not None and self.spent > self.cap


@dataclass(frozen=True, slots=True)
class Line:
    source: Literal['card', 'cap']
    name: str
    cells: tuple[Cell, ...]
    basis: Literal['budget', 'week', 'month', '']   # the card budget lines, a weekly or monthly cap, or none
    cap_amount: Cents | None = None  # a cap's own amount per its period

    @property
    def spent(self) -> Cents:
        return sum(c.spent or 0 for c in self.cells)

    @property
    def months_over(self) -> int:
        return sum(1 for c in self.cells if c.over)

    def average(self, current: date) -> Cents | None:
        """Average per finished month with history (the current month is left out while it runs)."""
        done = [c.spent for c in self.cells if c.spent is not None and c.month < current]
        return (2 * sum(done) + len(done)) // (2 * len(done)) if done else None


@dataclass(frozen=True, slots=True)
class Trends:
    months: tuple[date, ...]
    current: date                    # first of this month: its figures are so far
    lines: tuple[Line, ...]


def cap_for_month(cap: CapRule, month: date, week_starts: int) -> Cents:
    """A monthly cap as it is; a weekly cap times the weeks that start in the month (as the card plan counts)."""
    if cap.period == 'month':
        return cap.amount
    end = add_months(month, 1)
    d = week_start(month, week_starts)
    if d < month:
        d += timedelta(days=7)
    n = 0
    while d < end:
        n += 1
        d += timedelta(days=7)
    return cap.amount * n


def _card_lines(budget: Budget, card_txns: Sequence[CardTxn], months: tuple[date, ...], until: date) -> list[Line]:
    cats = budget.card_categories
    shown = [c.name for c in cats if not c.has_own_rows]
    budgeted = {c.name for c in cats if c.weekly_series and not c.has_own_rows}
    own = {c.name for c in cats if c.has_own_rows}
    buys = [t for t in card_txns if t.amount < 0]
    first = min((t.purchased for t in buys), default=None)
    periods = {p.start: p for p in spending(card_txns, budget, cats, since=months[0], until=until)}
    spent: dict[str, Counter[date]] = defaultdict(Counter)
    for m, p in periods.items():
        for name, v in p.spent:
            if name not in own:
                spent[name if name in shown else OTHER][m] += v
    names = [*shown, OTHER]
    out = []
    for name in names:
        if name not in budgeted and not any(spent[name].values()):
            continue                 # a category with no budget and nothing spent in these months says nothing
        plan = {m: dict(periods[m].budget).get(name, 0) if m in periods else 0 for m in months}
        cells = tuple(Cell(m, None if first is None or add_months(m, 1) <= first else spent[name][m],
                           plan[m] if name in budgeted else None) for m in months)
        out.append(Line('card', name, cells, 'budget' if name in budgeted else ''))
    return out


def _cap_lines(budget: Budget, history: Sequence[BankTxn], months: tuple[date, ...]) -> list[Line]:
    ws = budget.settings.week_starts
    first = min((t.posted for t in history), default=None)
    out = []
    for cap in budget.settings.alerts.caps:
        per: Counter[date] = Counter()
        for t in history:
            if t.amount < 0 and t.posted >= months[0]:
                rule = classify(t, budget.rules)
                if rule is not None and rule.id in cap.rule_ids:
                    per[date(t.posted.year, t.posted.month, 1)] += -t.amount
        cells = tuple(Cell(m, None if first is None or add_months(m, 1) <= first else per[m],
                           cap_for_month(cap, m, ws)) for m in months)
        out.append(Line('cap', cap.name, cells, cap.period, cap.amount))
    return out


def compute(budget: Budget, history: Sequence[BankTxn], card_txns: Sequence[CardTxn], *, today: date,
            months: int = 6) -> Trends:
    """The last `months` months, the current one included: card categories (against their weekly spending lines)
    then spending caps (bank postings under the cap's payee rules, against the cap)."""
    span = months_back(today, months)
    end = add_months(span[-1], 1) - timedelta(days=1)   # the current month's whole budget, spent so far
    lines = _card_lines(budget, card_txns, span, end) + _cap_lines(budget, history, span)
    return Trends(span, span[-1], tuple(lines))
