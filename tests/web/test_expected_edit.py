"""Expected items open, edit and go on a card like the other rows (D-140), and rows that changed keep their actions
(D-139)."""
from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from test_api_v1 import anon, make_token, rpc, tool  # noqa: F401 - anon is a fixture
from test_cardbucket_web import as_role, setup
from test_reconcile_flow import FIX, import_synthetic, upload

from factories import D, budget
from hbudget.core import cardbucket
from hbudget.core.models import ExpectedItem
from webhelpers import Client

ITEM: dict[str, Any] = {'label': 'Winter coat', 'amount': 12000, 'direction': 'out', 'date': '2029-03-10'}
WAS = {**ITEM, 'status': 'open'}


def add(c: Client, **over: Any) -> str:
    r = c.api('POST', '/expected', {**ITEM, **over})
    assert r.status_code == 200, r.text
    return str(r.json()['id'])


def items(c: Client) -> list[dict[str, Any]]:
    return list(c.api('GET', '/expected').json()['items'])


def outlook(c: Client) -> tuple[int, int]:
    s = c.api('GET', '/summary').json()
    return s['low'], s['end']


def undo_name(r: Any) -> str:
    from urllib.parse import unquote
    return unquote(r.headers['X-Undo-Label'])


def test_an_edit_from_an_old_page_is_refused(admin: Client) -> None:
    eid = add(admin)
    r = admin.api('PUT', '/expected/' + eid, {**ITEM, 'amount': 13000, 'was': WAS})
    assert r.status_code == 200 and undo_name(r) == 'Changed Winter coat'
    late = admin.api('PUT', '/expected/' + eid, {**ITEM, 'label': 'Coat', 'was': WAS})
    assert late.status_code == 409 and 'nothing was saved' in late.json()['message']
    assert items(admin)[0]['amount'] == 13000 and items(admin)[0]['label'] == 'Winter coat'
    assert admin.api('POST', '/undo', {'token': r.headers['X-Undo']}).status_code == 200
    assert items(admin)[0]['amount'] == 12000
    assert admin.api('PUT', '/expected/nope', {**ITEM, 'was': WAS}).status_code == 404


def test_an_edit_leaves_the_status_alone(admin: Client) -> None:
    eid = add(admin)
    r = admin.api('POST', '/expected/%s/status' % eid, {'status': 'done'})
    assert undo_name(r) == 'Marked paid: Winter coat'
    assert admin.api('PUT', '/expected/' + eid, {**ITEM, 'amount': 1}).status_code == 200
    assert (items(admin)[0]['status'], items(admin)[0]['amount']) == ('done', 1)


def test_the_undo_note_uses_the_words_of_the_buttons(admin: Client) -> None:
    pay_in = add(admin, label='Refund', direction='in')
    assert undo_name(admin.api('POST', '/expected/%s/status' % pay_in, {'status': 'done'})) == 'Marked received: Refund'
    assert undo_name(admin.api('DELETE', '/expected/' + pay_in)) == "Won't come in: Refund"
    assert undo_name(admin.api('DELETE', '/expected/' + add(admin))) == 'Released Winter coat'
    _, g = setup(admin)
    assert undo_name(admin.api('POST', '/rows/%s/remove' % g['id'], {})) == 'Released Grocery, Mar 5'
    pay = next(r for r in admin.api('GET', '/ledger').json()['rows'] if r['kind'] == 'income')
    assert undo_name(admin.api('POST', '/rows/%s/done' % pay['id'], {})) == 'Marked received: Pay, Mar 15'


def test_charging_an_expected_item_counts_it_once(admin: Client, app: Any, tmp_path: Any) -> None:
    blue, _ = setup(admin)
    eid = add(admin)
    before = outlook(admin)
    assert admin.api('GET', '/expected').json()['credit_cards'] == [{'id': blue, 'name': 'Blue card'}]
    body = {'card': blue, 'amount': 5000, 'was': WAS}
    helper = as_role(admin, app, tmp_path, 'contributor')
    assert helper.api('POST', '/expected/%s/charge' % eid, body).status_code == 403
    assert admin.api('POST', '/expected/%s/charge' % eid, {**body, 'was': {**WAS, 'amount': 1}}).status_code == 409
    assert admin.api('POST', '/expected/%s/charge' % eid, {**body, 'card': 'nope'}).status_code == 400
    assert len(items(admin)) == 1                                                  # a refused charge changes nothing
    r = admin.api('POST', '/expected/%s/charge' % eid, body)
    assert r.status_code == 200, r.text
    assert items(admin) == [] and outlook(admin) == before
    d = admin.api('GET', '/ledger').json()
    row = next(x for x in d['rows'] if x['id'] == r.json()['row_id'])
    assert (row['name'], row['amount'], row['due'], row['spending']) == ('Winter coat', 7000, '2029-03-10', True)
    assert d['buckets'][0]['total'] == 5000
    # Undo puts the expected item back in one step
    assert admin.api('POST', '/undo', {'token': r.headers['X-Undo']}).status_code == 200
    assert items(admin)[0] == {'id': eid, **WAS} and outlook(admin) == before
    assert admin.api('GET', '/ledger').json()['buckets'] == []


