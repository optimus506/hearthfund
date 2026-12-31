"""Passkeys in headless Chromium with its virtual device: add one, sign in with it, remove it (D-143).

Skipped unless HBUDGET_E2E=1, like test_browser_smoke.py."""
from __future__ import annotations

import os
import socket
import threading
import time
from pathlib import Path

import pytest

if os.environ.get('HBUDGET_E2E') != '1':
    pytest.skip('browser test: set HBUDGET_E2E=1 (and install playwright)', allow_module_level=True)
playwright = pytest.importorskip('playwright.sync_api')


def test_passkeys_page(tmp_path: Path) -> None:
    import uvicorn

    from hbudget.web.app import create_app
    from hbudget.web.config import Settings
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = int(s.getsockname()[1])
    app = create_app(Settings(data_dir=tmp_path, port=port, allowed_hosts=('localhost',), cookie_secure='false',
                              admin_username='admin', admin_password='correct horse battery'))
    srv = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning'))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.05)
    base, shots = 'http://localhost:%d' % port, os.environ.get('HBUDGET_E2E_SHOTS')
    problems: list[str] = []
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_context(viewport={'width': 360, 'height': 740}).new_page()
            page.set_default_timeout(10000)
            page.on('pageerror', lambda e: problems.append(str(e)))
            page.on('console', lambda m: problems.append(m.text) if m.type in ('error', 'warning') else None)
            cdp = page.context.new_cdp_session(page)
            cdp.send('WebAuthn.enable')
            device = cdp.send('WebAuthn.addVirtualAuthenticator', {'options': {
                'protocol': 'ctap2', 'transport': 'internal', 'hasResidentKey': True, 'hasUserVerification': True,
                'isUserVerified': True, 'automaticPresenceSimulation': True}})['authenticatorId']

            def shot(name: str) -> None:
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                if shots:
                    page.screenshot(path='%s/passkeys-%s.png' % (shots, name), full_page=True)
            page.goto(base + '/login')
            assert page.locator('#pkSignIn').count() == 0
            page.fill('[name=username]', 'admin')
            page.fill('[name=password]', 'correct horse battery')
            page.click('main button[type=submit]')
            page.wait_for_url('**/h/1*')
            page.goto(base + '/account')
            shot('account')
            page.click('a[href="/account/passkeys"]')
            page.fill('#pkName', 'My phone')
            page.fill('#pkPass', 'correct horse battery')
            shot('add')
            page.click('#pkForm button[type=submit]')
            page.wait_for_selector('#pkList:has-text("My phone")')
            shot('list')
            # the same device is not added twice
            page.fill('#pkPass', 'correct horse battery')
            page.click('#pkForm button[type=submit]')
            page.wait_for_selector('#pkMsg:has-text("already has a passkey")')

            page.context.clear_cookies()
            page.goto(base + '/login')
            page.wait_for_selector('#pkSignIn:visible')
            shot('login')
            # the person is not recognised: a calm message, and the password form is still there
            cdp.send('WebAuthn.setUserVerified', {'authenticatorId': device, 'isUserVerified': False})
            page.click('#pkSignIn')
            page.wait_for_selector('#pkMsg:has-text("Cancelled")')
            shot('cancelled')
            cdp.send('WebAuthn.setUserVerified', {'authenticatorId': device, 'isUserVerified': True})
            page.click('#pkSignIn')
            page.wait_for_url('**/h/1*')

            page.goto(base + '/account/passkeys')
            page.wait_for_selector('#pkList:has-text("last used")')
            page.click('[data-remove]')
            page.click('[data-remove]:has-text("Remove it?")')
            page.wait_for_selector('text=You have no passkeys yet')
            browser.close()
    finally:
        srv.should_exit = True
        app.state.stop.set()
    assert problems == []
