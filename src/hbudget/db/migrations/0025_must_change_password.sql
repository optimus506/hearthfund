-- 0025: a password an admin set or generated is temporary (D-117): until the user chooses their own, every page
-- sends them to Account and the session API answers 403. Access tokens are not affected.
ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0;
