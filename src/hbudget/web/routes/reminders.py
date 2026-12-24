"""Bill reminders (D-131): More > Reminders, where each member says when and where to be reminded, and the background
job that sends. Loaded only with HBUDGET_REMINDERS on; settings belong to the member, not to the household."""
from __future__ import annotations

import logging
import re
import time
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from hbudget.core import reminders as core
from hbudget.db import connection, repo
from hbudget.db import reminders as rdb
from hbudget.db.plaid import seal, unseal
from hbudget.io import notify
from hbudget.web.deps import ApiError, Member, Viewer, member
from hbudget.web.routes.pages import _page

log = logging.getLogger('hbudget')
router = APIRouter()
api = APIRouter(prefix='/api/h/{hid}/reminders')

RETRY_AFTER = timedelta(hours=1)     # a destination that failed is tried again this much later
TEST_EVERY = timedelta(seconds=10)
CODES_A_DAY = 10                     # confirmation e-mails one user can cause


def channels(settings: Any, vapid: str) -> dict[str, notify.Channel]:
    """Every way to send, by kind. E-mail is there only when the server has a mail server configured."""
    out: dict[str, notify.Channel] = {'push': notify.Push(vapid), 'discord': notify.Discord()}
    if settings.smtp_host:
        out['email'] = notify.Email(settings.smtp_host, settings.smtp_port, settings.smtp_security,
                                    settings.smtp_from or '', settings.smtp_user, settings.smtp_password)
    return out


def vapid_key(conn: Any, key: bytes) -> str:
    """This server's push identity, made on first use and kept sealed. A changed secret key means a new one, and
    devices have to turn notifications on again."""
    sealed = repo.get_setting(conn, rdb.VAPID_SETTING)
    if sealed:
        try:
            return unseal(key, sealed, rdb.VAPID_AAD)
        except ValueError:
            log.warning('The push key cannot be read with this secret key: made a new one. Devices must turn '
                        'notifications on again under More > Reminders.')
    raw = notify.new_vapid_key()
    repo.set_setting(conn, rdb.VAPID_SETTING, seal(key, raw, rdb.VAPID_AAD))
    return raw


def _note(settings: Any, hid: int, title: str, body: str) -> notify.Note:
    path = '/h/%d/bills' % hid
    return notify.Note(title, body, path, settings.public_url.rstrip('/') + path if settings.public_url else None)


def _send(state: Any, conn: Any, d: rdb.Destination, note: notify.Note, now: datetime | None = None) -> str:
    """Send and record how it went. Returns '' or the problem in plain words."""
    error, gone = '', False
    channel = state.reminder_channels.get(d.kind)
    try:
        if channel is None:
            raise notify.NotifyError('This server no longer has this way of sending set up.')
        channel.send(rdb.config(state.reminder_key, d), note)
    except notify.NotifyError as e:
        error, gone = e.message, e.gone
    except ValueError:
        error = 'The saved address cannot be read any more. Remove it and add it again.'
    except Exception as e:          # an unforeseen failure must not stop the others, nor put an address in the log
        log.error('reminder to destination %d failed: %s', d.id, type(e).__name__)
        error = 'Sending failed on the server.'
    rdb.tried(conn, d.id, error, gone, now)
    return error


def look(app: Any, now: datetime | None = None) -> int:
    """Send what is due now: for each member with a destination, once their hour has come, the bills not yet
    mentioned there. Returns how many messages went out."""
    now = now or datetime.now(UTC)
    state, sent = app.state, 0
    conn = connection.connect(state.settings.db_path)
    try:
        rdb.purge(conn, now)
        budgets: dict[int, Any] = {}
        for hid, uid in rdb.audience(conn):
            w = rdb.when(conn, hid, uid) or rdb.When()
            local = now.astimezone(_zone(w.tz))
            if local.hour < w.hour:
                continue
            if hid not in budgets:
                budgets[hid] = repo.load_budget(conn, hid)
            items = core.pick(budgets[hid], local.date(), w.prefs)
            if not items:
                continue
            for d in rdb.destinations(conn, hid, uid):
                if d.gone or not d.confirmed or (d.last_error and d.last_try_at
                                                 and datetime.fromisoformat(d.last_try_at) > now - RETRY_AFTER):
                    continue
                fresh = rdb.claim(conn, d.id, items, now)
                if not fresh:
                    continue
                if _send(state, conn, d, _note(state.settings, hid, *core.message(fresh)), now):
                    rdb.unclaim(conn, d.id, fresh)
                else:
                    sent += 1
    finally:
        conn.close()
    return sent


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):       # ZoneInfoNotFoundError is a KeyError
        return ZoneInfo('UTC')


