-- One row per person (Google's stable `sub`), the whole progress map as JSON.
-- Applied to the D1 database `ccse-reviewer` on 2026-12-09; local dev:
--   npx wrangler d1 execute ccse-reviewer --local --file db/schema.sql
CREATE TABLE IF NOT EXISTS progress (
  user_id    TEXT PRIMARY KEY,
  email      TEXT,
  marks      TEXT NOT NULL DEFAULT '{}',
  position   TEXT,
  updated_at TEXT NOT NULL
);
