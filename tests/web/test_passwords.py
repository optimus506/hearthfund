"""D-117: generated one-time passwords, the must-change gate and the common-password check, end to end."""
from __future__ import annotations

from typing import Any

from webhelpers import PASSWORD, Client, add_user, csrf_from, login, own_password

HEAD = {'Origin': 'http://testserver'}


def admin_api(c: Client, method: str, path: str, body: object = None) -> Any:
    return c.request(method, '/api/admin' + path, json=body, headers={**HEAD, 'X-CSRF-Token': c.csrf})


def overview(c: Client) -> dict[str, Any]:
    return {u['username']: u for u in admin_api(c, 'GET', '/overview').json()['users']}


def test_a_generated_password_works_once_then_the_user_chooses_their_own(admin, app) -> None:  # type: ignore[no-untyped-def]
    r = admin_api(admin, 'POST', '/users', {'username': 'sam', 'generate': True})
    assert r.status_code == 200, r.text
    made = r.json()['password']
    assert len(made) == 23 and overview(admin)['sam']['must_change'] is True
    assert admin_api(admin, 'POST', '/users', {'username': 'kim'}).status_code == 400    # neither typed nor generated
    sam = login(app, 'sam', made)
    # every page sends them to Account; the session API says why; Account and signing out stay open
    r = sam.get('/h/%d/bills' % admin.hid, follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == '/account'
    r = sam.get('/api/h/%d/summary' % admin.hid, headers=HEAD)
    assert r.status_code == 403 and r.json()['error'] == 'password_change_required'
    page = sam.get('/account')
    assert page.status_code == 200 and 'Choose your own password to go on' in page.text
    r = sam.post('/account/password', data={'csrf_token': csrf_from(page.text), 'current': made, 'new': made})
    assert r.status_code == 400 and 'not the one you were given' in r.text
    r = sam.post('/account/password', data={'csrf_token': csrf_from(page.text), 'current': made,
                                            'new': 'qwertyuiop'})
    assert r.status_code == 400 and 'common passwords' in r.text
    own_password(sam, made)
    assert 'Choose your own password' not in sam.get('/account').text
    assert sam.get('/account/2fa').status_code == 200 and overview(admin)['sam']['must_change'] is False


def test_an_admin_reset_is_temporary_except_for_the_admin_themselves(admin, app, tmp_path) -> None:  # type: ignore[no-untyped-def]
    add_user(tmp_path, admin.hid, 'partner', 'owner')
    partner = login(app, 'partner')
    partner.hid = admin.hid
    partner.csrf = csrf_from(partner.get('/account').text)
    tok = partner.request('POST', '/api/h/%d/tokens' % admin.hid, json={'name': 'Agent', 'scope': 'read'},
                          headers={**HEAD, 'X-CSRF-Token': partner.csrf}).json()['secret']
    ids = {u['username']: u['id'] for u in overview(admin).values()}
    r = admin_api(admin, 'POST', '/users/%d/password' % ids['partner'], {'password': 'a reset password here'})
    assert r.status_code == 200 and r.json()['password'] is None
    assert overview(admin)['partner']['must_change'] is True
    assert partner.get('/account', follow_redirects=False).status_code == 303        # signed out by the reset
    # an access token made before is not a session: it keeps working (revoking it is the household's call)
    assert admin.get('/api/v1/summary', headers={'Authorization': 'Bearer ' + tok}).status_code == 200
    r = admin_api(admin, 'POST', '/users/%d/password' % ids['partner'], {'generate': True})
    made = r.json()['password']
    p2 = login(app, 'partner', made)
    assert p2.get('/h/%d/bills' % admin.hid, follow_redirects=False).headers['location'] == '/account'
    assert admin_api(admin, 'POST', '/users/%d/password' % ids['admin'], {'password': 'the admins new one'}
                     ).status_code == 200
    assert overview(admin)['admin']['must_change'] is False
    assert admin_api(admin, 'POST', '/users/%d/password' % ids['admin'], {'password': 'basketball'}
                     ).status_code == 400


def test_an_owner_adding_a_new_member_hands_over_a_temporary_password(admin, app) -> None:  # type: ignore[no-untyped-def]
    r = admin.api('POST', '/members', {'username': 'teen', 'role': 'viewer', 'generate': True})
    assert r.status_code == 200 and len(r.json()['password']) == 23
    r = admin.api('POST', '/members', {'username': 'gran', 'role': 'viewer', 'password': PASSWORD})
    assert r.status_code == 200 and r.json()['password'] is None
    assert overview(admin)['teen']['must_change'] and overview(admin)['gran']['must_change']
    gran = login(app, 'gran')
    own_password(gran, PASSWORD)
    assert gran.get('/h/%d/bills' % admin.hid).status_code == 200
    r = admin.api('POST', '/members', {'username': 'pal', 'role': 'viewer', 'password': 'pal'})
    assert r.status_code == 400