# ---------------------------------------------------------------- the page's calls

class WhenIn(BaseModel):
    days_before: int = Field(ge=0, le=core.MAX_DAYS_BEFORE)
    due_day: bool
    late: bool
    handled: bool
    hour: int = Field(ge=0, le=23)
    tz: str = Field(max_length=64)


class PushIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)
    label: str = Field(default='', max_length=60)


class EmailIn(BaseModel):
    address: str = Field(max_length=254)


class CodeIn(BaseModel):
    code: str = Field(max_length=12)


class DiscordIn(BaseModel):
    url: str = Field(max_length=400)


def _state(request: Request, m: Member) -> dict[str, Any]:
    w = rdb.when(m.conn, m.hid, m.user_id)
    p = (w or rdb.When()).prefs
    s = request.app.state
    return {'when': {'days_before': p.days_before, 'due_day': p.due_day, 'late': p.late, 'handled': p.handled,
                     'hour': (w or rdb.When()).hour, 'tz': w.tz if w else None},
            'destinations': [{'id': d.id, 'kind': d.kind, 'label': d.label, 'confirmed': d.confirmed,
                              'last_ok_at': d.last_ok_at, 'problem': d.last_error or None}
                             for d in rdb.destinations(m.conn, m.hid, m.user_id)],
            'push_key': s.reminder_push_key, 'email': 'email' in s.reminder_channels}


def _audit(m: Member, action: str, kind: str) -> None:
    repo.audit(m.conn, household_id=m.hid, user_id=m.user_id, action=action, detail={'kind': kind})


def _add(request: Request, m: Member, kind: str, label: str, config: Mapping[str, str], *,
         confirm: bool = False) -> tuple[rdb.Destination, str | None]:
    try:
        did, code = rdb.add(m.conn, request.app.state.reminder_key, m.hid, m.user_id, kind, label, config,
                            confirm=confirm)
    except ValueError as e:
        raise ApiError(400, 'validation', str(e)) from None
    d = rdb.get(m.conn, m.hid, m.user_id, did)
    assert d is not None
    return d, code


def _first(request: Request, m: Member, d: rdb.Destination, title: str, body: str) -> None:
    """The first message proves the address works; when it cannot be sent, nothing is kept."""
    problem = _send(request.app.state, m.conn, d, _note(request.app.state.settings, m.hid, title, body))
    if problem:
        rdb.remove(m.conn, m.hid, m.user_id, d.id)
        raise ApiError(502, 'notify', problem)
    _audit(m, 'reminders.add', d.kind)


def _checked(make: Any, *args: str) -> dict[str, str]:
    try:
        out: dict[str, str] = make(*args)
    except ValueError as e:
        raise ApiError(400, 'validation', str(e)) from None
    return out


HELLO = ('Bill reminders are on', 'This is where Hearthfund will remind you.')


@api.get('')
def get_reminders(request: Request, m: Viewer) -> dict[str, Any]:
    return _state(request, m)


@api.put('/when')
def put_when(request: Request, m: Viewer, body: WhenIn) -> dict[str, Any]:
    if _zone(body.tz).key != body.tz:
        raise ApiError(400, 'validation', 'The server does not know the time zone %s.' % body.tz[:40])
    rdb.set_when(m.conn, m.hid, m.user_id, rdb.When(
        core.Prefs(body.days_before, body.due_day, body.late, body.handled), body.hour, body.tz))
    return _state(request, m)


