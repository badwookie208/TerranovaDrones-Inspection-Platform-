/** Pull sync engine (M3 β.2). Fills the offline mirror from the Phase-0 delta
 * API and answers the offline-first reads the UI needs.
 *
 * Flow: `syncAssignedSites` enumerates the tech's assigned sites over the
 * network (GET /sites — the source of truth for assignment), prunes any the
 * tech lost, then pulls each site's delta via `syncSite`. Each `syncSite` reads
 * the site's stored cursor, asks the delta endpoint for everything changed
 * since, and upserts under a last-write-wins guard (server `updated_at` wins;
 * LBD-2) inside one transaction, advancing the cursor.
 *
 * The expo-sqlite Drizzle driver is the SYNC dialect, so every DB call uses
 * `.all()/.get()/.run()` and `db.transaction()` runs synchronously — only the
 * network fetch is awaited. */

import { and, eq, inArray, isNotNull, isNull, notInArray, sql } from 'drizzle-orm';

import { apiGet, apiPatch, apiUpload } from '@/lib/api';
import type { ApiDefect, FieldAssessment, FieldSyncResponse } from '@/lib/api-types';

import { db } from './index';
import { defectToRow, inspectionToRow, siteToRow } from './mappers';
import {
  buildFieldAssessmentPayload,
  buildPhotoPayload,
  buildResolvePayload,
  buildWithdrawAssessmentPayload,
} from './outbox-payload';
import { decideOutboxOutcome } from './outbox-retry';
import {
  cacheFileName,
  needsThermalDownload,
  stripLocalCacheColumns,
  thermalCacheDir,
} from './thermal-cache';
import {
  defects,
  inspections,
  outbox,
  sites,
  syncMeta,
  type DefectRow,
  type InspectionRow,
  type SiteRow,
} from './schema';

/** LWW guard for an upsert: on conflict, only overwrite when the incoming row
 * is at least as fresh as the stored one (server `updated_at` is the arbiter). */
function fresherThan(col: typeof sites.updatedAt | typeof inspections.updatedAt | typeof defects.updatedAt) {
  return sql`excluded.updated_at >= ${col}`;
}

function siteSet(r: SiteRow) {
  const { id: _id, ...rest } = r;
  return rest;
}
function inspectionSet(r: InspectionRow) {
  const { id: _id, ...rest } = r;
  return rest;
}
function defectSet(r: DefectRow) {
  // 🔴 `thermalImageLocalUri` / `thermalImageCachedFor` are LOCAL state, owned by
  // this device — the server knows nothing about them and `defectToRow` leaves
  // them undefined. Spreading the whole row into the conflict SET would write
  // those undefined values back over a good cached path on EVERY sync, so the
  // image would be re-downloaded every time and be missing in between.
  const { id: _id, ...rest } = r;
  return stripLocalCacheColumns(rest);
}

export interface SyncSummary {
  syncedAt: string;
  syncedSiteIds: string[];
  failedSiteIds: string[];
  /** Result of the outbound drain that ran before the pull. Previously this
   * was computed and thrown away, which is why a technician was never told
   * their work had not been sent. */
  drain: DrainSummary;
}

/** A queued edit the server permanently refused. */
export interface ParkedOutboxItem {
  id: number;
  defectId: string;
  op: string;
  queuedAt: string;
  /** Non-null by construction — `getParkedOutbox` filters on `isNotNull`. */
  failedAt: string;
  failedStatus: number | null;
  failedReason: string | null;
}

/** Pull one site's delta and merge it into the mirror. Throws on network/HTTP
 * failure so the caller can record the site as failed and keep going. */
