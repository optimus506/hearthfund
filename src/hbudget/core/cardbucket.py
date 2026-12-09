"""Card buckets (D-119): money already on a credit card that still has to move from checking to it.

Charging a row to a card splits it: the charged part becomes a bucket item (an open row with the card and a
Charge naming the row it came from), and the rest stays on the row as open budget. A row charged in full leaves
the open list as "on card" (cleared, with no bank line). Card bills on autopay join the bucket by themselves on
their due date. Every bucket item is an open row, so the forecast counts it against checking until a card payment
clears it; it is never "late"."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, timedelta

from .models import (
    AccountKind,
    Budget,
    CardTxn,
    Cents,
    Charge,
    Kind,
    LedgerRow,
    RowState,
    RuleKind,
    Series,
    Status,
    row_status,
)
from .rules import matches

__all__ = ['AUTO_BACK_DAYS', 'AUTO_DAYS', 'Bucket', 'add_credit', 'buckets', 'charge', 'charged_from', 'clear_credit',
           'credit_of', 'from_purchases', 'is_item', 'stale', 'uncharge']

AUTO_DAYS = 7          # a purchase matches an open row due this many days either side of it (D-121)
AUTO_BACK_DAYS = 14    # purchases older than this when they arrive are history, not new charges
STALE_DAYS = 16        # with no pay rows to go by: an item older than this is waiting too long


@dataclass(frozen=True, slots=True)
class Bucket:
    card: str
    by_hand: tuple[LedgerRow, ...]       # charged from a row by a person, oldest first
    automatic: tuple[LedgerRow, ...]     # due card bills on autopay and purchases the card showed, oldest first
    credit: Cents = 0                    # already moved to the card, not used by a charge yet (D-120)

    @property
    def hand_total(self) -> Cents:
        return sum(r.amount for r in self.by_hand)

    @property
    def auto_total(self) -> Cents:
        return sum(r.amount for r in self.automatic)

    @property
    def total(self) -> Cents:
        return self.hand_total + self.auto_total


def is_item(r: LedgerRow, by_id: dict[str, Series], today: date) -> bool:
    """Is this row in a card's bucket: open money out on a card, either charged from a row or an autopay card bill
    that is due?"""
    if r.state is not RowState.OPEN or not r.card or r.kind is Kind.INCOME or r.amount <= 0:
        return False
    return r.charge is not None or (row_status(r, by_id) is Status.AUTOPAY and r.due_date <= today)


def _oldest(r: LedgerRow) -> tuple[date, int, str]:
    return (r.order_date, r.seq, r.id)


def buckets(budget: Budget, today: date) -> tuple[Bucket, ...]:
    """Every card with something in its bucket: credit cards in account order, then any other card id rows name."""
    by_id = budget.series_by_id()
    items = [r for r in budget.rows if is_item(r, by_id, today)]
    order = [a.id for a in budget.accounts if a.kind is AccountKind.CREDIT_CARD]
    order += sorted({r.card for r in items if r.card and r.card not in order})
    credit = {a.id: a.moved_ahead for a in budget.accounts}
    out = []
    for card in order:
        mine = sorted((r for r in items if r.card == card), key=_oldest)
        if mine or credit.get(card, 0) > 0:
            out.append(Bucket(card, tuple(r for r in mine if r.charge is not None and not r.charge.auto),
                              tuple(r for r in mine if r.charge is None or r.charge.auto), credit.get(card, 0)))
    return tuple(out)


def credit_of(budget: Budget, card: str) -> Cents:
    """What was moved to the card before anything was charged to it, not used yet (D-120)."""
    return next((a.moved_ahead for a in budget.accounts if a.id == card), 0)


def _set_credit(budget: Budget, card: str, cents: Cents) -> Budget:
    if not any(a.id == card and a.kind is AccountKind.CREDIT_CARD for a in budget.accounts):
        raise ValueError('No credit card with that id.')
    return replace(budget, accounts=tuple(replace(a, moved_ahead=max(cents, 0)) if a.id == card else a
                                          for a in budget.accounts))


def add_credit(budget: Budget, card: str, cents: Cents) -> Budget:
    """A card payment that went beyond everything on the card: the rest is a credit later charges use up."""
    return _set_credit(budget, card, credit_of(budget, card) + cents)


def clear_credit(budget: Budget, card: str) -> Budget:
    """The person says the credit was really paying the card down: it no longer covers charges."""
    return _set_credit(budget, card, 0)


def charged_from(rows: Iterable[LedgerRow], row_id: str) -> list[LedgerRow]:
    """The bucket items charged from one row, in any state, oldest first."""
    return sorted((r for r in rows if r.charge is not None and r.charge.from_row == row_id), key=_oldest)


def _find(budget: Budget, row_id: str) -> LedgerRow:
    for r in budget.rows:
        if r.id == row_id:
            return r
    raise KeyError(row_id)


def charge(budget: Budget, row_id: str, card: str, amount: Cents, *, on: date, by: str, item_id: str,
           auto: bool = False) -> Budget:
    """Charge `amount` of an open bill or spending row to a credit card. The row keeps the rest as open budget; a row
    charged in full is cleared as "on card". Charging more than the row has puts the real amount in the bucket and
    takes the row to nothing. ValueError says why it cannot be done."""
    r = _find(budget, row_id)
    if r.state is not RowState.OPEN:
        raise ValueError('This row is not open any more: it was paid, skipped or charged already.')
    if r.kind is Kind.INCOME or r.amount <= 0:
        raise ValueError('Only a bill or spending row can be charged to a card.')
    if r.charge is not None:
        raise ValueError('This is a card charge already.')
    if card not in {a.id for a in budget.accounts if a.kind is AccountKind.CREDIT_CARD}:
        raise ValueError('No credit card with that id.')
    if amount <= 0:
        raise ValueError('The amount charged must be more than 0.')
    if any(x.id == item_id for x in budget.rows):
        raise ValueError('row id %r already exists' % item_id)
    took = min(amount, r.amount)
    rest = r.amount - took
    # money already moved to the card pays the charge first (D-120): that part never counts against checking again
    covered = min(amount, credit_of(budget, card))
    parent = replace(r, amount=rest, overridden=True)
    if rest == 0:                                   # used up: off the open list, "on card"
        parent = replace(parent, state=RowState.CLEARED, cleared_on=on)
    seq = max([x.seq for x in budget.rows if x.order_date == on] + [-1]) + 1
    item = LedgerRow(id=item_id, series_id=None, name=r.name, kind=r.kind, amount=amount, due_date=on, order_date=on,
                     seq=seq, card=card, charge=Charge(r.id, by, took, auto))
    if covered == amount:
        item = replace(item, state=RowState.CLEARED, cleared_on=on)
    elif covered:
        item = replace(item, amount=amount - covered, paid=covered)
    rows = tuple(parent if x.id == r.id else x for x in budget.rows)
    b = replace(budget, rows=(*rows, item))
    return _set_credit(b, card, credit_of(b, card) - covered) if covered else b


def uncharge(budget: Budget, item_id: str) -> Budget:
    """Undo one card charge: the item leaves the bucket and what it took goes back on its row, which opens again
    if the charge had used it up. An item a card payment has already cleared is undone with that reconciliation."""
    item = _find(budget, item_id)
    if item.charge is None:
        raise ValueError('This row is not a card charge.')
    if item.cleared_txn_id is not None or item.paid_txn_ids or item.state is RowState.REMOVED:
        raise ValueError('A card payment has paid this charge already; reopen it in that reconciliation first.')
    # what the card's credit paid goes back to the credit (all of it when the credit covered the whole charge)
    back_to_credit = item.amount if item.state is RowState.CLEARED else item.paid
    rows = []
    for x in budget.rows:
        if x.id == item_id:
            continue
        if x.id == item.charge.from_row:
            back = x.amount + item.charge.took
            x = (replace(x, amount=back, state=RowState.OPEN, cleared_on=None)
                 if x.state is RowState.CLEARED and x.cleared_txn_id is None else replace(x, amount=back))
        rows.append(x)
    b = replace(budget, rows=tuple(rows))
    return add_credit(b, item.card, back_to_credit) if back_to_credit and item.card else b


def from_purchases(budget: Budget, purchases: Iterable[CardTxn], card: str, *, today: date) -> tuple[Budget, list[str]]:
    """Purchases a linked card showed join its bucket by themselves when they match an open row planned on that card
    (D-121): a bill or spending row with `card` set, not on autopay (those join on their due date) and not charged
    already, due within AUTO_DAYS of the purchase, whose amount is the purchase's or whose payee rule (bill or ask)
    names it. The closest such row is charged the purchase's amount, as an automatic item. A purchase is used once
    (the item's id comes from it), and purchases older than AUTO_BACK_DAYS are left alone. Returns the budget and
    the new item ids."""
    if card not in {a.id for a in budget.accounts if a.kind is AccountKind.CREDIT_CARD}:
        return budget, []
    by_id = budget.series_by_id()
    added: list[str] = []
    for t in sorted(purchases, key=lambda x: (x.purchased, x.id)):
        cost = -t.amount
        item_id = 'card-' + t.id
        if cost <= 0 or t.purchased < today - timedelta(days=AUTO_BACK_DAYS) or any(r.id == item_id
                                                                                  for r in budget.rows):
            continue
        named = {x for rule in budget.rules if rule.kind in (RuleKind.BILL, RuleKind.ASK)
                 and matches(rule, t.description, t.amount) for x in rule.targets}
        rows = [r for r in budget.rows if r.state is RowState.OPEN and r.card == card and r.charge is None
                and r.kind is not Kind.INCOME and r.amount > 0 and row_status(r, by_id) is not Status.AUTOPAY
                and abs((r.due_date - t.purchased).days) <= AUTO_DAYS
                and (r.amount == cost or (r.series_id or r.name) in named or r.name in named)]
        if not rows:
            continue
        r = min(rows, key=lambda x: (x.amount != cost, abs((x.due_date - t.purchased).days), x.seq, x.id))
        budget = charge(budget, r.id, card, cost, on=min(t.purchased, today), by='', item_id=item_id, auto=True)
        added.append(item_id)
    return budget, added


def stale(budget: Budget, today: date) -> list[LedgerRow]:
    """Bucket items waiting longer than a pay period (D-121): two paydays have come since the item was charged, so
    the card payment was probably forgotten or not matched. With no pay rows, older than STALE_DAYS. Oldest first."""
    by_id = budget.series_by_id()
    paydays = sorted({r.due_date for r in budget.rows if r.kind is Kind.INCOME and r.state is not RowState.REMOVED
                      and r.due_date <= today})
    out = []
    for r in budget.rows:
        if not is_item(r, by_id, today):
            continue
        since = r.order_date
        if paydays:
            if sum(1 for d in paydays if d > since) >= 2:
                out.append(r)
        elif (today - since).days > STALE_DAYS:
            out.append(r)
    return sorted(out, key=_oldest)
