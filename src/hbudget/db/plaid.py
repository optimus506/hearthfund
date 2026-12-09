"""Storage for the optional Plaid connection (migration 0010, docs/PLAID.md). No network here."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from .connection import transaction

ROLES = ('bank', 'card', 'ignore')
AUTO_SYNC = ('off', 'daily')


# ---------------------------------------------------------------- sealing the access token

def token_key(secret_key: str) -> bytes:
    """The AES-256 key for access tokens, derived from the server's secret key (HMAC-SHA256 as the KDF)."""
    return hmac.new(secret_key.encode('utf-8'), b'hbudget plaid access token v1', hashlib.sha256).digest()


def seal(key: bytes, plaintext: str, aad: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, plaintext.encode('utf-8'), aad.encode('utf-8'))
    return 'v1:' + base64.b64encode(nonce + ct).decode('ascii')


def unseal(key: bytes, sealed: str, aad: str) -> str:
    """Raises ValueError when the token was sealed with another key (a new secret key) or was changed."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not sealed.startswith('v1:'):
        raise ValueError('unknown token format')
    raw = base64.b64decode(sealed[3:])
    try:
        return AESGCM(key).decrypt(raw[:12], raw[12:], aad.encode('utf-8')).decode('utf-8')
    except InvalidTag:
        raise ValueError('the bank connection cannot be read with this server\'s secret key') from None


def aad(hid: int, item_id: str) -> str:
    return '%d:%s' % (hid, item_id)


# ---------------------------------------------------------------- values

@dataclass(frozen=True, slots=True)
class Item:
    item_id: str
    institution: str
    token_sealed: str
    cursor: str | None
    linked_at: str
    linked_by: str | None
    last_sync_at: str | None
    last_error: str
    last_refresh_at: str | None = None
    liabilities: bool = False        # the owner turned Plaid Liabilities on for this bank (migration 0021)
    liabilities_note: str = ''       # why the last try did not work, in plain words


@dataclass(frozen=True, slots=True)
class Account:
    account_id: str
    item_id: str
    name: str
    mask: str
    type: str
    subtype: str
    role: str
    current: int | None
    tracks: str | None = None        # the investment account whose balance this one keeps (migration 0018)
    tracking: bool = False
    debt: str | None = None          # the debt whose balance this one keeps (migration 0020)
    liability: dict[str, Any] | None = None   # apr_bp, minimum, next_due, statement_balance (migration 0021)
    credit_limit: int | None = None  # credit accounts: the bank's limit and available credit (migration 0024)
    available: int | None = None
    balances_at: str | None = None   # when the balances were read (UTC, ISO)
    limit_kept: bool = False         # the debt it keeps takes its credit limit from the bank (D-116)


@dataclass(frozen=True, slots=True)
class StoredTxn:
    plaid_id: str
    account_id: str
    txn_id: str | None
    posted: date
    authorized: date | None
    amount: int
    description: str


def _now(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).isoformat(timespec='seconds')


# ---------------------------------------------------------------- household switch

def enabled(conn: sqlite3.Connection, hid: int) -> bool:
    return conn.execute('SELECT 1 FROM plaid_households WHERE household_id = ?', (hid,)).fetchone() is not None


def enable(conn: sqlite3.Connection, hid: int, by: str | None) -> None:
    with transaction(conn):
        conn.execute('INSERT INTO plaid_households (household_id, enabled_at, enabled_by) VALUES (?, ?, ?) '
                     'ON CONFLICT (household_id) DO NOTHING', (hid, _now(), by))


def disable(conn: sqlite3.Connection, hid: int) -> None:
    """Forget everything Plaid-related for the household. The postings already stored in the history stay."""
    with transaction(conn):
        for table in ('plaid_pending', 'plaid_txns', 'plaid_accounts', 'plaid_items', 'plaid_households'):
            conn.execute('DELETE FROM %s WHERE household_id = ?' % table, (hid,))  # noqa: S608 - constant names


def auto_sync(conn: sqlite3.Connection, hid: int) -> str:
    r = conn.execute('SELECT auto_sync FROM plaid_households WHERE household_id = ?', (hid,)).fetchone()
    return str(r[0]) if r else 'off'


def set_auto_sync(conn: sqlite3.Connection, hid: int, value: str) -> None:
    if value not in AUTO_SYNC:
        raise ValueError(value)
    with transaction(conn):
        conn.execute('UPDATE plaid_households SET auto_sync = ? WHERE household_id = ?', (value, hid))


def auto_households(conn: sqlite3.Connection) -> list[int]:
    return [r[0] for r in conn.execute("SELECT household_id FROM plaid_households WHERE auto_sync = 'daily' "
                                       'ORDER BY household_id')]


def claim(conn: sqlite3.Connection, hid: int, item_id: str, older_than: datetime, now: datetime | None = None) -> bool:
    """Mark the item as syncing now unless it synced after `older_than`: True = this caller syncs it. One atomic
    update, so a restart or a second server process never syncs the same bank twice in a day."""
    with transaction(conn):
        return conn.execute('UPDATE plaid_items SET last_sync_at = ? WHERE household_id = ? AND item_id = ? AND '
                            '(last_sync_at IS NULL OR last_sync_at < ?)',
                            (_now(now), hid, item_id, _now(older_than))).rowcount == 1


def forget_history(conn: sqlite3.Connection, hid: int) -> None:
    """For a wipe: the next sync starts over from the history Plaid keeps; links and roles stay."""
    with transaction(conn):
        conn.execute('DELETE FROM plaid_txns WHERE household_id = ?', (hid,))
        conn.execute('DELETE FROM plaid_pending WHERE household_id = ?', (hid,))
        conn.execute('UPDATE plaid_items SET cursor = NULL WHERE household_id = ?', (hid,))


# ---------------------------------------------------------------- items and accounts

def _item(r: sqlite3.Row) -> Item:
    return Item(r['item_id'], r['institution'], r['token_sealed'], r['cursor'], r['linked_at'], r['linked_by'],
                r['last_sync_at'], r['last_error'], r['last_refresh_at'], bool(r['liabilities']),
                r['liabilities_note'])


def items(conn: sqlite3.Connection, hid: int) -> list[Item]:
    rows = conn.execute('SELECT * FROM plaid_items WHERE household_id = ? ORDER BY linked_at, item_id', (hid,))
    return [_item(r) for r in rows]


def get_item(conn: sqlite3.Connection, hid: int, item_id: str) -> Item | None:
    r = conn.execute('SELECT * FROM plaid_items WHERE household_id = ? AND item_id = ?', (hid, item_id)).fetchone()
    return _item(r) if r else None


def add_item(conn: sqlite3.Connection, hid: int, item_id: str, institution: str, token_sealed: str,
             by: str | None) -> None:
    with transaction(conn):
        conn.execute('INSERT INTO plaid_items (household_id, item_id, institution, token_sealed, linked_at, linked_by) '
                     'VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (household_id, item_id) DO UPDATE SET '
                     'token_sealed = excluded.token_sealed, institution = excluded.institution, last_error = \'\'',
                     (hid, item_id, institution[:80], token_sealed, _now(), by))


def remove_item(conn: sqlite3.Connection, hid: int, item_id: str) -> None:
    with transaction(conn):
        ids = [r[0] for r in conn.execute('SELECT account_id FROM plaid_accounts WHERE household_id = ? AND '
                                          'item_id = ?', (hid, item_id))]
        conn.executemany('DELETE FROM plaid_txns WHERE household_id = ? AND account_id = ?', [(hid, a) for a in ids])
        conn.executemany('DELETE FROM plaid_pending WHERE household_id = ? AND account_id = ?',
                         [(hid, a) for a in ids])
        conn.execute('DELETE FROM plaid_items WHERE household_id = ? AND item_id = ?', (hid, item_id))


def save_sync(conn: sqlite3.Connection, hid: int, item_id: str, cursor: str | None, error: str = '',
              now: datetime | None = None) -> None:
    with transaction(conn):
        conn.execute('UPDATE plaid_items SET cursor = COALESCE(?, cursor), last_sync_at = ?, last_error = ? '
                     'WHERE household_id = ? AND item_id = ?', (cursor, _now(now), error[:300], hid, item_id))


def claim_refresh(conn: sqlite3.Connection, hid: int, item_id: str, older_than: datetime,
                  now: datetime | None = None) -> bool:
    """Take the bank's turn for an on-demand refresh: true, and the time is noted, when the last one was before
    `older_than` (or never). One statement, so two requests at once cannot both pay for one."""
    with transaction(conn):
        cur = conn.execute('UPDATE plaid_items SET last_refresh_at = ? WHERE household_id = ? AND item_id = ? AND '
                           '(last_refresh_at IS NULL OR last_refresh_at < ?)',
                           (_now(now), hid, item_id, _now(older_than)))
    return cur.rowcount == 1


def release_refresh(conn: sqlite3.Connection, hid: int, item_id: str, was: str | None) -> None:
    """The refresh did not happen (Plaid refused it): give the turn back, so the next try is not made to wait."""
    with transaction(conn):
        conn.execute('UPDATE plaid_items SET last_refresh_at = ? WHERE household_id = ? AND item_id = ?',
                     (was, hid, item_id))


def accounts(conn: sqlite3.Connection, hid: int) -> list[Account]:
    rows = conn.execute('SELECT * FROM plaid_accounts WHERE household_id = ? ORDER BY item_id, name, account_id',
                        (hid,))
    return [Account(r['account_id'], r['item_id'], r['name'], r['mask'], r['type'], r['subtype'], r['role'],
                    r['current'], r['tracks'], bool(r['tracking']), r['debt'],
                    json.loads(r['liability_json']) if r['liability_json'] else None, r['credit_limit'],
                    r['available'], r['balances_at'], bool(r['limit_kept'])) for r in rows]


def upsert_accounts(conn: sqlite3.Connection, hid: int, item_id: str,
                    found: Iterable[tuple[str, str, str, str, str, int | None, int | None, int | None]],
                    roles: dict[str, str], now: datetime | None = None) -> None:
    """(account_id, name, mask, type, subtype, current, credit limit, available). A new account takes its role from
    `roles`; a known one keeps the role the household chose. The balances are noted as read `now`."""
    at = _now(now)
    with transaction(conn):
        for account_id, name, mask, typ, subtype, current, limit, available in found:
            conn.execute('INSERT INTO plaid_accounts (household_id, account_id, item_id, name, mask, type, subtype, '
                         'role, current, credit_limit, available, balances_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '
                         '?, ?) ON CONFLICT (household_id, account_id) DO UPDATE SET name = excluded.name, '
                         'mask = excluded.mask, current = excluded.current, credit_limit = excluded.credit_limit, '
                         'available = excluded.available, balances_at = excluded.balances_at',
                         (hid, account_id, item_id, name, mask, typ, subtype, roles.get(account_id, 'ignore'),
                          current, limit, available, at))


def set_role(conn: sqlite3.Connection, hid: int, account_id: str, role: str) -> bool:
    """One reconciled (bank) account per household: choosing another moves the role. False = no such account."""
    if role not in ROLES:
        raise ValueError(role)
    with transaction(conn):
        if conn.execute('SELECT 1 FROM plaid_accounts WHERE household_id = ? AND account_id = ?',
                        (hid, account_id)).fetchone() is None:
            return False
        if role == 'bank':
            conn.execute("UPDATE plaid_accounts SET role = 'ignore' WHERE household_id = ? AND role = 'bank'", (hid,))
        conn.execute('UPDATE plaid_accounts SET role = ? WHERE household_id = ? AND account_id = ?',
                     (role, hid, account_id))
    return True


def set_liabilities(conn: sqlite3.Connection, hid: int, item_id: str, on: bool) -> None:
    """Whether syncs ask this bank for rates, minimums and due dates. Off forgets what was read."""
    with transaction(conn):
        conn.execute("UPDATE plaid_items SET liabilities = ?, liabilities_note = '' WHERE household_id = ? AND "
                     'item_id = ?', (int(on), hid, item_id))
        if not on:
            conn.execute('UPDATE plaid_accounts SET liability_json = NULL WHERE household_id = ? AND item_id = ?',
                         (hid, item_id))


def save_liabilities(conn: sqlite3.Connection, hid: int, item_id: str, note: str,
                     by_account: dict[str, dict[str, Any]] | None = None) -> None:
    """What the bank sent per account (None: nothing came, keep what is there) and the note for the page."""
    with transaction(conn):
        conn.execute('UPDATE plaid_items SET liabilities_note = ? WHERE household_id = ? AND item_id = ?',
                     (note[:300], hid, item_id))
        for account_id, data in (by_account or {}).items():
            conn.execute('UPDATE plaid_accounts SET liability_json = ? WHERE household_id = ? AND item_id = ? AND '
                         'account_id = ?', (json.dumps(data, separators=(',', ':')), hid, item_id, account_id))


def set_debt(conn: sqlite3.Connection, hid: int, account_id: str, debt: str | None) -> None:
    """The debt whose balance each sync takes from this account (None: none). A debt has one keeper at most."""
    with transaction(conn):
        if debt is not None:
            conn.execute('UPDATE plaid_accounts SET debt = NULL, limit_kept = 0 WHERE household_id = ? AND debt = ?',
                         (hid, debt))
        conn.execute('UPDATE plaid_accounts SET debt = ?, limit_kept = 0 WHERE household_id = ? AND account_id = ?',
                     (debt, hid, account_id))


def keep_limit(conn: sqlite3.Connection, hid: int, debt: str, on: bool) -> None:
    """Whether the account that keeps this debt's balance also keeps its credit limit (D-116)."""
    with transaction(conn):
        conn.execute('UPDATE plaid_accounts SET limit_kept = ? WHERE household_id = ? AND debt = ?',
                     (int(on), hid, debt))


