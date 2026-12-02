-- 0023: Trash and Undo (D-109). A deleted recurring item, expected item, payee rule or debt is kept in `trash` for
-- 30 days so it can be restored exactly; `payload_json` holds its records (and, for an item, the rows deleted with
-- it). `undo_last` keeps, per household, what the last undoable change replaced, so Undo can put it back while the
-- records are still as that change left them.
CREATE TABLE trash (
    household_id INTEGER NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    id TEXT NOT NULL,
    kind TEXT NOT NULL,                     -- series, expected, rule, debt
    name TEXT NOT NULL,
    deleted_at TEXT NOT NULL,
    deleted_on TEXT NOT NULL,               -- the household's day, for the 30 days
    by_user TEXT,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (household_id, id)
);

CREATE TABLE undo_last (
    household_id INTEGER PRIMARY KEY REFERENCES households(id) ON DELETE CASCADE,
    token TEXT NOT NULL,
    user_id INTEGER,
    action TEXT NOT NULL,
    label TEXT NOT NULL,
    at TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
