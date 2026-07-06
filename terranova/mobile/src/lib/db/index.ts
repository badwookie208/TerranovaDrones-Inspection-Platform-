/** Offline mirror entry point (M3 β.1). Opens the on-device SQLite file, runs
 * the idempotent schema bootstrap, and exposes a typed Drizzle handle for the
 * sync engine (β.2) and outbound queue (β.3) to query.
 *
 * `initDb()` is called once at app start (before the first mirror read). It
 * returns whether the cache was reset by a schema-version bump so the caller
 * can force a full re-sync. */

import { drizzle } from 'drizzle-orm/expo-sqlite';
import { openDatabaseSync } from 'expo-sqlite';

import { bootstrap, type BootstrapResult } from './bootstrap';
import * as schema from './schema';

const DB_NAME = 'terranova-field.db';

const sqlite = openDatabaseSync(DB_NAME);

/** Typed Drizzle client over the mirror. Import `{ db }` for queries; import
 * table objects from `./schema`. */
export const db = drizzle(sqlite, { schema });

let bootstrapped = false;

/** Idempotent app-start hook. Ensures the schema exists (wiping + recreating on
 * a SCHEMA_VERSION bump) and returns `{ reset }` — when true the mirror is empty
 * and the sync engine must pull a full sync. */
export function initDb(): BootstrapResult {
  const result = bootstrap(sqlite);
  bootstrapped = true;
  return result;
}

/** Guard for callers that must not touch the mirror before init. */
export function assertReady(): void {
  if (!bootstrapped) {
    throw new Error('offline mirror used before initDb() — call it at app start');
  }
}

export * from './schema';
export { siteToRow, inspectionToRow, defectToRow } from './mappers';
