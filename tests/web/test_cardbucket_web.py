"""D-119: "Charged to credit card" on the page API, roles, and the MCP tools."""
from __future__ import annotations

from typing import Any

from test_api_v1 import anon, make_token, rpc, tool  # noqa: F401 - anon is a fixture

from webhelpers import Client, add_user, login, page_csrf

SCHED = {'cadence': 'monthly', 'start': '2029-03-05', 'day': 5}


def setup(c: Client) -> tuple[str, dict[str, Any]]:
    blue = c.api('POST', '/accounts', {'name': 'Blue card', 'kind': 'credit_card', 'balance': 0}).json()['id']
    c.api('POST', '/series', {'name': 'Grocery', 'kind': 'spending', 'amount': 25000, 'schedule': SCHED})
    c.api('POST', '/series', {'name': 'Pay', 'kind': 'income', 'amount': 300000,
                              'schedule': {**SCHED, 'start': '2029-03-15', 'day': 15}})
    rows = c.api('GET', '/ledger').json()['rows']
    return blue, next(r for r in rows if r['name'] == 'Grocery')


def as_role(admin: Client, app: Any, tmp_path: Any, role: str) -> Client:
    add_user(tmp_path, admin.hid, role + '9', role)
    c = login(app, role + '9')
    c.hid, c.csrf = admin.hid, page_csrf(c, '/h/%d/bills' % admin.hid)
    return c


def test_a_contributor_charges_part_of_a_row_and_takes_it_back(admin: Client, app: Any, tmp_path: Any) -> None:
    blue, g = setup(admin)
    wife = as_role(admin, app, tmp_path, 'contributor')
    r = wife.api('POST', '/rows/%s/charge' % g['id'], {'card': blue, 'amount': 8740, 'expected_amount': 25000})
    assert r.status_code == 200, r.text
    item_id = r.json()['id']
    assert r.headers.get('X-Undo') or r.headers.get('X-Undo-Label')                # the page offers Undo
    d = admin.api('GET', '/ledger').json()
    rows = {x['id']: x for x in d['rows']}
    assert rows[g['id']]['amount'] == 16260 and rows[g['id']]['in_bucket'] is False
    item = rows[item_id]
    assert (item['in_bucket'], item['late'], item['card'], item['charge']['from'], item['charge']['by']) == (
        True, False, blue, g['id'], 'contributor9')
    assert d['credit_cards'] == [{'id': blue, 'name': 'Blue card'}]
    assert [(b['card_name'], b['total'], b['hand_total'], [x['id'] for x in b['by_hand']]) for b in d['buckets']] == [
        ('Blue card', 8740, 8740, [item_id])]
    assert admin.api('GET', '/card-buckets').json()['buckets'][0]['by_hand'][0]['by'] == 'contributor9'
    assert admin.api('GET', '/home').json()['buckets'][0]['total'] == 8740
    # the page still showed 250.00: the same money cannot be charged twice
    again = admin.api('POST', '/rows/%s/charge' % g['id'], {'card': blue, 'amount': 8740, 'expected_amount': 25000})
    assert again.status_code == 409
    bad = admin.api('POST', '/rows/%s/charge' % g['id'], {'card': 'nope', 'amount': 1, 'expected_amount': 16260})
    assert bad.status_code == 400 and 'credit card' in bad.json()['message']
    viewer = as_role(admin, app, tmp_path, 'viewer')
    assert viewer.api('POST', '/rows/%s/uncharge' % item_id, {}).status_code == 403
    assert wife.api('POST', '/rows/%s/uncharge' % g['id'], {}).status_code == 400   # not a charge
    assert wife.api('POST', '/rows/nope/uncharge', {}).status_code == 404
    assert wife.api('POST', '/rows/%s/uncharge' % item_id, {}).status_code == 200
    d = admin.api('GET', '/ledger').json()
    assert {x['id']: x['amount'] for x in d['rows']}[g['id']] == 25000 and d['buckets'] == []


def test_agents_charge_read_and_undo(admin: Client, anon) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    blue, g = setup(admin)
    rw, ro = make_token(admin, 'write', name='Writer'), make_token(admin)
    got = tool(anon, rw, 'charge_row_to_card', row_id=g['id'], card=blue, expected_amount=25000)   # all of it
    item_id = got['id']
    b = tool(anon, ro, 'get_card_bucket', card=blue)['buckets']
    assert [(x['total'], x['by_hand'][0]['id']) for x in b] == [(25000, item_id)]
    assert tool(anon, ro, 'get_card_bucket', card='other')['buckets'] == []
    assert tool(anon, ro, 'get_paydays')['card_buckets'][0]['total'] == 25000
    plan = tool(anon, ro, 'card_transfer_plan', card_id=blue)
    assert plan['bucket']['total'] == 25000
    denied = rpc(anon, ro, 'tools/call', {'name': 'undo_card_charge', 'arguments': {'item_id': item_id}}).json()
    assert 'error' in denied or denied['result']['isError']                     # a read token cannot
    assert 'changed since' in tool(anon, rw, 'charge_row_to_card', row_id=g['id'], card=blue, expected_amount=25000)
    assert tool(anon, rw, 'undo_card_charge', item_id=item_id)['ok'] is True
    assert tool(anon, ro, 'get_card_bucket')['buckets'] == []
    assert tool(anon, rw, 'clear_card_credit', card=blue)['ok'] is True              # nothing to clear: still fine
    assert 'No credit card' in tool(anon, rw, 'clear_card_credit', card='nope')
