-- 0035: how much the scene behind a theme moves for this user (D-137): moving, still or off.
ALTER TABLE users ADD COLUMN scene_motion TEXT NOT NULL DEFAULT 'moving' CHECK (scene_motion IN ('moving', 'still', 'off'));
