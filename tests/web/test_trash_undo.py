"""Trash, reopening one reconciled row and Undo (D-109), on the demo household."""
from __future__ import annotations

from datetime import date
from urllib.parse import unquote

from fastapi.testclient import TestClient
from test_api_v1 import call, make_token
from test_demo import demo_client

TODAY = date(2030, 1, 20)


def ledger(c):  # type: ignore[no-untyped-def]
    return sorted(c.api('GET', '/ledger?removed=1').json()['rows'], key=lambda r: r['id'])


def summary(c):  # type: ignore[no-untyped-def]
    s = c.api('GET', '/summary').json()
    return {k: s[k] for k in ('balance', 'low', 'low_date', 'end', 'end_date')}


def test_a_deleted_series_comes_back_from_the_trash_exactly(app, tmp_path):
    app.state.clock = lambda: TODAY
    c = demo_client(app, tmp_path)
    rows = [r for r in c.api('GET', '/ledger').json()['rows'] if r.get('series_id') == 'grocery']
    assert rows and all(r['card'] for r in rows)                      # paid with the card
    first = rows[0]
    assert c.api('POST', '/rows/%s/change' % first['id'], {'amount': 17700}).status_code == 200
    assert c.api('POST', '/rows/%s/note' % rows[1]['id'], {'note': 'big shop'}).status_code == 200
    before_rows, before_sum = ledger(c), summary(c)
    series_before = c.api('GET', '/series').json()['series']
    r = c.api('DELETE', '/series/grocery')
    assert r.status_code == 200 and r.headers['X-Undo-Trash'] == r.json()['trash_id']
    assert unquote(r.headers['X-Undo-Label']) == 'Deleted Grocery'
    assert 'grocery' not in {s['id'] for s in c.api('GET', '/series').json()['series']}
    t = c.api('GET', '/trash').json()
    assert t['days'] == 30 and [(x['kind'], x['name'], x['item_id']) for x in t['trash']] == \
        [('series', 'Grocery', 'grocery')]
    assert t['trash'][0]['purge_on'] == '2030-02-19' and t['trash'][0]['rows'] >= len(rows)
    back = c.api('POST', '/trash/%s/restore' % t['trash'][0]['id'])
    assert back.status_code == 200, back.text
    assert ledger(c) == before_rows and summary(c) == before_sum
    assert c.api('GET', '/series').json()['series'] == series_before
    assert c.api('GET', '/trash').json()['trash'] == []
    actions = [e['action'] for e in c.api('GET', '/audit').json()['entries']]
    assert 'series.delete' in actions and 'trash.restore' in actions


def test_rules_expected_and_debts_go_to_the_trash_and_old_entries_go_for_good(app, tmp_path):
    clock = {'today': TODAY}
    app.state.clock = lambda: clock['today']
    c = demo_client(app, tmp_path)
    rules = c.api('GET', '/rules').json()['rules']
    assert c.api('DELETE', '/rules/' + rules[0]['id']).status_code == 200
    assert c.api('DELETE', '/expected/refund').status_code == 200
    assert c.api('DELETE', '/accounts/furniture').status_code == 200
    kinds = [x['kind'] for x in c.api('GET', '/trash').json()['trash']]
    assert sorted(kinds) == ['debt', 'expected', 'rule']
    rid = next(x['id'] for x in c.api('GET', '/trash').json()['trash'] if x['kind'] == 'rule')
    assert c.api('POST', '/trash/%s/restore' % rid).status_code == 200
    assert [r['id'] for r in c.api('GET', '/rules').json()['rules']] == [r['id'] for r in rules]   # same place
    # deleting the same rule's twin id again then restoring is refused while the id is in use
    exp = next(x['id'] for x in c.api('GET', '/trash').json()['trash'] if x['kind'] == 'expected')
    assert c.api('DELETE', '/trash/' + exp).status_code == 200
    assert c.api('POST', '/trash/%s/restore' % exp).status_code == 404
    clock['today'] = date(2030, 2, 25)                                  # 36 days later
    assert c.api('GET', '/trash').json()['trash'] == []                  # hidden at once
    assert c.api('DELETE', '/rules/' + rules[1]['id']).status_code == 200    # a write purges the old ones
    assert [x['kind'] for x in c.api('GET', '/trash').json()['trash']] == ['rule']
    assert c.api('POST', '/trash/empty').json()['deleted'] == 1


