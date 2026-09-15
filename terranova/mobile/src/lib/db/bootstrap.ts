/** Schema bootstrap for the offline mirror (M3 β.1).
 *
 * The MIRROR is a disposable cache of server data, so we don't run a data
 * migration engine. We stamp the DB with SCHEMA_VERSION via SQLite's
 * `PRAGMA user_version`; on a bump we DROP those tables and recreate them,
 * discarding the re-derivable cache and — because sync_meta cursors go with it
 * — forcing a full re-sync. Callers treat `reset` as "pull everything".
 *
 * ⛔⛔ `outbox` IS NOT PART OF THAT. It holds queued field edits that exist
 * ONLY on the device until they drain — a technician's resolves, dismissals and
 * photos. It used to sit in the drop list under the "disposable cache"
 * rationale, which is true of every other table and false of this one, so a
 * SCHEMA_VERSION bump silently deleted a full day of unsynced work. The bump
 * arrives as a store update (there is no OTA), i.e. overnight, on top of a full
 * queue. Queued photo FILES survive and orphan, since their rows are gone.
 *
 * ⇒ `outbox` is migrated ADDITIVELY and never dropped. Adding a column to it
 * means an `ALTER TABLE` entry in OUTBOX_MIGRATIONS, not a version bump that
 * wipes it.
 *
 * DDL here MUST match ./schema.ts. */

import type { SQLiteDatabase } from 'expo-sqlite';

/** 4 (2026-09-15): the nine field-assessment columns on `defects`. The mirror
 * is dropped and re-pulled; `outbox` is untouched, so a proposal queued on
 * version 3 code still drains — its payload shape is the server's, not the
 * mirror's. */
export const SCHEMA_VERSION = 4;

/** Cache tables — safe to drop and re-pull on a version bump. `outbox` is
 * deliberately absent; see the note above before adding anything here. */
const TABLES = ['defects', 'inspections', 'sites', 'sync_meta'];

/** Additive migrations for the one table that carries irreplaceable data.
 * Each runs only when its column is missing, so this is safe on every start
 * and safe at any starting version. */
const OUTBOX_MIGRATIONS: { column: string; ddl: string }[] = [
  { column: 'failed_at', ddl: 'ALTER TABLE outbox ADD COLUMN failed_at TEXT;' },
  { column: 'failed_status', ddl: 'ALTER TABLE outbox ADD COLUMN failed_status INTEGER;' },
  { column: 'failed_reason', ddl: 'ALTER TABLE outbox ADD COLUMN failed_reason TEXT;' },
];

/** Exported for the drift test only (`bootstrap.test.ts`): every column the
 * Drizzle schema declares must appear in the DDL that creates the table, or a
 * query for a column the table lacks fails at runtime on a phone. */
export const CREATE_STATEMENTS = [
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
     field_assessment TEXT,
     field_assessment_by TEXT,
     field_assessment_at TEXT,
     field_assessment_reason TEXT,
     field_assessment_review TEXT,
     field_assessment_reviewed_by TEXT,
     field_assessment_reviewed_at TEXT,
     dismissed_by TEXT,
     dismissed_at TEXT,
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
     attempts INTEGER NOT NULL DEFAULT 0,
     failed_at TEXT,
     failed_status INTEGER,
     failed_reason TEXT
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
    // Cache tables only. `outbox` is never in TABLES — see the module note.
    for (const t of TABLES) db.execSync(`DROP TABLE IF EXISTS ${t};`);
  }
  for (const stmt of CREATE_STATEMENTS) db.execSync(stmt);

  // Bring a pre-existing outbox up to the current shape without touching its
  // rows. Runs on every start: each step is a no-op once its column exists.
  const cols = db
    .getAllSync<{ name: string }>('PRAGMA table_info(outbox);')
    .map((c) => c.name);
  for (const m of OUTBOX_MIGRATIONS) {
    if (!cols.includes(m.column)) db.execSync(m.ddl);
  }

  if (reset) db.execSync(`PRAGMA user_version = ${SCHEMA_VERSION};`);

  return { reset };
}
