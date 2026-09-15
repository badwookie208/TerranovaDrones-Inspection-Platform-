import type { ApiDefect, ApiInspection, ApiSite } from '@/lib/api-types';

import { defectToRow, inspectionToRow, siteToRow } from './mappers';

describe('siteToRow', () => {
  const base: ApiSite = {
    id: 'site-1',
    organization_id: 'org-1',
    name: 'Permian Block A',
    vertical: 'solar',
    location_text: 'Midland, TX',
    centroid: { lat: 31.99, lng: -102.08 },
    capacity_mw: 420,
    updated_at: '2026-07-06T12:00:00Z',
  };

  it('splits the GeoPoint centroid into lat/lng columns', () => {
    const row = siteToRow(base);
    expect(row.lat).toBe(31.99);
    expect(row.lng).toBe(-102.08);
  });

  it('maps a null centroid to null lat/lng, not undefined', () => {
    const row = siteToRow({ ...base, centroid: null });
    expect(row.lat).toBeNull();
    expect(row.lng).toBeNull();
  });

  it('copies scalar fields straight through', () => {
    const row = siteToRow(base);
    expect(row).toMatchObject({
      id: 'site-1',
      organizationId: 'org-1',
      name: 'Permian Block A',
      vertical: 'solar',
      locationText: 'Midland, TX',
      capacityMw: 420,
      updatedAt: '2026-07-06T12:00:00Z',
    });
  });
});

describe('inspectionToRow', () => {
  it('maps snake_case wire fields to camelCase columns', () => {
    const wire: ApiInspection = {
      id: 'insp-1',
      site_id: 'site-1',
      inspection_date: '2026-07-01T00:00:00Z',
      status: 'complete',
      inspection_type: 'routine',
      pilot_name: 'A. Tech',
      orthomosaic_thermal_url: 'https://x/thermal.tif',
      updated_at: '2026-07-06T12:00:00Z',
    };
    expect(inspectionToRow(wire)).toEqual({
      id: 'insp-1',
      siteId: 'site-1',
      inspectionDate: '2026-07-01T00:00:00Z',
      status: 'complete',
      inspectionType: 'routine',
      pilotName: 'A. Tech',
      orthomosaicThermalUrl: 'https://x/thermal.tif',
      updatedAt: '2026-07-06T12:00:00Z',
    });
  });
});

describe('defectToRow', () => {
  const wire: ApiDefect = {
    id: 'def-1',
    inspection_id: 'insp-1',
    severity: 4,
    status: 'new',
    location: { lat: 32.0, lng: -102.1 },
    delta_temp_c: 18.5,
    thermal_image_url: 'https://x/def.tif',
    rgb_image_url: null,
    recommended_action: 'Replace module',
    notes: null,
    resolved_at: null,
    field_assessment: null,
    field_assessment_by: null,
    field_assessment_at: null,
    field_assessment_reason: null,
    field_assessment_review: null,
    field_assessment_reviewed_by: null,
    field_assessment_reviewed_at: null,
    dismissed_by: null,
    dismissed_at: null,
    updated_at: '2026-07-06T12:00:00Z',
  };

  it('carries every field-assessment column, so a rejected proposal survives the pull', () => {
    // If one of these were dropped the upsert would write NULL over it on every
    // sync and the office's answer would vanish from the phone with no trace.
    const reviewed = defectToRow(
      {
        ...wire,
        field_assessment: 'not_a_defect',
        field_assessment_by: 'user-tech',
        field_assessment_at: '2026-09-15T10:00:00Z',
        field_assessment_reason: 'ground glint, not a module',
        field_assessment_review: 'rejected',
        field_assessment_reviewed_by: 'user-office',
        field_assessment_reviewed_at: '2026-09-15T11:00:00Z',
        dismissed_by: null,
        dismissed_at: null,
      },
      's',
    );
    expect(reviewed).toMatchObject({
      fieldAssessment: 'not_a_defect',
      fieldAssessmentBy: 'user-tech',
      fieldAssessmentAt: '2026-09-15T10:00:00Z',
      fieldAssessmentReason: 'ground glint, not a module',
      fieldAssessmentReview: 'rejected',
      fieldAssessmentReviewedBy: 'user-office',
      fieldAssessmentReviewedAt: '2026-09-15T11:00:00Z',
      dismissedBy: null,
      dismissedAt: null,
    });
    // Nulls stay null (not undefined): undefined in an upsert SET is what
    // blanks a column.
    const bare = defectToRow(wire, 's');
    for (const k of [
      'fieldAssessment', 'fieldAssessmentBy', 'fieldAssessmentAt',
      'fieldAssessmentReason', 'fieldAssessmentReview',
      'fieldAssessmentReviewedBy', 'fieldAssessmentReviewedAt',
      'dismissedBy', 'dismissedAt',
    ] as const) {
      expect(bare[k]).toBeNull();
    }
  });

  it('stamps siteId from the sync response, not the defect payload', () => {
    // ApiDefect carries inspection_id but no site_id — the engine passes the
    // owning site of the sync response.
    const row = defectToRow(wire, 'site-99');
    expect(row.siteId).toBe('site-99');
    expect(row.inspectionId).toBe('insp-1');
  });

  it('splits location into lat/lng and preserves nulls', () => {
    expect(defectToRow(wire, 's').lat).toBe(32.0);
    expect(defectToRow(wire, 's').lng).toBe(-102.1);
    const noLoc = defectToRow({ ...wire, location: null }, 's');
    expect(noLoc.lat).toBeNull();
    expect(noLoc.lng).toBeNull();
  });
});
