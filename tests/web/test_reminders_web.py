"""Bill reminders end to end with fake channels (D-131): off by default, each member's own destinations, what the
background job sends and when, failures, and that nothing secret is shown or left behind."""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from factories import row
from hbudget.db import connection, repo
from hbudget.io import notify
from hbudget.web.app import create_app
from hbudget.web.config import ConfigError, Settings
from hbudget.web.routes import reminders
from webhelpers import TODAY, Client, add_user, login, make_settings, page_csrf

# a browser subscription (keys from RFC 8291, appendix A) and a made-up webhook
ENDPOINT = 'https://fcm.googleapis.com/fcm/send/abc'
P256DH = 'BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4'
AUTH = 'BTBZMqHH6r4Tts7J_aSIgg'
HOOK = 'https://discord.com/api/webhooks/123456789012345678/' + 'a' * 68
NOON = datetime(TODAY.year, TODAY.month, TODAY.day, 12, tzinfo=UTC)
WHEN = {'days_before': 3, 'due_day': True, 'late': True, 'handled': False, 'hour': 8, 'tz': 'UTC'}


class Fake:
    def __init__(self) -> None:
        self.sent: list[tuple[dict[str, str], notify.Note]] = []
        self.fail: Exception | None = None

    def send(self, config: dict[str, str], note: notify.Note) -> None:
        if self.fail:
            raise self.fail
        self.sent.append((config, note))


@pytest.fixture
def app(tmp_path: Path):  # type: ignore[no-untyped-def]
    a = create_app(make_settings(tmp_path, reminders=True, public_url='https://budget.example'))
    a.state.clock = lambda: TODAY
    a.state.reminder_channels = {k: Fake() for k in ('push', 'discord', 'email')}
    yield a
    a.state.stop.set()


def bills(tmp: Path, hid: int, *rows: Any) -> None:
    conn = connection.connect(tmp / 'hbudget.db')
    b = repo.load_budget(conn, hid)
    repo.save_budget(conn, hid, replace(b, rows=rows), user_id=None, action='test')
    conn.close()


def discord(c: Client) -> Any:
    r = c.api('POST', '/reminders/discord', {'url': HOOK})
    assert r.status_code == 200, r.text
    return r.json()


def days(n: int) -> Any:
    return TODAY + timedelta(days=n)


def test_off_by_default(tmp_path: Path):
    code = ("import sys; from pathlib import Path; from hbudget.web.app import create_app; "
            "from hbudget.web.config import Settings; a = create_app(Settings(data_dir=Path(sys.argv[1]))); "
            "a.state.stop.set(); sys.exit(any(m in sys.modules for m in ('hbudget.io.notify', 'cryptography')))")
    assert subprocess.run([sys.executable, '-c', code, str(tmp_path / 'd')], check=False).returncode == 0
    a = create_app(make_settings(tmp_path))
    with Client(a, base_url='http://testserver') as c:
        from webhelpers import setup_admin
        setup_admin(c, tmp_path)
        assert c.get('/h/1/reminders').status_code == 404
        more = c.get('/h/1/more').text
        assert 'Reminders' not in more and 'nothing leaves it' in more
    a.state.stop.set()


def test_settings():
    env = {'HBUDGET_REMINDERS': '1', 'HBUDGET_SMTP_HOST': 'm.example', 'HBUDGET_SMTP_FROM': 'Me <me@example.com>'}
    s = Settings.from_env(env)
    assert s.reminders and s.smtp_port == 587 and s.smtp_security == 'starttls'
    assert Settings.from_env({**env, 'HBUDGET_SMTP_SECURITY': 'tls'}).smtp_port == 465
    assert Settings.from_env({**env, 'HBUDGET_REMINDERS': '0'}).smtp_host is None
    for bad in ({'HBUDGET_SMTP_FROM': ''}, {'HBUDGET_SMTP_USER': 'x'}, {'HBUDGET_SMTP_SECURITY': 'ssl'},
                {'HBUDGET_SMTP_USER': 'x', 'HBUDGET_SMTP_PASSWORD': 'y', 'HBUDGET_SMTP_SECURITY': 'none'}):
        with pytest.raises(ConfigError):
            Settings.from_env({**env, **bad})


