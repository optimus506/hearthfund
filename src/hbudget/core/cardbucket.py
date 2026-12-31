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

from .ledger import add_row
from .models import (
    Account,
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

__all__ = ['AUTO_BACK_DAYS', 'AUTO_DAYS', 'Bucket', 'add_credit', 'buckets', 'charge', 'charge_expected',
           'charged_from', 'clear_credit', 'credit_of', 'from_purchases', 'is_item', 'mark_sent', 'sent_posted',
           'stale', 'uncharge', 'unmark_sent']

AUTO_DAYS = 7          # a purchase matches an open row due this many days either side of it (D-121)
AUTO_BACK_DAYS = 14    # purchases older than this when they arrive are history, not new charges
STALE_DAYS = 16        # with no pay rows to go by: an item older than this is waiting too long


@dataclass(frozen=True, slots=True)
class Bucket:
    card: str
    by_hand: tuple[LedgerRow, ...]       # charged from a row by a person, oldest first
    automatic: tuple[LedgerRow, ...]     # due card bills on autopay and purchases the card showed, oldest first
    credit: Cents = 0                    # already moved to the card, not used by a charge yet (D-120)
    sent: Cents = 0                      # a transfer on its way: sent, not posted yet (D-134)
    sent_on: date | None = None

    @property
    def hand_total(self) -> Cents:
        return sum(r.amount for r in self.by_hand)

    @property
    def auto_total(self) -> Cents:
        return sum(r.amount for r in self.automatic)

    @property
    def total(self) -> Cents:
        return self.hand_total + self.auto_total

    @property
    def to_move(self) -> Cents:
        """What the person still has to send: the total less what is on its way."""
        return max(self.total - self.sent, 0)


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
    accounts = {a.id: a for a in budget.accounts}
    out = []
    for card in order:
        mine = sorted((r for r in items if r.card == card), key=_oldest)
        a = accounts.get(card)
        credit, sent = (a.moved_ahead, a.transfer_sent) if a else (0, 0)
        if mine or credit > 0 or sent > 0:
            out.append(Bucket(card, tuple(r for r in mine if r.charge is not None and not r.charge.auto),
                              tuple(r for r in mine if r.charge is None or r.charge.auto), credit, sent,
                              a.transfer_sent_on if a and sent else None))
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


def mark_sent(budget: Budget, card: str, cents: Cents, *, on: date, today: date) -> Budget:
    """The person sent `cents` from checking to the card and the bank has not posted it yet (D-134). Only a mark: every
    item stays open and counted until a payment clears it. A second transfer before the first posts adds up."""
    b = next((x for x in buckets(budget, today) if x.card == card), None)
    a = next((x for x in budget.accounts if x.id == card and x.kind is AccountKind.CREDIT_CARD), None)
    if a is None:
        raise ValueError('No credit card with that id.')
    if b is None or b.total == 0:
        raise ValueError('Nothing is waiting to move to this card.')
    if cents <= 0:
        raise ValueError('The amount sent must be more than 0.')
    new = replace(a, transfer_sent=a.transfer_sent + cents, transfer_sent_on=a.transfer_sent_on or on)
    return replace(budget, accounts=tuple(new if x.id == card else x for x in budget.accounts))


def unmark_sent(budget: Budget, card: str) -> Budget:
    """The transfer was not sent after all, or is not coming."""
    if not any(a.id == card and a.kind is AccountKind.CREDIT_CARD for a in budget.accounts):
        raise ValueError('No credit card with that id.')
    return replace(budget, accounts=tuple(replace(a, transfer_sent=0, transfer_sent_on=None) if a.id == card else a
                                          for a in budget.accounts))


def sent_posted(budget: Budget, card: str, cents: Cents, posted: date) -> Budget:
    """A payment of `cents` to the card posted: that much is no longer on its way. One from before the transfer was
    sent is another payment and leaves the mark alone."""
    def one(a: Account) -> Account:
        if a.id != card or not a.transfer_sent or (a.transfer_sent_on is not None and posted < a.transfer_sent_on):
            return a
        left = max(a.transfer_sent - cents, 0)
        return replace(a, transfer_sent=left, transfer_sent_on=a.transfer_sent_on if left else None)
    return replace(budget, accounts=tuple(one(a) for a in budget.accounts))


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


def charge_expected(budget: Budget, item_id: str, card: str, amount: Cents, *, on: date, by: str, row_id: str,
                    charge_id: str) -> Budget:
    """Charge an expected item to a card (D-140). It is not a ledger row, so it first becomes a one-off spending row
    (`row_id`) of the same name, amount and date, and that row is charged: the forecast counts the money once, and
    what is not charged stays on the row."""
    e = next((x for x in budget.expected if x.id == item_id), None)
    if e is None:
        raise KeyError(item_id)
    if e.status != 'open' or e.direction != 'out':
        raise ValueError('Only an open expected item with money going out can be charged to a card.')
    b = replace(budget, expected=tuple(x for x in budget.expected if x.id != item_id))
    b = add_row(b, row_id, e.label, Kind.SPENDING, e.amount, e.date)
    return charge(b, row_id, card, amount, on=on, by=by, item_id=charge_id)


def uncharge(budget: Budget, item_id: str) -> Budget:
    """Undo one card charge: the item leaves the bucket and what it took goes back on its row, which opens again
    if the charge had used it up. A charge from before the row's Change goes back on the amount Undo restores as well
    (D-142). An item a card payment has already cleared is undone with that reconciliation."""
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
            if x.amount_was is not None and x.charges_at_change and item_id in x.charges_at_change:
                x = replace(x, amount_was=x.amount_was + item.charge.took,
                            charges_at_change=tuple(i for i in x.charges_at_change if i != item_id))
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
