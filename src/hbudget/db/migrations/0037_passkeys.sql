-- 0037: sign-in with passkeys (D-143). Optional: nobody has one until they add it under Account.
-- Only the public half is stored. rp_id is the host name the passkey was made for; it works nowhere else.
CREATE TABLE passkeys (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    credential_id BLOB NOT NULL UNIQUE,
    credential BLOB NOT NULL,
    rp_id TEXT NOT NULL,
    name TEXT NOT NULL,
    sign_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_used_at TEXT
);
CREATE INDEX passkeys_user ON passkeys (user_id);

-- What an authenticator knows a user by: random, so it tells nothing about the account.
ALTER TABLE users ADD COLUMN passkey_handle BLOB;

-- A question waiting for its answer: used once, for minutes. user_id is NULL while signing in.
CREATE TABLE passkey_challenges (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    state_json TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
