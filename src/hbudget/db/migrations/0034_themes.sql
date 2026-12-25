-- 0034: how the app looks for each user (D-135). users.theme is empty (the app's own look), the id of a built-in
-- theme, or 'my:<id>' for one of the user's own. A theme only holds colours and named options, never CSS.
ALTER TABLE users ADD COLUMN theme TEXT;
CREATE TABLE user_themes (
  id         INTEGER PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  doc        TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX user_themes_user ON user_themes(user_id);
