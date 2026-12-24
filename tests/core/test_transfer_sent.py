"""D-134: "Transfer sent" marks a card payment that has not posted: the forecast stays, a posted payment ends it."""
from __future__ import annotations

import pytest
from test_reconcile_bucket import CARD, TODAY, charged, household, pay

from factories import D
from hbudget.core import cardbucket as cb
from hbudget.core import forecast as fc
from hbudget.core.models import Budget
from hbudget.core.reconcile import Assign, apply

MAR12 = D(2029, 3, 12)


def bucket(b: Budget) -> cb.Bucket:
    return cb.buckets(b, TODAY)[0]


def sent(b: Budget, cents: int, on=MAR12) -> Budget:  # type: ignore[no-untyped-def]
    return cb.mark_sent(b, 'card-a', cents, on=on, today=TODAY)


def test_a_mark_lowers_what_is_left_to_send_and_not_the_forecast() -> None:
    b = charged(household())                                                   # 87.40 + 60.00
    s = sent(b, 10000)
    assert (bucket(s).total, bucket(s).sent, bucket(s).sent_on, bucket(s).to_move) == (14740, 10000, MAR12, 4740)
    assert fc.compute(s, today=TODAY).points == fc.compute(b, today=TODAY).points
    again = sent(s, 5000, D(2029, 3, 14))                                      # more than what is left is fine
    assert (bucket(again).sent, bucket(again).sent_on, bucket(again).to_move) == (15000, MAR12, 0)
    assert cb.unmark_sent(again, 'card-a') == b


def test_what_cannot_be_marked() -> None:
    b = charged(household())
    with pytest.raises(ValueError, match='more than 0'):
        sent(b, 0)
    with pytest.raises(ValueError, match='Nothing is waiting'):
        sent(household(), 100)
    with pytest.raises(ValueError, match='No credit card'):
        cb.mark_sent(b, 'nope', 100, on=TODAY, today=TODAY)
    with pytest.raises(ValueError, match='No credit card'):
        cb.unmark_sent(b, 'nope')


def test_a_posted_payment_ends_the_mark() -> None:
    b = sent(charged(household()), 14740)
    res = pay(b, 14740)                                                        # posts on Mar 15
    after = apply(b, res, {'P1': 'clear'}, today=TODAY).budget
    assert cb.buckets(after, TODAY) == () and after.accounts == (CARD,)
    # not accepted: nothing was paid, so the transfer is still on its way
    assert bucket(apply(b, res, {}, today=TODAY).budget).sent == 14740
    # two transfers were sent, one posted
    two = sent(b, 5000)
    left = apply(two, pay(two, 14740), {'P1': 'clear'}, today=TODAY).budget
    assert (bucket(left).total, bucket(left).sent) == (0, 5000)
    # a payment from before the transfer was sent is another one
    late = sent(charged(household()), 4740, D(2029, 3, 16))
    kept = apply(late, pay(late, 10000), {'P1': 'clear'}, today=TODAY).budget
    assert (bucket(kept).total, bucket(kept).sent, bucket(kept).to_move) == (4740, 4740, 0)


def test_rows_chosen_by_hand_end_it_too() -> None:
    b = sent(charged(household()), 14740)
    res = pay(b, 14740)
    after = apply(b, res, {}, today=TODAY, assign={'t1': Assign(clear=('i1', 'i2'))}).budget
    assert after.accounts == (CARD,)
