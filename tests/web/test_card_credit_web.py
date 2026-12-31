"""D-120: a card payment with nothing on the card becomes credit; charges use it; undoing the reconciliation
takes the credit back, unless a charge has used it since."""
from __future__ import annotations

from typing import Any

from test_reconcile_flow import FIX, import_synthetic, upload

from webhelpers import Client


def credit(c: Client) -> int:
    return sum(b['credit'] for b in c.api('GET', '/card-buckets').json()['buckets'])


def moved_first(admin: Client, app: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """The synthetic household with its card rows skipped: the card payment in the export pays nothing."""
    import_synthetic(admin)
    app.state.clock = lambda: __import__('datetime').date(2029, 3, 12)
    rows = admin.api('GET', '/ledger').json()['rows']
    skip = [{'id': r['id'], 'expected_amount': r['amount']} for r in rows
            if r['card'] == 'rewards' and r['state'] == 'open' and r['due'] <= '2029-03-31']
    assert admin.api('POST', '/rows/bulk', {'rows': skip, 'action': 'remove'}).status_code == 200
    up = upload(admin, 'export.csv', (FIX / 'synthetic' / 'bank.csv').read_bytes()).json()
    return up, admin.api('POST', '/reconcile/preview', {'upload_id': up['id']}).json()


def test_credit_from_a_payment_is_used_and_undone(admin: Client, app: Any) -> None:
    up, p = moved_first(admin, app)
    card = next(x for x in p['proposals'] if x['kind'] == 'card_bundle')
    assert card['rows'] == [] and 'becomes credit on the card' in card['note']
    body = {'upload_id': up['id'], 'fingerprint': p['fingerprint']}
    assert admin.api('POST', '/reconcile/apply', {**body, 'accept': {card['id']: 'clear'}}).status_code == 200
    got = credit(admin)
    assert got == -card['txn']['amount'] > 0
    assert admin.api('GET', '/home').json()['buckets'][0]['credit'] == got
    rec = admin.api('GET', '/reconciliations').json()['reconciliations'][0]
    # a charge uses the credit: the reconciliation can no longer be undone without undoing the charge first
    g = next(r for r in admin.api('GET', '/ledger').json()['rows'] if r['state'] == 'open' and r['amount'] > 0
             and r['kind'] != 'income' and not r['card'])
    r = admin.api('POST', '/rows/%s/charge' % g['id'], {'card': 'rewards', 'amount': 1000,
                                                       'expected_amount': g['amount']})
    assert r.status_code == 200 and credit(admin) == got - 1000
    item = r.json()['id']
    assert not any(x['id'] == item for x in admin.api('GET', '/ledger').json()['rows']
                   if x['state'] == 'open')                                   # paid by the credit at once
    u = admin.api('POST', '/reconciliations/%s/undo' % rec['id'], {})
    assert u.status_code == 409 and 'credit on Rewards card' in u.json()['message']
    assert admin.api('POST', '/rows/%s/uncharge' % item, {}).status_code == 200 and credit(admin) == got
    assert admin.api('POST', '/reconciliations/%s/undo' % rec['id'], {}).status_code == 200
    assert credit(admin) == 0


def test_count_the_credit_as_a_debt_payment(admin: Client, app: Any) -> None:
    up, p = moved_first(admin, app)
    card = next(x for x in p['proposals'] if x['kind'] == 'card_bundle')
    admin.api('POST', '/reconcile/apply', {'upload_id': up['id'], 'fingerprint': p['fingerprint'],
                                           'accept': {card['id']: 'clear'}})
    assert credit(admin) > 0
    assert admin.api('POST', '/card-credit/nope/clear', {}).status_code == 404
    assert admin.api('POST', '/card-credit/rewards/clear', {}).status_code == 200
    assert credit(admin) == 0 and admin.api('GET', '/card-buckets').json()['buckets'] == []


def test_editing_the_card_keeps_its_credit(admin: Client, app: Any) -> None:
    up, p = moved_first(admin, app)
    card = next(x for x in p['proposals'] if x['kind'] == 'card_bundle')
    admin.api('POST', '/reconcile/apply', {'upload_id': up['id'], 'fingerprint': p['fingerprint'],
                                           'accept': {card['id']: 'clear'}})
    got = credit(admin)
    body = {'name': 'Rewards card', 'kind': 'credit_card', 'balance': 12300, 'apr_bp': 1999}
    assert admin.api('PUT', '/accounts/rewards', body).status_code == 200
    assert credit(admin) == got > 0


def test_a_reconciliation_ends_a_sent_transfer_and_undo_brings_it_back(admin: Client, app: Any) -> None:
    import_synthetic(admin)
    app.state.clock = lambda: __import__('datetime').date(2029, 3, 5)
    row = next(r for r in admin.api('GET', '/ledger').json()['rows'] if r['state'] == 'open' and r['amount'] > 0
               and r['kind'] != 'income' and not r['card'])
    assert admin.api('POST', '/rows/%s/charge' % row['id'], {'card': 'rewards', 'amount': 500}).status_code == 200
    assert admin.api('POST', '/card-transfer/rewards/sent', {'amount': 500}).status_code == 200

    def sent() -> list[Any]:
        return [(b['sent'], b['sent_on']) for b in admin.api('GET', '/card-buckets').json()['buckets'] if b['sent']]
    assert sent() == [(500, '2029-03-05')]
    app.state.clock = lambda: __import__('datetime').date(2029, 3, 12)
    up = upload(admin, 'export.csv', (FIX / 'synthetic' / 'bank.csv').read_bytes()).json()
    p = admin.api('POST', '/reconcile/preview', {'upload_id': up['id']}).json()
    card = next(x for x in p['proposals'] if x['kind'] == 'card_bundle')
    assert admin.api('POST', '/reconcile/apply', {'upload_id': up['id'], 'fingerprint': p['fingerprint'],
                                                  'accept': {card['id']: 'clear'}}).status_code == 200
    assert sent() == []
    rec = admin.api('GET', '/reconciliations').json()['reconciliations'][0]
    assert admin.api('POST', '/reconciliations/%s/undo' % rec['id'], {}).status_code == 200
    assert sent() == [(500, '2029-03-05')]


def test_a_reconciliation_from_before_a_new_column_can_still_be_undone(admin: Client, app: Any, tmp_path: Any) -> None:
    """The rows it kept lack `charges_at_change_json` (migration 0036): that is no change to them (D-142)."""
    import json

    from hbudget.db import connection
    import_synthetic(admin)
    app.state.clock = lambda: __import__('datetime').date(2029, 3, 12)
    up = upload(admin, 'export.csv', (FIX / 'synthetic' / 'bank.csv').read_bytes()).json()
    p = admin.api('POST', '/reconcile/preview', {'upload_id': up['id']}).json()
    assert admin.api('POST', '/reconcile/apply', {'upload_id': up['id'], 'fingerprint': p['fingerprint'],
                                                  'accept': {}}).status_code == 200
    rec = admin.api('GET', '/reconciliations').json()['reconciliations'][0]
    conn = connection.connect(tmp_path / 'hbudget.db')
    row = conn.execute('SELECT result_json FROM reconciliations WHERE id = ?', (rec['id'],)).fetchone()
    result = json.loads(row[0])
    kept = [r for k in ('rows_before', 'rows_after', 'rows_added') for r in result['undo'][k]]
    assert result['undo']['rows_after']
    for r in kept:
        del r['charges_at_change_json']
    conn.execute('UPDATE reconciliations SET result_json = ? WHERE id = ?', (json.dumps(result), rec['id']))
    conn.commit()
    conn.close()
    u = admin.api('POST', '/reconciliations/%s/undo' % rec['id'], {})
    assert u.status_code == 200, u.text
