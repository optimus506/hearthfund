"""Suggest amounts (D-108) on the demo household: its electric bill has a year of payments, dearer in summer."""
from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from test_api_v1 import call, make_token
from test_demo import demo_client

from hbudget import demo

TODAY = date(2030, 1, 20)


def _up5(vals: list[int]) -> int:
    """The average rounded up to $5."""
    return -(-sum(vals) // (500 * len(vals))) * 500


def test_demo_electric_gets_flat_and_seasonal_suggestions_that_match_a_hand_calculation(app, tmp_path):
    app.state.clock = lambda: TODAY
    c = demo_client(app, tmp_path)
    s = c.api('GET', '/series/electric/suggest').json()['suggest']
    assert s['name'] == 'Electric' and s['amount'] == 15000
    pays = s['payments']
    assert len(pays) >= 11 and all(p['source'] == 'bank' and p['row_id'] is None for p in pays)
    by_month = {}
    for p in pays:
        by_month[p['date'][:7]] = p['amount']
    vals = [by_month[k] for k in sorted(by_month)]
    sug = {x['id']: x for x in s['suggestions']}
    for n in (3, 6):
        assert sug['flat-%d' % n]['amount'] == _up5(vals[-n:])
    summer = [v for k, v in by_month.items() if 6 <= int(k[5:]) <= 9]
    rest = [v for k, v in by_month.items() if not 6 <= int(k[5:]) <= 9]
    sea = dict(sug['seasonal']['months'])
    assert sea == {'6-9': _up5(summer), '10-5': _up5(rest)}
    for x in s['suggestions']:
        assert x['effect']['changes'] > 0 and isinstance(x['effect']['low'], int)
    # applying seasonal gives the same rows as Seasonal amounts on the page (set_series_seasonal)
    dry = c.api('POST', '/series/electric/suggest', {'choice': 'seasonal'}).json()
    rules = [{'months': k, 'amount': v} for k, v in sea.items()]
    same = c.api('POST', '/series/electric/seasonal', {'rules': rules, 'dry_run': True}).json()
    assert dry['dry_run'] and [(x['row_id'], x['now']) for x in dry['changes']] == \
        [(x['row_id'], abs(x['now'])) for x in same['changes']]
    assert dry['low'] == same['low']
    done = c.api('POST', '/series/electric/suggest', {'choice': 'seasonal', 'dry_run': False}).json()
    assert done['dry_run'] is False
    series = {x['id']: x for x in c.api('GET', '/series').json()['series']}
    assert series['electric']['month_amounts']
    entries = c.api('GET', '/audit').json()['entries']
    assert any(e['action'] == 'series.suggest' for e in entries)


def test_hand_changed_rows_stay_unless_ticked(app, tmp_path):
    app.state.clock = lambda: TODAY
    c = demo_client(app, tmp_path)
    rows = [r for r in c.api('GET', '/ledger').json()['rows'] if r.get('series_id') == 'electric'
            and r['state'] == 'open']
    first = rows[0]
    r = c.api('POST', '/rows/%s/change' % first['id'], {'amount': 9900, 'expected_amount': first['amount']})
    assert r.status_code == 200, r.text
    s = c.api('GET', '/series/electric/suggest').json()['suggest']
    assert [h['row_id'] for h in s['hand_changed']] == [first['id']]
    kept = c.api('POST', '/series/electric/suggest', {'choice': 'flat-3'}).json()
    assert first['id'] not in {x['row_id'] for x in kept['changes']}
    ticked = c.api('POST', '/series/electric/suggest', {'choice': 'flat-3', 'include': [first['id']]}).json()
    assert first['id'] in {x['row_id'] for x in ticked['changes']}


def test_bad_choices_and_viewers(app, tmp_path):
    app.state.clock = lambda: TODAY
    c = demo_client(app, tmp_path)
    r = c.api('POST', '/series/electric/suggest', {'choice': 'lowest-3'})       # pay only
    assert r.status_code == 400 and 'not offered' in r.json()['message']
    assert c.api('GET', '/series/nope/suggest').status_code == 404
    assert c.api('GET', '/series/electric/suggest?months=0').status_code == 400       # validation errors are 400 here
    pay = c.api('GET', '/series/pay-a/suggest').json()['suggest']
    assert {x['kind'] for x in pay['suggestions']} <= {'flat', 'lowest'} and 'not pay' in pay['why_not_seasonal']


def test_checkup_notes_a_bill_that_drifted(app, tmp_path):
    # January: the last three electric bills (Oct-Dec) are about $130, so no note; in September they are about $210
    app.state.clock = lambda: date(2030, 9, 25)
    c = demo_client(app, tmp_path)
    drift = c.api('GET', '/checkup').json()['checkup']['drift']
    assert [d['series_id'] for d in drift] == ['electric']
    assert drift[0]['row_amount'] == 15000 and drift[0]['typical'] > 18000


def test_suggest_over_mcp_and_rest(app, tmp_path):
    app.state.clock = lambda: TODAY
    c = demo_client(app, tmp_path)
    ro = make_token(c, 'read')
    anon = TestClient(app, base_url='http://testserver')
    out = call(anon, ro, 'suggest_series_amounts', {'series_id': 'electric', 'months_back': 6})['result']
    assert out['isError'] is False
    data = out['structuredContent']
    assert data['series_id'] == 'electric' and data['suggestions']
    rest = anon.get('/api/v1/series/electric/suggest?months_back=6', headers={'Authorization': 'Bearer ' + ro})
    assert rest.status_code == 200 and rest.json()['suggestions'] == data['suggestions']
    bad = call(anon, ro, 'suggest_series_amounts', {'series_id': 'electric', 'months_back': 99})['result']
    assert bad['isError'] is True
    assert demo.ELECTRIC_DAYS >= 365
