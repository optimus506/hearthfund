"""Trash (D-109): deleting a recurring item, an expected item, a payee rule or a debt keeps what is needed to put it
back exactly. The web layer stores a Trashed for TRASH_DAYS days; restore() puts it back.

A recurring item takes with it its open rows due from today on that were not changed by hand (as before); its other
rows stay as one-off rows (series_id None) and are linked again on restore, and items paid from it lose that link
and get it back.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal

from .models import Account, AccountKind, Budget, ExpectedItem, LedgerRow, PayeeRule, RowState, Series

__all__ = ['TRASH_DAYS', 'Trashed', 'delete_account', 'delete_expected', 'delete_rule', 'delete_series', 'restore']

TRASH_DAYS = 30
TrashKind = Literal['series', 'expected', 'rule', 'debt']


@dataclass(frozen=True, slots=True)
class Trashed:
    kind: TrashKind
    name: str
    position: int                    # where it was in its list
    series: Series | None = None
    rows: tuple[LedgerRow, ...] = ()       # rows deleted with the item
    detached: tuple[str, ...] = ()         # rows kept as one-off rows: linked again on restore
    funded: tuple[str, ...] = ()           # items that were paid from this one (funded_by)
    expected: ExpectedItem | None = None
    rule: PayeeRule | None = None
    account: Account | None = None

    @property
    def item_id(self) -> str:
        thing = self.series or self.expected or self.rule or self.account
        assert thing is not None
        return thing.id


def _index[T](items: tuple[T, ...], pred: Callable[[T], bool]) -> int:
    for i, x in enumerate(items):
        if pred(x):
            return i
    raise KeyError('not found')


def delete_series(budget: Budget, series_id: str, *, today: date) -> tuple[Budget, Trashed]:
    pos = _index(budget.series, lambda s: s.id == series_id)
    s = budget.series[pos]
    rows: list[LedgerRow] = []
    gone: list[LedgerRow] = []
    detached: list[str] = []
    for r in budget.rows:
        if r.series_id != series_id:
            rows.append(r)
        elif r.state is RowState.OPEN and not r.overridden and r.due_date >= today:
            gone.append(r)
        else:
            detached.append(r.id)
            rows.append(replace(r, series_id=None))
    funded = tuple(x.id for x in budget.series if x.funded_by == series_id)
    series = tuple(replace(x, funded_by=None) if x.funded_by == series_id else x
                   for x in budget.series if x.id != series_id)
    return (replace(budget, series=series, rows=tuple(rows)),
            Trashed('series', s.name, pos, series=s, rows=tuple(gone), detached=tuple(detached), funded=funded))


def delete_expected(budget: Budget, item_id: str) -> tuple[Budget, Trashed]:
    pos = _index(budget.expected, lambda e: e.id == item_id)
    e = budget.expected[pos]
    return (replace(budget, expected=tuple(x for x in budget.expected if x.id != item_id)),
            Trashed('expected', e.label, pos, expected=e))


def delete_rule(budget: Budget, rule_id: str) -> tuple[Budget, Trashed]:
    pos = _index(budget.rules, lambda r: r.id == rule_id)
    r = budget.rules[pos]
    return (replace(budget, rules=tuple(x for x in budget.rules if x.id != rule_id)),
            Trashed('rule', r.name, pos, rule=r))


def delete_account(budget: Budget, account_id: str) -> tuple[Budget, Trashed]:
    """A debt or a bank account (not an investment, which has its own page)."""
    pos = _index(budget.accounts, lambda a: a.id == account_id and a.kind is not AccountKind.INVESTMENT)
    a = budget.accounts[pos]
    return (replace(budget, accounts=tuple(x for x in budget.accounts if x.id != account_id)),
            Trashed('debt', a.name, pos, account=a))


def _insert[T](items: tuple[T, ...], pos: int, item: T) -> tuple[T, ...]:
    pos = min(max(pos, 0), len(items))
    return (*items[:pos], item, *items[pos:])


def restore(budget: Budget, t: Trashed) -> Budget:
    """Put a trashed thing back. Refused when something with its id exists again. Rows deleted with an item come
    back as they were, except one whose id is in use; rows it left behind are linked again if still unlinked."""
    if t.series is not None:
        s = t.series
        if any(x.id == s.id for x in budget.series):
            raise ValueError('a recurring item with the id %r exists again; rename or delete it first' % s.id)
        taken = {r.id for r in budget.rows}
        relink = set(t.detached)
        rows = tuple(replace(r, series_id=s.id) if r.id in relink and r.series_id is None else r for r in budget.rows)
        rows += tuple(r for r in t.rows if r.id not in taken)
        funded = set(t.funded)
        others = tuple(replace(x, funded_by=s.id) if x.id in funded and x.funded_by is None else x
                       for x in budget.series)
        return replace(budget, series=_insert(others, t.position, s), rows=rows)
    if t.expected is not None:
        if any(x.id == t.expected.id for x in budget.expected):
            raise ValueError('an expected item with the id %r exists again' % t.expected.id)
        return replace(budget, expected=_insert(budget.expected, t.position, t.expected))
    if t.rule is not None:
        if any(x.id == t.rule.id for x in budget.rules):
            raise ValueError('a payee rule with the id %r exists again' % t.rule.id)
        return replace(budget, rules=_insert(budget.rules, t.position, t.rule))
    if t.account is not None:
        if any(x.id == t.account.id for x in budget.accounts):
            raise ValueError('a debt or account with the id %r exists again' % t.account.id)
        return replace(budget, accounts=_insert(budget.accounts, t.position, t.account))
    raise ValueError('nothing to restore')