def test_only_open_money_out_goes_on_a_card() -> None:
    def go(*xs: ExpectedItem) -> None:
        cardbucket.charge_expected(budget(expected=xs), 'e', 'card-a', 1, on=D(2029, 3, 1), by='x', row_id='r',
                                   charge_id='c')
    day = date(2029, 3, 10)
    for x in (ExpectedItem('e', 'Refund', 100, 'in', day), ExpectedItem('e', 'Coat', 100, 'out', day, 'done')):
        with pytest.raises(ValueError, match='money going out'):
            go(x)
    with pytest.raises(KeyError):
        go()


def test_agents_edit_an_expected_item(admin: Client, anon) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    eid = add(admin)
    ro, rw = make_token(admin, scope='read'), make_token(admin, scope='write')
    seen = tool(anon, rw, 'list_expected_items')
    assert 'credit_cards' not in seen
    was = seen['items'][0]
    assert tool(anon, rw, 'edit_expected_item', item_id=eid, was=was, date='2029-03-12')['ok'] is True
    assert items(admin)[0] == {'id': eid, **WAS, 'date': '2029-03-12'}
    stale = rpc(anon, rw, 'tools/call', {'name': 'edit_expected_item',
                                         'arguments': {'item_id': eid, 'was': was, 'amount': 5}}).json()['result']
    assert stale['isError'] is True and 'changed since' in stale['content'][0]['text']
    url = '/api/v1/expected/' + eid
    now = {**WAS, 'date': '2029-03-12'}
    assert anon.put(url, json={**ITEM, 'was': now}, headers={'Authorization': 'Bearer ' + ro}).status_code == 403
    h = {'Authorization': 'Bearer ' + rw}
    assert anon.put(url, json=ITEM, headers=h).status_code == 400                   # `was` is required
    assert anon.put(url, json={**ITEM, 'was': now}, headers=h).status_code == 200
    assert items(admin)[0]['date'] == '2029-03-10'


def test_a_changed_row_can_be_changed_again_and_charged_but_not_undone_while_on_a_card(admin: Client) -> None:
    blue, g = setup(admin)
    url = '/rows/%s/' % g['id']
    assert admin.api('POST', url + 'change', {'amount': 35000, 'expected_amount': 25000}).status_code == 200
    assert admin.api('POST', url + 'change', {'amount': 36000, 'expected_amount': 35000}).status_code == 200
    charge = admin.api('POST', url + 'charge', {'card': blue, 'amount': 6000, 'expected_amount': 36000})
    assert charge.status_code == 200
    no = admin.api('POST', url + 'undo', {'expected_amount': 30000})
    assert no.status_code == 400 and 'undo those charges first' in no.json()['message']
    assert admin.api('POST', '/rows/%s/uncharge' % charge.json()['id'], {}).status_code == 200
    assert admin.api('POST', url + 'undo', {'expected_amount': 36000}).status_code == 200
    row = next(x for x in admin.api('GET', '/ledger').json()['rows'] if x['id'] == g['id'])
    assert (row['amount'], row['amount_was']) == (25000, None)


def test_reconciling_still_closes_an_edited_item(admin: Client, app: Any) -> None:
    import_synthetic(admin)
    app.state.clock = lambda: date(2029, 3, 12)
    up = upload(admin, 'export.csv', (FIX / 'synthetic' / 'bank.csv').read_bytes()).json()['id']

    def preview() -> dict[str, Any]:
        return dict(admin.api('POST', '/reconcile/preview', {'upload_id': up}).json())
    txn = next(x['txn'] for x in preview()['unknown'] if x['txn']['amount'] < 0)
    eid = add(admin, amount=99999, date='2029-06-01')
    assert not [p for p in preview()['proposals'] if p['kind'] == 'expected']
    fixed = {**ITEM, 'label': 'Coat', 'amount': -txn['amount'], 'date': txn['posted']}
    assert admin.api('PUT', '/expected/' + eid, {**fixed, 'was': {**WAS, 'amount': 99999, 'date': '2029-06-01'}}
                     ).status_code == 200
    offer = next(p for p in preview()['proposals'] if p['kind'] == 'expected')
    assert offer['expected_id'] == eid and offer['txn']['id'] == txn['id']
    r = admin.api('POST', '/reconcile/apply', {'upload_id': up, 'accept': {offer['id']: 'clear'}})
    assert r.status_code == 200, r.text
    assert next(x for x in items(admin) if x['id'] == eid)['status'] == 'done'
