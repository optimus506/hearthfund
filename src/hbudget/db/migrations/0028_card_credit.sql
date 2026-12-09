-- 0028: money moved to a credit card before anything was charged to it (D-120): later charges use it up.
ALTER TABLE accounts ADD COLUMN moved_ahead INTEGER NOT NULL DEFAULT 0;
