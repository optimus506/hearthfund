"""D-118: a line's breakdown through the page API, Bills rows, the agent API and MCP."""
from __future__ import annotations

import json

from test_api_v1 import anon, make_token, rpc  # noqa: F401 - anon is a fixture

from webhelpers import Client

SCHED = {'cadence': 'monthly', 'start': '2029-03-01', 'day': 6}
FAMILY = [{'name': 'Dad', 'amount': 10000}, {'name': ' Mom ', 'amount': 10000}, {'name': 'Wife', 'amount': 20000},
          {'name': '', 'amount': 0}]


def gifts(c: Client) -> dict:  # type: ignore[type-arg]
    return next(x for x in c.api('GET', '/series').json()['series'] if x['name'] == 'Holiday gifts')


def test_a_breakdown_is_saved_kept_and_shown(admin: Client) -> None:
    body = {'name': 'Holiday gifts', 'kind': 'spending', 'amount': 50000, 'schedule': SCHED, 'parts': FAMILY}
    sid = admin.api('POST', '/series', body).json()['id']
    s = gifts(admin)
    assert s['parts'] == [{'name': 'Dad', 'amount': 10000}, {'name': 'Mom', 'amount': 10000},
                          {'name': 'Wife', 'amount': 20000}] and s['parts_left'] == 10000
    # saving the item back as read (parts_left included) keeps the parts; leaving parts out keeps them too
    assert admin.api('PUT', '/series/' + sid, {k: v for k, v in s.items() if k not in (
        'id', 'month_amounts', 'cycle_amounts', 'generated_through')}).status_code == 200
    assert admin.api('PUT', '/series/' + sid, {**body, 'parts': None, 'amount': 60000}).status_code == 200
    assert gifts(admin)['parts_left'] == 20000                              # the amount is the budget
    row = next(r for r in admin.api('GET', '/ledger').json()['rows'] if r['series_id'] == sid)
    assert (row['parts_of'], row['parts_assigned'], row['parts_left']) == (60000, 40000, 20000)
    # wrong input says what is wrong; [] clears the breakdown
    bad = admin.api('PUT', '/series/' + sid, {**body, 'parts': [{'name': '', 'amount': 500}]})
    assert bad.status_code == 400 and 'give it a name' in bad.json()['message']
    assert admin.api('PUT', '/series/' + sid, {**body, 'parts': []}).status_code == 200
    assert gifts(admin)['parts'] == [] and 'parts' not in next(
        r for r in admin.api('GET', '/ledger').json()['rows'] if r['series_id'] == sid)


def test_agents_set_a_breakdown(admin: Client, anon) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    rw = make_token(admin, 'write', name='Writer')
    r = rpc(anon, rw, 'tools/call', {'name': 'add_series', 'arguments': {
        'name': 'Holiday gifts', 'kind': 'spending', 'amount': 50000, 'cadence': 'monthly', 'start': '2029-03-01',
        'parts': [{'name': 'Dad', 'amount': 10000}]}})
    assert not r.json()['result'].get('isError'), r.text
    sid = gifts(admin)['id']
    r = rpc(anon, rw, 'tools/call', {'name': 'set_series_details', 'arguments': {
        'series_id': sid, 'parts': [{'name': 'Mom', 'amount': 30000}]}})
    assert not r.json()['result'].get('isError'), r.text
    assert gifts(admin)['parts'] == [{'name': 'Mom', 'amount': 30000}] and gifts(admin)['parts_left'] == 20000
    r = rpc(anon, rw, 'tools/call', {'name': 'list_series', 'arguments': {}})
    listed = json.loads(r.json()['result']['content'][0]['text'])
    assert next(x for x in listed['series'] if x['id'] == sid)['parts_left'] == 20000
    r = rpc(anon, rw, 'tools/call', {'name': 'set_series_details', 'arguments': {
        'series_id': sid, 'parts': [{'name': '', 'amount': 5}]}})
    assert r.json()['result'].get('isError')