export async function syncSite(siteId: string, token: string | null): Promise<string> {
  const meta = db.select().from(syncMeta).where(eq(syncMeta.siteId, siteId)).get();
  const since = meta?.cursor ?? null;
  const path =
    `/api/v1/field/sites/${siteId}/sync` +
    (since ? `?since=${encodeURIComponent(since)}` : '');

  const delta = await apiGet<FieldSyncResponse>(path, token);
  const syncedAt = new Date().toISOString();

  db.transaction((tx) => {
    const siteRow = siteToRow(delta.site);
    tx.insert(sites)
      .values(siteRow)
      .onConflictDoUpdate({ target: sites.id, set: siteSet(siteRow), setWhere: fresherThan(sites.updatedAt) })
      .run();

    for (const insp of delta.inspections) {
      const row = inspectionToRow(insp);
      tx.insert(inspections)
        .values(row)
        .onConflictDoUpdate({ target: inspections.id, set: inspectionSet(row), setWhere: fresherThan(inspections.updatedAt) })
        .run();
    }

    // Defects with an un-pushed local edit queued in the outbox must not be
    // clobbered by the server's (still stale) copy — skip them until the edit
    // drains and the server returns the authoritative row (β.3).
    //
    // ⚠️ PARKED rows are excluded from that protection on purpose. A parked
    // edit is one the server permanently refused, so the local optimistic
    // value is the WRONG one; shielding it would freeze the mirror on a green
    // tick the office never accepted — for good. `parkItem` clears the site's
    // cursor so the next pull actually RE-SENDS that defect (the delta only
    // returns rows whose `updated_at` moved, and a refused patch never moved
    // it), letting the server's copy win here.
    const pendingIds = new Set(
      tx
        .select({ id: outbox.defectId })
        .from(outbox)
        .where(isNull(outbox.failedAt))
        .all()
        .map((r) => r.id),
    );
    for (const d of delta.defects) {
      const row = defectToRow(d, siteId);
      if (pendingIds.has(d.id)) {
        // Don't overwrite an un-pushed local edit — but DO insert when the row
        // is absent altogether. The mirror can be empty while the queue is not
        // (a SCHEMA_VERSION bump now wipes the cache and KEEPS the outbox), and
        // the cursor advances unconditionally below: a plain `continue` there
        // would skip the defect forever, since the delta only resends rows
        // whose `updated_at` moved and a queued edit has not changed it.
        tx.insert(defects).values(row).onConflictDoNothing().run();
        continue;
      }
      tx.insert(defects)
        .values(row)
        .onConflictDoUpdate({ target: defects.id, set: defectSet(row), setWhere: fresherThan(defects.updatedAt) })
        .run();
    }

    if (delta.deleted_ids.length > 0) {
      tx.delete(defects).where(inArray(defects.id, delta.deleted_ids)).run();
    }

    tx.insert(syncMeta)
      .values({ siteId, cursor: delta.cursor, lastSyncedAt: syncedAt })
      .onConflictDoUpdate({
        target: syncMeta.siteId,
        set: { cursor: delta.cursor, lastSyncedAt: syncedAt },
      })
      .run();
  });

  // Outside the transaction: the Drizzle expo driver is the SYNC dialect, so a
  // transaction body cannot await. Also correct on its own terms — a slow or
  // failed image download must not roll back a good delta.
  await cacheThermalImages(siteId);
  await dropCachedImages(delta.deleted_ids);

  return syncedAt;
}

/** Pull the bytes for any of this SITE's defects whose thermal image is missing
 * or stale.
 *
 * Runs immediately after a delta, while the presigned URLs are seconds old and
 * the device is by definition online. Best-effort throughout: this is a
 * usability cache, and a failed download must never fail a sync that otherwise
 * succeeded.
 *
 * 🔴 Scoped to the SITE, deliberately, not to `delta.defects`. An incremental
 * delta only carries defects that CHANGED, so a download that failed once (dead
 * zone mid-sync, disk full) would never be retried — the defect is already
 * up-to-date and will not appear in another delta until it is edited. Sweeping
 * the site each time means a failure costs one sync, not forever. The sweep is
 * cheap: rows already needing bytes are the only ones touched, and once a site
 * is fully cached the loop body never runs. */
