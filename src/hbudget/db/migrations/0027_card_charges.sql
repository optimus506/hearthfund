-- 0027: card-bucket items (D-119): a row charged to a credit card from another row, waiting for a transfer.
ALTER TABLE ledger_rows ADD COLUMN charge_json TEXT;
