"""D-116: credit limit, available credit and use, per card and for all cards."""
from __future__ import annotations

from datetime import date

from hbudget.core import credit as cr
from hbudget.core.models import Account, AccountKind

TODAY = date(2029, 3, 15)


def acct(aid: str, balance: int, limit: int | None, kind: AccountKind = AccountKind.CREDIT_CARD) -> Account:
    return Account(id=aid, name=aid.title(), kind=kind, balance=balance, limit=limit)


def bank(current: int | None = 30000, limit: int | None = 100000, available: int | None = 70000,
         as_of: date | None = TODAY, kept: bool = True) -> cr.BankCredit:
    return cr.BankCredit(current, limit, available, as_of, kept)


def card(a: Account, b: cr.BankCredit | None = None, today: date = TODAY) -> cr.CardCredit:
    return cr.card(a, b, today=today, stale_days=35)


def test_a_typed_card_counts_its_available_credit_from_the_limit() -> None:
    c = card(acct('a', 25000, 100000))
    assert (c.limit, c.limit_source, c.available, c.available_source, c.utilization_bp) == (
        100000, 'typed', 75000, 'typed', 2500)
    assert (c.bank_limit, c.held, c.stale, c.limit_as_of) == (None, None, False, None)
    over = card(acct('o', 120000, 100000))                      # over the limit: nothing available, not negative
    assert (over.available, over.utilization_bp) == (0, 12000)


def test_a_card_without_a_limit_has_no_available_credit_or_use() -> None:
    c = card(acct('a', 25000, None))
    assert (c.limit, c.limit_source, c.available, c.available_source, c.utilization_bp) == (None, None, None, None,
                                                                                           None)
    assert card(acct('z', 25000, 0)).limit is None              # a zero limit is no limit


def test_a_linked_card_shows_the_banks_numbers() -> None:
    c = card(acct('a', 30000, 100000), bank())
    assert (c.limit_source, c.limit_as_of, c.available, c.available_source, c.bank_limit) == (
        'bank', TODAY, 70000, 'bank', None)
    assert (c.held, c.utilization_bp) == (None, 3000)


def test_pending_purchases_and_holds_show_as_held() -> None:
    """The bank's available may already leave out pending purchases its balance does not count yet."""
    c = card(acct('a', 30000, 100000), bank(available=64000))
    assert (c.available, c.held) == (64000, 6000)
    paid_off = card(acct('p', 0, 100000), bank(current=-1200, available=100000))   # a credit on the card
    assert (paid_off.owed, paid_off.held, paid_off.available) == (0, None, 100000)


def test_a_typed_limit_stays_and_the_banks_is_offered() -> None:
    c = card(acct('a', 30000, 90000), bank(kept=False))
    assert (c.limit, c.limit_source, c.bank_limit, c.limit_as_of) == (90000, 'typed', 100000, None)
    assert c.available == 70000                                 # the bank's own available credit all the same
    same = card(acct('s', 30000, 100000), bank(kept=False))     # typed the same number: nothing to offer
    assert (same.limit_source, same.bank_limit) == ('typed', None)


def test_what_the_bank_does_not_send() -> None:
    c = card(acct('a', 30000, None), bank(limit=None, available=None, kept=False))
    assert (c.limit, c.available, c.bank_limit, c.held) == (None, None, None, None)
    computed = card(acct('b', 30000, 90000), bank(limit=None, available=None, kept=False))
    assert (computed.available, computed.available_source) == (60000, 'typed')


def test_old_bank_numbers_are_stale() -> None:
    assert card(acct('a', 1, 100), bank(as_of=date(2029, 2, 8))).stale is False     # 35 days
    assert card(acct('a', 1, 100), bank(as_of=date(2029, 2, 7))).stale is True      # 36 days
    assert card(acct('a', 1, 100), bank(as_of=None)).stale is False


def test_only_cards_and_linked_lines_of_credit_are_in_scope() -> None:
    assert cr.in_scope(acct('c', 0, None), None)
    assert not cr.in_scope(acct('l', 0, None, AccountKind.LOAN), bank())
    assert not cr.in_scope(acct('o', 0, None, AccountKind.OTHER), None)
    assert cr.in_scope(acct('o', 0, None, AccountKind.OTHER), bank())


def test_totals_over_all_cards() -> None:
    cards = [card(acct('linked', 30000, 100000), bank()),             # bank: 70000 available
             card(acct('typed', 20000, 50000)),                       # typed: 30000 available
             card(acct('nolimit', 15000, None)),                      # owed, but no limit: out of the use
             card(acct('paid', 0, 40000))]                            # paid in full: still counts its limit
    t = cr.totals(cards)
    assert (t.cards, t.limit, t.owed, t.available) == (4, 190000, 65000, 140000)
    assert t.utilization_bp == 2632                                   # 50000 / 190000
    assert (t.no_limit, t.typed) == (('nolimit',), ('typed', 'paid'))
    empty = cr.totals([])
    assert (empty.limit, empty.owed, empty.available, empty.utilization_bp) == (0, 0, 0, None)


def test_utilization_rounds_half_up() -> None:
    assert cr.utilization_bp(1, 3) == 3333 and cr.utilization_bp(2, 3) == 6667
    assert cr.utilization_bp(-5, 100) == 0 and cr.utilization_bp(5, None) is None