async function cacheThermalImages(siteId: string): Promise<void> {
  let FileSystem;
  try {
    FileSystem = await import('expo-file-system/legacy');
  } catch {
    return; // no native module in this build — the app still works, images just don't cache
  }
  const dir = thermalCacheDir(FileSystem.documentDirectory);
  try {
    await FileSystem.makeDirectoryAsync(dir, { intermediates: true });
  } catch {
    return;
  }

  const rows = db.select().from(defects).where(eq(defects.siteId, siteId)).all();
  for (const row of rows) {
    if (!needsThermalDownload(row)) continue;
    const url = row.thermalImageUrl;
    if (!url) continue;
    const dest = `${dir}${cacheFileName(row.id, url)}`;
    try {
      const res = await FileSystem.downloadAsync(url, dest);
      if (res.status !== 200) continue;
      db.update(defects)
        .set({ thermalImageLocalUri: dest, thermalImageCachedFor: row.updatedAt })
        .where(eq(defects.id, row.id))
        .run();
    } catch {
      // Offline mid-sync, expired signature, disk full. Left uncached, and the
      // site sweep above is what makes the next sync pick it up again.
    }
  }
}

/** Remove cached files for defects the server dropped, so the mirror does not
 * leak image files for defects that no longer exist. */
async function dropCachedImages(defectIds: string[]): Promise<void> {
  if (defectIds.length === 0) return;
  const rows = db
    .select({ uri: defects.thermalImageLocalUri })
    .from(defects)
    .where(inArray(defects.id, defectIds))
    .all();
  const uris = rows.map((r) => r.uri).filter((u): u is string => !!u);
  if (uris.length === 0) return;
  try {
    const FileSystem = await import('expo-file-system/legacy');
    for (const uri of uris) {
      await FileSystem.deleteAsync(uri, { idempotent: true });
    }
  } catch {
    // Best-effort: an orphaned file costs disk, not correctness.
  }
}

interface AssignedSite {
  id: string;
}
interface Paginated<T> {
  items: T[];
  total: number;
}

/** Enumerate assigned sites, prune the mirror of any the tech lost, then pull
 * each site's delta. Per-site failures are collected (one dead site doesn't
 * abort the rest); a failure to even enumerate (offline) rejects so the hook
 * falls back to the last synced mirror. */
export async function syncAssignedSites(token: string | null): Promise<SyncSummary> {
  // Push local edits first so the pull that follows sees (and reconciles to)
  // the server's post-edit state. The summary is CARRIED OUT of this function:
  // a permanently-refused item means the technician's work did not reach the
  // office, and they have to be told.
  const drain = await drainOutbox(token);

  const list = await apiGet<Paginated<AssignedSite>>(
    '/api/v1/sites?page=1&page_size=200',
    token,
  );
  const assignedIds = list.items.map((s) => s.id);

  // Prune sites (and their children) no longer assigned to this tech.
  db.transaction((tx) => {
    if (assignedIds.length === 0) {
      tx.delete(defects).run();
      tx.delete(inspections).run();
      tx.delete(sites).run();
      tx.delete(syncMeta).run();
      return;
    }
    tx.delete(defects).where(notInArray(defects.siteId, assignedIds)).run();
    tx.delete(inspections).where(notInArray(inspections.siteId, assignedIds)).run();
    tx.delete(sites).where(notInArray(sites.id, assignedIds)).run();
    tx.delete(syncMeta).where(notInArray(syncMeta.siteId, assignedIds)).run();
  });

  const syncedSiteIds: string[] = [];
  const failedSiteIds: string[] = [];
  let syncedAt = new Date().toISOString();
  for (const id of assignedIds) {
    try {
      syncedAt = await syncSite(id, token);
      syncedSiteIds.push(id);
    } catch {
      failedSiteIds.push(id);
    }
  }

  return { syncedAt, syncedSiteIds, failedSiteIds, drain };
}

// ---- Outbound mutation queue (β.3) ----

/** Queue a mark-resolved edit and optimistically reflect it in the mirror so
 * the UI updates immediately. IMPORTANT: the optimistic write deliberately does
 * NOT bump `updated_at` — leaving it at the server's last value means the
 * server's post-edit row (a newer `updated_at`) wins the LWW reconcile on the
 * next pull, so a device clock ahead of the server can't strand a stale local
 * copy. The outbox row also marks the defect as pending, which `syncSite` skips
 * on pull. */
export function queueResolve(defectId: string, opts?: { notes?: string | null }): void {
  const payload = buildResolvePayload(opts);
  db.transaction((tx) => {
    tx.insert(outbox)
      .values({ defectId, op: 'resolve', payload: JSON.stringify(payload) })
      .run();
    tx.update(defects)
      .set({
        status: payload.status,
        resolvedAt: new Date().toISOString(),
        ...(payload.notes != null ? { notes: payload.notes } : {}),
      })
      .where(eq(defects.id, defectId))
      .run();
  });
}

