"""Themes (D-135): what a theme file may hold, how readable the result is, and that a theme is one person's own."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hbudget.web import theme as looks
from webhelpers import PASSWORD, Client, add_user, csrf_from, page_csrf

ROOT = Path(__file__).resolve().parents[2]
CSS = (ROOT / 'src/hbudget/web/static/css/app.css').read_text()
GUIDE = (ROOT / 'src/hbudget/web/static/theme-guide.md').read_text()


def call(c: TestClient, method: str, path: str, body: object = None, csrf: str = '') -> Any:
    return c.request(method, '/api/themes' + path, json=body,
                     headers={'X-CSRF-Token': csrf or c.csrf, 'Origin': 'http://testserver'})  # type: ignore[attr-defined]


def make(**kw: Any) -> dict[str, Any]:
    return {**copy.deepcopy(looks.BUILTIN['forest']), 'name': 'Mine', **kw}


# ---------------------------------------------------------------- the engine
@pytest.mark.parametrize('name', ['default', *looks.BUILTIN])
def test_built_in_themes_are_valid_and_easy_to_read(name: str) -> None:
    t = looks.BUILTIN.get(name, looks.DEFAULT)
    assert looks.clean(t) == t and looks.warnings(t) == []
    for mode in looks.MODES:
        s = looks.shades(t[mode])
        assert looks.is_dark(t[mode]) == (mode == 'dark')
        for ink in ('--ink', '--ink-2', '--ink-3', '--accent', '--good', '--warn', '--bad'):
            for ground in ('--bg', '--surface', '--accent-soft'):
                assert looks.contrast(s[ink], s[ground]) >= 4.5, (name, mode, ink, ground)
        for k in ('--good', '--warn', '--bad'):
            assert looks.contrast(s[k], s[k + '-soft']) >= 4.5, (name, mode, k)
        assert looks.contrast(s['--on-accent'], s['--accent']) >= 4.5
        assert min(looks.contrast(s['--field-line'], s[g]) for g in ('--bg', '--surface')) >= 3


def test_fixed_colours_and_variables_match_the_stylesheet() -> None:
    light = CSS[CSS.index(':root {'):CSS.index('@media (prefers-color-scheme: dark)')]
    dark = CSS[CSS.index(':root[data-theme="dark"]'):CSS.index('* { box-sizing')]
    for mode, block in (('light', light), ('dark', dark)):
        have = dict(re.findall(r'(--[a-z0-9-]+):\s*(#[0-9a-f]{6})', block))
        assert {k: have[k] for k in looks._FIXED[mode]} == looks._FIXED[mode]
        # every colour of the app is set by a theme too: none is left over from the default look
        assert set(have) <= set(looks.shades(looks.DEFAULT[mode]))
    declared = set(re.findall(r'(--[a-z0-9-]+):', light))
    used = {v for vals in looks.OPTIONS.values() for _, css in vals.values() for v in css}
    assert used == set(looks.BASE_LOOK)
    assert {k: v.strip() for k, v in re.findall(r'(--[a-z0-9-]+):([^;]+);', light) if k in used} == looks.BASE_LOOK
    assert set(re.findall(r'var\((--[a-z0-9-]+)', CSS)) <= declared


@pytest.mark.parametrize(('change', 'says'), [
    ({'format': 2}, 'another version'), ({'format': True}, 'another version'), ({'name': ' \n '}, 'name'),
    ({'name': 'x' * 41}, 'name'), ({'name': 7}, 'name'), ({'light': None, 'dark': None}, 'needs colours'),
    ({'light': []}, 'must hold'), ({'light': {'background': '#ffffff'}}, 'has no "panel"'),
    ({'buttons': 'solid; } body { display: none'}, 'must be one of'), ({'font': ['serif']}, 'must be one of'),
    ({'extra': 'x' * 9000}, '8 KB'),
])
def test_bad_themes_are_refused(change: dict[str, Any], says: str) -> None:
    with pytest.raises(looks.ThemeError, match=re.escape(says)):
        looks.clean(make(**change))


@pytest.mark.parametrize('value', ['red', '#12345', '#36609c;}', '#36609c\n}', 'url(https://example.com/x)',
                                   'var(--bad)', '', 5, None])
def test_only_plain_colours_get_in(value: Any) -> None:
    doc = make()
    doc['dark']['accent'] = value
    with pytest.raises(looks.ThemeError):
        looks.clean(doc)


def test_short_files_are_filled_in_and_unknown_keys_dropped() -> None:
    t = looks.clean({'name': 'Night\x00 owl', 'css': 'body{}', 'dark': {'background': '#000', 'panel': '#111111',
                                                                        'text': '#EEEEEE', 'accent': '#FC0', 'x': 1}})
    assert t['name'] == 'Night owl' and 'css' not in t and 'x' not in t['dark']
    assert t['light'] == t['dark'] and t['dark']['accent'] == '#ffcc00' and t['buttons'] == 'solid'
    assert looks.contrast(t['dark']['muted'], '#111111') >= 4.5 and looks.warnings(t) == []
    assert looks.stylesheet(t).count('color-scheme: dark;') == 3       # a dark theme in both versions


def test_hard_to_read_is_warned_about_and_invisible_text_refused() -> None:
    doc = make()
    doc['light']['accent'] = '#b8d8c0'
    assert any('Light version: links' in w for w in looks.warnings(looks.clean(doc)))
    doc['light']['text'] = '#e0e8e0'
    with pytest.raises(looks.ThemeError, match='could not be read'):
        looks.clean(doc)
    doc = make()
    doc['light'].update(background='#101010', panel='#ffffff', text='#808080')
    assert any('too different' in w for w in looks.warnings(looks.clean(doc)))


def test_the_guide_matches_the_code() -> None:
    m = re.search(r'```json\n(.*?)```', GUIDE, re.S)
    assert m
    assert looks.clean(json.loads(m.group(1))) == looks.BUILTIN['forest']
    for key, values in looks.OPTIONS.items():
        assert '| `%s` | %s |' % (key, ', '.join('`%s`' % v for v in values)) in GUIDE
    for key, _ in looks.COLOURS:
        assert '| `%s` |' % key in GUIDE


# ---------------------------------------------------------------- the pages and the API
def link(c: TestClient, path: str = '/account') -> str | None:
    m = re.search(r'href="(/account/theme\.css\?v=[0-9a-f]+)"', c.get(path).text)
    return m.group(1) if m else None


def test_choose_a_theme_and_go_back(admin: Client) -> None:
    bills = '/h/%d/bills' % admin.hid
    assert link(admin, bills) is None and admin.get('/account/theme.css').text == ''
    assert call(admin, 'PUT', '/current', {'theme': 'lagoon'}).json()['current'] == 'lagoon'
    href = link(admin, bills)
    assert href and link(admin, '/account/themes') == href
    r = admin.get(href)
    assert r.headers['content-type'].startswith('text/css') and 'immutable' in r.headers['cache-control']
    assert '--accent: #0b6a80;' in r.text and 'private' in r.headers['cache-control']
    assert admin.get('/account/theme.css?v=old').headers['cache-control'] == 'no-store'
    assert '<meta name="theme-color" content="#0b6a80">' in admin.get(bills).text
    assert call(admin, 'PUT', '/current', {'theme': 'nope'}).status_code == 404
    assert call(admin, 'PUT', '/current', {'theme': 'my:9'}).status_code == 404
    assert call(admin, 'PUT', '/current', {'theme': ''}).json()['current'] == ''
    assert link(admin, bills) is None


def test_make_edit_export_and_delete(admin: Client) -> None:
    p = call(admin, 'POST', '/preview', {'doc': make()}).json()
    assert p['doc'] == make() and '--accent: #2f6b3f;' in p['css'] and p['warnings'] == []
    assert call(admin, 'GET', '').json()['mine'] == []                    # a preview keeps nothing
    d = call(admin, 'POST', '', {'doc': make()}).json()
    tid = d['current']
    assert d['mine'] == [{'id': tid, 'doc': make()}]
    before = link(admin)
    d = call(admin, 'PUT', '/' + tid[3:], {'doc': make(name='"Söt" theme', corners='square')}).json()
    assert d['mine'][0]['doc']['corners'] == 'square' and link(admin) != before
    r = admin.get('/account/themes/%s/theme.json' % tid)
    assert r.headers['content-disposition'] == 'attachment; filename="s-t-theme-theme.json"'
    assert call(admin, 'POST', '/preview', {'doc': r.json()}).json()['doc'] == d['mine'][0]['doc']
    assert admin.get('/account/themes/default/theme.json').json() == looks.DEFAULT
    assert admin.get('/account/themes/nope/theme.json').status_code == 404
    r = call(admin, 'POST', '', {'doc': {'name': 'x'}})
    assert r.status_code == 422 and 'needs colours' in r.json()['message']
    d = call(admin, 'DELETE', '/' + tid[3:]).json()
    assert (d['current'], d['mine']) == ('', []) and link(admin) is None
    for method in ('PUT', 'DELETE'):
        assert call(admin, method, '/' + tid[3:], {'doc': make()}).status_code == 404
    assert admin.get('/account/themes/guide').text == GUIDE


def test_themes_are_private_to_each_user(app, admin: Client, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    tid = call(admin, 'POST', '', {'doc': make()}).json()['current']
    add_user(tmp_path, admin.hid, 'sam', 'viewer')
    with TestClient(app, base_url='http://testserver') as c:
        assert c.get('/account/theme.css', follow_redirects=False).status_code == 303       # signed out
        c.post('/login', data={'csrf_token': csrf_from(c.get('/login').text), 'username': 'sam', 'password': PASSWORD})
        csrf = page_csrf(c, '/account')
        assert link(c) is None
        d = call(c, 'GET', '', csrf=csrf).json()
        assert (d['current'], d['mine']) == ('', [])
        assert c.get('/account/themes/%s/theme.json' % tid).status_code == 404
        assert call(c, 'PUT', '/current', {'theme': tid}, csrf).status_code == 404
        assert call(c, 'PUT', '/' + tid[3:], {'doc': make()}, csrf).status_code == 404
        assert call(c, 'DELETE', '/' + tid[3:], csrf=csrf).status_code == 404
        assert call(c, 'PUT', '/current', {'theme': 'sunset'}, csrf).status_code == 200     # a viewer may
        assert call(c, 'PUT', '/current', {'theme': ''}, 'wrong').status_code == 403
    assert call(admin, 'GET', '').json()['current'] == tid


def test_scenes_and_how_much_they_move(admin: Client) -> None:
    bills = '/h/%d/bills' % admin.hid
    assert 'scene.js' not in admin.get(bills).text                       # the app's own look has none
    call(admin, 'PUT', '/current', {'theme': 'lagoon'})
    assert 'data-scene="lagoon" data-motion="moving"' in admin.get(bills).text
    assert call(admin, 'PUT', '/motion', {'motion': 'still'}).json()['motion'] == 'still'
    page = admin.get(bills).text
    assert 'data-motion="still"' in page and 'scene.js' in page
    call(admin, 'PUT', '/motion', {'motion': 'off'})
    assert 'scene.js' not in admin.get(bills).text
    assert 'scene.js' in admin.get('/account/themes').text               # the maker's preview needs it
    assert call(admin, 'PUT', '/motion', {'motion': 'fast'}).status_code == 400
    call(admin, 'PUT', '/motion', {'motion': 'moving'})
    call(admin, 'PUT', '/current', {'theme': 'contrast'})
    assert 'scene.js' not in admin.get(bills).text
    old = make()
    del old['scene']                                                     # a file from 1.9.0
    assert looks.clean(old)['scene'] == 'none'


def test_every_scene_is_drawn() -> None:
    js = (ROOT / 'src/hbudget/web/static/js/scene.js').read_text()
    m = re.search(r'const SCENES = \{([^}]*)\}', js)
    assert m and {'none', *m.group(1).replace(' ', '').split(',')} == set(looks.OPTIONS['scene'])
    assert 'prefers-reduced-motion: reduce) { .scene' in CSS and '@media print { .scene' in CSS


def test_there_is_a_limit(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    from hbudget.db import themes
    monkeypatch.setattr(themes, 'MAX_THEMES', 1)
    assert call(admin, 'POST', '', {'doc': make()}).status_code == 200
    r = call(admin, 'POST', '', {'doc': make()})
    assert r.status_code == 409 and 'Delete one first' in r.json()['message']


def test_a_stored_theme_that_no_longer_works_falls_back(admin: Client, tmp_path: Path) -> None:
    from hbudget.db import connection
    call(admin, 'POST', '', {'doc': make()})
    conn = connection.connect(tmp_path / 'hbudget.db')
    conn.execute("UPDATE user_themes SET doc = '{}'")
    conn.commit()
    conn.close()
    assert link(admin) is None and admin.get('/account/themes').status_code == 200
