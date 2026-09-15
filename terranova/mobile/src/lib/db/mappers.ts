/** Pure mappers: Phase-0 sync wire shapes → local mirror rows. Kept free of any
 * DB/native dependency so they're unit-testable on plain Node (β.2/β.3 add the
 * test runner). The flat GeoPoint {lat,lng} is split into columns; everything
 * else is a straight copy of the fields the app renders. */

import type { ApiDefect, ApiInspection, ApiSite } from '@/lib/api-types';

import type { DefectRow, InspectionRow, SiteRow } from './schema';

export function siteToRow(s: ApiSite): SiteRow {
  return {
    id: s.id,
    organizationId: s.organization_id,
    name: s.name,
    vertical: s.vertical,
    locationText: s.location_text,
    lat: s.centroid?.lat ?? null,
    lng: s.centroid?.lng ?? null,
    capacityMw: s.capacity_mw,
    updatedAt: s.updated_at,
  };
}

export function inspectionToRow(i: ApiInspection): InspectionRow {
  return {
    id: i.id,
    siteId: i.site_id,
    inspectionDate: i.inspection_date,
    status: i.status,
    inspectionType: i.inspection_type,
    pilotName: i.pilot_name,
    orthomosaicThermalUrl: i.orthomosaic_thermal_url,
    updatedAt: i.updated_at,
  };
}

/** Defects arrive scoped to one site's sync response, so `siteId` is stamped
 * from the response's site rather than the defect payload (which carries only
 * `inspection_id`). */
export function defectToRow(d: ApiDefect, siteId: string): DefectRow {
  return {
    id: d.id,
    inspectionId: d.inspection_id,
    siteId,
    severity: d.severity,
    status: d.status,
    lat: d.location?.lat ?? null,
    lng: d.location?.lng ?? null,
    deltaTempC: d.delta_temp_c,
    thermalImageUrl: d.thermal_image_url,
    // Local cache state is this device's, not the server's. Null on INSERT (a
    // defect we have never cached); on CONFLICT `defectSet` drops these two so
    // an existing cached path survives the upsert.
    thermalImageLocalUri: null,
    thermalImageCachedFor: null,
    rgbImageUrl: d.rgb_image_url,
    recommendedAction: d.recommended_action,
    notes: d.notes,
    resolvedAt: d.resolved_at,
    // ⚠️ All nine must be mapped. A missing one here would be `undefined`, the
    // upsert would write NULL over it on every pull, and a rejected proposal
    // would vanish from the phone with no trace — the exact failure the
    // second-signature memo names for this file.
    fieldAssessment: d.field_assessment,
    fieldAssessmentBy: d.field_assessment_by,
    fieldAssessmentAt: d.field_assessment_at,
    fieldAssessmentReason: d.field_assessment_reason,
    fieldAssessmentReview: d.field_assessment_review,
    fieldAssessmentReviewedBy: d.field_assessment_reviewed_by,
    fieldAssessmentReviewedAt: d.field_assessment_reviewed_at,
    dismissedBy: d.dismissed_by,
    dismissedAt: d.dismissed_at,
    updatedAt: d.updated_at,
  };
}