/** Revert an accidental mark-resolved back to "new" (M5). Queues a status PATCH
 * via the same outbox 'resolve' op and optimistically updates the mirror
 * (status→new, resolved_at cleared). Reconciles LWW on the next pull. */
export function queueUnresolve(defectId: string): void {
  db.transaction((tx) => {
    tx.insert(outbox)
      .values({
        defectId,
        op: 'resolve',
        payload: JSON.stringify({ status: 'new' }),
      })
      .run();
    tx.update(defects)
      .set({ status: 'new', resolvedAt: null })
      .where(eq(defects.id, defectId))
      .run();
  });
}

/** Queue a field assessment ("not a defect" / "duplicate" / "needs another
 * visit") for the office to confirm. Returns false, and queues nothing, when
 * the reason is blank — the server would refuse it with a 422 and park it.
 *
 * The optimistic mirror write records the proposal as PENDING (review null)
 * and leaves `status` alone: the phone proposes, only the office moves the
 * status. `updated_at` is deliberately not bumped, for the same reason as
 * `queueResolve` — the server's answer must win the next pull. */
export function queueFieldAssessment(
  defectId: string,
  assessment: FieldAssessment,
  reason: string,
): boolean {
  const payload = buildFieldAssessmentPayload(assessment, reason);
  if (!payload) return false;
  db.transaction((tx) => {
    tx.insert(outbox)
      .values({ defectId, op: 'field-assessment', payload: JSON.stringify(payload) })
      .run();
    tx.update(defects)
      .set({
        fieldAssessment: payload.field_assessment,
        fieldAssessmentReason: payload.field_assessment_reason,
        fieldAssessmentAt: new Date().toISOString(),
        fieldAssessmentBy: null,
        fieldAssessmentReview: null,
        fieldAssessmentReviewedBy: null,
        fieldAssessmentReviewedAt: null,
      })
      .where(eq(defects.id, defectId))
      .run();
  });
  return true;
}

/** Withdraw an unreviewed proposal. Same outbox op; the payload's explicit
 * null is the server's withdraw signal. If the office has answered in the
 * meantime the server refuses with a 409, the item parks with the office's
 * sentence, and the cursor reset makes the server's row (with its review)
 * win the next pull. */
export function queueWithdrawAssessment(defectId: string): void {
  db.transaction((tx) => {
    tx.insert(outbox)
      .values({
        defectId,
        op: 'field-assessment',
        payload: JSON.stringify(buildWithdrawAssessmentPayload()),
      })
      .run();
    tx.update(defects)
      .set({
        fieldAssessment: null,
        fieldAssessmentReason: null,
        fieldAssessmentAt: null,
        fieldAssessmentBy: null,
      })
      .where(eq(defects.id, defectId))
      .run();
  });
}

/** Queue a resolution photo for offline upload (M5 β.2). The photo file already
 * lives in app storage (persisted at capture); the drain uploads it and deletes
 * the file on success. No optimistic mirror change — the photo lands in the
 * defect's correlation_notes server-side and shows on the next pull. */
export function queuePhoto(defectId: string, localUri: string): void {
  const payload = buildPhotoPayload(localUri);
  db.insert(outbox)
    .values({ defectId, op: 'photo', payload: JSON.stringify(payload) })
    .run();
}

export interface DrainSummary {
  /** Accepted by the server and removed from the queue. */
  pushed: number;
  /** Permanently refused — moved aside, still on the device, needs a human. */
  parked: number;
  /** Dropped because the office had already answered (a 409 on a proposal or
   * withdrawal). Not lost work: the finding itself now carries the answer,
   * which the forced re-pull shows. */
  superseded: number;
  /** The drain stopped on a transient failure and left this item queued. 0 or
   * 1 by construction — the drain breaks immediately — NOT a count of what
   * remains in the queue. */
  deferred: number;
}

type OutboxItem = typeof outbox.$inferSelect;

