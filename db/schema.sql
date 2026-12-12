-- One row per person (Google's stable `sub`), the whole progress map as JSON.
-- Applied to the D1 database `ccse-reviewer` on 2026-12-09; local dev:
--   npx wrangler d1 execute ccse-reviewer --local --file db/schema.sql
CREATE TABLE IF NOT EXISTS progress (
  user_id    TEXT PRIMARY KEY,
  email      TEXT,
  marks      TEXT NOT NULL DEFAULT '{}',
  fails      TEXT NOT NULL DEFAULT '{}',
  position   TEXT,
  updated_at TEXT NOT NULL
);

-- `fails` ({"1001": 3, ...}, times each question was marked repasar) was added
-- on 2026-12-12, after the table was already live. On an existing database run
-- the migration instead of the CREATE above, which is a no-op there:
--   npx wrangler d1 execute ccse-reviewer --remote \
--     --command "ALTER TABLE progress ADD COLUMN fails TEXT NOT NULL DEFAULT '{}'"

