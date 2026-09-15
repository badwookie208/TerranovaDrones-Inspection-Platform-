/** Drizzle schema for the offline mirror (M3 β.1). Typed source of truth for
 * every local query in β.2/β.3. Dates are stored as ISO-8601 text — SQLite has
 * no date type and lexical compare on identical-format UTC strings is a correct
 * `updated_at` high-watermark for last-write-wins (see the M3 arc memo, LBD-2).
 *
 * The DDL that actually creates these tables lives in ./bootstrap.ts and MUST
 * be kept in sync with the columns here. Drift is cheap to recover from: the
 * mirror is a disposable cache, so a SCHEMA_VERSION bump drops + recreates and
 * forces a full re-sync rather than migrating data. */

import { sql } from 'drizzle-orm';
import { integer, real, sqliteTable, text } from 'drizzle-orm/sqlite-core';

export const sites = sqliteTable('sites', {
  id: text('id').primaryKey(),
  organizationId: text('organization_id').notNull(),
  name: text('name').notNull(),
  vertical: text('vertical').notNull(),
  locationText: text('location_text'),
  lat: real('lat'),
  lng: real('lng'),
  capacityMw: real('capacity_mw'),
  updatedAt: text('updated_at').notNull(),
});

export const inspections = sqliteTable('inspections', {
  id: text('id').primaryKey(),
  siteId: text('site_id').notNull(),
  inspectionDate: text('inspection_date').notNull(),
  status: text('status').notNull(),
  inspectionType: text('inspection_type').notNull(),
  pilotName: text('pilot_name'),
  orthomosaicThermalUrl: text('orthomosaic_thermal_url'),
  updatedAt: text('updated_at').notNull(),
});

export const defects = sqliteTable('defects', {
  id: text('id').primaryKey(),
  inspectionId: text('inspection_id').notNull(),
  // Denormalized from the sync response (defects arrive scoped to one site);
  // lets the map query a site's defects without joining through inspections.
  siteId: text('site_id').notNull(),
  severity: integer('severity').notNull(),
  status: text('status').notNull(),
  lat: real('lat'),
  lng: real('lng'),
  deltaTempC: real('delta_temp_c'),
  thermalImageUrl: text('thermal_image_url'),
  // Local copy of the thermal image, pulled during sync. The URL above is a
  // 900-second presigned link and is useless by the time the tech is on site;
  // see lib/db/thermal-cache.ts.
  thermalImageLocalUri: text('thermal_image_local_uri'),
  // The defect `updated_at` the cached file corresponds to. NOT the URL — a
  // presigned URL is a new string every sync, so it cannot be a cache key.
  thermalImageCachedFor: text('thermal_image_cached_for'),
  rgbImageUrl: text('rgb_image_url'),
  recommendedAction: text('recommended_action'),
  notes: text('notes'),
  resolvedAt: text('resolved_at'),
  // Field assessment ("field proposes, office confirms"). Server-owned like
  // every other column here except the two cache columns above: the pull
  // overwrites them, which is how a rejected proposal reaches the phone.
  fieldAssessment: text('field_assessment'),
  fieldAssessmentBy: text('field_assessment_by'),
  fieldAssessmentAt: text('field_assessment_at'),
  fieldAssessmentReason: text('field_assessment_reason'),
  fieldAssessmentReview: text('field_assessment_review'),
  fieldAssessmentReviewedBy: text('field_assessment_reviewed_by'),
  fieldAssessmentReviewedAt: text('field_assessment_reviewed_at'),
  dismissedBy: text('dismissed_by'),
  dismissedAt: text('dismissed_at'),
  updatedAt: text('updated_at').notNull(),
});

/** One row per assigned site: the last sync cursor (server updated_at
 * high-watermark) and when we last pulled. β.2 reads/writes this. */
export const syncMeta = sqliteTable('sync_meta', {
  siteId: text('site_id').primaryKey(),
  cursor: text('cursor'),
  lastSyncedAt: text('last_synced_at'),
});

/** Outbound mutation queue (β.3): offline mark-resolved, resolution photos.
 *
 * ⚠️ NOT a cache. Every other table here is re-derivable from the server; this
 * one holds work that exists ONLY on the device until it drains. Treat it as
 * the technician's notebook, not as state you may rebuild. */
export const outbox = sqliteTable('outbox', {
  id: integer('id').primaryKey({ autoIncrement: true }),
  defectId: text('defect_id').notNull(),
  op: text('op').notNull(), // e.g. 'resolve'
  payload: text('payload').notNull(), // JSON
  queuedAt: text('queued_at')
    .notNull()
    .default(sql`(strftime('%Y-%m-%dT%H:%M:%fZ','now'))`),
  attempts: integer('attempts').notNull().default(0),
  /** Set when the server PERMANENTLY refused this item (see outbox-retry.ts).
   * A parked row is skipped by the drain so it cannot block the queue behind
   * it, and is never deleted — it is the only copy of that work. Non-null
   * means: this did NOT reach the office, and a person has to look. */
  failedAt: text('failed_at'),
  failedStatus: integer('failed_status'),
  failedReason: text('failed_reason'),
});

export type SiteRow = typeof sites.$inferSelect;
export type InspectionRow = typeof inspections.$inferSelect;
export type DefectRow = typeof defects.$inferSelect;
export type SyncMetaRow = typeof syncMeta.$inferSelect;
export type OutboxRow = typeof outbox.$inferSelect;
