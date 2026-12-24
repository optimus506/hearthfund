"""Bill setup's windows in headless Chromium: add, edit, problems, unsaved changes, Back, phone width (D-133).

Skipped unless HBUDGET_E2E=1, like test_browser_smoke.py."""
from __future__ import annotations

import os
import socket
import threading
import time
from pathlib import Path
from typing import Any

import pytest

if os.environ.get('HBUDGET_E2E') != '1':
    pytest.skip('browser test: set HBUDGET_E2E=1 (and install playwright)', allow_module_level=True)
playwright = pytest.importorskip('playwright.sync_api')

FOCUSED = '(document.activeElement.getAttribute("aria-label") || document.activeElement.id)'

FILL = '''async () => {
    const src = document.querySelector('script[src$="series.js"]').src;
    const { api } = await import(src.replace('series.js', 'api.js'));
    await api('POST', '/accounts', { name: 'Blue card', kind: 'credit_card', balance: 0 });
    for (let i = 10; i < 40; i++) await api('POST', '/series', { name: 'Bill ' + i, kind: 'bill', amount: 1000,
        schedule: { cadence: 'weekly', start: '2030-01-07', day: 9 } });
}'''
WATER_DAY = '''async () => (await (await fetch('/api/h/1/series')).json())
    .series.find((s) => s.name === 'Water').schedule.day'''


def until(page: Any, script: str) -> None:
    """Wait until `script` is true (page.wait_for_function needs eval, which the page's CSP blocks)."""
    end = time.monotonic() + 5
    while not page.evaluate(script):
        assert time.monotonic() < end, script + ', focus on: ' + str(page.evaluate(FOCUSED))
        time.sleep(0.02)


