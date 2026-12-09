"""A line's breakdown (D-118): Holiday gifts 500 -> Dad 100, Mom 100, Wife 200, with 100 not assigned yet.

The line's amount stays the budget; the parts are a plan of how it splits. They never change rows or payments."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .models import Cents, Part, Series

__all__ = ['MAX_NAME', 'MAX_PARTS', 'assigned', 'clean', 'left']

MAX_NAME = 40
MAX_PARTS = 30


def clean(items: Iterable[Part | Mapping[str, Any]]) -> tuple[Part, ...]:
    """Parts as typed: names tidied; a row with neither a name nor an amount is a blank and dropped; a name is needed
    when an amount is given; amounts are whole cents >= 0; at most MAX_PARTS. ValueError says what is wrong."""
    out: list[Part] = []
    for i, it in enumerate(items, 1):
        name, amount = (it.name, it.amount) if isinstance(it, Part) else (it.get('name'), it.get('amount'))
        name = ' '.join(str(name or '').split())
        if amount is None or amount == '':
            amount = 0
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
            raise ValueError('Part %d: the amount is a whole number of cents, 0 or more.' % i)
        if not name:
            if amount:
                raise ValueError('Part %d: give it a name.' % i)
            continue
        if len(name) > MAX_NAME:
            raise ValueError('Part %d: the name is at most %d characters.' % (i, MAX_NAME))
        out.append(Part(name, amount))
    if len(out) > MAX_PARTS:
        raise ValueError('A line has at most %d parts.' % MAX_PARTS)
    return tuple(out)


def assigned(s: Series) -> Cents:
    """How much of the line the parts take."""
    return sum(p.amount for p in s.parts)


def left(s: Series) -> Cents:
    """The line's amount not given to a part yet; below zero when the parts add up to more than the budget."""
    return s.amount - assigned(s)
