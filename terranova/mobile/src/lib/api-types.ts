/** Wire shapes returned by the Phase-0 field sync API. These mirror the
 * backend Read models (SiteRead / InspectionRead / DefectRead) but carry only
 * the fields the field app renders — the mirror is a disposable cache, not a
 * full replica, so it's fine to omit columns and re-derive on a schema bump.
 * Source of truth: terranova/backend/app/schemas/{site,inspection,defect}.py */

export interface GeoPoint {
  lat: number;
  lng: number;
}

export interface ApiSite {
  id: string;
  organization_id: string;
  name: string;
  vertical: string;
  location_text: string | null;
  centroid: GeoPoint | null;
  capacity_mw: number | null;
  updated_at: string; // ISO-8601
}

export interface ApiInspection {
  id: string;
  site_id: string;
  inspection_date: string;
  status: string;
  inspection_type: string;
  pilot_name: string | null;
  orthomosaic_thermal_url: string | null;
  updated_at: string;
}

export interface ApiDefect {
  id: string;
  inspection_id: string;
  severity: number;
  status: string;
  location: GeoPoint | null;
  delta_temp_c: number | null;
  thermal_image_url: string | null;
  rgb_image_url: string | null;
  recommended_action: string | null;
  notes: string | null;
  resolved_at: string | null;
  updated_at: string;
}

/** `GET /api/v1/field/sites/{site_id}/sync?since=<cursor>` response. */
export interface FieldSyncResponse {
  cursor: string; // ISO-8601 high-watermark to send back next time
  site: ApiSite;
  inspections: ApiInspection[];
  defects: ApiDefect[];
  deleted_ids: string[]; // defect tombstones (empty in v1)
}
