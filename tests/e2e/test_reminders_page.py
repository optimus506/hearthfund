"""More > Reminders in headless Chromium: the page, its forms and the service worker's notification (D-131).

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

HOOK = 'https://discord.com/api/webhooks/123456789012345678/' + 'a' * 68


class Fake:
    def __init__(self) -> None:
        self.sent: list[Any] = []

    def send(self, config: Any, note: Any) -> None:
        self.sent.append(note)


def test_reminders_page(tmp_path: Path) -> None:
    import uvicorn

    from hbudget.web.app import create_app
    from hbudget.web.config import Settings
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = int(s.getsockname()[1])
    app = create_app(Settings(data_dir=tmp_path, port=port, allowed_hosts=('127.0.0.1',), cookie_secure='false',
                              reminders=True, admin_username='admin', admin_password='correct horse battery'))
    fakes = {k: Fake() for k in ('push', 'discord', 'email')}
    app.state.reminder_channels = fakes
    srv = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning'))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.05)
    base, shots = 'http://127.0.0.1:%d' % port, os.environ.get('HBUDGET_E2E_SHOTS')
    problems: list[str] = []
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, timezone_id='America/Los_Angeles')
            page = ctx.new_page()
            page.on('pageerror', lambda e: problems.append(str(e)))
            page.on('console', lambda m: problems.append(m.text) if m.type in ('error', 'warning') else None)
            page.goto(base + '/login')
            page.fill('[name=username]', 'admin')
            page.fill('[name=password]', 'correct horse battery')
            page.click('main button[type=submit]')
            page.wait_for_url('**/h/1*')
            page.goto(base + '/h/1/reminders')
            page.wait_for_selector('#remList .empty:has-text("Nowhere yet")')
            assert page.input_value('#remBefore') == '3' and page.input_value('#remHour') == '8'
            assert 'America/Los_Angeles' in page.inner_text('#remZone').replace(' ', '_')
            page.fill('#discordUrl', HOOK)
            page.click('#discordForm button')
            page.wait_for_selector('#remList b:has-text("Discord channel")')
            assert fakes['discord'].sent[0].title == 'Bill reminders are on'
            page.fill('#mailTo', 'me@example.com')
            page.click('#mailForm button')
            page.wait_for_selector('#remList input')
            code = fakes['email'].sent[0].body.split(': ')[1][:6]
            page.fill('#remList input', code)
            page.click('#remList button:has-text("Confirm")')
            page.locator('#remList button:has-text("Send a test")').nth(1).wait_for()
            page.select_option('#remBefore', '5')
            page.uncheck('#remLate')
            page.click('#whenForm button')
            page.wait_for_selector('.formmsg.ok:has-text("Saved.")')
            page.reload()
            page.wait_for_selector('#remList b')
            page.wait_for_selector('#remBefore option[value="5"]:checked', state='attached')
            assert not page.is_checked('#remLate')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            if shots:
                page.screenshot(path=shots + '/reminders-phone.png', full_page=True)
            button = page.locator('#remList button:has-text("Remove")').first
            button.click()
            page.click('#remList button:has-text("Remove?")')
            page.wait_for_selector('#remList b:has-text("Discord channel")', state='detached')
            assert page.locator('#remList .item').count() == 1
            assert page.evaluate("navigator.serviceWorker.ready.then((r) => r.active !== null)")
            browser.close()
    finally:
        srv.should_exit = True
        app.state.stop.set()
    assert problems == []