def test_page_and_member_only(app, admin: Client, tmp_path: Path):
    page = admin.get('/h/%d/reminders' % admin.hid)
    assert page.status_code == 200 and 'Notify this device' in page.text and 'nothing leaves it' not in page.text
    assert 'aria-current="page">Reminders' in page.text
    discord(admin)
    add_user(tmp_path, admin.hid, 'vera', 'viewer')
    add_user(tmp_path, admin.hid, 'otto', None)
    v = login(app, 'vera')
    v.hid, v.csrf = admin.hid, page_csrf(v, '/h/%d/bills' % admin.hid)
    did = admin.api('GET', '/reminders').json()['destinations'][0]['id']
    assert v.api('GET', '/reminders').json()['destinations'] == []           # another member's are not shown
    assert v.api('DELETE', '/reminders/%d' % did).status_code == 404
    assert v.api('POST', '/reminders/%d/test' % did).status_code == 404
    o = login(app, 'otto')
    assert o.get('/api/h/%d/reminders' % admin.hid).status_code == 404


def test_each_bill_once_per_stage_after_the_hour(app, admin: Client, tmp_path: Path):
    fake = app.state.reminder_channels['discord']
    assert discord(admin)['destinations'][0]['label'].endswith('5678)') and fake.sent.pop()[1].title
    assert admin.api('PUT', '/reminders/when', WHEN).status_code == 200
    bills(tmp_path, admin.hid, row('w', 'Water', 1000, days(3)), row('p', 'Power', 1000, days(2)))
    assert reminders.look(app, NOON.replace(hour=7)) == 0                    # not before 8
    assert reminders.look(app, NOON) == 1 and reminders.look(app, NOON) == 0
    note = fake.sent.pop()[1]
    assert note.body.startswith('Coming up: Power (') and 'Water' in note.body
    assert note.link == 'https://budget.example/h/%d/bills' % admin.hid
    assert reminders.look(app, NOON + timedelta(days=1)) == 0
    assert reminders.look(app, NOON + timedelta(days=2)) == 1 and fake.sent.pop()[1].body == 'Due today: Power'
    bills(tmp_path, admin.hid, row('w', 'Water', 1000, days(3)))             # Power was paid: it is not late
    assert reminders.look(app, NOON + timedelta(days=3)) == 1 and fake.sent.pop()[1].body == 'Due today: Water'
    assert reminders.look(app, NOON + timedelta(days=4)) == 1 and 'Not marked paid: Water' in fake.sent.pop()[1].body
    assert reminders.look(app, NOON + timedelta(days=5)) == 0


def test_the_members_time_zone_decides_the_day_and_hour(app, admin: Client, tmp_path: Path):
    discord(admin)
    west = {**WHEN, 'tz': 'America/Los_Angeles', 'days_before': 0}
    assert admin.api('PUT', '/reminders/when', west).status_code == 200
    bills(tmp_path, admin.hid, row('w', 'Water', 1000, TODAY))
    assert reminders.look(app, NOON) == 0                                    # 4 AM there
    assert reminders.look(app, NOON.replace(hour=2) + timedelta(days=1)) == 1        # 6 PM there, still that day
    for bad in ({'tz': 'Mars/Base'}, {'tz': '../etc/passwd'}, {'hour': 24}, {'days_before': 15}):
        assert admin.api('PUT', '/reminders/when', {**WHEN, **bad}).status_code == 400


def test_a_failure_is_shown_and_tried_again_later(app, admin: Client, tmp_path: Path):
    fake = app.state.reminder_channels['discord']
    discord(admin)
    bills(tmp_path, admin.hid, row('w', 'Water', 1000, TODAY))
    fake.sent.clear()
    fake.fail = notify.NotifyError('No luck.')
    assert reminders.look(app, NOON) == 0
    assert admin.api('GET', '/reminders').json()['destinations'][0]['problem'] == 'No luck.'
    fake.fail = None
    assert reminders.look(app, NOON + timedelta(minutes=10)) == 0            # not hammered
    assert reminders.look(app, NOON + timedelta(minutes=61)) == 1
    assert admin.api('GET', '/reminders').json()['destinations'][0]['problem'] is None
    bills(tmp_path, admin.hid, row('x', 'Gas', 1000, TODAY))
    fake.fail = notify.NotifyError('Gone.', gone=True)
    assert reminders.look(app, NOON + timedelta(hours=3)) == 0
    fake.fail = None
    assert reminders.look(app, NOON + timedelta(hours=6)) == 0               # a dead address is left alone