def set_tracking(conn: sqlite3.Connection, hid: int, account_id: str, on: bool, tracks: str | None = None) -> None:
    """Whether each sync notes this account's balance for an investment account. `tracks` names that account; left
    out, the one remembered from before stays."""
    with transaction(conn):
        conn.execute('UPDATE plaid_accounts SET tracking = ?, tracks = COALESCE(?, tracks) WHERE household_id = ? '
                     'AND account_id = ?', (int(on), tracks, hid, account_id))


# ---------------------------------------------------------------- transactions

def store_txns(conn: sqlite3.Connection, hid: int,
               txns: Iterable[tuple[str, str, date, date | None, int, str]]) -> list[str]:
    """(plaid_id, account_id, posted, authorized, amount, description) of posted transactions; returns the ids
    that were new (a repeat of a known id changes nothing)."""
    new = []
    for plaid_id, account_id, posted, authorized, amount, desc in txns:
        cur = conn.execute('INSERT INTO plaid_txns (household_id, plaid_id, account_id, posted, authorized, amount, '
                           'description) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (household_id, plaid_id) DO NOTHING',
                           (hid, plaid_id, account_id, posted.isoformat(),
                            authorized.isoformat() if authorized else None, amount, desc))
        if cur.rowcount:
            new.append(plaid_id)
    return new


