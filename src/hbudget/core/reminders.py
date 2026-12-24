"""Bill reminders (D-131): which unpaid bills to remind about today, and the words. Names and dates, no amounts."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from .models import Budget, Kind, LedgerRow, RowState, Status, needs_scheduling, row_status

__all__ = ['LATE_DAYS', 'MAX_DAYS_BEFORE', 'Prefs', 'Reminder', 'Stage', 'message', 'pick']

MAX_DAYS_BEFORE = 14
LATE_DAYS = 7          # a bill older than this gets no late reminder (a server that was off, or a new destination)
MAX_NAMES = 8          # per stage; the rest is counted
MAX_NAME = 60


class Stage(StrEnum):
    LATE = 'late'
    TODAY = 'today'
    SOON = 'soon'


@dataclass(frozen=True, slots=True)
class Prefs:
    days_before: int = 3
    due_day: bool = True
    late: bool = True
    handled: bool = False      # also bills that are scheduled, on autopay or paid with a card


@dataclass(frozen=True, slots=True)
class Reminder:
    row_id: str
    name: str
    due: date
    stage: Stage


def _stage(due: date, today: date, prefs: Prefs) -> Stage | None:
    days = (due - today).days
    if days == 0:
        return Stage.TODAY if prefs.due_day else None
    if days > 0:
        return Stage.SOON if days <= prefs.days_before else None
    return Stage.LATE if prefs.late and days >= -LATE_DAYS else None


def _wanted(row: LedgerRow, budget: Budget, prefs: Prefs) -> bool:
    if row.state is not RowState.OPEN or row.kind is not Kind.BILL or row.amount <= 0 or row.hold or row.charge:
        return False
    by_id = budget.series_by_id()
    if not needs_scheduling(row, by_id):           # an allowance that its charges pay down (D-104)
        return False
    return prefs.handled or (not row.card and row_status(row, by_id) is Status.NONE)


def pick(budget: Budget, today: date, prefs: Prefs) -> list[Reminder]:
    """The open bills that are late, due today or due soon, oldest first. The caller leaves out what it has
    already sent, so each bill is mentioned once per stage."""
    first, last = today - timedelta(days=LATE_DAYS), today + timedelta(days=prefs.days_before)
    out = []
    for r in sorted(budget.rows, key=lambda r: (r.due_date, r.name, r.id)):
        if not first <= r.due_date <= last:
            continue
        stage = _stage(r.due_date, today, prefs)
        if stage is not None and _wanted(r, budget, prefs):
            out.append(Reminder(r.id, r.name, r.due_date, stage))
    return out


def _day(d: date) -> str:
    return '%s, %s %d' % (d.strftime('%a'), d.strftime('%b'), d.day)


def _name(text: str) -> str:
    flat = ' '.join(text.split())
    return flat if len(flat) <= MAX_NAME else flat[:MAX_NAME - 1] + '…'


def message(items: Sequence[Reminder]) -> tuple[str, str]:
    """(title, text): one line per stage, the most urgent first."""
    title = '1 bill needs a look' if len(items) == 1 else '%d bills need a look' % len(items)
    lines = []
    for stage, head in ((Stage.LATE, 'Not marked paid'), (Stage.TODAY, 'Due today'), (Stage.SOON, 'Coming up')):
        of = [i for i in items if i.stage is stage]
        if not of:
            continue
        names = [_name(i.name) + ('' if stage is Stage.TODAY else ' (%s)' % _day(i.due)) for i in of[:MAX_NAMES]]
        more = ' and %d more' % (len(of) - MAX_NAMES) if len(of) > MAX_NAMES else ''
        lines.append('%s: %s%s' % (head, ', '.join(names), more))
    return title, '\n'.join(lines)
