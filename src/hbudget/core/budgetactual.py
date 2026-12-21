"""Budget vs actual per recurring item, month by month (D-123).

Built from the ledger rows alone: a row keeps what it was planned at and the bank postings that paid it, so no
history table is needed.

- **Planned** is the row's original budget: before any hand change (``amount_was``), with partial payments and
  amounts charged to a card added back.
- **Actual** is what was paid: partial payments, the bank posting that cleared it, and amounts charged to a card
  from it (the card-bucket items, D-119). A posting that cleared several rows at once is split by their
  remaining amounts, so each row shows its own share and the shares add up to the posting.
- A row cleared without any posting or charge ("Already paid", a released leftover) has no actual: it is
  counted as planned and flagged, never as $0 spent.
- A removed row ("won't be paid") counts as planned with nothing spent.
- A row still open counts as planned; what it has been paid so far is its actual, and it is flagged as open.

The month is the row's occurrence date before any weekend shift, so a bill due the 31st that the bank takes on the
2nd stays in its own month.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from .models import BankTxn, Budget, Kind, LedgerRow, RowState
from .money import Cents

__all__ = ['Cell', 'Figure', 'Line', 'Report', 'compute', 'months_back', 'row_figures']

Flag = Literal['', 'open', 'no_record', 'removed', 'changed', 'shared']
Verdict = Literal['ok', 'over', 'under', 'open', 'none']


@dataclass(frozen=True, slots=True)
class Cell:
    month: date                      # the 1st
    planned: Cents
    actual: Cents | None             # None: no bank record for any of its rows
    rows: int
    flags: tuple[Flag, ...]          # sorted, without ''
    verdict: Verdict


@dataclass(frozen=True, slots=True)
class Line:
    series_id: str
    name: str
    kind: Kind
    cells: tuple[Cell, ...]          # one per month of the report, empty months included (rows == 0)
    planned: Cents
    actual: Cents                    # months with a bank record only
    planned_known: Cents             # planned of the months that have an actual, to compare like with like
    verdict: Verdict


@dataclass(frozen=True, slots=True)
class Report:
    months: tuple[date, ...]
    lines: tuple[Line, ...]
    totals: tuple[tuple[Kind, tuple[tuple[date, Cents, Cents], ...]], ...]   # kind -> (month, planned, actual)
    variance_bp: int


def _first(d: date) -> date:
    return date(d.year, d.month, 1)


def months_back(today: date, n: int) -> tuple[date, ...]:
    """The first days of the last `n` months, the current one included, oldest first."""
    y, m = today.year, today.month
    out = []
    for _ in range(n):
        out.append(date(y, m, 1))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return tuple(reversed(out))


@dataclass(frozen=True, slots=True)
class Figure:
    planned: Cents
    actual: Cents | None
    flags: tuple[Flag, ...]


def row_figures(budget: Budget, history: Sequence[BankTxn]) -> dict[str, Figure]:
    """Planned and actual (magnitudes) for every row that is not a card-bucket item."""
    txn_amount = {t.id: abs(t.amount) for t in history}
    charged: dict[str, list[LedgerRow]] = defaultdict(list)
    for r in budget.rows:
        if r.charge is not None:
            charged[r.charge.from_row].append(r)
    # what each posting paid in part elsewhere, known exactly when a row has a single partial payment
    part_of: dict[str, Cents] = defaultdict(int)
    for r in budget.rows:
        if len(r.paid_txn_ids) == 1:
            part_of[r.paid_txn_ids[0]] += r.paid
    cleared_by: dict[str, list[LedgerRow]] = defaultdict(list)
    for r in budget.rows:
        if r.charge is None and r.state is RowState.CLEARED and r.cleared_txn_id:
            cleared_by[r.cleared_txn_id].append(r)

    out: dict[str, Figure] = {}
    for r in budget.rows:
        if r.charge is None:
            out[r.id] = _figure(r, charged.get(r.id, ()), cleared_by, part_of, txn_amount)
    return out


def _figure(r: LedgerRow, items: Sequence[LedgerRow], cleared_by: dict[str, list[LedgerRow]],
            part_of: dict[str, Cents], txn_amount: dict[str, Cents]) -> Figure:
    flags: list[Flag] = []
    took = sum(i.charge.took for i in items if i.charge is not None)
    on_card = sum(abs(i.amount) + i.paid for i in items)       # what was really charged (D-119)
    if r.amount_was is not None:
        planned = abs(r.amount_was) + r.paid_at_change
        flags.append('changed')
    else:
        planned = abs(r.amount) + r.paid + took
    paid = r.paid + on_card
    if r.state is RowState.REMOVED:
        return Figure(planned, paid, ('removed',))
    if r.state is RowState.OPEN:
        return Figure(planned, paid, tuple(sorted({*flags, 'open'})))
    if r.cleared_txn_id is None:
        if paid:
            return Figure(planned, paid, tuple(sorted(flags)))
        return Figure(planned, None, tuple(sorted({*flags, 'no_record'})))
    total = txn_amount.get(r.cleared_txn_id)
    if total is None:                                          # the posting is no longer in the history
        return Figure(planned, paid + abs(r.amount), tuple(sorted(flags)))
    together = cleared_by[r.cleared_txn_id]
    rest = max(0, total - part_of.get(r.cleared_txn_id, 0))
    if len(together) == 1:
        share = rest
    else:
        flags.append('shared')
        weight = sum(abs(x.amount) for x in together)
        if weight == 0:
            share = rest // len(together)
        else:
            # largest-remainder split so the shares add up to the posting exactly
            raw = [(abs(x.amount) * rest, x.id) for x in together]
            base = {i: v // weight for v, i in raw}
            left = rest - sum(base.values())
            for _, i in sorted(raw, key=lambda p: (-(p[0] % weight), p[1]))[:left]:
                base[i] += 1
            share = base[r.id]
    return Figure(planned, paid + share, tuple(sorted(flags)))


def _verdict(planned: Cents, actual: Cents | None, kind: Kind, bp: int, *, open_: bool) -> Verdict:
    if actual is None:
        return 'none'
    if open_:
        return 'open'
    if planned == 0:
        return 'ok' if actual == 0 else ('under' if kind is Kind.INCOME else 'over')
    diff = (actual - planned) * 10000
    if abs(diff) <= bp * planned:
        return 'ok'
    return 'over' if diff > 0 else 'under'


def compute(budget: Budget, history: Sequence[BankTxn], *, today: date, months: int = 6) -> Report:
    """Planned and actual per recurring item for the last `months` months (the current one included)."""
    span = months_back(today, months)
    first, bp = span[0], budget.settings.alerts.bill_variance_bp
    figs = row_figures(budget, history)
    series = {s.id: s for s in budget.series}
    by_line: dict[str, dict[date, list[tuple[LedgerRow, Figure]]]] = defaultdict(lambda: defaultdict(list))
    for r in budget.rows:
        if r.series_id is None or r.charge is not None or r.id not in figs:
            continue
        month = _first(r.nominal_date or r.due_date)
        if month < first or month > span[-1]:
            continue
        by_line[r.series_id][month].append((r, figs[r.id]))

    lines: list[Line] = []
    totals: dict[Kind, dict[date, list[Cents]]] = defaultdict(lambda: {m: [0, 0] for m in span})
    for sid, per_month in by_line.items():
        s = series.get(sid)
        rows_any = next(iter(per_month.values()))[0][0]
        kind, name = (s.kind, s.name) if s else (rows_any.kind, rows_any.name)
        cells = []
        p_all = a_all = p_known = 0
        for m in span:
            got = per_month.get(m, [])
            planned = sum(f.planned for _, f in got)
            known = [f.actual for _, f in got if f.actual is not None]
            actual = sum(known) if known else None
            flags = tuple(sorted({fl for _, f in got for fl in f.flags}))
            open_ = 'open' in flags
            cells.append(Cell(m, planned, actual, len(got), flags,
                              _verdict(planned, actual, kind, bp, open_=open_) if got else 'none'))
            p_all += planned
            if actual is not None:
                a_all += actual
                known_planned = sum(f.planned for _, f in got if f.actual is not None)
                p_known += known_planned
                totals[kind][m][0] += planned
                totals[kind][m][1] += actual
            else:
                totals[kind][m][0] += planned
        done = [c for c in cells if c.rows and c.actual is not None and c.verdict != 'open']
        verdict = _verdict(sum(c.planned for c in done), sum(c.actual or 0 for c in done), kind, bp, open_=False) \
            if done else 'none'
        lines.append(Line(sid, name, kind, tuple(cells), p_all, a_all, p_known, verdict))

    order = {Kind.INCOME: 0, Kind.BILL: 1, Kind.SPENDING: 2}
    position = {s.id: i for i, s in enumerate(budget.series)}
    lines.sort(key=lambda x: (order[x.kind], position.get(x.series_id, len(position)), x.name))
    return Report(span, tuple(lines),
                  tuple((k, tuple((m, v[0], v[1]) for m, v in totals[k].items()))
                        for k in sorted(totals, key=lambda k: order[k])),
                  bp)