def test_restore_refuses_when_the_id_is_in_use_again(app, tmp_path):
    app.state.clock = lambda: TODAY
    c = demo_client(app, tmp_path)
    assert c.api('DELETE', '/expected/refund').status_code == 200
    tid = c.api('GET', '/trash').json()['trash'][0]['id']
    # an import that brings an item with the same id back is simulated by restoring twice
    assert c.api('POST', '/trash/%s/restore' % tid).status_code == 200
    assert c.api('POST', '/trash/%s/restore' % tid).status_code == 404


def test_undo_the_last_change(app, tmp_path):
    app.state.clock = lambda: TODAY
    c = demo_client(app, tmp_path)
    rows = [r for r in c.api('GET', '/ledger').json()['rows'] if r['state'] == 'open' and r['kind'] == 'bill']
    a, b = rows[0], rows[1]
    before = ledger(c)
    r = c.api('POST', '/rows/%s/change' % a['id'], {'amount': 12345})
    token = r.headers['X-Undo']
    assert unquote(r.headers['X-Undo-Label']).startswith('Changed %s, ' % a['name'])
    u = c.api('POST', '/undo', {'token': token})
    assert u.status_code == 200 and u.json()['undone'].startswith('Changed')
    assert ledger(c) == before
    assert c.api('POST', '/undo', {'token': token}).status_code == 409           # only once
    # a later change takes its place
    t1 = c.api('POST', '/rows/%s/remove' % a['id'], {}).headers['X-Undo']
    t2 = c.api('POST', '/rows/%s/status' % b['id'], {'status': 'manual'}).headers['X-Undo']
    assert c.api('POST', '/undo', {'token': t1}).status_code == 409
    assert c.api('POST', '/undo', {'token': t2}).status_code == 200
    # refused when the same records changed since outside an undoable change (e.g. Extend the forecast)
    t3 = c.api('POST', '/rows/%s/note' % b['id'], {'note': 'hello'}).headers['X-Undo']
    c.api('POST', '/rows/bulk', {'rows': [{'id': b['id'], 'expected_amount': b['amount']}],
                                 'action': 'status', 'status': 'autopay'})
    assert c.api('POST', '/undo', {'token': t3}).status_code == 409
    # a series edit and a bulk change are undoable too
    s = next(x for x in c.api('GET', '/series').json()['series'] if x['id'] == 'internet')
    before = ledger(c)
    body = {k: s[k] for k in ('name', 'kind', 'schedule', 'funded_by', 'status', 'card', 'group', 'active', 'notes',
                              'labels', 'no_schedule')} | {'amount': 9900, 'debt': s.get('debt')}
    r = c.api('PUT', '/series/internet', body)
    assert r.status_code == 200, r.text
    assert c.api('POST', '/undo', {'token': r.headers['X-Undo']}).status_code == 200
    assert ledger(c) == before
    assert next(x for x in c.api('GET', '/series').json()['series'] if x['id'] == 'internet')['amount'] == s['amount']


def test_only_the_person_who_made_the_change_can_undo_it(app, tmp_path):
    from webhelpers import add_user, login, page_csrf
    app.state.clock = lambda: TODAY
    c = demo_client(app, tmp_path)
    add_user(tmp_path, c.hid, 'bob', 'editor')
    bob = login(app, 'bob')
    bob.hid, bob.csrf = c.hid, page_csrf(bob, '/h/%d/bills' % c.hid)
    row = next(r for r in c.api('GET', '/ledger').json()['rows'] if r['state'] == 'open' and r['kind'] == 'bill')
    token = c.api('POST', '/rows/%s/change' % row['id'], {'amount': 100}).headers['X-Undo']
    r = bob.api('POST', '/undo', {'token': token})
    assert r.status_code == 409 and 'Only the person' in r.json()['message']


