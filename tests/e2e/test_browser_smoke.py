"""Browser smoke test in headless Chromium: setup, bill-system import, every tab, a full reconciliation, phone width.

Skipped unless playwright is installed and HBUDGET_E2E=1:

    pip install playwright && python -m playwright install chromium-headless-shell
    HBUDGET_E2E=1 python -m pytest tests/e2e

Asserts no page errors, no console errors or warnings, no failed requests, and the hand-checked numbers of the
synthetic fixture (tests/core/test_synthetic_regression.py).
"""
from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

if os.environ.get('HBUDGET_E2E') != '1':
    pytest.skip('browser test: set HBUDGET_E2E=1 (and install playwright)', allow_module_level=True)
playwright = pytest.importorskip('playwright.sync_api')

from hbudget.web.routes.pages import STRIP  # noqa: E402
from hbudget.web.routes.pages import TABS as PAGE_TABS  # noqa: E402

FIX = Path(__file__).parents[1] / 'fixtures' / 'synthetic'
PASSWORD = 'correct horse battery'
TABS = [key for key, _ in PAGE_TABS]          # every page in the navigation, so none is missed


def free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope='module')
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, Path]]:
    import uvicorn

    from hbudget.web.app import create_app
    from hbudget.web.config import Settings
    data = tmp_path_factory.mktemp('data')
    port = free_port()
    app = create_app(Settings(data_dir=data, port=port, allowed_hosts=('127.0.0.1',), cookie_secure='false'))
    app.state.clock = lambda: date(2029, 3, 12)      # the day the synthetic bank export ends
    srv = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning'))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield 'http://127.0.0.1:%d' % port, data
    srv.should_exit = True
    app.state.stop.set()
    t.join(timeout=5)


# The browser cancels a request that is still in flight when the page navigates away (a click that
# leaves the page while a fetch runs). That is not a server failure: errors still show as HTTP 4xx/5xx.
CANCELLED = ('net::ERR_ABORTED', 'NS_BINDING_ABORTED')


def is_cancelled(failure: str | None) -> bool:
    return failure is not None and any(c in failure for c in CANCELLED)


