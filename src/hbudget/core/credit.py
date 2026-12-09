"""Credit cards: limit, available credit and how much of the limit is used, per card and for all cards (D-116).

A card linked to the bank connection brings the bank's own numbers from each sync (`BankCredit`); a card that is
not linked uses its typed limit. Installment loans (loans, mortgages, retirement loans) have no revolving limit
and are left out. Pure: the web layer reads the database and passes what it found.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from .models import Account, AccountKind
from .money import Cents

__all__ = ['BankCredit', 'CardCredit', 'Totals', 'card', 'in_scope', 'totals', 'utilization_bp']

Source = Literal['bank', 'typed']


@dataclass(frozen=True, slots=True)
class BankCredit:
    """What a linked credit account's balances said at the last sync. Banks may leave `limit` or `available`
    out (None)."""
    current: Cents | None
    limit: Cents | None
    available: Cents | None
    as_of: date | None
    limit_kept: bool                 # the debt takes its limit from the bank at every sync


@dataclass(frozen=True, slots=True)
class CardCredit:
    id: str
    owed: Cents                      # the debt's balance, never below 0 (a credit on the card is nothing owed)
    limit: Cents | None              # the debt's credit limit (None: neither the bank nor the household gave one)
    limit_source: Source | None      # bank: kept from the linked account; typed: entered by hand
    limit_as_of: date | None         # bank: the day of the sync it came from
    bank_limit: Cents | None         # the bank's limit when it differs from the debt's (to offer "use the bank's")
    available: Cents | None          # None: no limit and the bank sent none
    available_source: Source | None  # bank: the bank's own figure; typed: limit - owed
    held: Cents | None               # pending purchases and holds the bank already took off `available`
    utilization_bp: int | None       # owed as basis points of the limit
    stale: bool                      # the bank's numbers are older than the debt reminder allows


@dataclass(frozen=True, slots=True)
class Totals:
    cards: int
    limit: Cents                     # cards with a limit only
    owed: Cents                      # all cards
    available: Cents                 # cards whose available credit is known
    utilization_bp: int | None       # owed on cards with a limit, over their limits
    no_limit: tuple[str, ...]        # ids of cards left out of the limit and the use: no limit known
    typed: tuple[str, ...]           # ids of cards counted with a typed limit


def utilization_bp(owed: Cents, limit: Cents | None) -> int | None:
    """`owed` as basis points of `limit`, rounded half up (None without a limit). As core.payoff.utilization."""
    if not limit or limit <= 0:
        return None
    n = max(0, owed) * 10000
    return (2 * n + limit) // (2 * limit)


def in_scope(acct: Account, bank: BankCredit | None) -> bool:
    """Credit cards, and any debt kept by a linked credit account (a line of credit typed as `other`)."""
    return acct.kind is AccountKind.CREDIT_CARD or (bank is not None and acct.kind is AccountKind.OTHER)


def card(acct: Account, bank: BankCredit | None, *, today: date, stale_days: int) -> CardCredit:
    owed = max(0, acct.balance)
    limit = acct.limit if acct.limit and acct.limit > 0 else None
    from_bank = bank is not None and bank.limit_kept and bank.limit is not None and bank.limit == limit
    source: Source | None = None if limit is None else 'bank' if from_bank else 'typed'
    offer = bank.limit if bank is not None and bank.limit is not None and bank.limit != limit else None
    available: Cents | None
    avail_source: Source | None
    if bank is not None and bank.available is not None:
        available, avail_source = bank.available, 'bank'
    elif limit is not None:
        available, avail_source = max(0, limit - owed), 'typed'
    else:
        available, avail_source = None, None
    held = None
    if bank is not None and None not in (bank.limit, bank.current, bank.available):
        assert bank.limit is not None and bank.current is not None and bank.available is not None
        gap = bank.limit - max(0, bank.current) - bank.available
        held = gap if gap > 0 else None
    stale = bank is not None and bank.as_of is not None and (today - bank.as_of).days > stale_days
    return CardCredit(acct.id, owed, limit, source, bank.as_of if from_bank and bank else None, offer, available,
                      avail_source, held, utilization_bp(owed, limit), stale)


def totals(cards: Sequence[CardCredit]) -> Totals:
    with_limit = [c for c in cards if c.limit is not None]
    limit = sum(c.limit or 0 for c in with_limit)
    return Totals(len(cards), limit, sum(c.owed for c in cards),
                  sum(c.available or 0 for c in cards if c.available is not None),
                  utilization_bp(sum(c.owed for c in with_limit), limit),
                  tuple(c.id for c in cards if c.limit is None),
                  tuple(c.id for c in with_limit if c.limit_source == 'typed'))
