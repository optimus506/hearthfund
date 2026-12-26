"""Account > Themes in headless Chromium: choosing, the live preview, saving, a pasted theme and the reset (D-135).

Skipped unless HBUDGET_E2E=1, like test_browser_smoke.py."""
from __future__ import annotations

import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest

if os.environ.get('HBUDGET_E2E') != '1':
    pytest.skip('browser test: set HBUDGET_E2E=1 (and install playwright)', allow_module_level=True)
playwright = pytest.importorskip('playwright.sync_api')

VAR = "(n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim()"

# how far the last column on each side is from the inner edge of that side
BARE = """() => [...document.querySelectorAll('.scene .side')].map((s, k) => {
  const side = s.getBoundingClientRect(), last = s.lastElementChild.getBoundingClientRect();
  return k ? last.left - side.left : side.right - last.right; })"""


def test_themes_page(tmp_path: Path) -> None:
    import uvicorn

    from hbudget.web import theme as looks
    from hbudget.web.app import create_app
    from hbudget.web.config import Settings
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = int(s.getsockname()[1])
    app = create_app(Settings(data_dir=tmp_path, port=port, allowed_hosts=('127.0.0.1',), cookie_secure='false',
                              admin_username='admin', admin_password='correct horse battery'))
    srv = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning'))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.05)
    base, shots = 'http://127.0.0.1:%d' % port, os.environ.get('HBUDGET_E2E_SHOTS')
    problems: list[str] = []
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_context(viewport={'width': 1000, 'height': 900}).new_page()
            page.set_default_timeout(10000)
            page.on('pageerror', lambda e: problems.append(str(e)))
            page.on('console', lambda m: problems.append(m.text) if m.type in ('error', 'warning') else None)

            def shot(name: str) -> None:
                if shots:
                    page.screenshot(path='%s/themes-%s.png' % (shots, name), full_page=True)

            def wait_var(name: str, value: str) -> None:
                # not wait_for_function: it needs eval, which the page's content policy refuses
                end, have = time.monotonic() + 10, None
                while time.monotonic() < end:
                    have = page.evaluate(VAR, name)
                    if have == value:
                        return
                    page.wait_for_timeout(50)
                raise AssertionError('%s is %s, not %s' % (name, have, value))

            def accent(value: str) -> None:
                wait_var('--accent', value)
            page.goto(base + '/login')
            page.fill('[name=username]', 'admin')
            page.fill('[name=password]', 'correct horse battery')
            page.click('main button[type=submit]')
            page.wait_for_url('**/h/1*')
            page.goto(base + '/account/themes')
            page.wait_for_selector('.themecard[data-id=""][aria-pressed="true"]')
            shot('default')
            assert page.locator('nav.sections a').count() == 5
            for name, t in looks.BUILTIN.items():
                page.click('.themecard[data-id="%s"]' % name)
                page.wait_for_selector('.themecard[data-id="%s"][aria-pressed="true"]' % name)
                accent(t['light']['accent'])
                page.wait_for_selector('#msg:has-text("%s is on.") a[href="/h/1"]' % t['name'])
                assert page.locator('.scene').count() == (0 if t['scene'] == 'none' else 1), name
                # the page really has the background, and the background style on top of it
                rgb = 'rgb(%d, %d, %d)' % tuple(int(t['light']['background'][i:i + 2], 16) for i in (1, 3, 5))
                assert page.evaluate('getComputedStyle(document.body).backgroundColor') == rgb, name
                image = page.evaluate('getComputedStyle(document.body).backgroundImage')
                assert (image == 'none') == (t['backdrop'] == 'plain'), name
                if shots:
                    page.goto(base + '/h/1/home')
                    page.wait_for_load_state('networkidle')
                    shot('home-' + name)
                    page.goto(base + '/account/themes')

            # scenes: wide and narrow, day and night, always outside the content column
            wide = page
            for name in ('lagoon', 'forest', 'ledger', 'sunset', 'code'):
                wide.click('.themecard[data-id="%s"]' % name)
                wide.wait_for_selector('.themecard[data-id="%s"][aria-pressed="true"]' % name)
                for w, h in ((1440, 900), (390, 844)):
                    wide.set_viewport_size({'width': w, 'height': h})
                    for scheme in ('light', 'dark'):
                        wide.emulate_media(color_scheme=scheme)
                        wide.goto(base + '/h/1/home')
                        when = 'night' if scheme == 'dark' else 'day'
                        wide.wait_for_selector('.scene[data-show="%s-%s"]' % (name, when), state='attached')
                        wide.wait_for_load_state('networkidle')
                        assert wide.evaluate('document.documentElement.scrollWidth <= innerWidth')
                        assert wide.locator('.scene[aria-hidden="true"]').count() == 1
                        clicks = "getComputedStyle(document.querySelector('.scene')).pointerEvents"
                        assert wide.evaluate(clicks) == 'none'
                        running = "document.getAnimations().filter((a) => a.playState === 'running').length"
                        assert wide.evaluate(running) > 0
                        if shots:
                            wide.screenshot(path='%s/scene-%s-%s-%d.png' % (shots, name, when, w), full_page=w < 500)
                wide.emulate_media(color_scheme='light', reduced_motion='reduce')
                assert wide.evaluate(running) == 0
                wide.emulate_media(color_scheme='light', reduced_motion='no-preference')
                wide.set_viewport_size({'width': 1440, 'height': 900})
                wide.goto(base + '/account/themes')
                wide.wait_for_selector('.themecard')
            # raining code, still on, reaches the content column on a very wide screen too
            page.set_viewport_size({'width': 3840, 'height': 1200})
            page.goto(base + '/account/themes')
            page.wait_for_selector('.scene.wide .rain', state='attached')
            for bare in page.evaluate(BARE):
                assert 0 <= bare < 60
            assert page.locator('.scene .rain').count() <= 96
            if shots:
                page.screenshot(path='%s/scene-code-3840.png' % shots)
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.click('[data-motion-set="still"]')
            page.wait_for_selector('.scene.still', state='attached')
            assert page.evaluate(running) == 0
            page.click('[data-motion-set="off"]')
            page.wait_for_selector('.scene', state='detached')
            page.click('[data-motion-set="moving"]')
            page.wait_for_selector('.scene.wide', state='attached')
            page.set_viewport_size({'width': 1000, 'height': 900})
            page.click('.themecard[data-id="contrast"]')
            page.wait_for_selector('.themecard[data-id="contrast"][aria-pressed="true"]')

            # the maker: changes show at once, Cancel puts everything back
            page.click('#themeNew')
            page.fill('#c-accent', '#7a1fa2')
            accent('#7a1fa2')
            page.select_option('#t-corners', 'round')
            wait_var('--radius', '18px')
            page.fill('#c-accent', '#eeeeee')
            page.wait_for_selector('#tWarn li:has-text("links may be hard to read")')
            page.click('[data-mode="dark"]')
            accent(looks.BUILTIN['contrast']['dark']['accent'])
            page.select_option('#t-scene', 'lagoon')
            page.wait_for_selector('.scene[data-show="lagoon-night"]', state='attached')
            page.click('#tCancel')
            page.wait_for_selector('.scene', state='detached')
            accent(looks.BUILTIN['contrast']['light']['accent'])
            assert not page.is_visible('#maker')

            # a pasted theme, with words around it as an assistant writes them, opens in the maker
            page.fill('#themeText', 'nonsense')
            page.click('#importForm button')
            page.wait_for_selector('.formmsg.err:has-text("not valid JSON")')
            page.fill('#themeText', 'Here:\n```json\n%s\n```' % json.dumps({**looks.BUILTIN['sunset'], 'name': 'Dusk'}))
            page.click('#importForm button')
            page.wait_for_selector('#maker:visible')
            accent(looks.BUILTIN['sunset']['light']['accent'])
            # nothing of the theme in use (High contrast: square, outline) shows through the preview
            wait_var('--radius', '10px')
            assert page.evaluate("getComputedStyle(document.querySelector('#makeForm .primary')).backgroundColor") \
                == 'rgb(168, 58, 82)'
            shot('maker')
            page.click('#makeForm button[type=submit]')
            page.wait_for_selector('.themecard[data-id="my:1"][aria-pressed="true"]')
            page.goto(base + '/h/1/bills')
            accent(looks.BUILTIN['sunset']['light']['accent'])

            page.set_viewport_size({'width': 360, 'height': 740})
            page.goto(base + '/account/themes')
            page.click('.theme:has([data-id="my:1"]) button:has-text("Edit")')
            page.wait_for_selector('#maker:visible')
            assert page.input_value('#tName') == 'Dusk'
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            shot('phone')
            page.click('#themeReset')
            page.wait_for_selector('.themecard[data-id=""][aria-pressed="true"]')
            accent(looks.DEFAULT['light']['accent'])
            page.click('.theme:has([data-id="my:1"]) button:has-text("Delete")')
            page.click('.theme:has([data-id="my:1"]) button:has-text("Delete?")')
            page.wait_for_selector('[data-id="my:1"]', state='detached')
            browser.close()
    finally:
        srv.should_exit = True
        app.state.stop.set()
    assert problems == []
