-- 0024: what a linked credit account's balances say besides the amount owed (D-116): the credit limit and the
-- credit still available as the bank counts them, and when they were read. `limit_kept`: the debt this account
-- keeps takes its credit limit from the bank at every sync (set when the debt had none or the household chose
-- "use the bank's limit"; a limit typed by hand turns it off).
ALTER TABLE plaid_accounts ADD COLUMN credit_limit INTEGER;
ALTER TABLE plaid_accounts ADD COLUMN available INTEGER;
ALTER TABLE plaid_accounts ADD COLUMN balances_at TEXT;
ALTER TABLE plaid_accounts ADD COLUMN limit_kept INTEGER NOT NULL DEFAULT 0;