def test_leaving_or_being_disabled_stops_reminders(app, admin: Client, tmp_path: Path):
    add_user(tmp_path, admin.hid, 'vera', 'viewer')
    v = login(app, 'vera')
    v.hid, v.csrf = admin.hid, page_csrf(v, '/h/%d/bills' % admin.hid)
    discord(v)
    bills(tmp_path, admin.hid, row('w', 'Water', 1000, TODAY))
    conn = connection.connect(tmp_path / 'hbudget.db')
    uid = conn.execute("SELECT id FROM users WHERE username = 'vera'").fetchone()[0]
    conn.execute('UPDATE users SET disabled = 1 WHERE id = ?', (uid,))
    conn.commit()
    assert reminders.look(app, NOON) == 0
    conn.execute('UPDATE users SET disabled = 0 WHERE id = ?', (uid,))
    conn.commit()
    repo.remove_member(conn, admin.hid, uid)
    assert conn.execute('SELECT COUNT(*) FROM reminder_destinations').fetchone()[0] == 0
    conn.close()


def test_push_is_checked_and_an_address_that_fails_is_not_kept(app, admin: Client, tmp_path: Path):
    body = {'endpoint': ENDPOINT, 'p256dh': P256DH, 'auth': AUTH, 'label': 'Chrome on Android<b>'}
    r = admin.api('POST', '/reminders/push', body)
    assert r.status_code == 200 and r.json()['destinations'][0]['label'] == 'Chrome on Androidb'
    assert len(admin.api('POST', '/reminders/push', body).json()['destinations']) == 1       # the same device again
    assert admin.api('POST', '/reminders/push', {**body, 'endpoint': 'https://192.168.0.1/x'}).status_code == 400
    raw = b''.join(p.read_bytes() for p in tmp_path.glob('hbudget.db*'))
    assert ENDPOINT.encode() not in raw                                      # stored sealed
    app.state.reminder_channels['discord'].fail = notify.NotifyError('No such webhook.', gone=True)
    r = admin.api('POST', '/reminders/discord', {'url': HOOK})
    assert r.status_code == 502 and r.json()['message'] == 'No such webhook.'
    assert len(admin.api('GET', '/reminders').json()['destinations']) == 1


def test_email_needs_its_code(app, admin: Client, tmp_path: Path):
    fake = app.state.reminder_channels['email']
    bills(tmp_path, admin.hid, row('w', 'Water', 1000, TODAY))
    d = admin.api('POST', '/reminders/email', {'address': 'me@example.com'}).json()['destinations'][0]
    code = re.search(r': (\d{6})\n', fake.sent.pop()[1].body).group(1)       # type: ignore[union-attr]
    assert not d['confirmed'] and reminders.look(app, NOON) == 0
    assert admin.api('POST', '/reminders/%d/test' % d['id']).status_code == 400
    wrong = '%06d' % ((int(code) + 1) % 10 ** 6)
    for _ in range(5):
        assert admin.api('POST', '/reminders/%d/confirm' % d['id'], {'code': wrong}).status_code == 400
    assert admin.api('POST', '/reminders/%d/confirm' % d['id'], {'code': code}).status_code == 400   # too many tries
    admin.api('POST', '/reminders/email', {'address': 'me@example.com'})
    code = re.search(r': (\d{6})\n', fake.sent.pop()[1].body).group(1)       # type: ignore[union-attr]
    assert admin.api('POST', '/reminders/%d/confirm' % d['id'], {'code': code}).json()['destinations'][0]['confirmed']
    assert reminders.look(app, NOON) == 1 and fake.sent.pop()[1].body == 'Due today: Water'
    for _ in range(8):
        assert admin.api('POST', '/reminders/email', {'address': 'me@example.com'}).status_code == 200
    assert admin.api('POST', '/reminders/email', {'address': 'me@example.com'}).status_code == 429


def test_the_push_key_is_kept_and_replaced_with_a_new_secret_key(tmp_path: Path):
    def key(secret: str) -> str:
        a = create_app(make_settings(tmp_path, reminders=True, secret_key=secret))
        a.state.stop.set()
        return str(a.state.reminder_push_key)
    first = key('one')
    assert key('one') == first and key('two') != first


def test_service_worker_shows_and_opens_only_this_app(app, admin: Client):
    sw = admin.get('/sw.js').text
    assert "addEventListener('push'" in sw and r'/^\/h\/\d+\/bills$/.test(d.path)' in sw
