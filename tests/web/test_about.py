"""The About page and the license (D-136): open to everyone, linked from every page, and the same license everywhere."""
from __future__ import annotations

import hashlib
import tomllib
from pathlib import Path

from fastapi.testclient import TestClient

from hbudget import SOURCE_URL
from webhelpers import Client

ROOT = Path(__file__).resolve().parents[2]


def test_about_is_open_to_everyone_and_offers_the_source(app, admin: Client) -> None:  # type: ignore[no-untyped-def]
    with TestClient(app, base_url='http://testserver') as c:
        r = c.get('/about', follow_redirects=False)
        assert r.status_code == 200 and 'href="%s"' % SOURCE_URL in r.text
        assert 'GNU Affero General Public License, version 3' in r.text and 'no warranty' in r.text
        assert 'href="/about"' in c.get('/login').text
    for path in ('/account', '/h/%d/bills' % admin.hid):
        page = admin.get(path).text
        assert 'href="/about"' in page and '© 2026 Hearthfund contributors' in page


def test_the_license_is_the_same_everywhere() -> None:
    # the official text, unchanged: the privacy scan relies on it to skip the names in this file
    assert hashlib.sha256((ROOT / 'LICENSE').read_bytes()).hexdigest() == \
        '0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0'
    assert tomllib.loads((ROOT / 'pyproject.toml').read_text())['project']['license'] == 'AGPL-3.0-only'
    assert 'image.licenses="AGPL-3.0-only"' in (ROOT / 'Dockerfile').read_text()
