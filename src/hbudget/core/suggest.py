"""Suggested amounts for a recurring item from what was really paid (D-108).

The payments of an item are found three ways, each bank line counted once:
1. rows of the item cleared (or partly paid) against a bank line: the line's amount, shared by row amount when one
   line paid several rows;
2. bank lines no row points at that a payee rule sends to the item (history from before the app, the demo);
3. for an item paid with a card, card purchases a payee rule sends to the item.

Payments are summed per period before averaging, so a bill paid in two parts counts once: per calendar month for
monthly and yearly items, per week for weekly ones, and per row (or per bank line) for the rest.

Nothing here changes the budget except `apply`, which works like ledger.set_series_amount (flat) or
ledger.set_month_amounts (seasonal) from a date, but leaves rows changed by hand alone unless they are named.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal

from . import forecast as fc
from .dates import add_months, week_start
from .ledger import RowChange
from .models import BankTxn, Budget, Cadence, CardTxn, Kind, LedgerRow, RowState, RuleKind, Series
from .money import Cents
from .rules import classify

__all__ = ['DRIFT_BP', 'Drift', 'Effect', 'Payment', 'Suggestion', 'Suggestions', 'apply', 'drifting', 'month_spec',
           'payments', 'suggest']

ROUND = 500                  # suggestions are rounded to $5: bills up, pay down
SEASON_SPREAD_BP = 14000     # seasonal is offered when the dearest month is at least 40% over the cheapest
SEASON_MIN_MONTHS = 4        # ... and at least this many months have a payment
GROUP_TOL_BP = 2000          # a month joins a seasonal group while within 20% of the group's average
DRIFT_BP = 1000              # Check-up note: the last 3 payments all more than 10% away from the row amount
DRIFT_COUNT = 3
FLAT_COUNTS = (3, 6, 12)
_RULE_KINDS = (RuleKind.BILL, RuleKind.ASK, RuleKind.PAY, RuleKind.ALLOWANCE)

SuggestionKind = Literal['flat', 'lowest', 'seasonal', 'last_year']


@dataclass(frozen=True, slots=True)
class Payment:
    on: date
    amount: Cents                    # magnitude
    source: Literal['bank', 'card']
    description: str
    txn_id: str
    row_id: str | None = None        # the row it cleared or paid part of
    row_due: date | None = None


@dataclass(frozen=True, slots=True)
class Effect:
    low: Cents
    low_date: date
    end: Cents
    changes: int                     # open rows whose amount changes


@dataclass(frozen=True, slots=True)
class Suggestion:
    id: str                          # 'flat-3', 'lowest-6', 'seasonal', 'last-year'
    kind: SuggestionKind
    label: str
    amount: Cents | None = None      # flat and lowest
    months: tuple[tuple[str, Cents], ...] = ()   # seasonal and last year: ("4-11", 19000), ("12-3", 9500)
    effect: Effect | None = None


@dataclass(frozen=True, slots=True)
class Suggestions:
    series_id: str
    name: str
    kind: Kind
    amount: Cents
    month_amounts: tuple[tuple[int, Cents], ...]
    since: date
    through: date
    payments: tuple[Payment, ...]    # newest first
    periods: tuple[tuple[date, Cents], ...]   # (period start, total), oldest first: what the averages use
    suggestions: tuple[Suggestion, ...]
    hand_changed: tuple[LedgerRow, ...]       # open rows from `from_date` changed by hand: left alone unless ticked
    before: Effect
    why_not_seasonal: str = ''


@dataclass(frozen=True, slots=True)
class Drift:
    series_id: str
    name: str
    row_amount: Cents                # the item's amount for the latest period's month
    typical: Cents                   # the average of the last DRIFT_COUNT periods
    count: int


# ---------------------------------------------------------------- payments

def _targets(rule_targets: Sequence[str], s: Series) -> bool:
    return s.id in rule_targets or s.name in rule_targets


def _right_way(s: Series, bank_amount: Cents) -> bool:
    return bank_amount > 0 if s.kind is Kind.INCOME else bank_amount < 0


def payments(budget: Budget, history: Sequence[BankTxn], card_txns: Sequence[CardTxn], series_id: str, *,
             since: date, through: date) -> list[Payment]:
    """The item's payments posted in [since, through], newest first."""
    s = budget.series_by_id().get(series_id)
    if s is None:
        raise KeyError(series_id)
    txns = {t.id: t for t in history}
    rows_of: dict[str, list[LedgerRow]] = defaultdict(list)       # bank line -> every row (any item) it paid
    for r in budget.rows:
        for tid in {*r.paid_txn_ids, *((r.cleared_txn_id,) if r.cleared_txn_id else ())}:
            rows_of[tid].append(r)
    out: list[Payment] = []
    for tid, rows in rows_of.items():
        t = txns.get(tid)
        mine = [r for r in rows if r.series_id == series_id]
        if t is None or not mine or not since <= t.posted <= through or not _right_way(s, t.amount):
            continue
        total = sum(abs(r.amount) + abs(r.paid) for r in rows)
        for r in mine:
            mine_part = abs(r.amount) + abs(r.paid)
            share = abs(t.amount) if len(rows) == 1 or total == 0 else abs(t.amount) * mine_part // total
            out.append(Payment(t.posted, share, 'bank', t.description, t.id, r.id, r.due_date))
    for t in history:
        if t.id in rows_of or not since <= t.posted <= through or not _right_way(s, t.amount):
            continue
        rule = classify(t, budget.rules)
        if rule is not None and rule.kind in _RULE_KINDS and _targets(rule.targets, s):
            out.append(Payment(t.posted, abs(t.amount), 'bank', t.description, t.id))
    if s.card:
        for c in card_txns:
            if c.amount >= 0 or not since <= c.purchased <= through:
                continue
            rule = classify(BankTxn(c.id, c.purchased, c.amount, c.description), budget.rules)
            if rule is not None and rule.kind in _RULE_KINDS and _targets(rule.targets, s):
                out.append(Payment(c.purchased, -c.amount, 'card', c.description, c.id))
    return sorted(out, key=lambda p: (p.on, p.txn_id, p.row_id or ''), reverse=True)


