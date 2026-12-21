-- 0031: holds (D-127): money out with no date that counts first in the forecast until spent or released, and its
-- optional latest date. 0: an ordinary row.
ALTER TABLE ledger_rows ADD COLUMN hold INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ledger_rows ADD COLUMN hold_by TEXT;
