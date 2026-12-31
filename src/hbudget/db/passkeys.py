"""Passkeys (D-143): the public keys people sign in with, and the one-time questions sent to their devices.

The checking of signatures is in hbudget.web.passkeys. Times are UTC; functions take `now` so tests control the clock.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from .connection import transaction

__all__ = ['CHALLENGE_MINUTES', 'MAX_NAME', 'MAX_PASSKEYS', 'Passkey', 'add', 'any_for', 'ask', 'clean_name', 'counts',
           'find', 'handle', 'mine', 'remove', 'remove_all', 'take', 'used']

CHALLENGE_MINUTES = 5
MAX_WAITING = 1000        # sign-ins begun and not finished, over all visitors: the oldest make room
MAX_PASSKEYS = 20         # per user
MAX_NAME = 60


@dataclass(frozen=True, slots=True)
class Passkey:
    id: int
    user_id: int
    credential_id: bytes
    credential: bytes          # the authenticator's credential data: its id and public key
    rp_id: str
    name: str
    sign_count: int
    created_at: str
    last_used_at: str | None


def _now(now: datetime | None) -> datetime:
    return (now or datetime.now(UTC)).astimezone(UTC)


def _iso(d: datetime) -> str:
    return d.isoformat(timespec='seconds')


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _passkey(r: sqlite3.Row) -> Passkey:
    return Passkey(r['id'], r['user_id'], bytes(r['credential_id']), bytes(r['credential']), r['rp_id'], r['name'],
                   r['sign_count'], r['created_at'], r['last_used_at'])


def clean_name(name: str) -> str:
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in name).split())[:MAX_NAME] or 'Passkey'


def handle(conn: sqlite3.Connection, user_id: int) -> bytes:
    """The random id authenticators know this user by, made the first time it is needed."""
    with transaction(conn, immediate=True):
        conn.execute('UPDATE users SET passkey_handle = ? WHERE id = ? AND passkey_handle IS NULL',
                     (secrets.token_bytes(32), user_id))
        row = conn.execute('SELECT passkey_handle FROM users WHERE id = ?', (user_id,)).fetchone()
    if row is None:
        raise KeyError(user_id)
    return bytes(row[0])


def mine(conn: sqlite3.Connection, user_id: int) -> list[Passkey]:
    return [_passkey(r) for r in conn.execute('SELECT * FROM passkeys WHERE user_id = ? ORDER BY id', (user_id,))]


def counts(conn: sqlite3.Connection) -> dict[int, int]:
    """How many passkeys each user has (the Admin page)."""
    return {r[0]: r[1] for r in conn.execute('SELECT user_id, COUNT(*) FROM passkeys GROUP BY user_id')}


def any_for(conn: sqlite3.Connection, rp_id: str) -> bool:
    return conn.execute('SELECT 1 FROM passkeys WHERE rp_id = ? LIMIT 1', (rp_id,)).fetchone() is not None


def find(conn: sqlite3.Connection, credential_id: bytes, rp_id: str) -> Passkey | None:
    row = conn.execute('SELECT * FROM passkeys WHERE credential_id = ? AND rp_id = ?',
                       (credential_id, rp_id)).fetchone()
    return _passkey(row) if row else None


def add(conn: sqlite3.Connection, user_id: int, *, credential_id: bytes, credential: bytes, rp_id: str, name: str,
        sign_count: int, now: datetime | None = None) -> int:
    with transaction(conn, immediate=True):
        have = conn.execute('SELECT COUNT(*) FROM passkeys WHERE user_id = ?', (user_id,)).fetchone()[0]
        if have >= MAX_PASSKEYS:
            raise ValueError('You have %d passkeys already. Remove one first.' % have)
        try:
            cur = conn.execute('INSERT INTO passkeys (user_id, credential_id, credential, rp_id, name, sign_count, '
                               'created_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
                               (user_id, credential_id, credential, rp_id, clean_name(name), sign_count,
                                _iso(_now(now))))
        except sqlite3.IntegrityError:
            raise ValueError('That passkey is here already.') from None
    assert cur.lastrowid is not None
    return cur.lastrowid


def used(conn: sqlite3.Connection, passkey_id: int, sign_count: int, *, now: datetime | None = None) -> bool:
    """Record a sign-in. False, and nothing recorded, when the device's counter did not go up: a copy of the key may
    be in use. Synced passkeys have no counter (always 0)."""
    with transaction(conn):
        cur = conn.execute('UPDATE passkeys SET sign_count = ?, last_used_at = ? WHERE id = ? AND '
                           '((sign_count = 0 AND ? = 0) OR sign_count < ?)',
                           (sign_count, _iso(_now(now)), passkey_id, sign_count, sign_count))
        return cur.rowcount == 1


def remove(conn: sqlite3.Connection, user_id: int, passkey_id: int) -> bool:
    with transaction(conn):
        return conn.execute('DELETE FROM passkeys WHERE id = ? AND user_id = ?', (passkey_id, user_id)).rowcount == 1


def remove_all(conn: sqlite3.Connection, user_id: int) -> int:
    with transaction(conn):
        conn.execute('DELETE FROM passkey_challenges WHERE user_id = ?', (user_id,))
        return conn.execute('DELETE FROM passkeys WHERE user_id = ?', (user_id,)).rowcount


# ---------------------------------------------------------------- questions waiting for an answer
def ask(conn: sqlite3.Connection, state: dict[str, Any], *, user_id: int | None = None, session: str | None = None,
        now: datetime | None = None) -> str:
    """Keep the state of a question and return the token that finds it again. Adding a passkey: `user_id`, and the
    token is the `session` that gave the password. Signing in: neither; the token goes in a cookie."""
    token = session or secrets.token_urlsafe(32)
    t = _now(now)
    with transaction(conn, immediate=True):
        conn.execute('DELETE FROM passkey_challenges WHERE expires_at <= ? OR token_hash = ?', (_iso(t), _hash(token)))
        if user_id is None:
            conn.execute('DELETE FROM passkey_challenges WHERE token_hash IN (SELECT token_hash FROM '
                         'passkey_challenges WHERE user_id IS NULL ORDER BY expires_at DESC, rowid DESC '
                         'LIMIT -1 OFFSET ?)',
                         (MAX_WAITING - 1,))
        conn.execute('INSERT INTO passkey_challenges (token_hash, user_id, state_json, expires_at) VALUES (?, ?, ?, ?)',
                     (_hash(token), user_id, json.dumps(state), _iso(t + timedelta(minutes=CHALLENGE_MINUTES))))
    return token


def take(conn: sqlite3.Connection, token: str | None, *, user_id: int | None = None,
         now: datetime | None = None) -> dict[str, Any] | None:
    """The state of a live question, once: it is gone afterwards, whatever the answer was."""
    if not token:
        return None
    with transaction(conn, immediate=True):
        row = conn.execute('SELECT user_id, state_json, expires_at FROM passkey_challenges WHERE token_hash = ?',
                           (_hash(token),)).fetchone()
        conn.execute('DELETE FROM passkey_challenges WHERE token_hash = ?', (_hash(token),))
    if row is None or row['user_id'] != user_id or datetime.fromisoformat(row['expires_at']) <= _now(now):
        return None
    state: dict[str, Any] = json.loads(row['state_json'])
    return state
