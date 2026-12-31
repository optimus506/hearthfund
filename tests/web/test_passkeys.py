"""Passkeys through the pages (D-143): adding, signing in, what is refused, and the ways out for a lost device."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from test_cli import data, run  # noqa: F401 - `data` is a fixture

from hbudget.core import totp
from hbudget.db import connection, passkeys, twofactor, users
from hbudget.web.app import create_app
from passkeydevice import PRESENT, Device
from webhelpers import PASSWORD, Client, add_user, csrf_from, make_settings, own_password, page_csrf, setup_admin

SITE = 'https://testserver'


def visitor(app: Any, base: str = SITE) -> Client:
    return Client(app, base_url=base)


def sign_in(app: Any, username: str = 'admin', password: str = PASSWORD, base: str = SITE) -> Client:
    c = visitor(app, base)
    r = c.post('/login', data={'csrf_token': csrf_from(c.get('/login').text), 'username': username,
                               'password': password}, headers={'Origin': base}, follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == '/', r.text[:300]
    c.csrf = page_csrf(c, '/account')
    return c


def send(c: Client, path: str, body: object, base: str = SITE, method: str = 'POST', **headers: str) -> Any:
    return c.request(method, path, json=body, headers={'X-CSRF-Token': c.csrf, 'Origin': base,
                                                     'Accept': 'application/json', **headers})


def start(c: Client, base: str = SITE, password: str = PASSWORD, **headers: str) -> Any:
    return send(c, '/account/passkeys/start', {'password': password}, base, **headers)


def enrol(c: Client, base: str = SITE, name: str = 'My phone', **headers: str) -> Device:
    r = start(c, base, **headers)
    assert r.status_code == 200, r.text
    d = Device(base)
    r = send(c, '/account/passkeys/finish', {'credential': d.make(r.json()['publicKey']), 'name': name}, base)
    assert r.status_code == 200, r.text
    return d


def question(c: Client, base: str = SITE) -> dict[str, Any]:
    c.csrf = csrf_from(c.get('/login').text)
    r = send(c, '/login/passkey/start', {}, base)
    assert r.status_code == 200, r.text
    options: dict[str, Any] = r.json()['publicKey']
    return options


def answer(c: Client, credential: object, base: str = SITE) -> Any:
    return send(c, '/login/passkey/finish', {'credential': credential}, base)


def with_passkey(app: Any, d: Device, base: str = SITE, **kw: Any) -> tuple[Client, Any]:
    c = visitor(app, base)
    return c, answer(c, d.use(question(c, base), **kw), base)


def db(tmp: Path) -> Any:
    return connection.connect(tmp / 'hbudget.db')


def forget_failures(tmp: Path) -> None:
    conn = db(tmp)
    conn.execute('DELETE FROM login_attempts')
    conn.execute('DELETE FROM login_backoff')
    conn.commit()
    conn.close()


def actions(tmp: Path, like: str) -> list[str]:
    conn = db(tmp)
    got = [r[0] for r in conn.execute('SELECT action FROM audit_log WHERE action LIKE ? ORDER BY id', (like,))]
    conn.close()
    return got


def test_add_one_then_sign_in_with_it(admin: Client, app: Any, tmp_path: Path) -> None:
    assert 'pkSignIn' not in visitor(app).get('/login').text        # nobody has one: no button
    c = sign_in(app)
    assert 'You have no passkeys yet' in c.get('/account/passkeys').text
    options = start(c).json()['publicKey']
    assert options['rp'] == {'id': 'testserver', 'name': 'Hearthfund'} and options['attestation'] == 'none'
    assert options['authenticatorSelection']['residentKey'] == 'required'
    assert options['authenticatorSelection']['userVerification'] == 'required'
    d = enrol(c, name='  My\nphone ')
    page = c.get('/account/passkeys').text
    assert 'My phone' in page and 'not used yet' in page and 'Manage' in c.get('/account').text
    # the next question names those there already, so a device is not added twice
    assert [x['id'] for x in start(c).json()['publicKey']['excludeCredentials']] == [d.make(options)['id']]

    assert 'pkSignIn' in visitor(app).get('/login').text
    c2, r = with_passkey(app, d)
    assert r.status_code == 200 and r.json() == {'to': '/'}
    cookie = r.headers['set-cookie']
    assert 'hb_session' in cookie and 'HttpOnly' in cookie
    assert c2.get('/h/%d/bills' % admin.hid).status_code == 200
    assert 'last used' in c2.get('/account/passkeys').text
    assert actions(tmp_path, '%passkey%') == ['passkey.add'] and len(actions(tmp_path, 'login.ok')) == 2
    sign_in(app)                                                    # the password still works


def test_adding_asks_for_the_password_and_the_code(admin: Client, app: Any, tmp_path: Path) -> None:
    c = sign_in(app)
    r = start(c, password='not the password')
    assert r.status_code == 400 and 'password is not right' in r.json()['message']
    # an answer with no question, and from another session
    assert 'too long' in send(c, '/account/passkeys/finish', {'credential': {}}).json()['message']
    other, d = sign_in(app), Device()
    made = d.make(start(c).json()['publicKey'])
    assert send(other, '/account/passkeys/finish', {'credential': made}).status_code == 400
    assert send(c, '/account/passkeys/finish', {'credential': made}).status_code == 200
    assert send(c, '/account/passkeys/finish', {'credential': made}).status_code == 400       # one answer each

    conn = db(tmp_path)
    uid = users.get_user_by_name(conn, 'admin').id  # type: ignore[union-attr]
    secret = twofactor.begin(conn, uid, session='s')
    assert twofactor.confirm(conn, uid, totp.code_at(secret, time.time() - 30), session='s')
    c, r = with_passkey(app, d)                                     # it is both steps in one: no code
    assert r.status_code == 200
    c.csrf = page_csrf(c, '/account')
    r = start(c)
    assert r.status_code == 403 and r.json()['error'] == 'two_factor'
    assert start(c, **{'X-2FA-Code': '000000'}).status_code == 403
    enrol(c, name='Tablet', **{'X-2FA-Code': totp.code_at(secret, time.time())})
    assert len(passkeys.mine(conn, uid)) == 2
    conn.close()


@pytest.mark.parametrize('change', ['not verified', 'other origin', 'plain http', 'other challenge', 'nonsense'])
def test_a_new_passkey_that_does_not_check_out_is_refused(admin: Client, app: Any, change: str) -> None:
    c = sign_in(app)
    options, d = start(c).json()['publicKey'], Device()
    made: object = {'rawId': 5}
    if change == 'not verified':
        made = d.make(options, flags=PRESENT)
    elif change == 'other challenge':
        made = d.make({**options, 'challenge': 'A' * 43})
    elif change != 'nonsense':
        d.origin = 'https://evil.example' if change == 'other origin' else 'http://testserver'
        made = d.make(options)
    r = send(c, '/account/passkeys/finish', {'credential': made})
    assert r.status_code == 400 and 'could not be checked' in r.json()['message']
    assert 'You have no passkeys yet' in c.get('/account/passkeys').text


def test_a_sign_in_that_does_not_check_out_is_refused(admin: Client, app: Any, tmp_path: Path) -> None:
    d = enrol(sign_in(app))

    def refused(c: Client, r: Any) -> None:
        assert r.status_code == 400 and r.json()['error'] == 'refused', r.text
        assert 'hb_session' not in c.cookies
        forget_failures(tmp_path)       # each is refused for its own reason, not held back by the ones before
    refused(*with_passkey(app, d, flags=PRESENT))                   # nobody checked the person
    refused(*with_passkey(app, d, crossOrigin=True))                # asked from inside another site's page
    d.origin = 'https://evil.example'
    refused(*with_passkey(app, d))
    d.origin = SITE
    refused(*with_passkey(app, Device()))                           # not one we know
    right, d.key = d.key, Device().key
    refused(*with_passkey(app, d))                                  # signed with another key
    d.key = right
    handle, d.handle = d.handle, b'someone else'
    refused(*with_passkey(app, d))
    d.handle = handle
    c = visitor(app)
    question(c)
    refused(c, answer(c, {}))
    assert actions(tmp_path, 'login.passkey.failed') == ['login.passkey.failed'] * 7
    # an answer works once, and only for the browser that asked
    c = visitor(app)
    good = d.use(question(c))
    other = visitor(app)
    question(other)
    refused(other, answer(other, good))
    assert answer(c, good).status_code == 200
    again = visitor(app)
    again.csrf = csrf_from(again.get('/login').text)
    assert answer(again, good).json()['error'] == 'expired'


def test_a_counter_that_goes_back_is_refused(admin: Client, app: Any) -> None:
    d = enrol(sign_in(app))
    d.count = 5
    assert with_passkey(app, d)[1].status_code == 200
    assert with_passkey(app, d)[1].status_code == 400
    d.count = 6
    assert with_passkey(app, d)[1].status_code == 200


def test_failures_hold_passkeys_back_but_not_the_password(admin: Client, app: Any) -> None:
    c = visitor(app)
    held = None
    for _ in range(8):
        c.csrf = csrf_from(c.get('/login').text)
        r = send(c, '/login/passkey/start', {})
        if r.status_code == 429:
            held = r
            break
        r = answer(c, Device().use(r.json()['publicKey']))
        assert r.status_code == 400
    assert held is not None and int(held.headers['Retry-After']) > 0
    sign_in(app)


@pytest.mark.parametrize('base', ['http://testserver', 'https://127.0.0.1'])
def test_not_offered_where_browsers_refuse_them(admin: Client, app: Any, base: str) -> None:
    enrol(sign_in(app))
    assert 'pkSignIn' not in visitor(app, base).get('/login').text
    c = sign_in(app, base=base)
    assert 'cannot be used at this address' in c.get('/account/passkeys').text
    assert start(c, base).json()['error'] == 'passkeys_unavailable'
    c = visitor(app, base)
    c.csrf = csrf_from(c.get('/login').text)
    assert send(c, '/login/passkey/start', {}, base).json()['error'] == 'passkeys_unavailable'


def test_a_passkey_belongs_to_the_name_it_was_made_for(admin: Client, app: Any) -> None:
    here = 'http://localhost'                                       # the one plain-HTTP address browsers allow
    d = enrol(sign_in(app, base=here), here)
    assert with_passkey(app, d, here)[1].status_code == 200
    assert 'pkSignIn' not in visitor(app).get('/login').text
    d.origin = SITE
    assert with_passkey(app, d)[1].status_code == 400
    assert 'only works at localhost' in sign_in(app).get('/account/passkeys').text


def test_a_proxy_that_does_not_say_https(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path, public_url='https://testserver'))
    try:
        with visitor(app, 'http://testserver') as c:
            setup_admin(c, tmp_path)
            c.csrf = page_csrf(c, '/account')
            d = enrol(c)
            c2 = visitor(app, 'http://testserver')
            assert answer(c2, d.use(question(c2))).status_code == 200
    finally:
        app.state.stop.set()


def test_removing_and_disabling(admin: Client, app: Any, tmp_path: Path) -> None:
    add_user(tmp_path, admin.hid, 'sam', 'editor')
    conn = db(tmp_path)
    sam_id = users.get_user_by_name(conn, 'sam').id  # type: ignore[union-attr]
    boss, sam = sign_in(app), sign_in(app, 'sam')

    def works() -> bool:
        return bool(with_passkey(app, d)[1].status_code == 200)
    d = enrol(sam)
    path = '/account/passkeys/%d' % passkeys.mine(conn, sam_id)[0].id
    assert send(boss, path, None, method='DELETE').status_code == 404       # only one's own
    assert works()
    assert send(sam, path, None, method='DELETE').status_code == 200
    assert not works()
    d = enrol(sam)
    own_password(sam, PASSWORD)                                     # one's own new password keeps them
    assert works()
    disabled = '/api/admin/users/%d/disabled' % sam_id
    assert send(boss, disabled, {'disabled': True}).status_code == 200
    assert not works()
    assert send(boss, disabled, {'disabled': False}).status_code == 200
    assert works()
    conn.close()


def test_the_admin_and_the_server_can_remove_them(admin: Client, app: Any, tmp_path: Path, monkeypatch: Any,
                                                  capsys: Any) -> None:
    add_user(tmp_path, admin.hid, 'sam', 'editor')
    conn = db(tmp_path)
    sam_id = users.get_user_by_name(conn, 'sam').id  # type: ignore[union-attr]
    conn.close()
    boss = sign_in(app)
    d = enrol(sign_in(app, 'sam'))
    sam, r = with_passkey(app, d)
    assert r.status_code == 200
    listed = {u['username']: u['passkeys'] for u in boss.get('/api/admin/overview').json()['users']}
    assert listed == {'admin': 0, 'sam': 1}
    reset = '/api/admin/users/%d/passkeys/reset' % sam_id
    assert send(boss, reset, {}).json() == {'ok': True, 'removed': 1}
    assert sam.get('/account', follow_redirects=False).status_code == 303           # signed out
    assert with_passkey(app, d)[1].status_code == 400
    assert send(boss, reset, {}).status_code == 400

    # an admin's password reset closes this way in too; with the temporary password none can be added
    d = enrol(sign_in(app, 'sam'))
    temporary = 'a temporary password'
    assert send(boss, '/api/admin/users/%d/password' % sam_id, {'password': temporary}).status_code == 200
    sam = sign_in(app, 'sam', temporary)
    assert start(sam, password=temporary).json()['error'] == 'password_change'
    page = sam.get('/account/passkeys').text
    assert 'Choose your own password first' in page and 'You have no passkeys yet' in page

    enrol(boss)
    monkeypatch.setenv('HBUDGET_DATA_DIR', str(tmp_path))
    assert run('remove-passkeys', 'admin') == 0 and 'Removed the passkeys of admin (1)' in capsys.readouterr().out
    assert run('remove-passkeys', 'admin') == 0 and 'no passkeys' in capsys.readouterr().out
    with pytest.raises(SystemExit):
        run('remove-passkeys', 'nobody')
