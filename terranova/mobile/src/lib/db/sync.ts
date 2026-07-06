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

import { eq, inArray, notInArray, sql } from 'drizzle-orm';

import { apiGet } from '@/lib/api';
import type { FieldSyncResponse } from '@/lib/api-types';

import { db } from './index';
import { defectToRow, inspectionToRow, siteToRow } from './mappers';
import {
  defects,
  inspections,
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
  const { id: _id, ...rest } = r;
  return rest;
}

export interface SyncSummary {
  syncedAt: string;
  syncedSiteIds: string[];
  failedSiteIds: string[];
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

    for (const d of delta.defects) {
      const row = defectToRow(d, siteId);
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

  return syncedAt;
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

  return { syncedAt, syncedSiteIds, failedSiteIds };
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
  defectCount: number;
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
  const meta = db.select().from(syncMeta).where(eq(syncMeta.siteId, siteId)).get();
  return {
    id: site.id,
    name: site.name,
    vertical: site.vertical,
    capacity_mw: site.capacityMw,
    location_text: site.locationText,
    defectCount: count?.n ?? 0,
    lastSyncedAt: meta?.lastSyncedAt ?? null,
  };
}