@api.post('/push')
def add_push(request: Request, m: Viewer, body: PushIn) -> dict[str, Any]:
    config = _checked(notify.push_config, body.endpoint, body.p256dh, body.auth)
    label = re.sub(r'[^A-Za-z0-9 .()-]', '', body.label).strip() or 'This device'
    d, _ = _add(request, m, 'push', label, config)
    _first(request, m, d, *HELLO)
    return _state(request, m)


@api.post('/discord')
def add_discord(request: Request, m: Viewer, body: DiscordIn) -> dict[str, Any]:
    config = _checked(notify.discord_config, body.url)
    d, _ = _add(request, m, 'discord', 'Discord channel (webhook …%s)' % config['id'][-4:], config)
    _first(request, m, d, *HELLO)
    return _state(request, m)


@api.post('/email')
def add_email(request: Request, m: Viewer, body: EmailIn) -> dict[str, Any]:
    """The address gets a code first: a typing mistake must not send the household's bills to a stranger."""
    s = request.app.state
    if 'email' not in s.reminder_channels:
        raise ApiError(400, 'validation', 'This server has no mail server set up (HBUDGET_SMTP_HOST).')
    config = _checked(notify.email_config, body.address)
    with s.cache_lock:
        day = [t for t in s.reminder_codes.get(m.user_id, []) if t > time.monotonic() - 24 * 3600]
        if len(day) >= CODES_A_DAY:
            raise ApiError(429, 'too_many', 'Too many codes sent today. Try again tomorrow.')
        s.reminder_codes[m.user_id] = [*day, time.monotonic()]
    d, code = _add(request, m, 'email', config['to'], config, confirm=True)
    problem = _send(s, m.conn, d, notify.Note('Your Hearthfund code', (
        'Someone wants to send bill reminders to this address. To allow it, enter this code under More > Reminders '
        'within %d minutes: %s\n\nIf it was not you, ignore this message.') % (rdb.CODE_MINUTES, code), '/'))
    if problem:
        rdb.remove(m.conn, m.hid, m.user_id, d.id)
        raise ApiError(502, 'notify', problem)
    return _state(request, m)


@api.post('/{did}/confirm')
def confirm_email(request: Request, m: Viewer, did: int, body: CodeIn) -> dict[str, Any]:
    if not rdb.confirm(m.conn, request.app.state.reminder_key, m.hid, m.user_id, did, body.code.strip()):
        raise ApiError(400, 'code', 'That code is wrong or too old. Add the address again for a new one.')
    _audit(m, 'reminders.add', 'email')
    return _state(request, m)


def _mine(m: Member, did: int) -> rdb.Destination:
    d = rdb.get(m.conn, m.hid, m.user_id, did)
    if d is None:
        raise ApiError(404, 'not_found', 'Not found.')
    return d


@api.post('/{did}/test')
def send_test(request: Request, m: Viewer, did: int) -> dict[str, Any]:
    d = _mine(m, did)
    if not d.confirmed:
        raise ApiError(400, 'code', 'Enter the code sent to this address first.')
    if d.last_try_at and datetime.fromisoformat(d.last_try_at) > datetime.now(UTC) - TEST_EVERY:
        raise ApiError(429, 'too_many', 'Wait a few seconds before the next test.')
    problem = _send(request.app.state, m.conn, d, _note(request.app.state.settings, m.hid, 'Test reminder',
                                                        'Bill reminders reach you here.'))
    if problem:
        raise ApiError(502, 'notify', problem)
    return _state(request, m)


@api.delete('/{did}')
def remove(request: Request, m: Viewer, did: int) -> dict[str, Any]:
    d = _mine(m, did)
    rdb.remove(m.conn, m.hid, m.user_id, did)
    _audit(m, 'reminders.remove', d.kind)
    return _state(request, m)


@router.get('/h/{hid}/reminders', response_class=HTMLResponse)
def reminders_page(request: Request, m: Member = Depends(member('viewer'))) -> Response:  # noqa: B008
    return _page(request, m, 'reminders')