def test_bill_setup_windows(tmp_path: Path) -> None:
    import uvicorn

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
            page = browser.new_page(viewport={'width': 1200, 'height': 800})
            page.set_default_timeout(5000)
            page.on('pageerror', lambda e: problems.append(str(e)))
            page.on('console', lambda m: problems.append(m.text) if m.type in ('error', 'warning') else None)
            page.goto(base + '/login')
            page.fill('[name=username]', 'admin')
            page.fill('[name=password]', 'correct horse battery')
            page.click('main button[type=submit]')
            page.wait_for_url('**/h/1*')
            page.goto(base + '/h/1/series')
            page.wait_for_selector('#seriesList .empty')
            # enough items for the list to scroll, and a card, made through the page's own API helper
            page.evaluate(FILL)
            page.reload()
            page.wait_for_selector('#seriesList >> text=Bill 39')
            opened, closed = '#seriesDialog[open]', '#seriesDialog:not([open])'

            # New: only what applies shows; problems stay in the window, under their fields
            page.click('#newBtn')
            page.wait_for_selector(opened)
            assert page.inner_text('#sTitle') == 'New item' and page.evaluate(FOCUSED) == 'sName'
            assert page.is_visible('#sDay') and not page.is_visible('#sDays') and not page.is_visible('#sMonth')
            assert not page.is_visible('#sNotes') and page.is_enabled('#sKind')
            page.select_option('#sCadence', 'semimonthly')
            assert page.is_visible('#sDays') and not page.is_visible('#sDay') and not page.is_visible('#sInterval')
            page.fill('#sDays', '1,1')
            page.click('#sSave')
            assert page.inner_text('#sNameErr') == 'Enter a name.' and page.is_visible('#sAmountErr')
            assert page.is_visible('#sStartErr') and page.is_visible('#sDaysErr')
            assert page.evaluate(FOCUSED) == 'sName'
            page.fill('#sName', 'Phone')
            assert page.locator('#sNameErr').count() == 0
            page.select_option('#sKind', 'income')
            assert not page.is_visible('#sCard') and not page.is_visible('#sStatus')
            page.select_option('#sKind', 'bill')
            page.select_option('#sCadence', 'monthly')
            page.fill('#sAmount', '60')
            page.fill('#sStart', '2030-01-05')
            page.select_option('#sCard', label='Blue card')
            page.click('#sSave')
            page.wait_for_selector(closed, state='attached')
            page.wait_for_selector('#seriesList >> text=Phone')
            until(page, FOCUSED + ' === "Edit Phone"')

            # Edit far down the list: the page keeps its place, nothing typed closes without asking
            row = '#seriesList tr:has-text("Bill 35") '
            page.locator(row).scroll_into_view_if_needed()
            y = page.evaluate('scrollY')
            assert y > 0
            page.click(row + '>> text=Edit')
            page.wait_for_selector(opened)
            assert page.inner_text('#sTitle') == 'Edit: Bill 35' and page.is_disabled('#sKind')
            page.keyboard.press('Escape')
            page.wait_for_selector(closed, state='attached')
            assert page.evaluate('scrollY') == y and page.evaluate(FOCUSED) == 'Edit Bill 35'
            for leave in ('Escape', 'outside', 'Cancel', 'Back'):
                page.click(row + '>> text=Edit')
                page.wait_for_selector(opened)
                page.fill('#sName', 'Typed')
                if leave == 'Escape':
                    page.keyboard.press('Escape')
                elif leave == 'outside':
                    page.mouse.click(5, 400)
                elif leave == 'Cancel':
                    page.click('#sCancel')
                else:
                    page.evaluate('history.back()')
                page.wait_for_selector('#seriesDialog .sheet-ask:not([hidden])')
                page.keyboard.press('Escape')                          # a second Escape keeps editing
                assert page.is_visible(opened) and page.input_value('#sName') == 'Typed'
                page.click('#sCancel')
                page.click('#seriesDialog .sheet-ask >> text=Discard >> nth=1')
                page.wait_for_selector(closed, state='attached')
                until(page, '!(history.state && history.state.sheet)')
                assert page.url.endswith('/h/1/series') and page.locator('#seriesList >> text=Typed').count() == 0

            # a name-only edit keeps the schedule's stored day, which weekly does not show
            page.click(row + '>> text=Edit')
            assert not page.is_visible('#sDay')
            page.fill('#sName', 'Water')
            page.click('#sMore > summary')
            page.fill('#sNotes', 'Ask about the fee')
            assert page.inner_text('#sMoreCount') == '(1 set)'
            page.click('#sSave')
            page.wait_for_selector('#seriesList >> text=Ask about the fee')
            until(page, FOCUSED + ' === "Edit Water"')
            assert page.evaluate('scrollY') > 0
            day = page.evaluate(WATER_DAY)
            assert day == 9

            # Seasonal and Suggest use the same window; saving keeps it open with the result
            page.click('#seriesList tr:has-text("Water") >> text=Seasonal')
            page.wait_for_selector('#seasonal[open]')
            page.fill('#seaRules', 'nonsense')
            page.click('#seaSave')
            assert page.is_visible('#seaRulesErr')
            # a slow server: the window is closed while the list still loads, and the focus survives the redraw
            page.route('**/api/h/1/series', lambda r: (time.sleep(0.4), r.continue_()))
            page.fill('#seaRules', '5-9=120')
            page.click('#seaSave')
            page.wait_for_selector('#seaMsg:has-text("Seasonal amounts saved.")')
            page.keyboard.press('Escape')                              # saved: nothing to ask
            page.wait_for_selector('#seasonal:not([open])', state='attached')
            page.wait_for_selector('#seriesList tr:has-text("Water") >> text=(seasonal)')
            page.unroute('**/api/h/1/series')
            until(page, FOCUSED + ' === "Seasonal amounts for Water"')
            page.click('#seriesList tr:has-text("Phone") >> text=Suggest')
            page.wait_for_selector('#suggest[open] >> text=No payments found')
            page.click('#sugClose')
            page.wait_for_selector('#suggest:not([open])', state='attached')
            until(page, '!(history.state && history.state.sheet)')

            # links from other pages open the window
            sid = page.get_attribute('#seriesList tr:has-text("Phone")', 'data-id')
            for link, title in (('#new', 'New item'), ('#edit/%s' % sid, 'Edit: Phone')):
                page.goto('about:blank')
                page.goto(base + '/h/1/series' + link)
                page.wait_for_selector(opened)
                assert page.inner_text('#sTitle') == title
            assert page.input_value('#sCard') != ''

            # phone: the window fills the screen, Save is in view, nothing scrolls sideways
            page.set_viewport_size({'width': 360, 'height': 740})
            box = page.locator('#seriesDialog').bounding_box()
            save = page.locator('#sSave').bounding_box()
            assert box and save and (box['x'], box['width'], box['height']) == (0, 360, 740)
            assert save['y'] + save['height'] <= 740
            assert page.evaluate("(d => d.scrollWidth <= d.clientWidth)(document.getElementById('seriesDialog'))")
            if shots:
                page.screenshot(path=shots + '/setup-phone.png')
                page.set_viewport_size({'width': 1200, 'height': 800})
                page.click('#sMore > summary')
                page.screenshot(path=shots + '/setup-wide.png')
            browser.close()
    finally:
        srv.should_exit = True
        app.state.stop.set()
    assert problems == []
