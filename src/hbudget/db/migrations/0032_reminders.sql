-- 0032: bill reminders (D-131). Empty unless a member adds a destination under More > Reminders, which the server
-- offers only with HBUDGET_REMINDERS on. Destinations are sealed (AES-GCM, key derived from the server's secret
-- key) and no backup file, export or API token can read these tables. Leaving the household removes them.

CREATE TABLE reminder_prefs (
    household_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    days_before INTEGER NOT NULL,          -- 0: no reminder before the due date
    due_day INTEGER NOT NULL,
    late INTEGER NOT NULL,
    handled INTEGER NOT NULL,              -- also bills that are scheduled, on autopay or paid with a card
    hour INTEGER NOT NULL,                 -- local hour from which the day's reminder goes out
    tz TEXT NOT NULL,
    PRIMARY KEY (household_id, user_id),
    FOREIGN KEY (user_id, household_id) REFERENCES memberships (user_id, household_id) ON DELETE CASCADE
);

CREATE TABLE reminder_destinations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,                    -- a channel of io/notify.py: push, email, discord
    label TEXT NOT NULL,                   -- what the page shows; never the secret part
    fingerprint TEXT NOT NULL,             -- keyed hash of the address, so the same one is not added twice
    config_sealed TEXT NOT NULL,
    created_at TEXT NOT NULL,
    code_hash TEXT,                        -- set until an e-mail address is confirmed
    code_expires_at TEXT,
    code_tries INTEGER NOT NULL DEFAULT 0,
    last_try_at TEXT,
    last_ok_at TEXT,
    last_error TEXT NOT NULL DEFAULT '',
    gone INTEGER NOT NULL DEFAULT 0,       -- the push service says the device unsubscribed: not tried again
    UNIQUE (household_id, user_id, fingerprint),
    FOREIGN KEY (user_id, household_id) REFERENCES memberships (user_id, household_id) ON DELETE CASCADE
);

-- what was already sent where: each bill gets each stage once per destination
CREATE TABLE reminder_sent (
    destination_id INTEGER NOT NULL REFERENCES reminder_destinations (id) ON DELETE CASCADE,
    row_id TEXT NOT NULL,
    due TEXT NOT NULL,
    stage TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    PRIMARY KEY (destination_id, row_id, due, stage)
);
