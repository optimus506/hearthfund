"""Sinking funds (D-125): save monthly toward a yearly (or every-N-months) cost.

A fund belongs to a recurring item. From the day it starts, the 1st of each month sets aside an even share of what
is still needed for the item's next row: (cost - saved) / set-asides left before its due date. Starting late or
changing the cost catches up by itself. When the row comes due the fund pays it:

- **less than saved:** the rest stays in the fund and lowers the next cycle's monthly amount (until released);
- **more than saved:** the fund pays what it has and the rest comes from checking like any bill ("over by").

Where the money waits is the fund's choice: in checking, set aside (the forecast holds back what is saved, so it
cannot be spent), or moved each month to another account ("Move to Savings"), from which it comes back to pay.

Everything is derived from the item's rows, so nothing is stored but the fund's start, what was already saved,
where it waits and any leftovers given back. A closed cycle's cost is what paid its row (the bank postings, as in
budget vs actual); `paid` maps bank transaction ids to their amounts. Without it a cleared row counts as paid at
its amount. A removed row ("won't be paid") ends no cycle: saving carries on toward the next one.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from .budgetactual import Figure, row_figures
from .dates import add_months
from .models import BankTxn, Budget, Cadence, Kind, LedgerRow, RowState, Series
from .money import Cents

__all__ = ['FundStatus', 'Movement', 'eligible', 'forecast_items', 'reserved', 'status', 'statuses']


def eligible(s: Series) -> bool:
    """A fund needs a cost that comes round less often than monthly: yearly, or every 2 months or more."""
    sc = s.schedule
    return s.kind is not Kind.INCOME and (
        sc.cadence is Cadence.YEARLY or (sc.cadence is Cadence.MONTHLY and sc.interval >= 2))


def _firsts(after: date, before: date) -> list[date]:
    """The 1st of each month strictly after `after` and strictly before `before`."""
    d = add_months(date(after.year, after.month, 1), 1)
    out = []
    while d < before:
        out.append(d)
        d = add_months(d, 1)
    return out


@dataclass(frozen=True, slots=True)
class Movement:
    on: date
    amount: Cents                    # > 0
    kind: str                        # 'set' (saved), 'pay' (the fund pays a row), 'release' (given back)
    row_id: str | None = None        # 'pay': the row it pays
    open: bool = True                # 'pay': the row is still open (a projection), else what happened


@dataclass(frozen=True, slots=True)
class FundStatus:
    series_id: str
    name: str
    account: str | None
    saved: Cents                     # in the fund on `on`
    target: Cents                    # the next open row's cost (0: no open row)
    due: date | None                 # that row's due date
    row_id: str | None
    monthly: Cents                   # the next set-aside (0: nothing more to save for this row)
    next_on: date | None             # when it is
    left: int                        # set-asides left before the due date
    pct: int                         # saved of target, 0..100
    last_target: Cents | None        # the last closed cycle: what was saved for it,
    last_paid: Cents | None          # what it really cost,
    last_over: Cents                 # and how much more than saved it was (0: within the fund)
    movements: tuple[Movement, ...]  # the whole timeline, oldest first


def _rows(budget: Budget, s: Series) -> list[LedgerRow]:
    started = s.fund.started if s.fund else date.min
    return sorted((r for r in budget.rows if r.series_id == s.id and r.charge is None
                   and r.state is not RowState.REMOVED and r.due_date > started),
                  key=lambda r: (r.due_date, r.id))


def _txns(paid: Mapping[str, Cents]) -> list[BankTxn]:
    return [BankTxn(id=k, posted=date.min, amount=-abs(v), description='') for k, v in paid.items()]


def status(budget: Budget, s: Series, *, on: date, paid: Mapping[str, Cents] | None = None,
           figures: Mapping[str, Figure] | None = None) -> FundStatus:
    f = s.fund
    if f is None:
        raise ValueError('%s has no sinking fund' % s.name)
    figs = figures if figures is not None else row_figures(budget, _txns(paid or {}))
    moves: list[Movement] = []
    releases = sorted(f.released)
    carry, start = f.opening, f.started
    last: tuple[Cents, Cents, Cents] | None = None
    current: tuple[LedgerRow, Cents, list[tuple[date, Cents]]] | None = None
    for r in _rows(budget, s):
        # leftovers given back before this row's due date leave the fund
        while releases and releases[0][0] < r.due_date:
            when, amount = releases.pop(0)
            amount = min(amount, carry)
            if amount > 0:
                carry -= amount
                moves.append(Movement(when, amount, 'release'))
        fig = figs[r.id]
        # the cost: its budget with what was charged to a card (a hand change counts: the fund saves for that)
        cost = fig.planned if r.amount_was is None else abs(r.amount) + r.paid
        dates = _firsts(start, r.due_date)
        need = max(0, cost - carry)
        steps: list[tuple[date, Cents]] = []
        done = 0
        for k, d in enumerate(dates, 1):
            upto = -(-need * k // len(dates))            # round up; the last one lands exactly on `need`
            steps.append((d, upto - done))
            done = upto
        steps = [(d, a) for d, a in steps if a > 0]
        moves += [Movement(d, a, 'set') for d, a in steps]
        saved = carry + done
        if r.state is RowState.OPEN:
            if current is None:
                current = (r, cost, steps)
            pays = min(saved, cost)
            if pays:
                moves.append(Movement(r.order_date, pays, 'pay', r.id, True))
            carry = saved - pays
        else:
            actual = cost if fig.actual is None else fig.actual
            pays = min(saved, actual)
            if pays:
                moves.append(Movement(r.cleared_on or r.due_date, pays, 'pay', r.id, False))
            last = (saved, actual, max(0, actual - saved))
            carry = saved - pays
        start = r.due_date
    for when, amount in releases:                        # given back after the last row
        amount = min(amount, carry)
        if amount > 0:
            carry -= amount
            moves.append(Movement(when, amount, 'release'))
    moves.sort(key=lambda m: (m.on, {'set': 0, 'pay': 1, 'release': 2}[m.kind]))

    saved_now = _held(f.opening, moves, on)
    lt, lp, lo = last if last is not None else (None, None, 0)
    if current is None:
        return FundStatus(s.id, s.name, f.account, saved_now, 0, None, None, 0, None, 0, 0, lt, lp, lo, tuple(moves))
    row, cost, steps = current
    ahead = [(d, a) for d, a in steps if d > on]
    pct = 100 if cost == 0 or saved_now >= cost else saved_now * 100 // cost
    return FundStatus(s.id, s.name, f.account, saved_now, cost, row.due_date, row.id,
                      ahead[0][1] if ahead else 0, ahead[0][0] if ahead else None, len(ahead), pct, lt, lp, lo,
                      tuple(moves))


def _held(opening: Cents, moves: Sequence[Movement], day: date) -> Cents:
    """What the fund holds at the end of `day`; a payment still to come (its row is open) has not happened."""
    total = opening
    for m in moves:
        if m.on > day:
            break
        if m.kind == 'set':
            total += m.amount
        elif not (m.kind == 'pay' and m.open):
            total -= m.amount
    return total


def statuses(budget: Budget, *, on: date, paid: Mapping[str, Cents] | None = None) -> list[FundStatus]:
    funds = [s for s in budget.series if s.fund is not None and s.active and eligible(s)]
    if not funds:
        return []
    figs = row_figures(budget, _txns(paid or {}))
    return [status(budget, s, on=on, figures=figs) for s in funds]


def reserved(funds: Sequence[FundStatus]) -> Cents:
    """What the funds that wait in checking hold: set aside, not to be spent."""
    return sum(x.saved for x in funds if x.account is None)


def forecast_items(budget: Budget, funds: Sequence[FundStatus], names: Mapping[str, str]) -> list[
        tuple[str, Cents, date, str | None]]:
    """Virtual forecast items (label, amount out of checking, date, the row a payment is for) for the funds, from the
    balance date on: what is held back at the start (funds in checking), each later set-aside or move, and each open
    row's payment from the fund (money back in, on the row's date)."""
    out: list[tuple[str, Cents, date, str | None]] = []
    for x in funds:
        where = names.get(x.account or '', x.account or '')
        if x.account is None:
            opening = next(s.fund.opening for s in budget.series if s.id == x.series_id and s.fund is not None)
            held = _held(opening, x.movements, budget.as_of)
            if held > 0:
                out.append(('Set aside: ' + x.name, held, budget.as_of, None))
        for m in x.movements:
            if m.on <= budget.as_of and not (m.kind == 'pay' and m.open):
                continue
            if m.kind == 'set':
                label = ('Set aside: ' if x.account is None else 'Move to %s: ' % where) + x.name
                out.append((label, m.amount, m.on, None))
            elif m.kind == 'pay' and m.open:
                out.append(((x.name + ' fund' if x.account is None else 'From %s: ' % where + x.name),
                            -m.amount, m.on, m.row_id))
            elif m.kind == 'release' and x.account is None:
                out.append(('Released: ' + x.name, -m.amount, m.on, None))
    return out
