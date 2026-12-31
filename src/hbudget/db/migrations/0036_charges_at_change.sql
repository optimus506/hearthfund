-- 0036: the card charges already taken off a row when its amount was changed (D-142), so Undo restores the right
-- amount whatever was charged before or after. NULL: not changed, or changed before this was recorded; []: none.
ALTER TABLE ledger_rows ADD COLUMN charges_at_change_json TEXT;
