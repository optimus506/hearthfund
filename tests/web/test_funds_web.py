"""D-125: sinking funds through the page API, the summary, Goals, the agent API and MCP."""
from __future__ import annotations

from test_api_v1 import anon, get, make_token, rpc  # noqa: F401 - anon is a fixture

from webhelpers import Client

YEARLY = {'cadence': 'yearly', 'start': '2029-01-01', 'month': 12, 'day': 1}


def christmas(c: Client) -> str:
    body = {'name': 'Christmas', 'kind': 'spending', 'amount': 60000, 'schedule': YEARLY}
    return str(c.api('POST', '/series', body).json()['id'])


def test_a_fund_saves_monthly_and_holds_back_what_it_saved(admin: Client) -> None:
    sid = christmas(admin)
    plain = admin.api('GET', '/summary').json()
    assert plain['set_aside'] == 0
    s = next(x for x in admin.api('GET', '/series').json()['series'] if x['id'] == sid)
    assert s['fund_ok'] and s['fund'] is None
    assert admin.api('PUT', '/series/%s/fund' % sid, {'opening': 5000}).status_code == 200
    f = admin.api('GET', '/funds').json()
    assert f['set_aside'] == 5000
    x = f['funds'][0]                                    # today is 2029-03-01: Apr..Nov share the other 55000
    assert (x['saved'], x['target'], x['due'], x['left'], x['monthly'], x['account']) == (
        5000, 60000, '2029-12-01', 8, 6875, None)
    summary = admin.api('GET', '/summary').json()
    assert summary['set_aside'] == 5000                                        # held back, not to be spent
    assert admin.api('GET', '/goals').json()['funds'][0]['series_id'] == sid
    # saving the item as read keeps the fund
    s = next(x for x in admin.api('GET', '/series').json()['series'] if x['id'] == sid)
    assert admin.api('PUT', '/series/' + sid, {k: v for k, v in s.items() if k not in (
        'id', 'month_amounts', 'cycle_amounts', 'generated_through')}).status_code == 200
    assert admin.api('GET', '/funds').json()['funds'][0]['saved'] == 5000
    # give back part of it; not more than it holds
    assert admin.api('POST', '/series/%s/fund/release' % sid, {'amount': 2000}).status_code == 200
    assert admin.api('GET', '/funds').json()['set_aside'] == 3000
    bad = admin.api('POST', '/series/%s/fund/release' % sid, {'amount': 9000})
    assert bad.status_code == 400 and '$30.00' in bad.json()['message']
    assert admin.api('DELETE', '/series/%s/fund' % sid).status_code == 200
    assert admin.api('GET', '/funds').json() == {'funds': [], 'set_aside': 0}


def test_a_fund_can_wait_in_savings_but_not_on_a_card(admin: Client) -> None:
    sid = christmas(admin)
    sav = admin.api('POST', '/accounts', {'name': 'Savings', 'kind': 'savings'}).json()['id']
    card = admin.api('POST', '/accounts', {'name': 'Card', 'kind': 'credit_card'}).json()['id']
    assert admin.api('PUT', '/series/%s/fund' % sid, {'account': card}).status_code == 400
    assert admin.api('PUT', '/series/%s/fund' % sid, {'account': sav}).status_code == 200
    x = admin.api('GET', '/funds').json()
    assert x['set_aside'] == 0 and x['funds'][0]['account_name'] == 'Savings'
    assert admin.api('GET', '/summary').json()['set_aside'] == 0           # already out of checking


def test_only_yearly_or_every_few_months(admin: Client) -> None:
    sched = {'cadence': 'monthly', 'start': '2029-03-01', 'day': 6}
    body = {'name': 'Phone', 'kind': 'bill', 'amount': 5000, 'schedule': sched}
    sid = admin.api('POST', '/series', body).json()['id']
    r = admin.api('PUT', '/series/%s/fund' % sid, {})
    assert r.status_code == 400 and 'yearly' in r.json()['message']


def test_agents_start_read_and_release_a_fund(admin: Client, anon) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    sid = christmas(admin)
    rw = make_token(admin, 'write', name='Writer')
    r = rpc(anon, rw, 'tools/call', {'name': 'set_sinking_fund', 'arguments': {'series_id': sid, 'opening': 4000}})
    assert not r.json()['result'].get('isError'), r.text
    got = rpc(anon, rw, 'tools/call', {'name': 'get_funds', 'arguments': {}}).json()['result']['structuredContent']
    assert got['funds'][0]['saved'] == 4000
    r = rpc(anon, rw, 'tools/call', {'name': 'release_fund', 'arguments': {'series_id': sid, 'amount': 1000}})
    assert not r.json()['result'].get('isError'), r.text
    assert get(anon, '/funds', rw).json()['set_aside'] == 3000
    r = rpc(anon, rw, 'tools/call', {'name': 'set_sinking_fund', 'arguments': {'series_id': sid, 'stop': True}})
    assert not r.json()['result'].get('isError') and get(anon, '/funds', rw).json()['funds'] == []


def test_the_form_previews_the_fund_before_saving(admin: Client) -> None:
    body = {'name': 'Christmas', 'kind': 'spending', 'amount': 60000, 'schedule': YEARLY}
    p = admin.api('POST', '/funds/preview', body).json()                 # today is 2029-03-01
    assert (p['ok'], p['due'], p['target'], p['count'], p['first_on'], p['last_on'], p['monthly']) == (
        True, '2029-12-01', 60000, 8, '2029-04-01', '2029-11-01', 7500)
    soon = {**body, 'schedule': {'cadence': 'yearly', 'start': '2029-04-01', 'month': 4, 'day': 1}}
    p = admin.api('POST', '/funds/preview', soon).json()                  # no 1st left before it: paid in full
    assert p['due'] == '2029-04-01' and p['count'] == 0
    monthly = {**body, 'schedule': {'cadence': 'monthly', 'start': '2029-04-01', 'day': 1}}
    assert admin.api('POST', '/funds/preview', monthly).json() == {'ok': False}
    assert admin.api('GET', '/series').json()['series'] == []                # nothing was saved
    sid = christmas(admin)
    p = admin.api('POST', '/funds/preview', {**body, 'series_id': sid, 'amount': 90000}).json()
    assert p['target'] == 90000 and p['count'] == 8


def test_bills_lists_the_set_asides_and_the_fund_on_its_row(admin: Client) -> None:
    sid = christmas(admin)
    admin.api('PUT', '/series/%s/fund' % sid, {'opening': 5000})
    d = admin.api('GET', '/ledger').json()
    moves = d['fund_moves']
    assert [m['date'] for m in moves][:2] == ['2029-04-01', '2029-05-01'] and moves[0]['amount'] == 6875
    assert moves[0]['name'] == 'Christmas' and moves[0]['account'] is None
    row = next(r for r in d['rows'] if r['series_id'] == sid)
    assert row['fund'] == {'pays': 60000, 'saved': 5000, 'target': 60000, 'account': None, 'account_name': None}
