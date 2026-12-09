"""What's new after an upgrade (D-122): notes a user has not seen, once; new users start on this release."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from hbudget import __version__, releasenotes
from hbudget.db import connection
from webhelpers import Client


def seen(tmp_path: Path, value: str | None) -> None:
    conn = connection.connect(tmp_path / 'hbudget.db')
    try:
        conn.execute('UPDATE users SET seen_version = ?', (value,))
        conn.commit()
    finally:
        conn.close()


def get(c: Client, q: str = '') -> dict[str, Any]:
    r = c.get('/api/whats-new' + q)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def test_new_users_see_nothing_until_an_upgrade(admin: Client) -> None:
    d = get(admin)
    assert (d['version'], d['seen'], d['notes']) == (__version__, __version__, [])
    assert 'data-whats-new' not in admin.get('/account').text
    assert 'id="whatsNewLink"' in admin.get('/account').text
    every = get(admin, '?all=true')['notes']                          # opened by hand: the latest few
    assert every[0]['version'] == __version__ and 1 <= len(every) <= 3 and every[0]['text']


def test_after_an_upgrade_the_unseen_notes_show_once(admin: Client, tmp_path: Path) -> None:
    older = releasenotes.latest(__version__, 3)[-1].version
    seen(tmp_path, older)
    assert 'data-whats-new="1"' in admin.get('/account').text
    d = get(admin)
    want = [n.version for n in releasenotes.latest(__version__, 3)][:-1]
    assert [n['version'] for n in d['notes']] == want and d['seen'] == older
    r = admin.post('/api/whats-new/seen', json={}, headers={'X-CSRF-Token': admin.csrf, 'Origin': 'http://testserver'})
    assert r.status_code == 200
    assert get(admin)['notes'] == [] and 'data-whats-new' not in admin.get('/account').text
    # a user from before the feature: this release's notes only
    seen(tmp_path, None)
    assert [n['version'] for n in get(admin)['notes']] == [__version__]


def test_signed_out_and_no_csrf(app: Any, admin: Client) -> None:
    anon = Client(app, base_url='http://testserver')
    assert anon.get('/api/whats-new').status_code == 401
    assert admin.post('/api/whats-new/seen', json={}).status_code == 403
