/** Schema bootstrap for the offline mirror (M3 β.1).
 *
 * The mirror is a disposable cache of server data, so we don't run a data
 * migration engine. Instead we stamp the DB with SCHEMA_VERSION via SQLite's
 * `PRAGMA user_version`. On a version bump we DROP every table and recreate it,
 * which discards the (re-derivable) cache and — because sync_meta cursors go
 * with it — forces a full re-sync on next connect. Callers should treat a
 * `reset` result as "the cache is empty, pull everything".
 *
 * DDL here MUST match ./schema.ts. When you change a column, bump
 * SCHEMA_VERSION; the wipe-and-recreate handles the rest. */

import type { SQLiteDatabase } from 'expo-sqlite';

export const SCHEMA_VERSION = 2;

const TABLES = ['outbox', 'defects', 'inspections', 'sites', 'sync_meta'];

const CREATE_STATEMENTS = [
  `CREATE TABLE IF NOT EXISTS sites (
     id TEXT PRIMARY KEY NOT NULL,
     organization_id TEXT NOT NULL,
     name TEXT NOT NULL,
     vertical TEXT NOT NULL,
     location_text TEXT,
     lat REAL,
     lng REAL,
     capacity_mw REAL,
     updated_at TEXT NOT NULL
   );`,
  `CREATE TABLE IF NOT EXISTS inspections (
     id TEXT PRIMARY KEY NOT NULL,
     site_id TEXT NOT NULL,
     inspection_date TEXT NOT NULL,
     status TEXT NOT NULL,
     inspection_type TEXT NOT NULL,
     pilot_name TEXT,
     orthomosaic_thermal_url TEXT,
     updated_at TEXT NOT NULL
   );`,
  `CREATE INDEX IF NOT EXISTS idx_inspections_site ON inspections (site_id);`,
  `CREATE TABLE IF NOT EXISTS defects (
     id TEXT PRIMARY KEY NOT NULL,
     inspection_id TEXT NOT NULL,
     site_id TEXT NOT NULL,
     severity INTEGER NOT NULL,
     status TEXT NOT NULL,
     lat REAL,
     lng REAL,
     delta_temp_c REAL,
     thermal_image_url TEXT,
     thermal_image_local_uri TEXT,
     thermal_image_cached_for TEXT,
     rgb_image_url TEXT,
     recommended_action TEXT,
     notes TEXT,
     resolved_at TEXT,
     updated_at TEXT NOT NULL
   );`,
  `CREATE INDEX IF NOT EXISTS idx_defects_site ON defects (site_id);`,
  `CREATE TABLE IF NOT EXISTS sync_meta (
     site_id TEXT PRIMARY KEY NOT NULL,
     cursor TEXT,
     last_synced_at TEXT
   );`,
  `CREATE TABLE IF NOT EXISTS outbox (
     id INTEGER PRIMARY KEY AUTOINCREMENT,
     defect_id TEXT NOT NULL,
     op TEXT NOT NULL,
     payload TEXT NOT NULL,
     queued_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
     attempts INTEGER NOT NULL DEFAULT 0
   );`,
];

export interface BootstrapResult {
  /** True when the schema version changed and the cache was wiped — the caller
   * must clear any in-memory cursor and pull a full sync. */
  reset: boolean;
}

/** Idempotent: safe to call on every app start. Creates the schema if missing
 * and wipes + recreates it when SCHEMA_VERSION has advanced past the stored
 * `user_version`. */
export function bootstrap(db: SQLiteDatabase): BootstrapResult {
  const row = db.getFirstSync<{ user_version: number }>('PRAGMA user_version;');
  const stored = row?.user_version ?? 0;
  const reset = stored !== SCHEMA_VERSION;

  db.execSync('PRAGMA foreign_keys = OFF;');
  if (reset && stored !== 0) {
    for (const t of TABLES) db.execSync(`DROP TABLE IF EXISTS ${t};`);
  }
  for (const stmt of CREATE_STATEMENTS) db.execSync(stmt);
  if (reset) db.execSync(`PRAGMA user_version = ${SCHEMA_VERSION};`);

  return { reset };
}