def mark_removed(conn: sqlite3.Connection, hid: int, plaid_ids: Sequence[str]) -> list[str]:
    """Plaid withdrew these postings; returns the stored ids they had (txn_id) so the caller can say so."""
    out = []
    for pid in plaid_ids:
        r = conn.execute('SELECT txn_id FROM plaid_txns WHERE household_id = ? AND plaid_id = ? AND removed = 0',
                         (hid, pid)).fetchone()
        if r is not None:
            conn.execute('UPDATE plaid_txns SET removed = 1 WHERE household_id = ? AND plaid_id = ?', (hid, pid))
            out.append(r[0] or '')
    return out


def set_pending(conn: sqlite3.Connection, hid: int, pending: Iterable[tuple[str, str, date, int]],
                gone: Iterable[str], older_than: date | None = None) -> None:
    """Keep the pending transactions Plaid reported, (plaid_id, account_id, date, amount), and drop the ids that
    are no longer pending: withdrawn (Plaid does that when one posts) or reported as posted. Those dated before
    `older_than` go too, so one Plaid never withdrew does not stay for ever."""
    with transaction(conn):
        if older_than is not None:
            conn.execute('DELETE FROM plaid_pending WHERE household_id = ? AND posted < ?',
                         (hid, older_than.isoformat()))
        conn.executemany('DELETE FROM plaid_pending WHERE household_id = ? AND plaid_id = ?',
                         [(hid, pid) for pid in gone])
        conn.executemany('INSERT INTO plaid_pending (household_id, plaid_id, account_id, posted, amount) '
                         'VALUES (?, ?, ?, ?, ?) ON CONFLICT (household_id, plaid_id) DO UPDATE SET '
                         'account_id = excluded.account_id, posted = excluded.posted, amount = excluded.amount',
                         [(hid, pid, account_id, posted.isoformat(), amount)
                          for pid, account_id, posted, amount in pending])