def test_browser_smoke(server: tuple[str, Path]) -> None:
    base, data = server
    problems: list[str] = []

    def watch(page: Any, label: str) -> None:
        page.on('pageerror', lambda e: problems.append('[%s] page error: %s' % (label, e)))
        page.on('console', lambda m: problems.append('[%s] console.%s: %s' % (label, m.type, m.text))
                if m.type in ('error', 'warning') else None)
        page.on('requestfailed', lambda r: None if is_cancelled(r.failure) else problems.append(
            '[%s] failed request %s (%s)' % (label, r.url, r.failure)))
        page.on('response', lambda r: problems.append('[%s] HTTP %d %s %s' % (label, r.status, r.request.method,
                                                                               r.url)) if r.status >= 400 else None)

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1200, 'height': 900})
        watch(page, 'desktop')

        # first-run setup with the token from the data folder
        page.goto(base + '/')
        assert page.url.endswith('/setup')
        page.fill('#token', (data / 'setup-token').read_text().strip())
        page.fill('#username', 'admin')
        page.fill('#password', PASSWORD)
        page.fill('#household', 'Test household')
        page.click('button[type=submit]')
        page.wait_for_load_state('networkidle')
        assert '/h/' in page.url
        h = page.url.split('/bills')[0]

        # "What's new" (D-122): a new user sees nothing; after an upgrade the notes open once, Got it marks them seen
        assert page.locator('#whatsNew').count() == 0
        import sqlite3
        db = sqlite3.connect(data / 'hbudget.db')
        db.execute("UPDATE users SET seen_version = NULL")
        db.commit()
        db.close()
        page.reload()
        page.wait_for_selector('#whatsNew[open] li')
        assert page.locator('#whatsNewTitle').inner_text().startswith('New in Hearthfund ')
        assert page.locator('#whatsNew strong').count() > 0        # **bold** became text in <strong>, not markup
        page.click('#whatsNew .sheet-head .btn')
        page.wait_for_load_state('networkidle')
        page.reload()
        page.wait_for_load_state('networkidle')
        assert page.locator('#whatsNew').count() == 0
        page.click('#whatsNewLink')                                  # opened by hand at any time
        page.wait_for_selector('#whatsNew[open] h3')
        page.click('#whatsNew .sheet-head .btn')
        # the easter egg (D-124): seven quick clicks on the footer name open Hearth flight; Esc closes it
        for _ in range(7):
            page.click('#brand')
        page.wait_for_selector('dialog.egg[open] canvas')
        page.wait_for_timeout(2800)                                  # the hearth turns into the ship
        page.keyboard.down('Space')
        page.keyboard.down('ArrowUp')
        page.wait_for_timeout(600)
        page.keyboard.up('ArrowUp')
        page.keyboard.up('Space')
        page.keyboard.press('Escape')
        page.wait_for_selector('dialog.egg', state='detached')
        assert 'sheet-open' not in (page.get_attribute('html', 'class') or '')

        # import the synthetic household (replace, not a dry run)
        page.goto(h + '/import')
        page.set_input_files('#bsFile', str(FIX / 'household.yaml'))
        page.select_option('#bsMode', 'replace')
        page.uncheck('#bsDry')
        page.click('#bsForm button[type=submit]')
        page.wait_for_selector('#bsResult >> text=Imported.')

        # every tab renders with its one-line summary (the full strip is on Home only, #99)
        for tab in TABS:
            page.goto(h + '/' + tab)
            page.wait_for_load_state('networkidle')
            assert page.inner_text('h1')
            page.wait_for_function('() => !document.getElementById("main").innerText.includes("Loading…")',
                                   timeout=10000)
            if tab in STRIP:
                page.wait_for_selector('#strip.slim a b')
        page.goto(h + '/bills')
        page.wait_for_selector('#groups .bill .name')
        assert 'Mortgage' in page.inner_text('#groups')
        # each payday group starts with the balance once the pay is in and closes with the ending balance (D-129);
        # only the note on moves to cards may follow it (D-130)
        heads = page.locator('#groups .ghead .bal').all_inner_texts()
        assert heads and all(t.startswith('Balance $') and 'Ends at' not in t for t in heads)
        feet = page.locator('#groups .group > .gfoot:is(:last-child, :has(+ .cardmoves:last-child))').all_inner_texts()
        assert len(feet) == len(heads) and all('Ending balance' in t and '$' in t for t in feet)
        # a hold (D-127): put on Bills, listed in its own group at the top, then released
        page.click('.holdadd summary')
        page.fill('#holdName', 'Vet visit')
        page.fill('#holdAmount', '800.00')
        page.click('text=Put a hold >> nth=-1')
        page.wait_for_selector('.group.holds .bill .name:has-text("Vet visit")')
        assert 'Held since' in page.inner_text('.group.holds')
        page.click('.group.holds button:has-text("Change…")')
        page.click('.group.holds button:has-text("Release")')
        page.wait_for_selector('.group.holds .released:has-text("Released")')
        page.click('.group.holds .released button:has-text("Undo")')
        page.wait_for_selector('.group.holds .bill:not(.released) .name:has-text("Vet visit")')
        page.click('.group.holds button:has-text("Change…")')
        words = page.locator('.group.holds .editrow > .acts button').all_inner_texts()
        assert words == ['Save', 'Already paid', 'Release', 'Make it a bill due today', 'Cancel']
        page.click('.group.holds button:has-text("Already paid")')
        page.wait_for_selector('.group.holds .released:has-text("Already paid")')
        page.goto(h + '/report')
        page.wait_for_selector('#flowKpis .kpi')
        page.click('text=Budget, next 12 months')
        page.wait_for_selector('#flow svg')

        # reconcile: upload, dry run, accept both proposals, apply. The review opens in its own window (a modal
        # dialog) with its own address; Esc, Close and Back close it and change nothing
        page.goto(h + '/reconcile')
        page.set_input_files('#upFile', str(FIX / 'bank.csv'))
        page.click('#upForm button[type=submit]')
        page.wait_for_selector('#recDialog[open] #preview >> text=Starting point')
        assert page.inner_text('#recTitle') == 'Dry run' and '#reconcile/' in page.url
        page.wait_for_function("document.activeElement === document.getElementById('recTitle')")
        page.keyboard.press('Escape')
        page.wait_for_selector('#recDialog', state='hidden')
        page.wait_for_function("() => !location.hash.startsWith('#reconcile/')")
        page.wait_for_function("document.activeElement === document.querySelector('#upForm button[type=submit]')")
        page.click('#uploads button:has-text("Review")')
        page.wait_for_selector('#recDialog[open] #preview >> text=Starting point')
        page.go_back()                                                   # Back closes it, the page stays
        page.wait_for_selector('#recDialog', state='hidden')
        assert page.url.endswith('/reconcile')
        # Home's check-in opens the same window over Home
        page.goto(h)
        page.click('#checkSteps button:has-text("Review the matches")')
        page.wait_for_selector('#recDialog[open] #preview >> text=Starting point')
        page.click('#recDialog .sheet-head button:has-text("Close")')
        page.wait_for_selector('#recDialog', state='hidden')
        page.wait_for_function("() => !location.hash.startsWith('#reconcile/')")
        # ?upload=<id> (an older link after a bank sync) opens that upload's review; an id that is gone says so
        page.goto(h + '/reconcile?upload=nope')
        page.wait_for_selector('#msg >> text=not on this list any more')
        assert page.locator('#recDialog[open]').count() == 0
        up_id = page.evaluate("fetch('/api' + location.pathname.replace('/reconcile', '/uploads'))"
                              ".then((r) => r.json()).then((d) => d.uploads.find((u) => u.status === 'waiting').id)")
        page.goto(h + '/reconcile?upload=' + up_id)
        page.wait_for_selector('#recDialog[open] #preview >> text=Starting point')
        assert 'upload=' not in page.url and page.url.endswith('#reconcile/' + up_id)
        page.reload()                                                    # the address reopens it
        page.wait_for_selector('#recDialog[open] #preview >> text=Starting point')
        text = page.inner_text('#preview')
        assert 'null' not in text and 'P1' in text and 'P2' in text
        page.select_option('#acc-P1', 'clear')
        # "Choose the rows it paid…": the proposal's own rows start ticked, with the total against the payment;
        # more than the payment holds Apply until a row comes off or a larger row keeps the rest
        page.select_option('#acc-P2', 'pick')
        page.wait_for_selector('.picker >> text=Chosen')
        assert page.locator('.picker input:checked').count() == 2 and page.is_enabled('#recApply')
        page.locator('.picker input:not(:checked)').first.check()     # 40.00 more than the 320.00 payment
        page.wait_for_selector('.picker >> text=more than the')
        assert page.is_disabled('#recApply') and 'total more than the payment' in page.inner_text('#recApplyNote')
        if os.environ.get('HBUDGET_E2E_SHOTS'):
            page.screenshot(path=os.environ['HBUDGET_E2E_SHOTS'] + '/picker.png', full_page=True)
        page.select_option('.item:has(#acc-P2) .picker select', index=1)     # that row keeps the rest
        page.wait_for_selector('.picker >> text=stays open with $40.00 left')
        assert page.is_enabled('#recApply')
        page.select_option('#acc-P2', 'clear')
        assert page.locator('.item:has(#acc-P2) .picker').count() == 0 and page.is_enabled('#recApply')
        # an unmatched line: "This paid…" a 40.00 row, which keeps the 15.00 the 25.00 payment did not cover
        shop = page.locator('#preview .item:has-text("MYSTERY SHOP")')
        shop.locator('summary').click()
        shop.locator('label:has-text("Lawn care") input').check()
        shop.locator('select').select_option(index=1)
        shop.locator('text=Lawn care stays open with $15.00 left').wait_for()
        assert page.locator('.item:has(#acc-P2) select').first.is_enabled()
        page.click('#preview button:has-text("Apply")')
        page.wait_for_selector('#recTitle:has-text("Applied")')
        page.wait_for_function("document.activeElement === document.getElementById('recTitle')")
        assert page.is_visible('#preview a:has-text("Go to Bills")')
        report = page.inner_text('#preview')
        # 620.00, not 595.00: the 25.00 the shop line paid is no longer counted a second time on Lawn care
        assert '$620.00 on 03/14/2029' in report
        assert 'chosen, part paid' in report and 'MYSTERY SHOP | unmatched' not in report

        # a card export, then the Card tab: move a store to another category (D-083)
        card_csv = data / 'card.csv'
        # budget vs actual (D-123): the reconciled rows show what was paid against their budget
        page.goto(h + '/checkup')
        page.wait_for_selector('#bvaTable table tr.total')
        assert '$' in page.inner_text('#bvaTable tbody')
        page.select_option('#bvaMonths', '3')
        page.wait_for_function('() => document.querySelectorAll("#bvaTable thead th").length === 5')
        card_csv.write_text('Date,Description,Amount\n03/02/2029,CORNER MARKET #12,-40.00\n'
                            '03/04/2029,KIOSK,-5.00\n')
        page.goto(h + '/reconcile')
        page.select_option('#upKind', 'card')
        page.set_input_files('#upFile', str(card_csv))
        page.click('#upForm button[type=submit]')
        page.wait_for_selector('#uploads >> text=card.csv')
        # #88: a waiting upload offers Hide, and Delete with postings says what goes before doing it
        extra = data / 'extra.csv'
        extra.write_text('Date,Description,Amount,Balance\n03/13/2029,ODD SHOP,-1.00,1.00\n')
        page.select_option('#upKind', 'bank')
        page.set_input_files('#upFile', str(extra))
        page.click('#upForm button[type=submit]')
        page.wait_for_selector('#recDialog[open] #preview .msg.err')       # its review says why it cannot run yet
        page.click('#recDialog .sheet-head button:has-text("Close")')
        page.wait_for_selector('#recDialog', state='hidden')
        page.wait_for_selector('#uploads .item:has-text("extra.csv") button:has-text("Delete with postings")')
        page.click('#uploads .item:has-text("extra.csv") button:has-text("Delete with postings")')
        page.wait_for_selector('#uploads .confirm >> text=This removes 1 posting')
        page.click('#uploads .confirm button:has-text("Delete file and 1 postings")')
        page.wait_for_selector('#uploads .item:has-text("extra.csv")', state='detached')
        # its automatic dry run answers 400 (no starting point: it only adds history); that one is expected
        expected = [x for x in problems if 'reconcile/preview' in x or 'status of 400' in x]
        assert len(expected) == 2
        problems[:] = [x for x in problems if x not in expected]
        page.goto(h + '/card')
        page.wait_for_selector('#stores td >> text=KIOSK')
        page.fill('#catName', 'Treats')
        page.click('#catAdd button[type=submit]')
        page.click('#catSave')
        page.wait_for_selector('select[aria-label="Move KIOSK to"] option[value="Treats"]', state='attached')
        # the order decides which keyword wins (D-113): Up moves Treats above the one before it and Save keeps it
        names = lambda: page.locator('#cats .form b').all_inner_texts()  # noqa: E731
        page.fill('#catName', 'Coffee')
        page.click('#catAdd button[type=submit]')
        before = names()
        assert before[-2:] == ['Treats', 'Coffee'] and page.is_disabled('button[aria-label="Move Coffee down"]')
        page.click('button[aria-label="Move Coffee up"]')
        assert names() == [*before[:-2], 'Coffee', 'Treats']
        assert page.evaluate('document.activeElement.getAttribute("aria-label")') == 'Move Coffee down'
        page.click('#catSave')
        page.wait_for_selector('#catSave ~ .msg.ok >> text=Categories saved', state='attached')
        page.reload()
        page.wait_for_selector('#cats .form b')
        assert names() == [*before[:-2], 'Coffee', 'Treats']
        # over a save limit, the page names the category and by how much before sending anything (D-114)
        kw = 'input[aria-label="Keywords for Treats"]'
        page.fill(kw, ', '.join('K%d' % i for i in range(503)))
        page.dispatch_event(kw, 'change')
        page.click('#catSave')
        page.wait_for_selector('#catSave ~ .msg.err >> text=Treats has 503 keywords; at most 500 can be saved. '
                               'Remove 3.', state='attached')
        page.reload()
        page.wait_for_selector('#cats .form b')
        page.select_option('select[aria-label="Move KIOSK to"]', 'Treats')
        page.wait_for_selector('#stores >> text=moved')
        page.click('#stores tr:has-text("KIOSK") button:has-text("1 purchase")')
        page.wait_for_selector('#stores td[colspan] table td >> text=KIOSK')
        # category trends (D-126): the card purchases by category and month, moved store included
        page.goto(h + '/checkup')
        page.wait_for_selector('#ctTable tr.total >> text=Card categories')
        trends = page.inner_text('#ctTable tbody')
        assert 'Treats' in trends and '$5.00' in trends and 'no budget' in trends
        page.screenshot(path=str(data / 'checkup-trends.png'), full_page=True)
        # Debts: payoff settings are the household's (D-112). This browser's old settings move over once, then the
        # extra can follow a budget line, and a reload (any browser) shows the same
        hid = h.rstrip('/').rsplit('/', 1)[-1]
        page.evaluate('k => localStorage.setItem(k, JSON.stringify({pExtra: "25"}))', 'hb.payoff.' + hid)
        page.goto(h + '/debts')
        page.wait_for_function('() => document.querySelector("#pExtra").value === "25.00"')
        assert page.evaluate('k => localStorage.getItem(k)', 'hb.payoff.' + hid) is None
        page.wait_for_function('() => document.querySelectorAll("#pExtraFrom option").length > 1')
        line = page.locator('#pExtraFrom option').nth(1)
        line_id, line_name = line.get_attribute('value'), line.inner_text().removeprefix('Budget line: ')
        page.select_option('#pExtraFrom', line_id)
        assert page.is_hidden('#pExtraField')
        page.wait_for_function('n => document.querySelector("#pSaved").textContent.startsWith("Extra follows " + n) '
                               '&& document.querySelector("#pSaved").textContent.endsWith("Saved for this household.")',
                               arg=line_name)
        page.reload()
        page.wait_for_function('v => document.querySelector("#pExtraFrom").value === v', arg=line_id)
        assert page.is_hidden('#pExtraField')
        # a card with a limit shows the credit left, and the cards together under the table (D-116)
        page.fill('#dName', 'Test card')
        page.select_option('#dKind', 'credit_card')
        for sel, val in (('#dBal', '250'), ('#dApr', '20'), ('#dPay', '25'), ('#dLimit', '1000')):
            page.fill(sel, val)
        page.click('#dSave')
        page.wait_for_selector('#debtTable tr:has-text("Test card") small >> text=$750 left')
        page.wait_for_selector('#debtCredit >> text=in limits', state='visible')
        page.click('#debtTable tr:has-text("Test card") button:has-text("Edit")')
        assert page.is_hidden('#dLimitHint')               # typed in, no bank: nothing to say
        page.click('#dCancel')
        row = page.locator('#debtTable tr:has-text("Test card")')
        row.locator('button:has-text("Delete")').click()
        row.locator('button:has-text("Delete")').click()
        page.wait_for_selector('#debtTable tr:has-text("Test card")', state='detached')
        page.goto(h + '/bills')
        page.wait_for_selector('#strip a b')
        strip = page.inner_text('#strip')
        assert '$635.00' in strip and '$620.00' in strip

        # Bills: mark autopay, Change + Undo, Remove + Undo; the summary strip follows every edit. Rows are compact
        # (#100): a status pill opens the status choice and Change under the row.
        def open_row(sel: str) -> None:
            page.locator(sel).first.locator('.pill').click()
            page.wait_for_selector('#groups .bill.more')

        page.goto(h + '/bills')
        page.wait_for_selector('#groups .bill .pill')
        # A budget line's "Change…" opens the editor at once (no strip with a second Change), and the editor's help
        # text, note and labels span the row instead of the 6px stripe column
        if page.locator('#groups .bill.fold').count():
            page.locator('#groups .bill.fold button').first.click()
        page.locator('#groups .bill.compact:not(.removed) .pill.plain').first.click()
        page.wait_for_selector('#groups .editrow')
        assert page.locator('#groups .bill.more').count() == 0
        # both boxes in one call: opening the editor focuses its amount, and that scroll must not fall between them
        help_box, note_box = page.evaluate('''() => ['.edithelp', 'input[id^="note-"]'].map((s) => {
            const b = document.querySelector('#groups .editrow ' + s).getBoundingClientRect();
            return {y: b.y, width: b.width, height: b.height}; })''')
        assert help_box['width'] > 400
        assert help_box['y'] + help_box['height'] <= note_box['y']
        # Charged to credit card (D-119): part of the line goes into the card's bucket above the list, the rest
        # stays on the line; Undo in the bucket puts it back
        page.locator('#groups .editrow input[id$="-amt"]').fill('1.25')
        page.locator('#groups .editrow button:has-text("Charge it")').click()
        page.wait_for_selector('#groups .group.bucket >> text=Charged by hand $1.25')
        page.wait_for_selector('#groups .bill .meta >> text=$1.25 charged to')
        # the transfer was sent (D-134): the box says so and asks for nothing more; "Not sent" takes it back
        assert page.input_value('#groups .bucket .sentform input') == '1.25'
        page.click('#groups .bucket .sentform button')
        page.wait_for_selector('#groups .bucket >> text=Transfer sent, waiting to post')
        assert 'On its way to' in page.inner_text('#groups .bucket .ghead') and page.locator('.sentform').count() == 0
        if os.environ.get('HBUDGET_E2E_SHOTS'):
            page.locator('#groups .bucket').first.screenshot(path=os.environ['HBUDGET_E2E_SHOTS'] + '/sent.png')
        page.click('#groups .bucket button:has-text("Not sent")')
        page.wait_for_selector('#groups .bucket .sentform')
        if os.environ.get('HBUDGET_E2E_SHOTS'):
            page.locator('#groups .bucket').first.screenshot(path=os.environ['HBUDGET_E2E_SHOTS'] + '/to-send.png')
        # on a phone the bucket's amount and Undo stay on the right of the name, not under it
        page.set_viewport_size({'width': 360, 'height': 780})
        beside = page.evaluate('''() => { const row = document.querySelector('#groups .group.bucket .bill');
            const [what, right] = ['.what', '.right'].map((s) => row.querySelector(s).getBoundingClientRect());
            return right.left >= what.right && right.top < what.bottom; }''')
        assert beside
        page.set_viewport_size({'width': 1200, 'height': 900})
        page.locator('#groups .group.bucket button:has-text("Undo")').first.click()
        page.wait_for_selector('#groups .group.bucket', state='detached')
        page.wait_for_selector('#groups .editrow', state='detached')
        page.goto(h + '/bills')
        page.wait_for_selector('#groups .bill .pill')
        marked =page.locator('#groups .bill[data-status="autopay"]').count()
        open_row('#groups .bill.compact:has(.pill.s-none), #groups .bill.compact:has(.pill.s-manual)')
        page.locator('#groups .bill.more button[data-v="autopay"]').click()
        page.wait_for_function('n => document.querySelectorAll("#groups .bill[data-status=autopay]").length > n',
                               arg=marked)
        # the mark also refreshes the summary (one "not scheduled" alert fewer); let that land before comparing
        page.wait_for_load_state('networkidle')
        assert page.locator('#groups .bill.more').count() == 0        # marking closes the row again
        strip0 = page.inner_text('#strip')
        open_row('#groups .bill.compact:has(.pill.s-autopay)')
        page.locator('#groups .bill.more button:has-text("Change")').click()
        page.locator('#groups input[id^="chg-"]').fill('999.00')
        page.locator('#groups .editrow button.primary:has-text("Save")').click()
        page.wait_for_selector('#groups .was')
        page.wait_for_function('s => document.getElementById("strip").innerText !== s', arg=strip0)
        assert page.locator('#groups .was').count() == 1
        open_row('#groups .bill.compact:has(.was)')
        page.locator('#groups .bill.more button:has-text("Undo")').click()
        page.wait_for_function('s => document.getElementById("strip").innerText === s', arg=strip0)
        open_row('#groups .bill.compact:has(.pill.s-autopay)')
        page.locator('#groups .bill.more button:has-text("Change")').click()
        page.locator('#groups button:has-text("Release")').click()
        page.wait_for_selector('#groups .bill.removed')
        page.wait_for_function('s => document.getElementById("strip").innerText !== s', arg=strip0)
        # A removed row stays in view on this visit only; after a reload it waits behind "Show removed rows"
        assert page.inner_text('#removedToggle') == 'Show removed rows (1)'
        page.goto(h + '/bills')
        page.wait_for_selector('#removedToggle:not([hidden])')
        assert page.locator('#groups .bill.removed').count() == 0
        page.click('#removedToggle')
        page.wait_for_selector('#groups .bill.removed')
        assert page.inner_text('#removedToggle') == 'Hide removed rows'
        open_row('#groups .bill.compact.removed')
        page.locator('#groups .bill.more button:has-text("Undo")').click()
        page.wait_for_function('s => document.getElementById("strip").innerText === s', arg=strip0)
        assert page.locator('#groups .bill.removed').count() == 0

        # Already paid: the row leaves the forecast, stays listed crossed out, and Undo brings it back
        open_row('#groups .bill.compact:has(.pill.s-autopay)')
        page.locator('#groups .bill.more button:has-text("Change")').click()
        page.locator('#groups button:has-text("Already paid")').click()
        page.wait_for_selector('#groups .bill.removed >> text=already paid')
        page.wait_for_function('s => document.getElementById("strip").innerText !== s', arg=strip0)
        open_row('#groups .bill.compact.removed')
        page.locator('#groups .bill.more button:has-text("Undo")').click()
        page.wait_for_function('s => document.getElementById("strip").innerText === s', arg=strip0)

        # a changed row keeps Change beside Undo (D-139), with the same words as a hold
        bill = '#groups .bill.compact:has(.pill.s-autopay)'
        name = page.locator(bill + ' .name').first.inner_text().split('\n')[0]
        mine = '#groups .bill.compact:has(.was):has(.name:has-text("%s"))' % name
        open_row(bill)
        page.locator('#groups .bill.more button:has-text("Change")').click()
        words = page.locator('#groups .editrow > .acts button').all_inner_texts()
        assert words == ['Save', 'Already paid', 'Release', 'Cancel']
        page.fill('#groups .editrow input[id^="chg-"]', '350.00')
        page.click('#groups .editrow button:has-text("Save") >> nth=0')
        page.wait_for_selector(mine)
        open_row(mine)
        assert page.locator('#groups .bill.more .acts > button').all_inner_texts() == ['Undo', 'Change']
        page.locator('#groups .bill.more button:has-text("Change")').click()
        page.wait_for_selector('#groups .editrow')
        # part of it on a card: Undo waits, and says why
        page.fill('#groups .form.charge input[id$="-amt"]', '50.00')
        page.click('#groups .form.charge button:has-text("Charge it")')
        page.wait_for_selector('.group.bucket')
        open_row(mine)
        assert page.locator('#groups .bill.more .acts > button:has-text("Undo")').is_disabled()
        assert 'undo that charge' in page.inner_text('#groups .bill.more .acts')
        page.locator('.group.bucket .bill.line:has-text("Charged") button:has-text("Undo")').first.click()
        page.wait_for_selector('#groups .bill.more .acts > button:has-text("Undo"):enabled')
        page.locator('#groups .bill.more button:has-text("Undo")').click()
        page.wait_for_function('s => document.getElementById("strip").innerText === s', arg=strip0)

        # the page search in the tab row: filters the payday list in place and lists every matching open row
        assert page.is_visible('#pageSearch')
        total = page.locator('#groups .bill:visible').count()
        page.fill('#pageSearch', 'mortgage')
        page.wait_for_selector('#findCard:not([hidden]) #findResults td >> text=Mortgage')
        shown = page.locator('#groups .bill:visible')
        assert 0 < shown.count() < total and all('Mortgage' in t for t in shown.all_inner_texts())
        page.press('#pageSearch', 'Escape')
        page.wait_for_selector('#findCard', state='hidden')
        assert page.locator('#groups .bill:visible').count() == total
        page.goto(h + '/rules')
        page.wait_for_selector('#pageSearch', state='visible')
        page.goto(h + '/settings')
        page.wait_for_load_state('networkidle')
        assert not page.is_visible('#pageSearch')     # nothing to search there

        # Plan: a what-if gives a verdict; an expected item is saved
        page.goto(h + '/plan')
        page.fill('#wiWhat', 'Car repair')
        page.fill('#wiAmt', '100000.00')
        page.fill('#wiDate', '2029-03-20')
        page.click('#wiForm button[type=submit]')
        page.wait_for_selector('#wiResult .verdict')
        assert page.inner_text('#wiResult .verdict b').startswith('No.')
        assert page.locator('#wiChart svg').count() == 1
        page.fill('#exWhat', 'Refund')
        page.fill('#exAmt', '40.00')
        page.fill('#exDate', '2029-03-25')
        page.select_option('#exDir', 'in')
        page.click('#exForm button[type=submit]')
        page.wait_for_selector('#exList >> text=Refund')
        # it opens on Plan and on Bills with the same editor (D-140); money out can go on a card
        page.click('#exList button:has-text("Change…")')
        words = page.locator('#exList .editrow > .acts button').all_inner_texts()
        assert words == ['Save', 'Already received', 'Won’t come in', 'Cancel']
        page.fill('#exList input[id^="exa-"]', '45.00')
        page.select_option('#exList select[id^="ext-"]', 'out')
        page.click('#exList button:has-text("Save")')
        page.wait_for_selector('#exList >> text=Money out $45.00')
        page.goto(h + '/bills')
        line = '#groups .bill.line:has(.name:text-is("Refund"))'
        page.wait_for_selector(line)
        page.click(line + ' button:has-text("Change…")')
        words = page.locator('#groups .editrow > .acts button').all_inner_texts()
        assert words == ['Save', 'Already paid', 'Release', 'Cancel']
        page.click('#groups .editrow button:has-text("Release")')
        page.wait_for_selector(line, state='detached')
        page.click('#undoToast button:has-text("Undo")')                 # back from the Trash
        page.wait_for_selector(line)
        page.click(line + ' button:has-text("Change…")')
        page.fill('#groups .form.charge input[id$="-amt"]', '20.00')
        page.click('#groups .form.charge button:has-text("Charge it")')
        page.wait_for_selector('.group.bucket .name:text-is("Refund")')
        page.wait_for_selector('#groups .bill.compact:has(.name:text-is("Refund")):has-text("$25.00")')
        assert page.locator(line + ':has-text("Expected")').count() == 0
        # a bucket of more than three items folds into a count and a total (D-141); a search still looks inside
        assert page.locator('.bucketfold').count() == 0
        page.evaluate('''async () => {
            const d = JSON.parse(document.getElementById('page-data').textContent), url = '/api/h/' + d.hid;
            const led = await (await fetch(url + '/ledger')).json();
            const row = led.rows.find((r) => r.name === 'Refund' && r.state === 'open' && !r.charge);
            for (let i = 0; i < 4; i++) {
              const r = await fetch(url + '/rows/' + row.id + '/charge', {method: 'POST', body: JSON.stringify(
                {card: led.credit_cards[0].id, amount: 100}),
                headers: {'Content-Type': 'application/json', 'X-CSRF-Token': d.csrf}});
              if (!r.ok) throw new Error(await r.text());
            } }''')
        page.goto(h + '/bills')
        page.wait_for_selector('.bucketfold:has-text("5 items on"):has-text("$24.00")')
        inside = page.locator('.group.bucket .bill.line')
        assert inside.count() == 0
        page.fill('#pageSearch', 'refund')
        inside.nth(4).wait_for()
        page.press('#pageSearch', 'Escape')
        inside.first.wait_for(state='detached')
        page.click('.bucketfold button:has-text("Show")')
        assert inside.count() == 5
        page.goto(h + '/bills')                                          # remembered in this browser
        page.wait_for_selector('.bucketfold button:has-text("Hide")')
        assert inside.count() == 5

        # Bill setup: "Every 3 months" is Monthly with every N filled in (D-099); the saved item says so and edits back
        page.goto(h + '/series')
        page.wait_for_selector('#seriesList table')
        page.click('#newBtn')                                # the form opens in its own window (D-133)
        page.fill('#sName', 'Trash pickup')
        page.fill('#sAmount', '75.00')
        page.select_option('#sCadence', 'monthly:3')
        assert page.input_value('#sInterval') == '3' and page.is_visible('#sCadenceHint')
        page.fill('#sStart', '2031-12-01')
        page.click('#sSave')
        page.wait_for_selector('#seriesList tr:has-text("Trash pickup") >> text=Every 3 months')
        page.click('#seriesList tr:has-text("Trash pickup") >> text=Edit')
        assert page.input_value('#sCadence') == 'monthly:3'
        page.fill('#sInterval', '4')                         # no choice of its own: plain Monthly, every 4
        assert page.input_value('#sCadence') == 'monthly' and page.is_visible('#sCadenceHint')
        page.click('#sMore > summary')
        page.click('#sPartAdd')                              # a breakdown (D-118): the total says what is left
        page.locator('#sParts .part-row').nth(0).locator('.part-name').fill('Bins')
        page.locator('#sParts .part-row').nth(0).locator('.part-amount').fill('50')
        assert 'left to assign' in page.inner_text('#sPartsSum')
        page.click('#sPartAdd')                              # a new part starts with what is left
        assert page.locator('#sParts .part-row').nth(1).locator('.part-amount').input_value() == '25.00'
        page.locator('#sParts .part-row').nth(1).locator('.part-name').fill('Recycling')
        assert 'all assigned' in page.inner_text('#sPartsSum')
        page.click('#sSave')
        page.wait_for_selector('#seriesList tr:has-text("Trash pickup") >> text=Every 4 months')
        page.wait_for_selector('#seriesList tr:has-text("Trash pickup") .parts-line >> text=Recycling $25.00')
        # a sinking fund (D-125): offered for an every-4-months item, started with what is saved, shown on Goals
        page.click('#seriesList tr:has-text("Trash pickup") >> text=Edit')
        page.wait_for_selector('#sFundBox:not([hidden])')
        page.check('#sFund')
        page.fill('#sFundOpening', '20')
        # the preview reads the form as typed: its first row (Dec 2031) is past the forecast
        page.wait_for_selector('#sFundPreview:not([hidden]) >> text=No date falls within the forecast yet')
        page.click('#sSave')
        page.wait_for_selector('text=Saved. Future rows were updated.')
        page.goto(h + '/goals')
        page.wait_for_selector('#fundList .goalrow:has-text("Trash pickup") >> text=Set aside in checking')
        assert '$20 in the fund; no cost coming up' in page.inner_text('#fundList')   # its first row is in 2031
        page.click('#fundList .goalrow:has-text("Trash pickup") >> text=Give back…')
        page.fill('#fundList input', '5')
        page.click('#fundList >> text=Give back to spending')
        page.wait_for_selector('#fundList >> text=$15 in the fund')
        page.goto(h + '/series')
        page.wait_for_selector('#seriesList tr:has-text("Trash pickup")')
        page.click('#seriesList tr:has-text("Trash pickup") >> text=Delete')
        page.click('#seriesList tr:has-text("Trash pickup") >> text=Delete future rows too?')
        page.wait_for_selector('#seriesList tr:has-text("Trash pickup")', state='detached')

        # Goals: the list loads and a first goal is saved and shown
        page.goto(h + '/goals')
        page.wait_for_selector('#goalList >> text=No goals yet')
        page.select_option('#gKind', 'savings')
        page.fill('#gName', 'Car fund')
        page.fill('#gTarget', '2000.00')
        page.click('#goalForm button[type=submit]')
        page.wait_for_selector('#goalList .goalrow >> text=Car fund')

        # Investments (D-128): an account added today is no gain; the figure says so and the chart marks it
        page.goto(h + '/investments')
        for name, bal, on in (('Savings', '1000.00', date.today() - timedelta(days=400)),
                              ('Retirement', '50000.00', None)):
            page.fill('#iName', name)
            page.fill('#iBal', bal)
            if on:
                page.fill('#iAsOf', on.isoformat())
            page.click('#iSave')
            page.wait_for_selector('#invTable >> text=' + name)
        page.wait_for_selector('#invKpis >> text=Leaves out 1 account added')
        assert 'Since the start\n$0.00\n' in page.inner_text('#invKpis')          # not +$50,000
        assert page.locator('#invChart circle.mark').count() == 1
        assert 'A dot marks an account added or emptied' in page.inner_text('#invNote')

        # starter rules (D-094): a preview, then one button adds them to the end of the list
        page.goto(h + '/rules')
        page.click('#packPreview')
        page.wait_for_selector('#packResult >> text=Would add')
        page.click('#packApply')
        page.wait_for_selector('#packResult .msg.ok >> text=Added')
        page.wait_for_selector('#ruleList td >> text=Groceries')
        page.click('#packPreview')
        page.wait_for_selector('#packResult >> text=Nothing to add')

        # theme toggle switches between light and dark
        first = page.evaluate('getComputedStyle(document.body).backgroundColor')
        page.click('.menu > summary')                   # the toggle is in the account menu
        page.click('#theme')
        assert page.evaluate('document.documentElement.dataset.theme') in ('light', 'dark')
        assert page.evaluate('getComputedStyle(document.body).backgroundColor') != first
        page.click('#theme')
        assert page.evaluate('getComputedStyle(document.body).backgroundColor') == first

        # phone width: no horizontal page scroll on any tab
        phone = browser.new_page(viewport={'width': 360, 'height': 780})
        phone.context.add_cookies(page.context.cookies())
        watch(phone, 'phone')
        for tab in TABS:
            phone.goto(h + '/' + tab)
            phone.wait_for_load_state('networkidle')
            wide = phone.evaluate('document.documentElement.scrollWidth - window.innerWidth')
            assert wide <= 1, (tab, wide)
        # Bills on a phone (D-130): the amount of a line that is not a bill ends at the same edge as the bills' amounts;
        # the moves to cards are one note after the ending balance, outside the amounts column
        phone.goto(h + '/bills')
        phone.wait_for_selector('#groups .bill.line')
        edges = phone.evaluate('''() => [...document.querySelectorAll('#groups .bill:is(.line, .compact) .right')]
            .map((x) => Math.round(x.getBoundingClientRect().right))''')
        assert len(set(edges)) == 1, edges
        assert phone.locator('#groups .gfoot + .cardmoves li').count() > 0
        assert phone.locator('#groups .bill .name:text-matches("^Move to ")').count() == 0
        # "low" only for a dip the opening and ending balances do not show, or one under the cushion
        # (a low under the cushion is coloured)
        pointless = phone.evaluate('''() => {
            const cents = (t) => Math.round(parseFloat(t.replace(/[^0-9.-]/g, '')) * 100);
            return [...document.querySelectorAll('#groups .ghead .bal')].filter((b) => {
                if (b.children.length < 2) return false;
                const low = b.children[1];
                return !low.matches('.warn, .bad') && cents(low.textContent) >= cents(b.children[0].textContent);
            }).map((b) => b.textContent); }''')
        assert pointless == []

        # two-factor sign-in (D-095): set up from the key the page shows, then sign in with password and code
        from hbudget.core import totp
        other = browser.new_page(viewport={'width': 360, 'height': 780})   # a second sign-in of the same user
        watch(other, 'second session')
        other.goto(base + '/login')
        other.fill('#username', 'admin')
        other.fill('#password', PASSWORD)
        other.click('button[type=submit]')
        other.wait_for_url('**/h/**')
        page.goto(base + '/account/2fa')
        page.fill('#startPass', PASSWORD)
        page.click('button:has-text("Set up two-factor sign-in")')
        page.wait_for_selector('.qr svg')
        secret = page.inner_text('#totpKey').replace(' ', '')
        page.fill('#code', totp.code_at(secret, time.time()))
        page.click('button:has-text("Turn on two-factor sign-in")')
        page.wait_for_selector('#recoveryCodes')
        assert len(page.inner_text('#recoveryCodes').split()) == 10
        # a new member is a new way in: the page asks for a code and tries again (the first answer is a 403)
        page.goto(h + '/members')
        page.fill('#mUser', 'pat')
        page.fill('#mPass', PASSWORD)
        page.once('dialog', lambda d: d.accept(totp.code_at(secret, time.time() + 30)))
        page.click('#addForm button[type=submit]')
        page.wait_for_selector('#memberList >> text=pat')
        asked = [x for x in problems if ('/members' in x and '403' in x) or 'status of 403' in x]
        assert asked, problems
        for x in asked:
            problems.remove(x)
        import sqlite3
        db = sqlite3.connect(data / 'hbudget.db')            # each code works once: forget the step just used
        db.execute('UPDATE users SET totp_last_step = NULL')
        db.commit()
        # a generated password is shown once, to copy (D-117)
        page.fill('#mUser', 'kai')
        page.check('#mGen')
        assert page.is_disabled('#mPass')
        page.once('dialog', lambda d: d.accept(totp.code_at(secret, time.time())))
        page.click('#addForm button[type=submit]')
        page.wait_for_selector('#mMadePass')
        assert len(page.inner_text('#mMadePass')) == 23 and page.is_enabled('#mPass')
        for x in [x for x in problems if ('/members' in x and '403' in x) or 'status of 403' in x]:
            problems.remove(x)
        db.execute('UPDATE users SET totp_last_step = NULL')
        db.commit()
        db.close()
        other.goto(h + '/bills')                         # the other session was signed out
        assert other.url.endswith('/login')
        other.fill('#username', 'admin')
        other.fill('#password', PASSWORD)
        other.click('button[type=submit]')
        other.wait_for_selector('#code')
        assert other.url.endswith('/login/code')
        wide = other.evaluate('document.documentElement.scrollWidth - window.innerWidth')
        assert wide <= 1, ('login/code', wide)
        other.fill('#code', totp.code_at(secret, time.time()))
        other.click('button[type=submit]')
        other.wait_for_load_state('networkidle')
        assert '/h/' in other.url
        other.goto(base + '/account/2fa')
        wide = other.evaluate('document.documentElement.scrollWidth - window.innerWidth')
        assert wide <= 1, ('account/2fa', wide)
        browser.close()
    assert not problems, '\n'.join(problems)
