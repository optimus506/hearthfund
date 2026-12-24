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


def test_a_charge_is_not_a_bill_to_schedule(admin: Client, anon) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    blue, _ = setup(admin)
    for name, card in (('Phone', None), ('Water', None), ('Lawn', blue)):
        admin.api('POST', '/series', {'name': name, 'kind': 'bill', 'amount': 6000, 'schedule': SCHED, 'card': card})
    phone = next(r for r in admin.api('GET', '/ledger').json()['rows'] if r['name'] == 'Phone')
    charged = admin.api('POST', '/rows/%s/charge' % phone['id'],
                        {'card': blue, 'amount': 6000, 'expected_amount': 6000}).json()['id']
    # neither the charge nor a bill paid with a card is something to schedule
    assert [r['name'] for r in admin.api('GET', '/checkin').json()['due']] == ['Water']
    assert admin.api('GET', '/summary').json()['unscheduled']['count'] == 1
    bills = tool(anon, make_token(admin), 'list_upcoming_bills', days=10)['bills']
    assert {b['name']: b['needs_scheduling'] for b in bills} == {
        'Phone': False, 'Water': True, 'Lawn': False, 'Grocery': False}
    marks = {b['id']: b['card_charge'] for b in bills if b['card_charge']}
    assert marks == {charged: {'charged_on': '2029-03-01', 'bill_due': '2029-03-05', 'from': phone['id']}}
    item = admin.api('GET', '/card-buckets').json()['buckets'][0]['by_hand'][0]
    assert (item['on'], item['bill_due']) == ('2029-03-01', '2029-03-05')


def test_transfer_sent_on_the_page_api(admin: Client, app: Any, tmp_path: Any) -> None:
    blue, g = setup(admin)
    admin.api('POST', '/rows/%s/charge' % g['id'], {'card': blue, 'amount': 8740, 'expected_amount': 25000})
    chart = admin.api('GET', '/ledger').json()['chart']
    wife, viewer = (as_role(admin, app, tmp_path, r) for r in ('contributor', 'viewer'))
    path = '/card-transfer/%s/' % blue
    assert viewer.api('POST', path + 'sent', {'amount': 8000, 'expected_sent': 0}).status_code == 403
    assert wife.api('POST', path + 'sent', {'amount': 8000, 'expected_sent': 0}).status_code == 200
    # the other person's page still says nothing was sent
    assert admin.api('POST', path + 'sent', {'amount': 8000, 'expected_sent': 0}).status_code == 409
    assert admin.api('POST', path + 'sent', {'amount': 0}).status_code == 400
    assert admin.api('POST', '/card-transfer/nope/sent', {'amount': 5}).status_code == 400
    assert admin.api('POST', '/card-transfer/nope/unsent', {}).status_code == 404
    b = admin.api('GET', '/home').json()['buckets'][0]
    assert (b['total'], b['sent'], b['sent_on'], b['to_move']) == (8740, 8000, '2029-03-01', 740)
    assert admin.api('GET', '/ledger').json()['chart'] == chart                    # still counted
    # a backup carries it, and editing the card on Debts keeps it
    doc = admin.get('/api/h/%d/export/backup.json' % admin.hid).json()
    assert '80' in str(doc) and 'transfer_sent_on' in str(doc)
    edited = {'name': 'Blue', 'kind': 'credit_card', 'balance': 100}
    assert admin.api('PUT', '/accounts/' + blue, edited).status_code == 200
    assert admin.api('GET', '/card-buckets').json()['buckets'][0]['sent'] == 8000
    # a card in the Trash comes back with it
    gone = admin.api('DELETE', '/accounts/' + blue).json()['trash_id']
    assert admin.api('POST', '/trash/%s/restore' % gone, {}).status_code == 200
    assert admin.api('GET', '/card-buckets').json()['buckets'][0]['sent'] == 8000
    r = wife.api('POST', path + 'unsent', {})
    assert r.status_code == 200 and r.headers.get('X-Undo')
    assert admin.api('GET', '/card-buckets').json()['buckets'][0]['to_move'] == 8740
    assert wife.api('POST', '/undo', {'token': r.headers['X-Undo']}).status_code == 200
    assert admin.api('GET', '/card-buckets').json()['buckets'][0]['sent'] == 8000


def test_agents_mark_a_transfer(admin: Client, anon) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    blue, g = setup(admin)
    rw = make_token(admin, 'write', name='Writer')
    assert 'Nothing is left to send' in tool(anon, rw, 'mark_transfer_sent', card=blue)
    tool(anon, rw, 'charge_row_to_card', row_id=g['id'], card=blue, expected_amount=25000, amount=5000)
    assert tool(anon, rw, 'mark_transfer_sent', card=blue)['ok'] is True           # all of it
    b = tool(anon, rw, 'get_card_bucket', card=blue)['buckets'][0]
    assert (b['total'], b['sent'], b['to_move']) == (5000, 5000, 0)
    assert 'Nothing is left to send' in tool(anon, rw, 'mark_transfer_sent', card=blue)
    assert tool(anon, rw, 'undo_transfer_sent', card=blue)['ok'] is True
    assert tool(anon, rw, 'get_card_bucket', card=blue)['buckets'][0]['sent'] == 0