def pending_amounts(conn: sqlite3.Connection, hid: int, account_id: str, since: date) -> list[int]:
    """Amounts (bank sign) of the account's pending transactions dated `since` or later; older ones are stale."""
    return [r[0] for r in conn.execute('SELECT amount FROM plaid_pending WHERE household_id = ? AND account_id = ? '
                                       'AND posted >= ? ORDER BY posted, plaid_id',
                                       (hid, account_id, since.isoformat()))]


def known(conn: sqlite3.Connection, hid: int, plaid_ids: Sequence[str]) -> int:
    return sum(1 for pid in plaid_ids if conn.execute(
        'SELECT 1 FROM plaid_txns WHERE household_id = ? AND plaid_id = ? AND removed = 0', (hid, pid)).fetchone())


def account_txns(conn: sqlite3.Connection, hid: int, account_id: str, since: date | None = None,
                 only: Sequence[str] | None = None, unassigned: bool = False) -> list[StoredTxn]:
    """An account's stored postings (not withdrawn), oldest first. `unassigned`: only those no upload has taken
    yet (no txn_id), which is what the next card upload brings in."""
    rows = conn.execute('SELECT * FROM plaid_txns WHERE household_id = ? AND account_id = ? AND removed = 0 '
                        'AND (? IS NULL OR posted >= ?) AND (? = 0 OR txn_id IS NULL) ORDER BY posted, plaid_id',
                        (hid, account_id, since and since.isoformat(), since and since.isoformat(),
                         int(unassigned))).fetchall()
    want = set(only) if only is not None else None
    return [StoredTxn(r['plaid_id'], r['account_id'], r['txn_id'], date.fromisoformat(r['posted']),
                      date.fromisoformat(r['authorized']) if r['authorized'] else None, r['amount'], r['description'])
            for r in rows if want is None or r['plaid_id'] in want]


