-- 0029: the app version whose release notes each user has seen (D-122). Empty for users from before: they are
-- shown the notes of the version they upgraded to, once.
ALTER TABLE users ADD COLUMN seen_version TEXT;