/** Replay a queued defect PATCH — a mark-resolved, an undo, a field
 * assessment or its withdrawal — and merge the authoritative row (LWW). Every
 * non-photo op is a body for the same endpoint, and the body was built by the
 * code that queued it, so a row queued on older app code drains unchanged. */
async function pushPatch(item: OutboxItem, token: string | null): Promise<void> {
  const payload = JSON.parse(item.payload) as unknown;
  const updated = await apiPatch<ApiDefect>(
    `/api/v1/defects/${item.defectId}`,
    payload,
    token,
  );
  db.transaction((tx) => {
    tx.delete(outbox).where(eq(outbox.id, item.id)).run();
    const existing = tx
      .select({ siteId: defects.siteId })
      .from(defects)
      .where(eq(defects.id, item.defectId))
      .get();
    if (existing) {
      const row = defectToRow(updated, existing.siteId);
      tx.insert(defects)
        .values(row)
        .onConflictDoUpdate({ target: defects.id, set: defectSet(row), setWhere: fresherThan(defects.updatedAt) })
        .run();
    }
  });
}

/** Replay a queued resolution photo (multipart upload), then drop the queue row
 * and delete the local file. */
async function pushPhoto(item: OutboxItem, token: string | null): Promise<void> {
  const { localUri } = JSON.parse(item.payload) as { localUri: string };
  await apiUpload<ApiDefect>(
    `/api/v1/defects/${item.defectId}/photos`,
    localUri,
    token,
  );
  db.delete(outbox).where(eq(outbox.id, item.id)).run();
  try {
    // Lazy-loaded so this native module isn't touched at app start (only when a
    // photo actually drains) — an out-of-date dev build can't crash on load.
    const FileSystem = await import('expo-file-system/legacy');
    await FileSystem.deleteAsync(localUri, { idempotent: true });
  } catch {
    // Best-effort cleanup — the row is already gone, so we won't re-upload.
  }
}

/** Replay queued edits to the server in FIFO order (mark-resolved + resolution
 * photos).
 *
 * Two failure kinds, two behaviours — see `outbox-retry.ts` for the rule:
 *
 *  - TRANSIENT (offline, 5xx, 408, 429): stop. Everything after it will fail
 *    too, and stopping preserves FIFO order for the next attempt.
 *  - PERMANENT (4xx the server will never accept): park the row and CARRY ON.
 *
 * ⛔ The old code treated every failure as transient and `break`, which meant
 * one permanently-refused item sat at the head of the queue and blocked every
 * later resolve and photo, for every site, forever — while the optimistic
 * mirror kept showing a green tick over work the office would never receive.
 * A parked row is skipped here but NEVER deleted: it is the only copy of that
 * work, and the count is surfaced to the technician.
 */
export async function drainOutbox(token: string | null): Promise<DrainSummary> {
  // ⚠️ Never push unauthenticated. Without a token the backend answers 401 on
  // every item; a drain here would burn an attempt on the whole queue for a
  // token refresh that simply had not landed yet.
  if (token == null) return { pushed: 0, parked: 0, superseded: 0, deferred: 0 };

  const rows = db
    .select()
    .from(outbox)
    .where(isNull(outbox.failedAt))
    .orderBy(outbox.id)
    .all();
  let pushed = 0;
  let parked = 0;
  let superseded = 0;
  let deferred = 0;

  for (const item of rows) {
    try {
      if (item.op === 'photo') {
        await pushPhoto(item, token);
      } else {
        // 'resolve' and 'field-assessment' are both PATCH bodies.
        await pushPatch(item, token);
      }
      pushed += 1;
    } catch (err) {
      const outcome = decideOutboxOutcome(err, item.attempts, item.op);
      if (outcome.action === 'park') {
        parkItem(item, outcome.status, outcome.reason ?? 'it could not be sent');
        parked += 1;
      } else if (outcome.action === 'discard') {
        discardSupersededItem(item);
        superseded += 1;
      } else {
        db.update(outbox)
          .set({ attempts: sql`${outbox.attempts} + 1` })
          .where(eq(outbox.id, item.id))
          .run();
        deferred += 1;
      }
      if (!outcome.keepDraining) break;
    }
  }

  return { pushed, parked, superseded, deferred };
}

