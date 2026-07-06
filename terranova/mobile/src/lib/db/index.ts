/** Offline mirror entry point (M3 β.1/β.2). Opens the on-device SQLite file and
 * runs the idempotent schema bootstrap AT MODULE LOAD — before anything can
 * import `db` and read the mirror — then exposes a typed Drizzle handle for the
 * sync engine (β.2) and outbound queue (β.3).
 *
 * Bootstrapping eagerly (rather than in an effect) matters: screens read the
 * mirror synchronously in `useState` initializers, which run during render,
 * before parent effects fire. Running it here guarantees the tables exist by
 * the time any of that code executes. A schema-version bump wipes the cache
 * here; because that clears the sync cursors too, the sync engine naturally
 * re-pulls everything (since=null) on next connect. */

import { drizzle } from 'drizzle-orm/expo-sqlite';
import { openDatabaseSync } from 'expo-sqlite';

import { bootstrap, type BootstrapResult } from './bootstrap';
import * as schema from './schema';

const DB_NAME = 'terranova-field.db';

const sqlite = openDatabaseSync(DB_NAME);

/** Typed Drizzle client over the mirror. Import `{ db }` for queries; import
 * table objects from `./schema`. */
export const db = drizzle(sqlite, { schema });

const bootstrapResult: BootstrapResult = bootstrap(sqlite);

/** App-start hook. Bootstrap already ran at import time; this returns its result
 * so the root layout can react to a cache reset if it ever needs to. Idempotent
 * and cheap to call. */
export function initDb(): BootstrapResult {
  return bootstrapResult;
}

export * from './schema';
export { siteToRow, inspectionToRow, defectToRow } from './mappers';
