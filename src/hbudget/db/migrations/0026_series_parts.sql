-- 0026: a line's optional breakdown into named parts, e.g. Holiday gifts -> Mom, Dad (D-118).
ALTER TABLE series ADD COLUMN parts_json TEXT NOT NULL DEFAULT '[]';