/** Drop a proposal or withdrawal the office has already answered (409), and
 * force the re-pull that shows the answer. The row is deleted rather than
 * parked: it is not work only the device holds — the server's row supersedes
 * it — and a parked copy would retry into the same 409 forever with a
 * permanent "needs attention" banner. The cursor reset is the same
 * load-bearing half as in `parkItem`: the optimistic write never bumped
 * `updated_at`, so without it the server's answer would never be pulled. */
function discardSupersededItem(item: OutboxItem): void {
  db.transaction((tx) => {
    tx.delete(outbox).where(eq(outbox.id, item.id)).run();
    const row = tx
      .select({ siteId: defects.siteId })
      .from(defects)
      .where(eq(defects.id, item.defectId))
      .get();
    if (row) {
      tx.update(syncMeta)
        .set({ cursor: null })
        .where(eq(syncMeta.siteId, row.siteId))
        .run();
    }
  });
}

/** Set an item aside and force its defect to reconcile to the server's copy.
 *
 * 🔑 THE CURSOR RESET IS THE LOAD-BEARING HALF. `queueResolve` optimistically
 * writes `status='resolved'` into the mirror and deliberately does NOT bump
 * `updated_at`. The delta endpoint only returns defects with
 * `updated_at >= cursor`, and a REFUSED patch never changed `updated_at`
 * server-side — so that defect is never in another delta, and simply letting
 * the pull overwrite it does nothing. The green tick would outlive the
 * refusal forever, which is the precise failure this whole change exists to
 * end. Clearing the site's cursor forces one full re-pull, and because the
 * optimistic write left `updated_at` alone, the LWW `>=` guard overwrites. */
function parkItem(
  item: OutboxItem,
  status: number | undefined,
  reason: string,
): void {
  db.transaction((tx) => {
    tx.update(outbox)
      .set({
        attempts: sql`${outbox.attempts} + 1`,
        failedAt: new Date().toISOString(),
        failedStatus: status ?? null,
        failedReason: reason,
      })
      .where(eq(outbox.id, item.id))
      .run();

    const row = tx
      .select({ siteId: defects.siteId })
      .from(defects)
      .where(eq(defects.id, item.defectId))
      .get();
    if (row) {
      tx.update(syncMeta)
        .set({ cursor: null })
        .where(eq(syncMeta.siteId, row.siteId))
        .run();
    }
  });
}

/** Queued items the server permanently refused. Never auto-deleted — the
 * technician has to see them, and they are the only copy of that work. */
export function getParkedOutbox(): ParkedOutboxItem[] {
  return db
    .select()
    .from(outbox)
    .where(isNotNull(outbox.failedAt))
    .orderBy(outbox.id)
    .all()
    .map((r) => ({
      id: r.id,
      defectId: r.defectId,
      op: r.op,
      queuedAt: r.queuedAt,
      failedAt: r.failedAt as string,
      failedStatus: r.failedStatus,
      failedReason: r.failedReason,
    }));
}

export function countParkedOutbox(): number {
  return getParkedOutbox().length;
}

/** A parked item with what the technician needs to act on it: which finding
 * (severity, so the list can name it the way the faults list does) and why. */
export interface ParkedSiteItem extends ParkedOutboxItem {
  severity: number;
  status: string;
}

/** The parked items for ONE site's findings, joined to the finding. The banner
 * on the sites list only ever said "N updates could not be sent"; the server's
 * sentence had been written to `failed_reason` and read by nothing. */
export function getParkedOutboxForSite(siteId: string): ParkedSiteItem[] {
  return db
    .select({
      id: outbox.id,
      defectId: outbox.defectId,
      op: outbox.op,
      queuedAt: outbox.queuedAt,
      failedAt: outbox.failedAt,
      failedStatus: outbox.failedStatus,
      failedReason: outbox.failedReason,
      severity: defects.severity,
      status: defects.status,
    })
    .from(outbox)
    .innerJoin(defects, eq(defects.id, outbox.defectId))
    .where(and(eq(defects.siteId, siteId), isNotNull(outbox.failedAt)))
    .orderBy(outbox.id)
    .all()
    .map((r) => ({ ...r, failedAt: r.failedAt as string }));
}

