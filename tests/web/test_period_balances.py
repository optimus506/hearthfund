"""Bills: a pay period adds up from its first line to its ending balance (D-129)."""
from __future__ import annotations

from dataclasses import replace
from itertools import pairwise

import pytest

from factories import D, budget, row
from hbudget.core import forecast as fc
from hbudget.core.models import (
    Account,
    AccountKind,
    Cadence,
    Charge,
    ExpectedItem,
    Fund,
    Kind,
    Schedule,
    Series,
)
from hbudget.web import views

TODAY = D(2029, 3, 1)


def full_budget(*, on_payday: bool):
    yearly = Series('gifts', 'Gifts', Kind.BILL, 120000, Schedule(Cadence.YEARLY, D(2029, 6, 20)),
                    fund=Fund(started=D(2029, 2, 1), opening=30000))
    b = budget(
        500000, series=(yearly,),
        accounts=(Account(id='blue', name='Blue card', kind=AccountKind.CREDIT_CARD),),
        rows=(
            row('h', 'Vacation', 40000, TODAY, hold=True),
            row('c0', 'Fuel', 1500, D(2029, 3, 1), card='blue', charge=Charge('gone')),
            row('p1', 'Pay', -200000, D(2029, 3, 9)),
            row('r1', 'Electric', 18000, D(2029, 3, 11)),
            row('c1', 'Grocery', 6500, D(2029, 3, 12), card='blue', charge=Charge('gone')),
            row('r2', 'Streaming', 1200, D(2029, 3, 13), card='blue'),
            row('p2', 'Pay', -200000, D(2029, 3, 23)),
            row('r3', 'Rent', 150000, D(2029, 4, 1)),
            row('p3', 'Pay', -200000, D(2029, 6, 8)),
            row('g', 'Gifts', 120000, D(2029, 6, 20), series_id='gifts'),
        ),
        expected=(ExpectedItem(id='e1', label='Bonus', amount=90000, direction='in', date=D(2029, 3, 10)),
                  ExpectedItem(id='e2', label='Vet', amount=7000, direction='out', date=D(2029, 3, 24))))
    return replace(b, settings=replace(b.settings, card_transfers_on_payday=on_payday))


@pytest.mark.parametrize('on_payday', [False, True])
def test_each_pay_period_adds_up_to_its_ending_balance(on_payday):
    b = full_budget(on_payday=on_payday)
    d = views.ledger(b, fc.compute(b, today=TODAY), today=TODAY)
    listed: dict[str, int] = {'': 0}
    pays = {}
    cur = ''
    for r in d['rows']:                       # as the page groups them
        if r['kind'] == 'income' and r['state'] == 'open':
            cur, pays[r['id']] = r['id'], -r['amount']
            listed[cur] = 0
        elif r['state'] == 'open' and not r['hold'] and not r['in_bucket']:
            listed[cur] += r['amount']
    xs = d['stretches']
    assert list(xs) == ['', 'p1', 'p2', 'p3']
    for key, x in xs.items():
        assert x['start'] - listed[key] - sum(e['amount'] for e in x['extras']) == x['end'], key
    keys = list(xs)
    for before, after in pairwise(keys):      # and the next one opens where this one ended
        assert xs[before]['end'] + pays[after] == xs[after]['start']

    labels = {k: [(e['kind'], e['label']) for e in x['extras']] for k, x in xs.items()}
    assert labels['p1'] == [('bucket', 'Already on Blue card'), ('item', 'Bonus')]      # no "Move to" line twice
    assert ('holds', 'On hold') in labels[''] and ('bucket', 'Already on Blue card') in labels['']
    assert ('item', 'Set aside: Gifts') in labels['']
    assert ('item', 'Gifts fund') in labels['p3']                                       # the fund's payment, money in
    assert next(e for e in xs['p1']['extras'] if e['kind'] == 'bucket')['names'] == ['Grocery']
