"""Pay periods for the Home page: what is due before the next payday, and the paydays after it.

A payday is a date with an open income row. Period 0 runs from now until the first payday (it also holds
open rows that are already late); each later period runs from one payday until the next. Rows on a payday
belong to the period that starts there. Totals come from the forecast, so open expected items count too.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from hbudget.core.cardbucket import is_item
from hbudget.core.forecast import BalancePoint, Forecast
from hbudget.core.ledger import ordered
from hbudget.core.models import Budget, Cents, Kind, LedgerRow, RowState

__all__ = ['CardTransfer', 'PayPeriod', 'Stretch', 'periods', 'stretches', 'transfer_plan', 'transfers']


@dataclass(frozen=True, slots=True)
class CardTransfer:
    """What to move from checking to one credit card: its card-funded rows that are still open (#31, D-085)."""
    card: str                    # the credit-card account id (row.card)
    total: Cents                 # positive
    rows: tuple[LedgerRow, ...]  # in ledger order


@dataclass(frozen=True, slots=True)
class PayPeriod:
    start: date | None          # the payday that opens it; None for "now until the first payday"
    end: date | None            # the next payday (not included); None when no later payday is known
    pay_in: Cents               # money in during the period (positive)
    out: Cents                  # money out during the period (positive)
    balance_start: Cents        # the balance once the period's payday is in (period 0: the opening balance)
    balance_end: Cents          # the balance just before `end` (or after the last row when end is None)
    low: Cents                  # the lowest balance in the period (the opening balance counts)
    rows: tuple[LedgerRow, ...]  # open bill and spending rows in the period, in ledger order
    transfers: tuple[CardTransfer, ...] = ()   # per card: the period's card-funded rows, to move to that card


def periods(budget: Budget, f: Forecast, *, today: date, count: int = 4) -> list[PayPeriod]:
    """Period 0 and up to `count - 1` periods after it. Empty when no payday is scheduled from today on."""
    pays = sorted({r.order_date for r in budget.rows
                   if r.state is RowState.OPEN and r.kind is Kind.INCOME and r.amount < 0 and r.order_date >= today})
    if not pays:
        return []
    bounds: list[date | None] = [None, *pays[:count]]
    out: list[PayPeriod] = []
    opening = f.start
    by_id = budget.series_by_id()
    pay_ids = {r.id for r in budget.rows if r.state is RowState.OPEN and r.kind is Kind.INCOME and r.amount < 0}
    # what is already in a card's bucket is shown as the bucket (D-119), not as bills due or a move to plan
    rows = [r for r in ordered(budget.rows) if r.state is RowState.OPEN and r.kind is not Kind.INCOME
            and not is_item(r, by_id, today)]
    for i in range(min(count, len(bounds))):
        lo_d, hi_d = bounds[i], bounds[i + 1] if i + 1 < len(bounds) else None

        def inside(d: date, lo_d: date | None = lo_d, hi_d: date | None = hi_d) -> bool:
            return (lo_d is None or d >= lo_d) and (hi_d is None or d < hi_d)
        pts = [p for p in f.points if inside(p.order_date)]
        balance_end = pts[-1].balance if pts else opening
        pay = sum(p.amount for p in pts if p.order_date == lo_d and p.row_id in pay_ids)
        out.append(PayPeriod(
            start=lo_d, end=hi_d,
            pay_in=-sum(p.amount for p in pts if p.amount < 0), out=sum(p.amount for p in pts if p.amount > 0),
            balance_start=opening - pay, balance_end=balance_end, low=min([opening, *(p.balance for p in pts)]),
            rows=tuple(r for r in rows if inside(r.order_date)),
            transfers=transfers(r for r in rows if inside(r.order_date))))
        opening = balance_end
    return out


@dataclass(frozen=True, slots=True)
class Stretch:
    """The Bills page's group for one payday (or, with pay_id None, the money out before the first one): the
    balance once the pay is in, just before the next pay comes in, and the lowest balance between."""
    pay_id: str | None
    start: Cents
    end: Cents
    low: Cents
    points: tuple[BalancePoint, ...] = ()   # what is counted after the pay: start less their amounts is the end


def stretches(budget: Budget, f: Forecast) -> list[Stretch]:
    """The forecast cut at every open income row, in forecast order, as the Bills page lists it: each stretch runs
    from its income row up to the next one. The end counts everything in the forecast before the next pay (bills,
    set-asides, expected items, moves to a card), not only the rows the page lists."""
    pays = {r.id for r in budget.rows if r.state is RowState.OPEN and r.kind is Kind.INCOME}
    out = [Stretch(None, f.start, f.start, f.start)]
    for p in f.points:
        cur = out[-1]
        if p.row_id in pays:
            out.append(Stretch(p.row_id, p.balance, p.balance, p.balance))
        else:
            out[-1] = Stretch(cur.pay_id, cur.start, p.balance, min(cur.low, p.balance), (*cur.points, p))
    return out


def transfers(rows: Iterable[LedgerRow]) -> tuple[CardTransfer, ...]:
    """The open card-funded rows grouped by card (in the order the cards first appear), with their totals."""
    by: dict[str, list[LedgerRow]] = defaultdict(list)
    for r in rows:
        if r.card and r.state is RowState.OPEN and r.kind is not Kind.INCOME and r.amount > 0:
            by[r.card].append(r)
    return tuple(CardTransfer(c, sum(r.amount for r in rs), tuple(rs)) for c, rs in by.items())


def transfer_plan(budget: Budget, card: str, *, through: date) -> CardTransfer:
    """The card's open card-funded rows due through `through` (late ones included): what to move to it by then."""
    t = transfers(r for r in ordered(budget.rows) if r.card == card and r.due_date <= through)
    return t[0] if t else CardTransfer(card, 0, ())