/** Un-park everything so the next drain retries it. For the case the refusal
 * was situational — a site re-assigned, a permission granted — rather than
 * about the item itself. */
export function retryParkedOutbox(): number {
  const n = countParkedOutbox();
  db.update(outbox)
    .set({ failedAt: null, failedStatus: null, failedReason: null })
    .where(isNotNull(outbox.failedAt))
    .run();
  return n;
}

// ---- Offline-first reads (sync; safe once initDb() has run) ----

export interface MirrorSite {
  id: string;
  name: string;
  vertical: string;
  capacity_mw: number | null;
  location_text: string | null;
}

/** The assigned sites as last synced, alphabetical. Reads the mirror only. */
export function getMirrorSites(): MirrorSite[] {
  return db
    .select()
    .from(sites)
    .orderBy(sites.name)
    .all()
    .map((r) => ({
      id: r.id,
      name: r.name,
      vertical: r.vertical,
      capacity_mw: r.capacityMw,
      location_text: r.locationText,
    }));
}

/** Most recent per-site sync time across the mirror, or null if never synced. */
export function getLastSyncedAt(): string | null {
  const row = db
    .select({ v: sql<string | null>`max(${syncMeta.lastSyncedAt})` })
    .from(syncMeta)
    .get();
  return row?.v ?? null;
}

export interface SiteDetail extends MirrorSite {
  /** Site centroid from the mirror — the map centers here (M4 β.1). Null until
   * the site has synced a centroid. */
  lat: number | null;
  lng: number | null;
  defectCount: number;
  /** Local edits for this site's defects not yet pushed to the server (β.3). */
  pendingCount: number;
  /** Local edits the server REFUSED. Distinct from `pendingCount`: pending
   * means "will go when there's signal", parked means "this will never go
   * without a person". Showing them as one number tells the technician the
   * comforting one. */
  parkedCount: number;
  lastSyncedAt: string | null;
}

/** One site's cached header + defect count for the detail screen. Null when the
 * site isn't in the mirror yet. */
export function getSiteDetail(siteId: string): SiteDetail | null {
  const site = db.select().from(sites).where(eq(sites.id, siteId)).get();
  if (!site) return null;
  const count = db
    .select({ n: sql<number>`count(*)` })
    .from(defects)
    .where(eq(defects.siteId, siteId))
    .get();
  const siteDefectIds = db
    .select({ id: defects.id })
    .from(defects)
    .where(eq(defects.siteId, siteId));
  // ⚠️ Split deliberately. "Pending" tells the technician it will go when
  // there is signal; a REFUSED item never will. Counting them together
  // reports the reassuring number for work that needs a person.
  const pending = db
    .select({ n: sql<number>`count(*)` })
    .from(outbox)
    .where(and(inArray(outbox.defectId, siteDefectIds), isNull(outbox.failedAt)))
    .get();
  const parked = db
    .select({ n: sql<number>`count(*)` })
    .from(outbox)
    .where(and(inArray(outbox.defectId, siteDefectIds), isNotNull(outbox.failedAt)))
    .get();
  const meta = db.select().from(syncMeta).where(eq(syncMeta.siteId, siteId)).get();
  return {
    id: site.id,
    name: site.name,
    vertical: site.vertical,
    capacity_mw: site.capacityMw,
    location_text: site.locationText,
    lat: site.lat,
    lng: site.lng,
    defectCount: count?.n ?? 0,
    pendingCount: pending?.n ?? 0,
    parkedCount: parked?.n ?? 0,
    lastSyncedAt: meta?.lastSyncedAt ?? null,
  };
}

/** A defect as the FAULT LIST holds it: the coordinate may be absent.
 *
 * 🔴 This type used to be `MapDefect` with non-null `lat`/`lng`, and
 * `getSiteDefects` silently skipped every row that lacked a coordinate. The
 * skipped rows then vanished from the map AND from the list — while the
 * header above them went on reporting `count(*)`. A technician standing in the
 * field read "20 defects synced" over a list they could not scroll to, with
 * nothing saying why. Block 072's two dead LBDs arrive as exactly that: 20
 * outage findings that all print "(unaddressed)".
 *
 * ⛔ The list carries everything. The MAP is the narrower thing, and it says
 * how much narrower — see `mappableDefects`. */