CARD_DAYS = 3     # a card export may date a purchase this many days away from Plaid's posting (D-111)


def _words(text: str) -> set[str]:
    return set(re.findall(r'[a-z]{3,}', text.casefold()))


def _card_matches(conn: sqlite3.Connection, hid: int, t: StoredTxn,
                  claimed: set[str]) -> list[tuple[tuple[int, int, str], str]]:
    """File-upload card purchases that may be the posting `t`: the same amount, dated (by purchase or posting) within
    CARD_DAYS of Plaid's posted or authorized date, in a file that reaches the day the purchase was made (Plaid's
    authorized date, else up to CARD_DAYS before it posted: a later purchase is a new one), not taken by another
    Plaid posting. Each with a sort key: a word in common first, then the nearest date, then the id."""
    days = [t.posted] + ([t.authorized] if t.authorized else [])
    lo, hi = min(days) - timedelta(days=CARD_DAYS), max(days) + timedelta(days=CARD_DAYS)
    rows = conn.execute(
        'SELECT c.id, c.posted, c.purchased, c.description FROM card_txns c LEFT JOIN uploads u ON '
        'u.household_id = c.household_id AND u.id = c.first_upload_id WHERE c.household_id = ? AND c.amount = ? '
        "AND c.id NOT LIKE 'plaid:%' AND (c.posted BETWEEN ? AND ? OR c.purchased BETWEEN ? AND ?) "
        'AND (u.date_to IS NULL OR u.date_to >= ?)',
        (hid, t.amount, lo.isoformat(), hi.isoformat(), lo.isoformat(), hi.isoformat(),
         (t.authorized or t.posted - timedelta(days=CARD_DAYS)).isoformat())).fetchall()
    words = _words(t.description)
    out = []
    for r in rows:
        if r[0] in claimed:
            continue
        gap = min(abs((d - date.fromisoformat(x)).days) for d in days for x in (r[1], r[2]))
        if gap <= CARD_DAYS:
            out.append(((0 if words & _words(r[3]) else 1, gap, r[0]), r[0]))
    return out


