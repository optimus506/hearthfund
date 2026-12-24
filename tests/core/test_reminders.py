"""Which bills a reminder mentions, and its words (D-131)."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from factories import AS_OF, budget, row, schedule, series
from hbudget.core.models import Kind, RowState, Status
from hbudget.core.reminders import LATE_DAYS, MAX_NAMES, Prefs, Reminder, Stage, message, pick

T = AS_OF + timedelta(days=10)


def at(days: int):  # type: ignore[no-untyped-def]
    return T + timedelta(days=days)


def test_stages_and_their_edges():
    b = budget(rows=tuple(row('r%d' % d, 'Bill %d' % d, 1000, at(d))
                          for d in (-LATE_DAYS - 1, -LATE_DAYS, -1, 0, 1, 3, 4)))
    assert [(r.row_id, r.stage) for r in pick(b, T, Prefs())] == [
        ('r-7', Stage.LATE), ('r-1', Stage.LATE), ('r0', Stage.TODAY), ('r1', Stage.SOON), ('r3', Stage.SOON)]
    assert [r.row_id for r in pick(b, T, Prefs(days_before=0))] == ['r-7', 'r-1', 'r0']
    assert [r.row_id for r in pick(b, T, Prefs(due_day=False, late=False))] == ['r1', 'r3']


def test_only_open_bills_someone_has_to_pay():
    allowance = series('food', Kind.BILL, 5000, schedule('monthly', AS_OF), no_schedule=True)
    rows = (row('open', 'Water', 1000, T), row('pay', 'Pay', -5000, T), row('zero', 'Nothing', 0, T),
            row('gone', 'Removed', 1000, T, state=RowState.REMOVED),
            row('done', 'Paid', 1000, T, state=RowState.CLEARED),
            row('hold', 'Hold', 1000, T, hold=True), row('food1', 'Food', 1000, T, series_id='food'),
            row('auto', 'Autopaid', 1000, T, status_override=Status.AUTOPAY),
            row('sched', 'Scheduled', 1000, T, status_override=Status.MANUAL),
            row('card', 'On card', 1000, T, card='cc'))
    b = replace(budget(rows=rows), series=(allowance,))
    assert [r.row_id for r in pick(b, T, Prefs())] == ['open']
    assert {r.row_id for r in pick(b, T, Prefs(handled=True))} == {'open', 'auto', 'sched', 'card'}


def test_the_words_have_names_and_dates_but_no_amounts():
    b = budget(rows=(row('a', 'Water', 123456, at(-1)), row('b', 'Power', 123456, T),
                     row('c', 'Rent\n now', 123456, at(2))))
    title, body = message(pick(b, T, Prefs()))
    assert title == '3 bills need a look'
    assert body == 'Not marked paid: Water (Sat, Mar 10)\nDue today: Power\nComing up: Rent now (Tue, Mar 13)'
    assert '1234' not in body and '1,234' not in body
    many = [Reminder(str(i), 'x' * 100, T, Stage.TODAY) for i in range(MAX_NAMES + 2)]
    assert message(many)[1].endswith('… and 2 more') and len(message(many)[1]) < 600
    assert message(many[:1])[0] == '1 bill needs a look'