export interface SiteDefect {
  id: string;
  lat: number | null;
  lng: number | null;
  severity: number;
  status: string;
  /** Field-assessment state, so the list can show a flagged finding as
   * flagged. Optional so map fixtures need not carry it. */
  fieldAssessment?: string | null;
  fieldAssessmentReview?: string | null;
}

/** A defect that can actually be drawn. Only `mappableDefects` may produce
 *  one, so the non-null coordinates are a fact rather than a hope. */
export interface MapDefect extends SiteDefect {
  lat: number;
  lng: number;
}

// `mappableDefects` — the one filter that decides what the map may draw —
// lives in `lib/map-geo.ts`, NOT here. ⛔ This module imports the native SQLite
// driver and the API client, so nothing in it is reachable from a plain-Node
// unit test; a filter placed here could only ever be tested through the UI.
// The TYPES above are fine to import from here: they are erased at runtime.

/** A site's defects — ALL of them, placeable or not. Reads the mirror.
 *  Pass through `mappableDefects` before handing them to the map. */
export function getSiteDefects(siteId: string): SiteDefect[] {
  const rows = db
    .select({
      id: defects.id,
      lat: defects.lat,
      lng: defects.lng,
      severity: defects.severity,
      status: defects.status,
      fieldAssessment: defects.fieldAssessment,
      fieldAssessmentReview: defects.fieldAssessmentReview,
    })
    .from(defects)
    .where(eq(defects.siteId, siteId))
    .all();
  // ⛔ NO `continue` on a missing coordinate. That skip is what made the
  // un-placeable defects invisible; the caller decides what the map gets.
  return rows.map((r) => ({
    id: r.id,
    lat: r.lat,
    lng: r.lng,
    severity: r.severity,
    status: r.status,
    fieldAssessment: r.fieldAssessment,
    fieldAssessmentReview: r.fieldAssessmentReview,
  }));
}

export interface DefectDetail {
  id: string;
  severity: number;
  status: string;
  /** Location for the GPS-nav hand-off (M5); null if the defect isn't placed. */
  lat: number | null;
  lng: number | null;
  deltaTempC: number | null;
  thermalImageUrl: string | null;
  /** On-device copy of the thermal image, or null if it was never cached. The
   * sheet must prefer this: `thermalImageUrl` is a 900-second presigned link
   * that has almost certainly expired by the time it is rendered on site. */
  thermalImageLocalUri: string | null;
  rgbImageUrl: string | null;
  recommendedAction: string | null;
  notes: string | null;
  resolvedAt: string | null;
  /** Field assessment state — see lib/assessment.ts for the rules. */
  fieldAssessment: string | null;
  fieldAssessmentReason: string | null;
  fieldAssessmentAt: string | null;
  fieldAssessmentReview: string | null;
  fieldAssessmentReviewedAt: string | null;
  dismissedAt: string | null;
}

/** Full cached detail for one defect, for the tap-to-detail sheet (M4 β.3).
 * Null when the defect isn't in the mirror. Reads only. */
export function getDefectDetail(defectId: string): DefectDetail | null {
  const d = db.select().from(defects).where(eq(defects.id, defectId)).get();
  if (!d) return null;
  return {
    id: d.id,
    severity: d.severity,
    status: d.status,
    lat: d.lat,
    lng: d.lng,
    deltaTempC: d.deltaTempC,
    thermalImageUrl: d.thermalImageUrl,
    thermalImageLocalUri: d.thermalImageLocalUri,
    rgbImageUrl: d.rgbImageUrl,
    recommendedAction: d.recommendedAction,
    notes: d.notes,
    resolvedAt: d.resolvedAt,
    fieldAssessment: d.fieldAssessment,
    fieldAssessmentReason: d.fieldAssessmentReason,
    fieldAssessmentAt: d.fieldAssessmentAt,
    fieldAssessmentReview: d.fieldAssessmentReview,
    fieldAssessmentReviewedAt: d.fieldAssessmentReviewedAt,
    dismissedAt: d.dismissedAt,
  };
}