def assign_ids(conn: sqlite3.Connection, hid: int, table: str, txns: Sequence[StoredTxn]) -> dict[str, str]:
    """The id each Plaid posting is stored under in `table` (bank_txns or card_txns). A posting the household
    already has from a file upload (same date and amount, not a Plaid id, not claimed by another Plaid posting)
    keeps that id, so nothing is counted twice; the rest become 'plaid:<id>'. Saved, so it never changes.
    A card export may carry the purchase date where Plaid has the posting date (D-111), so a card posting with no
    exact match takes the nearest file purchase of the same amount a few days away (_card_matches); pairs with a
    word in common and the nearest dates are settled first."""
    if table not in ('bank_txns', 'card_txns'):
        raise ValueError(table)
    out: dict[str, str] = {}
    claimed = {r[0] for r in conn.execute('SELECT txn_id FROM plaid_txns WHERE household_id = ? AND txn_id IS NOT '
                                          'NULL', (hid,))}

    def keep(t: StoredTxn, tid: str) -> None:
        claimed.add(tid)
        out[t.plaid_id] = tid
        conn.execute('UPDATE plaid_txns SET txn_id = ? WHERE household_id = ? AND plaid_id = ?', (tid, hid, t.plaid_id))

    todo = []
    for t in txns:
        if t.txn_id:
            out[t.plaid_id] = t.txn_id
            continue
        cands = [r[0] for r in conn.execute(
            "SELECT id FROM %s WHERE household_id = ? AND posted = ? AND amount = ? AND id NOT LIKE 'plaid:%%' "  # noqa: S608
            'ORDER BY id' % table, (hid, t.posted.isoformat(), t.amount))]
        tid = next((c for c in cands if c not in claimed), None)
        if tid is None:
            todo.append(t)
        else:
            keep(t, tid)
    if table == 'card_txns' and todo:
        pairs = sorted(((key, t.posted, t.plaid_id, tid) for t in todo
                        for key, tid in _card_matches(conn, hid, t, claimed)))
        by_id = {t.plaid_id: t for t in todo}
        for _, _, pid, tid in pairs:
            if pid not in out and tid not in claimed:
                keep(by_id[pid], tid)
    for t in todo:
        if t.plaid_id not in out:
            keep(t, 'plaid:' + t.plaid_id)
    return out


def merge_card_doubles(conn: sqlite3.Connection, hid: int) -> int:
    """Fold card purchases a Plaid sync stored a second time before D-111 (the file dated them a day or
    two away from Plaid) into the file's copy: the Plaid posting points at the file row, the copy's upload links
    move to it, a category set by hand on the copy is kept, and the copy is deleted. Safe to run again; quick when
    there are none. Returns how many were folded."""
    n = 0
    with transaction(conn, immediate=True):
        rows = conn.execute('SELECT p.*, c.category, c.by_hand FROM plaid_txns p JOIN card_txns c ON '
                            'c.household_id = p.household_id AND c.id = p.txn_id WHERE p.household_id = ? '
                            "AND p.removed = 0 AND p.txn_id LIKE 'plaid:%' ORDER BY p.posted, p.plaid_id",
                            (hid,)).fetchall()
        if not rows:
            return 0
        claimed = {r[0] for r in conn.execute('SELECT txn_id FROM plaid_txns WHERE household_id = ? AND txn_id IS '
                                              'NOT NULL', (hid,))}
        copies = {r['plaid_id']: r for r in rows}
        stored = [StoredTxn(r['plaid_id'], r['account_id'], r['txn_id'], date.fromisoformat(r['posted']),
                            date.fromisoformat(r['authorized']) if r['authorized'] else None, r['amount'],
                            r['description']) for r in rows]
        pairs = sorted(((key, t.posted, t.plaid_id, tid) for t in stored
                        for key, tid in _card_matches(conn, hid, t, claimed)))
        done: set[str] = set()
        for _, _, pid, tid in pairs:
            if pid in done or tid in claimed:
                continue
            done.add(pid)
            claimed.add(tid)
            copy = copies[pid]
            if copy['by_hand']:
                conn.execute('UPDATE card_txns SET category = ?, by_hand = 1 WHERE household_id = ? AND id = ? '
                             'AND by_hand = 0', (copy['category'], hid, tid))
            conn.execute('INSERT INTO card_upload_txns (household_id, upload_id, txn_id) SELECT household_id, '
                         'upload_id, ? FROM card_upload_txns WHERE household_id = ? AND txn_id = ? '
                         'ON CONFLICT DO NOTHING', (tid, hid, copy['txn_id']))
            conn.execute('UPDATE plaid_txns SET txn_id = ? WHERE household_id = ? AND plaid_id = ?', (tid, hid, pid))
            conn.execute('DELETE FROM card_txns WHERE household_id = ? AND id = ?', (hid, copy['txn_id']))
            n += 1
    return n
