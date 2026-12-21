-- 0030: a sinking fund on a recurring item: when saving began, what was already saved, where the money waits and
-- leftovers given back (D-125). NULL: no fund.
ALTER TABLE series ADD COLUMN fund_json TEXT;