def _periods(s: Series, pays: Sequence[Payment], week_starts: int) -> list[tuple[date, Cents]]:
    """Payments summed per period, oldest first."""
    by: dict[tuple[date, str], Cents] = defaultdict(int)
    for p in pays:
        if s.schedule.cadence in (Cadence.MONTHLY, Cadence.YEARLY):
            key = (date(p.on.year, p.on.month, 1), '')
        elif s.schedule.cadence is Cadence.WEEKLY:
            key = (week_start(p.on, week_starts), '')
        else:
            key = (p.on, p.row_id or p.txn_id)
        by[key] += p.amount
    return [(d, v) for (d, _), v in sorted(by.items())]


# ---------------------------------------------------------------- suggestions

def _up(c: int) -> Cents:
    return -(-c // ROUND) * ROUND


def _down(c: int) -> Cents:
    return c // ROUND * ROUND


def _avg(vals: Sequence[int]) -> int:
    return -(-sum(vals) // len(vals))           # whole cents, up


def month_spec(months: Sequence[int]) -> str:
    """Months in calendar order from the first, as set_series_seasonal reads them: [4..11] -> "4-11", [12,1,2] ->
    "12-2", [5] -> "5"."""
    return str(months[0]) if len(months) == 1 else '%d-%d' % (months[0], months[-1])


def _seasonal(per_month: dict[int, list[int]]) -> tuple[tuple[str, Cents], ...]:
    """Group neighbouring months with similar amounts. The walk starts after the biggest jump between neighbouring
    months (the year end is not special), and a month joins the group while within GROUP_TOL_BP of its average."""
    months = sorted(per_month)
    avg = {m: _avg(per_month[m]) for m in months}
    n = len(months)

    def jump(i: int) -> float:
        a, b = avg[months[i - 1]], avg[months[i]]
        return abs(b - a) / max(1, min(a, b))
    start = max(range(n), key=lambda i: (jump(i), -i))
    order = months[start:] + months[:start]
    groups: list[list[int]] = []
    for m in order:
        if groups:
            g = groups[-1]
            mean = _avg([v for x in g for v in per_month[x]])
            if abs(avg[m] - mean) * 10000 <= GROUP_TOL_BP * mean:
                g.append(m)
                continue
        groups.append([m])
    out = []
    for g in groups:
        # the range runs from the group's first to its last month: a month without payments inside it goes with it
        out.append((month_spec(g), _up(_avg([v for x in g for v in per_month[x]]))))
    return tuple(out)


def _expand(spec: str) -> list[int]:
    if '-' not in spec:
        return [int(spec)]
    a, b = (int(x) for x in spec.split('-'))
    return list(range(a, b + 1)) if a <= b else [*range(a, 13), *range(1, b + 1)]


def _month_map(months: Sequence[tuple[str, Cents]]) -> dict[int, Cents]:
    out: dict[int, Cents] = {}
    for spec, amount in months:
        for m in _expand(spec):
            out.setdefault(m, amount)
    return out


def _sign(kind: Kind, magnitude: Cents) -> Cents:
    return -magnitude if kind is Kind.INCOME else magnitude


def apply(budget: Budget, series_id: str, *, amount: Cents | None = None,
          months: Sequence[tuple[str, Cents]] = (), from_date: date,
          include: Collection[str] = ()) -> tuple[Budget, list[RowChange]]:
    """Use a suggestion from `from_date` on. With `amount` the item gets one amount (any seasonal amounts are
    dropped); with `months` it gets those month amounts (months not named keep the item's amount). Open rows of the
    item due on or after from_date change, except rows changed by hand whose id is not in `include`."""
    s = budget.series_by_id().get(series_id)
    if s is None:
        raise KeyError(series_id)
    if s.cycle_amounts:
        raise ValueError('this item repeats a list of amounts; change them on the page')
    if (amount is None) == (not months):
        raise ValueError('give one amount or month amounts')
    if (amount is not None and amount < 0) or any(a < 0 for _, a in months):
        raise ValueError('amounts are magnitudes (>= 0)')
    if amount is not None:
        new_s = replace(s, amount=amount, month_amounts=())
    else:
        new_s = replace(s, month_amounts=tuple(sorted(_month_map(months).items())))
    by_month = dict(new_s.month_amounts)
    changes: list[RowChange] = []
    rows: list[LedgerRow] = []
    for r in budget.rows:
        if (r.series_id == series_id and r.state is RowState.OPEN and r.due_date >= from_date
                and (not r.overridden or r.id in include)):
            now = _sign(s.kind, by_month.get((r.nominal_date or r.due_date).month, new_s.amount))
            if now != r.amount:
                changes.append(RowChange(r.id, r.name, r.due_date, r.amount, now))
                r = replace(r, amount=now)
        rows.append(r)
    series = tuple(new_s if x.id == series_id else x for x in budget.series)
    return (replace(budget, series=series, rows=tuple(rows)),
            sorted(changes, key=lambda c: (c.due_date, c.row_id)))


def _effect(b: Budget, today: date, changes: int) -> Effect:
    f = fc.compute(b, today=today)
    return Effect(f.low, f.low_date, f.end, changes)


def suggest(budget: Budget, history: Sequence[BankTxn], card_txns: Sequence[CardTxn], series_id: str, *,
            today: date, months_back: int = 12, from_date: date | None = None) -> Suggestions:
    """The item's payments over the last `months_back` months and what its amount could be, each with the forecast
    low and end balance it would give if used from `from_date` (default today)."""
    if not 1 <= months_back <= 36:
        raise ValueError('months back must be 1 to 36')
    s = budget.series_by_id().get(series_id)
    if s is None:
        raise KeyError(series_id)
    start = from_date or today
    since = add_months(today, -months_back)
    pays = payments(budget, history, card_txns, series_id, since=since, through=today)
    periods = _periods(s, pays, budget.settings.week_starts)
    vals = [v for _, v in periods]
    income = s.kind is Kind.INCOME
    out: list[Suggestion] = []
    seen: set[tuple[str, int]] = set()

    def add(sid: str, kind: SuggestionKind, label: str, amount: Cents) -> None:
        if (kind, amount) not in seen:
            seen.add((kind, amount))
            out.append(Suggestion(sid, kind, label, amount=amount))
    counts = [n for n in FLAT_COUNTS if n <= len(vals)] or ([len(vals)] if vals else [])
    for n in counts:
        last = vals[-n:]
        what = 'deposits' if income else 'payments'
        add('flat-%d' % n, 'flat', 'Average of the last %d %s' % (n, what) if n > 1 else 'The last %s' % what[:-1],
            _down(sum(last) // n) if income else _up(_avg(last)))
    if income:
        for n in counts:
            add('lowest-%d' % n, 'lowest', 'Lowest of the last %d deposits' % n, min(vals[-n:]))
    why = ''
    if income:
        why = 'Seasonal amounts are offered for bills and spending, not pay.'
    else:
        per_month: dict[int, list[int]] = defaultdict(list)
        for d, v in periods:
            per_month[d.month].append(v)
        avgs = [_avg(v) for v in per_month.values()]
        if len(per_month) < SEASON_MIN_MONTHS:
            why = 'Seasonal amounts need payments in at least %d different months.' % SEASON_MIN_MONTHS
        elif max(avgs) * 10000 < SEASON_SPREAD_BP * max(1, min(avgs)):
            why = 'The amounts hardly change with the season (the dearest month is less than 40% over the cheapest).'
        else:
            groups = _seasonal(per_month)
            if len(groups) > 1:
                out.append(Suggestion('seasonal', 'seasonal', 'Seasonal, from the last %d months' % months_back,
                                      months=groups))
            else:
                why = 'The months fall into one group.'
        if per_month:
            by_ym: dict[tuple[int, int], list[int]] = defaultdict(list)
            for d, v in periods:
                by_ym[(d.year, d.month)].append(v)
            latest = {m: _avg(by_ym[(y, m)]) for y, m in sorted(by_ym)}     # oldest first: the latest year wins
            out.append(Suggestion('last-year', 'last_year', 'Same as last year, month by month',
                                  months=tuple((str(m), latest[m]) for m in sorted(latest))))
    hand = tuple(sorted((r for r in budget.rows if r.series_id == series_id and r.state is RowState.OPEN
                         and r.overridden and r.due_date >= start), key=lambda r: (r.due_date, r.id)))
    priced = list(out)                         # an item with cycle amounts gets no forecast effects
    if not s.cycle_amounts:
        priced = []
        for sug in out:
            new_b, changes = apply(budget, series_id, amount=sug.amount, months=sug.months, from_date=start)
            priced.append(replace(sug, effect=_effect(new_b, today, len(changes))))
    return Suggestions(s.id, s.name, s.kind, s.amount, s.month_amounts, since, today, tuple(pays), tuple(periods),
                       tuple(priced), hand, _effect(budget, today, 0), why)


def drifting(budget: Budget, history: Sequence[BankTxn], card_txns: Sequence[CardTxn], *,
             today: date) -> list[Drift]:
    """Active bills and pay (with rows still to come) whose last DRIFT_COUNT periods all differ by more than DRIFT_BP
    from what the item says for that month: a quiet note on Check-up points at Suggest amounts. Items with cycle
    amounts are left out."""
    out = []
    since = add_months(today, -12)
    for s in budget.series:
        if not s.active or s.cycle_amounts or s.kind is Kind.SPENDING:
            continue
        if not any(r.series_id == s.id and r.state is RowState.OPEN and r.due_date >= today for r in budget.rows):
            continue
        pays = payments(budget, history, card_txns, s.id, since=since, through=today)
        last = _periods(s, pays, budget.settings.week_starts)[-DRIFT_COUNT:]
        by_month = dict(s.month_amounts)
        planned = [by_month.get(d.month, s.amount) for d, _ in last]       # what the item says for that month
        if len(last) == DRIFT_COUNT and all(p > 0 and abs(v - p) * 10000 > DRIFT_BP * p
                                            for (_, v), p in zip(last, planned, strict=True)):
            out.append(Drift(s.id, s.name, planned[-1], _avg([v for _, v in last]), DRIFT_COUNT))
    return out
