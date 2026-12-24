"""Storage for bill reminders (migration 0032, D-131). No network here."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from hbudget.core.reminders import Prefs, Reminder

from .connection import transaction
from .plaid import seal, unseal

MAX_DESTINATIONS = 10            # per member and household
CODE_MINUTES = 30
CODE_TRIES = 5
KEEP_SENT_DAYS = 60
VAPID_SETTING = 'reminders_vapid'
VAPID_AAD = 'vapid'


def reminder_key(secret_key: str) -> bytes:
    """The AES-256 key for destinations, derived from the server's secret key (HMAC-SHA256 as the KDF)."""
    return hmac.new(secret_key.encode('utf-8'), b'hbudget reminder destination v1', hashlib.sha256).digest()


@dataclass(frozen=True, slots=True)
class When:
    prefs: Prefs = field(default_factory=Prefs)
    hour: int = 8
    tz: str = 'UTC'


@dataclass(frozen=True, slots=True)
class Destination:
    id: int
    hid: int
    user_id: int
    kind: str
    label: str
    sealed: str
    confirmed: bool
    last_try_at: str | None
    last_ok_at: str | None
    last_error: str
    gone: bool


def _now(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).isoformat(timespec='seconds')


def _aad(hid: int, user_id: int) -> str:
    return 'reminder:%d:%d' % (hid, user_id)


# ---------------------------------------------------------------- when

def when(conn: sqlite3.Connection, hid: int, user_id: int) -> When | None:
    r = conn.execute('SELECT * FROM reminder_prefs WHERE household_id = ? AND user_id = ?', (hid, user_id)).fetchone()
    return When(Prefs(r['days_before'], bool(r['due_day']), bool(r['late']), bool(r['handled'])), r['hour'],
                r['tz']) if r else None


def set_when(conn: sqlite3.Connection, hid: int, user_id: int, w: When) -> None:
    p = w.prefs
    with transaction(conn):
        conn.execute('INSERT INTO reminder_prefs (household_id, user_id, days_before, due_day, late, handled, hour, '
                     'tz) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (household_id, user_id) DO UPDATE SET '
                     'days_before = excluded.days_before, due_day = excluded.due_day, late = excluded.late, '
                     'handled = excluded.handled, hour = excluded.hour, tz = excluded.tz',
                     (hid, user_id, p.days_before, int(p.due_day), int(p.late), int(p.handled), w.hour, w.tz))


# ---------------------------------------------------------------- where

def _destination(r: sqlite3.Row) -> Destination:
    return Destination(r['id'], r['household_id'], r['user_id'], r['kind'], r['label'], r['config_sealed'],
                       r['code_hash'] is None, r['last_try_at'], r['last_ok_at'], r['last_error'], bool(r['gone']))


def destinations(conn: sqlite3.Connection, hid: int, user_id: int) -> list[Destination]:
    return [_destination(r) for r in conn.execute(
        'SELECT * FROM reminder_destinations WHERE household_id = ? AND user_id = ? ORDER BY id', (hid, user_id))]


def get(conn: sqlite3.Connection, hid: int, user_id: int, did: int) -> Destination | None:
    r = conn.execute('SELECT * FROM reminder_destinations WHERE household_id = ? AND user_id = ? AND id = ?',
                     (hid, user_id, did)).fetchone()
    return _destination(r) if r else None


def _fingerprint(key: bytes, kind: str, config: Mapping[str, str]) -> str:
    where = {'push': 'endpoint', 'email': 'to', 'discord': 'id'}[kind]
    return hmac.new(key, ('%s\0%s' % (kind, config[where].lower() if kind == 'email' else config[where])).encode(),
                    hashlib.sha256).hexdigest()


def _code_hash(key: bytes, did_fp: str, code: str) -> str:
    return hmac.new(key, ('code\0%s\0%s' % (did_fp, code)).encode(), hashlib.sha256).hexdigest()


