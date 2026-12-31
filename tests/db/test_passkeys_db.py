"""Stored passkeys and the one-time questions (D-143)."""
from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from dbfactory import PW

from hbudget.db import passkeys, users

NOW = datetime(2029, 3, 1, 12, 0, tzinfo=UTC)


def put(conn: sqlite3.Connection, uid: int, n: int) -> int:
    return passkeys.add(conn, uid, credential_id=b'id%d' % n, credential=b'key', rp_id='budget.example.com',
                        name='Phone', sign_count=0, now=NOW)


def test_a_question_is_answered_once_and_in_time(conn: sqlite3.Connection) -> None:
    uid = users.create_user(conn, 'sam', PW)
    token = passkeys.ask(conn, {'challenge': 'x'}, now=NOW)
    assert passkeys.take(conn, token, now=NOW) == {'challenge': 'x'} and passkeys.take(conn, token, now=NOW) is None
    late = passkeys.ask(conn, {}, now=NOW)
    assert passkeys.take(conn, late, now=NOW + timedelta(minutes=passkeys.CHALLENGE_MINUTES)) is None
    # a question for adding one is not a question for signing in
    passkeys.ask(conn, {}, user_id=uid, session='s', now=NOW)
    assert passkeys.take(conn, 's', now=NOW) is None and passkeys.take(conn, None) is None


def test_waiting_sign_ins_are_capped(conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(passkeys, 'MAX_WAITING', 3)
    uid = users.create_user(conn, 'sam', PW)
    passkeys.ask(conn, {}, user_id=uid, session='s', now=NOW)
    tokens = [passkeys.ask(conn, {'n': n}, now=NOW) for n in range(5)]
    assert [passkeys.take(conn, t, now=NOW) for t in tokens] == [None, None, {'n': 2}, {'n': 3}, {'n': 4}]
    assert passkeys.take(conn, 's', user_id=uid, now=NOW) == {}         # adding one is not pushed out
    passkeys.ask(conn, {}, now=NOW)
    users.purge(conn, now=NOW + timedelta(hours=1))
    assert conn.execute('SELECT COUNT(*) FROM passkey_challenges').fetchone()[0] == 0


def test_limits_names_and_counters(conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    uid = users.create_user(conn, 'sam', PW)
    assert passkeys.handle(conn, uid) == passkeys.handle(conn, uid) and len(passkeys.handle(conn, uid)) == 32
    with pytest.raises(KeyError):
        passkeys.handle(conn, 999)
    a = put(conn, uid, 1)
    with pytest.raises(ValueError, match='already'):
        put(conn, uid, 1)
    monkeypatch.setattr(passkeys, 'MAX_PASSKEYS', 1)
    with pytest.raises(ValueError, match='Remove one first'):
        put(conn, uid, 2)
    assert passkeys.clean_name(' \n') == 'Passkey' and len(passkeys.clean_name('x' * 99)) == passkeys.MAX_NAME
    assert passkeys.used(conn, a, 0) and passkeys.used(conn, a, 0)      # synced: no counter
    assert passkeys.used(conn, a, 7) and not passkeys.used(conn, a, 7) and not passkeys.used(conn, a, 0)
    conn.execute('DELETE FROM users WHERE id = ?', (uid,))
    assert not passkeys.any_for(conn, 'budget.example.com')
