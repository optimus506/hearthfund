"""Which theme each user has chosen, and the ones they made (D-135). What a theme may hold: hbudget.web.theme."""
from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from .connection import transaction

MAX_THEMES = 20
MOTIONS = ('moving', 'still', 'off')


def listing(conn: sqlite3.Connection, user_id: int) -> list[tuple[int, dict[str, Any]]]:
    rows = conn.execute('SELECT id, doc FROM user_themes WHERE user_id = ? ORDER BY id', (user_id,))
    return [(r['id'], json.loads(r['doc'])) for r in rows]


def get(conn: sqlite3.Connection, user_id: int, theme_id: int) -> dict[str, Any] | None:
    r = conn.execute('SELECT doc FROM user_themes WHERE id = ? AND user_id = ?', (theme_id, user_id)).fetchone()
    return json.loads(r['doc']) if r else None


def choose(conn: sqlite3.Connection, user_id: int, theme: str | None) -> None:
    with transaction(conn):
        conn.execute('UPDATE users SET theme = ? WHERE id = ?', (theme, user_id))


def set_motion(conn: sqlite3.Connection, user_id: int, motion: str) -> None:
    with transaction(conn):
        conn.execute('UPDATE users SET scene_motion = ? WHERE id = ?', (motion, user_id))


def save(conn: sqlite3.Connection, user_id: int, doc: dict[str, Any], theme_id: int | None = None) -> int | None:
    """Store a theme and choose it; its id. None: no such theme of this user. ValueError: they have too many."""
    now = datetime.now(UTC).isoformat(timespec='seconds')
    with transaction(conn, immediate=True):
        if theme_id is None:
            n = conn.execute('SELECT COUNT(*) FROM user_themes WHERE user_id = ?', (user_id,)).fetchone()[0]
            if n >= MAX_THEMES:
                raise ValueError('You have %d themes, the most there can be. Delete one first.' % MAX_THEMES)
            theme_id = conn.execute('INSERT INTO user_themes (user_id, doc, created_at, updated_at) VALUES '
                                    '(?, ?, ?, ?)', (user_id, json.dumps(doc), now, now)).lastrowid
            assert theme_id is not None
        elif not conn.execute('UPDATE user_themes SET doc = ?, updated_at = ? WHERE id = ? AND user_id = ?',
                              (json.dumps(doc), now, theme_id, user_id)).rowcount:
            return None
        conn.execute('UPDATE users SET theme = ? WHERE id = ?', ('my:%d' % theme_id, user_id))
    return theme_id


def delete(conn: sqlite3.Connection, user_id: int, theme_id: int) -> bool:
    """Delete one of the user's themes; when it was the chosen one, they are back on the app's own look."""
    with transaction(conn):
        conn.execute('UPDATE users SET theme = NULL WHERE id = ? AND theme = ?', (user_id, 'my:%d' % theme_id))
        return bool(conn.execute('DELETE FROM user_themes WHERE id = ? AND user_id = ?',
                                 (theme_id, user_id)).rowcount)