def add(conn: sqlite3.Connection, key: bytes, hid: int, user_id: int, kind: str, label: str,
        config: Mapping[str, str], *, confirm: bool = False, now: datetime | None = None) -> tuple[int, str | None]:
    """Store a destination; the same address again replaces the old entry. With `confirm` it stays silent until
    the returned 6-digit code is typed in. Raises ValueError when the member has too many."""
    now = now or datetime.now(UTC)
    fp = _fingerprint(key, kind, config)
    code = '%06d' % secrets.randbelow(10 ** 6) if confirm else None
    sealed = seal(key, json.dumps(dict(config)), _aad(hid, user_id))
    with transaction(conn, immediate=True):
        n = conn.execute('SELECT COUNT(*) FROM reminder_destinations WHERE household_id = ? AND user_id = ? AND '
                         'fingerprint != ?', (hid, user_id, fp)).fetchone()[0]
        if n >= MAX_DESTINATIONS:
            raise ValueError('That is the most reminders can go to (%d). Remove one first.' % MAX_DESTINATIONS)
        r = conn.execute(
            'INSERT INTO reminder_destinations (household_id, user_id, kind, label, fingerprint, config_sealed, '
            'created_at, code_hash, code_expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) '
            'ON CONFLICT (household_id, user_id, fingerprint) DO UPDATE SET label = excluded.label, '
            "config_sealed = excluded.config_sealed, gone = 0, last_error = '', last_try_at = NULL, "
            'code_hash = excluded.code_hash, code_expires_at = excluded.code_expires_at, code_tries = 0 RETURNING id',
            (hid, user_id, kind, label, fp, sealed, _now(now), _code_hash(key, fp, code) if code else None,
             _now(now + timedelta(minutes=CODE_MINUTES)) if code else None)).fetchone()
    return int(r[0]), code


def confirm(conn: sqlite3.Connection, key: bytes, hid: int, user_id: int, did: int, code: str,
            now: datetime | None = None) -> bool:
    with transaction(conn, immediate=True):
        r = conn.execute('SELECT * FROM reminder_destinations WHERE household_id = ? AND user_id = ? AND id = ?',
                         (hid, user_id, did)).fetchone()
        if r is None or r['code_hash'] is None:
            return r is not None
        if r['code_tries'] >= CODE_TRIES or r['code_expires_at'] < _now(now):
            return False
        ok = hmac.compare_digest(r['code_hash'], _code_hash(key, r['fingerprint'], code))
        conn.execute('UPDATE reminder_destinations SET code_hash = NULL WHERE id = ?' if ok else
                     'UPDATE reminder_destinations SET code_tries = code_tries + 1 WHERE id = ?', (did,))
        return ok


def remove(conn: sqlite3.Connection, hid: int, user_id: int, did: int) -> bool:
    with transaction(conn):
        return conn.execute('DELETE FROM reminder_destinations WHERE household_id = ? AND user_id = ? AND id = ?',
                            (hid, user_id, did)).rowcount == 1


def config(key: bytes, d: Destination) -> dict[str, str]:
    """Raises ValueError when it was sealed with another secret key."""
    out: dict[str, str] = json.loads(unseal(key, d.sealed, _aad(d.hid, d.user_id)))
    return out


def tried(conn: sqlite3.Connection, did: int, error: str = '', gone: bool = False, now: datetime | None = None) -> None:
    with transaction(conn):
        conn.execute("UPDATE reminder_destinations SET last_try_at = ?, last_error = ?, gone = ?, "
                     "last_ok_at = CASE WHEN ? = '' THEN ? ELSE last_ok_at END WHERE id = ?",
                     (_now(now), error, int(gone), error, _now(now), did))


# ---------------------------------------------------------------- the background job

def audience(conn: sqlite3.Connection) -> list[tuple[int, int]]:
    """(household, user) of every member with a working destination; disabled users are left out."""
    return [(r[0], r[1]) for r in conn.execute(
        'SELECT DISTINCT d.household_id, d.user_id FROM reminder_destinations d JOIN users u ON u.id = d.user_id '
        'WHERE u.disabled = 0 AND d.gone = 0 AND d.code_hash IS NULL ORDER BY 1, 2')]


def claim(conn: sqlite3.Connection, did: int, items: Iterable[Reminder], now: datetime | None = None) -> list[Reminder]:
    """Mark the reminders as sent to this destination and return those that were not yet: claimed before sending,
    so a restart or a second process never sends the same one twice."""
    with transaction(conn, immediate=True):
        return [i for i in items if conn.execute(
            'INSERT INTO reminder_sent (destination_id, row_id, due, stage, sent_at) VALUES (?, ?, ?, ?, ?) '
            'ON CONFLICT DO NOTHING', (did, i.row_id, i.due.isoformat(), i.stage.value, _now(now))).rowcount == 1]


def unclaim(conn: sqlite3.Connection, did: int, items: Iterable[Reminder]) -> None:
    with transaction(conn):
        for i in items:
            conn.execute('DELETE FROM reminder_sent WHERE destination_id = ? AND row_id = ? AND due = ? AND stage = ?',
                         (did, i.row_id, i.due.isoformat(), i.stage.value))


def purge(conn: sqlite3.Connection, now: datetime | None = None) -> None:
    old = (now or datetime.now(UTC)) - timedelta(days=KEEP_SENT_DAYS)
    with transaction(conn):
        conn.execute('DELETE FROM reminder_sent WHERE sent_at < ?', (_now(old),))