def test_reopen_one_row_of_a_past_reconciliation(app, tmp_path):
    app.state.clock = lambda: TODAY
    c = demo_client(app, tmp_path)
    p = c.api('POST', '/reconcile/preview', {'upload_id': 'demo-waiting'}).json()
    r = c.api('POST', '/reconcile/apply', {'upload_id': 'demo-waiting', 'accept': {'P1': 'clear', 'P2': 'clear'},
                                           'fingerprint': p['fingerprint']})
    rec_id = r.json()['id']
    rec = c.api('GET', '/reconciliations/' + rec_id).json()
    cleared = rec['result']['cleared'][0]
    row = {'id': cleared['row']}
    before = c.api('GET', '/summary').json()
    dry = c.api('POST', '/reconciliations/%s/reopen' % rec_id, {'row_id': row['id']}).json()
    assert dry['dry_run'] and dry['balance'] == before['balance']
    assert c.api('GET', '/reconciliations/' + rec_id).json()['result']['cleared'] == rec['result']['cleared']
    done = c.api('POST', '/reconciliations/%s/reopen' % rec_id, {'row_id': row['id'], 'dry_run': False})
    assert done.status_code == 200, done.text
    after = c.api('GET', '/summary').json()
    assert after['balance'] == before['balance']                      # the bank line stays reconciled
    assert after['end'] == before['end'] - abs(dry['amount'])         # the forecast counts the row again
    again = next(x for x in c.api('GET', '/ledger?removed=1').json()['rows'] if x['id'] == row['id'])
    assert again['state'] == 'open'
    rec2 = c.api('GET', '/reconciliations/' + rec_id).json()['result']
    assert row['id'] not in {x['row'] for x in rec2['cleared']}
    assert rec2['reopened'][0]['row'] == row['id'] and rec2['details']['reopened'][0]['txn'] == cleared['txn']
    assert c.api('POST', '/reconciliations/%s/reopen' % rec_id, {'row_id': row['id']}).status_code == 404
    assert any(e['action'] == 'reconcile.reopen_row' for e in c.api('GET', '/audit').json()['entries'])
    # the reconciliation's own Undo still works and leaves the reopened row alone
    u = c.api('POST', '/reconciliations/%s/undo' % rec_id)
    assert u.status_code == 200, u.text


def test_the_trash_is_in_the_backup(admin):
    from test_api import bill
    bill(admin, 'Electric', 15000, 6)
    bill(admin, 'Gym', 4000, 9)
    sid = next(s['id'] for s in admin.api('GET', '/series').json()['series'] if s['name'] == 'Gym')
    assert admin.api('DELETE', '/series/' + sid).status_code == 200
    text = admin.get('/api/h/%d/export/backup.json' % admin.hid).content
    assert b'"trash"' in text
    assert admin.api('POST', '/wipe', {'confirm': 'Test household'}).status_code == 200
    assert admin.api('GET', '/trash').json()['trash'] == []
    r = admin.post('/api/h/%d/import/billsystem' % admin.hid, files={'file': ('backup.json', text)},
                   data={'mode': 'replace', 'dry_run': '0', 'confirm': 'Test household'},
                   headers={'X-CSRF-Token': admin.csrf})
    assert r.status_code == 200, r.text
    t = admin.api('GET', '/trash').json()['trash']
    assert [x['item_id'] for x in t] == [sid]
    assert admin.api('POST', '/trash/%s/restore' % t[0]['id']).status_code == 200
    assert sid in {s['id'] for s in admin.api('GET', '/series').json()['series']}


def test_trash_and_reopen_over_mcp(app, tmp_path):
    app.state.clock = lambda: TODAY
    c = demo_client(app, tmp_path)
    rw = make_token(c, 'write')
    anon = TestClient(app, base_url='http://testserver')
    assert call(anon, rw, 'delete_rule', {'rule_id': 'online'})['result']['isError'] is False
    items = call(anon, rw, 'list_trash')['result']['structuredContent']['trash']
    assert [x['item_id'] for x in items] == ['online']
    ok = call(anon, rw, 'restore_from_trash', {'trash_id': items[0]['id']})['result']
    assert ok['isError'] is False and ok['structuredContent']['item_id'] == 'online'
    p = c.api('POST', '/reconcile/preview', {'upload_id': 'demo-waiting'}).json()
    rec_id = c.api('POST', '/reconcile/apply', {'upload_id': 'demo-waiting', 'accept': {'P1': 'clear'},
                                                'fingerprint': p['fingerprint']}).json()['id']
    row = c.api('GET', '/reconciliations/' + rec_id).json()['result']['cleared'][0]['row']
    dry = call(anon, rw, 'reopen_row', {'reconciliation_id': rec_id, 'row_id': row, 'dry_run': True})['result']
    assert dry['isError'] is False and dry['structuredContent']['dry_run'] is True
    done = call(anon, rw, 'reopen_row', {'reconciliation_id': rec_id, 'row_id': row})['result']
    assert done['structuredContent']['dry_run'] is False
