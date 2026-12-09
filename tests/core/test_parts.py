"""D-118: a line's breakdown into named parts; the line's amount stays the budget."""
from __future__ import annotations

from dataclasses import replace
from datetime import date as D

import pytest

from factories import schedule, series
from hbudget.core import parts
from hbudget.core.models import Part

GIFTS = series('gifts', 'spending', 50000, schedule('yearly', D(2029, 12, 1), month=12), name='Holiday gifts')


def test_clean_tidies_drops_blanks_and_keeps_order() -> None:
    got = parts.clean([{'name': '  Dad ', 'amount': 10000}, {'name': '', 'amount': None}, {'name': 'Mom'},
                       Part('Big   sister', 0), {'name': None, 'amount': ''}])
    assert got == (Part('Dad', 10000), Part('Mom', 0), Part('Big sister', 0))
    assert parts.clean([]) == ()


@pytest.mark.parametrize(('items', 'says'), [
    ([{'name': '', 'amount': 500}], 'Part 1: give it a name'),
    ([{'name': 'A', 'amount': -1}], 'Part 1: the amount'),
    ([{'name': 'A', 'amount': 1.5}], 'Part 1: the amount'),
    ([{'name': 'A', 'amount': True}], 'Part 1: the amount'),
    ([{'name': 'A'}, {'name': 'x' * 41}], 'Part 2: the name is at most 40'),
    ([{'name': 'P%d' % i} for i in range(31)], 'at most 30 parts'),
])
def test_clean_says_what_is_wrong(items: list[dict[str, object]], says: str) -> None:
    with pytest.raises(ValueError, match=says):
        parts.clean(items)


def test_assigned_and_left() -> None:
    assert (parts.assigned(GIFTS), parts.left(GIFTS)) == (0, 50000)
    s = replace(GIFTS, parts=(Part('Dad', 10000), Part('Mom', 10000), Part('Wife', 20000)))
    assert (parts.assigned(s), parts.left(s)) == (40000, 10000)            # 100 not assigned yet
    over = replace(s, parts=(*s.parts, Part('Kids', 15000)))
    assert parts.left(over) == -5000                                       # over the budget by 50
