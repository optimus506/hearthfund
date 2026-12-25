"""Account, Themes and Admin lead back to the budget (D-137)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hbudget.db import connection, repo, users
from webhelpers import PASSWORD, Client, add_user, csrf_from

PAGES = ('/account', '/account/themes', '/account/2fa', '/admin')


def home(c: TestClient, path: str) -> str | None:
    m = re.search(r'<a href="([^"]+)" id="homeLink">', c.get(path).text)
    return m.group(1) if m else None


def second_household(tmp_path: Path, name: str) -> int:
    conn = connection.connect(tmp_path / 'hbudget.db')
    try:
        user = users.get_user_by_name(conn, 'admin')
        assert user
        hid = repo.create_household(conn, name)
        repo.add_member(conn, hid, user.id, 'owner')
        return hid
    finally:
        conn.close()


@pytest.mark.parametrize('path', PAGES)
def test_one_household(admin: Client, path: str) -> None:
    admin.cookies.delete('hb_last')
    html, here = admin.get(path).text, '/h/%d' % admin.hid
    assert home(admin, path) == here and '<a href="%s">Home</a>' % here in html
    nav = html[html.index('<nav class="sections"'):html.index('</nav>')]
    assert nav.count('<a ') == 5 and 'href="%s/bills"' % here in nav and 'aria-current' not in nav
    assert 'class="tabrow"' not in html and 'search.js' not in html
    assert home(admin, here + '/bills') == here


def test_several_households_go_to_the_last_one(admin: Client, tmp_path: Path) -> None:
    other = second_household(tmp_path, 'Cabin')
    admin.cookies.delete('hb_last')
    assert home(admin, '/account/themes') == '/account'                  # none opened here yet: the list
    assert '<nav class="sections"' not in admin.get('/account').text
    for hid in (other, admin.hid):
        admin.get('/h/%d/bills' % hid)
        assert home(admin, '/account/themes') == '/h/%d' % hid
        assert admin.get('/', follow_redirects=False).headers['location'] == '/h/%d' % hid
    admin.cookies.set('hb_last', '999')                                  # not a member of it, or made up
    assert home(admin, '/account') in ('/account', '/h/%d' % admin.hid)


def test_no_household_and_a_temporary_password_get_no_dead_links(app, admin: Client, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    add_user(tmp_path, admin.hid, 'sam', None)
    conn = connection.connect(tmp_path / 'hbudget.db')
    uid = users.create_user(conn, 'kim', PASSWORD, must_change=True)
    repo.add_member(conn, admin.hid, uid, 'viewer')
    conn.close()
    for name in ('sam', 'kim'):
        with TestClient(app, base_url='http://testserver') as c:
            c.post('/login', data={'csrf_token': csrf_from(c.get('/login').text), 'username': name,
                                   'password': PASSWORD})
            html = c.get('/account').text
            assert 'Change password' in html
            assert home(c, '/account') is None and '<nav class="sections"' not in html and '>Home</a>' not in html
