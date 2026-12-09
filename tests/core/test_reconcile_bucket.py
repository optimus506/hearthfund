"""D-120: a card payment pays the card's bucket first (oldest first, the last item in part), then the card rows
dated up to it; what is left is a credit the next charges to the card use up."""
from __future__ import annotations

from dataclasses import replace

import pytest

from factories import D, budget, chain, row, rule
from hbudget.core import cardbucket as cb
from hbudget.core import forecast as fc
from hbudget.core.models import Account, AccountKind, Budget, LedgerRow, RowState
from hbudget.core.reconcile import apply, match, prepare

TODAY = D(2029, 3, 17)
CARD = Account('card-a', 'Card A', AccountKind.CREDIT_CARD, balance=0)


def household(*extra: LedgerRow, accounts: tuple[Account, ...] = (CARD,)) -> Budget:
    b = budget(start=100000, as_of=D(2029, 3, 10), accounts=accounts,
               rules=(rule('card', 'card', ('TRANSFER TO CARD',), card='card-a'),),
               rows=(row('grocery', 'Grocery', 25000, D(2029, 3, 11), kind='spending'),
                     row('lawn', 'Lawn care', 6000, D(2029, 3, 12)), *extra))
    return b


def charged(b: Budget) -> Budget:
    b = cb.charge(b, 'grocery', 'card-a', 8740, on=D(2029, 3, 11), by='sam', item_id='i1')
    return cb.charge(b, 'lawn', 'card-a', 6000, on=D(2029, 3, 12), by='sam', item_id='i2')


def pay(b: Budget, cents: int):  # type: ignore[no-untyped-def]
    txns = chain(100100, basis=False, items=[('t0', D(2029, 3, 10), -100, 'COFFEE'),
                                              ('t1', D(2029, 3, 15), -cents, 'TRANSFER TO CARD')])
    return match(b, prepare(txns, b))


def rows(b: Budget) -> dict[str, LedgerRow]:
    return {r.id: r for r in b.rows}


def test_a_short_payment_pays_the_oldest_and_part_of_the_next() -> None:
    b = charged(household())
    res = pay(b, 10000)                                     # 100.00 against 87.40 + 60.00
    (p,) = res.proposals
    assert (p.kind, p.row_ids, p.part, p.credit, p.card, p.total) == ('card_bundle', ('i1',), ('i2', 1260), 0,
                                                                      'card-a', 10000)
    assert p.note == 'card payment covers these rows ($100.00 of $100.00); $12.60 of Lawn care, the rest stays to move'
    a = apply(b, res, {'P1': 'clear'}, today=TODAY)
    got = rows(a.budget)
    assert got['i1'].state is RowState.CLEARED and got['i1'].cleared_txn_id == 't1'
    assert (got['i2'].state, got['i2'].amount, got['i2'].paid) == (RowState.OPEN, 4740, 1260)
    assert [x.total for x in cb.buckets(a.budget, TODAY)] == [4740]            # the rest is still to move
    with pytest.raises(ValueError, match='paid this charge already'):
        cb.uncharge(a.budget, 'i2')


def test_bucket_first_then_card_rows_and_the_rest_becomes_credit() -> None:
    b = charged(household(row('stream', 'Streaming', 3000, D(2029, 3, 14), card='card-a'),
                          row('later', 'Insurance', 20000, D(2029, 3, 30), card='card-a')))
    res = pay(b, 20000)                                     # 147.40 bucket + 30.00 streaming, 22.60 left
    (p,) = res.proposals
    assert (p.row_ids, p.part, p.credit) == (('i1', 'i2', 'stream'), None, 2260)
    assert '$22.60 becomes credit on the card' in p.note
    a = apply(b, res, {'P1': 'clear'}, today=TODAY)
    assert cb.credit_of(a.budget, 'card-a') == 2260
    assert rows(a.budget)['later'].state is RowState.OPEN                       # not due yet: not paid by it
    skipped = apply(b, res, {}, today=TODAY)                                     # not accepted: no credit
    assert cb.credit_of(skipped.budget, 'card-a') == 0


def test_money_moved_first_is_credit_that_charges_use_up() -> None:
    b = household()
    res = pay(b, 6000)                                      # nothing charged yet
    (p,) = res.proposals
    assert (p.row_ids, p.part, p.credit, p.total) == ((), None, 6000, 0)
    assert p.note == 'nothing on the card to pay yet; $60.00 becomes credit on the card that later charges use up'
    b = apply(b, res, {'P1': 'clear'}, today=TODAY).budget
    assert [(x.card, x.total, x.credit) for x in cb.buckets(b, TODAY)] == [('card-a', 0, 6000)]
    before = fc.compute(b, today=TODAY)
    # a charge the credit covers in full: off the forecast at once (the money already left checking)
    c = cb.charge(b, 'grocery', 'card-a', 5000, on=TODAY, by='sam', item_id='i1')
    assert rows(c)['i1'].state is RowState.CLEARED and cb.credit_of(c, 'card-a') == 1000
    assert fc.compute(c, today=TODAY).end == before.end + 5000                  # the row gave up 50.00, nothing left
    # one it covers in part: the rest is in the bucket
    d = cb.charge(c, 'lawn', 'card-a', 6000, on=TODAY, by='sam', item_id='i2')
    assert (rows(d)['i2'].amount, rows(d)['i2'].paid, cb.credit_of(d, 'card-a')) == (5000, 1000, 0)
    assert [x.total for x in cb.buckets(d, TODAY)] == [5000]
    # undoing them gives the credit back
    e = cb.uncharge(cb.uncharge(d, 'i2'), 'i1')
    assert cb.credit_of(e, 'card-a') == 6000 and rows(e)['grocery'].amount == 25000
    assert cb.credit_of(cb.clear_credit(e, 'card-a'), 'card-a') == 0
    with pytest.raises(ValueError, match='No credit card'):
        cb.clear_credit(e, 'nope')


def test_no_card_account_keeps_the_old_answer() -> None:
    res = pay(household(accounts=()), 6000)
    assert res.proposals == () and 'no open card-funded rows' in res.unknown[0].reason
    b = replace(household(), rules=(rule('card', 'card', ('TRANSFER TO CARD',)),))   # a card rule with no card
    assert 'no open card-funded rows' in pay(b, 6000).unknown[0].reason
