/** Pure payload builders for the outbound mutation queue (M3 β.3). Kept free of
 * any DB/native import so they're unit-testable on plain Node (this is the
 * module the jest harness exercises). */

import type { FieldAssessment } from '@/lib/api-types';

/** The kinds of offline edits the field app can queue: mark a defect resolved,
 * attach a resolution photo (M5 β.2), or propose a field assessment
 * ("not a defect" / "duplicate" / "needs another visit") for the office to
 * confirm. A new op rather than a reuse of `'resolve'`: that builder hardcodes
 * `status`, and a proposal must never carry one. */
export type OutboxOp = 'resolve' | 'photo' | 'field-assessment';

/** Body sent to `PATCH /api/v1/defects/{id}` to mark a defect resolved. The
 * backend stamps `resolved_at` server-side on the status transition, so we only
 * send `status` (+ optional notes). */
export interface ResolvePayload {
  status: 'resolved';
  notes?: string;
}

/** The server's bound on `notes` (`DefectUpdate.notes`, max_length=4000).
 * Mirrored here so an over-long note is trimmed on the device rather than
 * queued, refused with a 422 the technician never asked for, and parked. */
export const NOTES_MAX_LENGTH = 4000;

/** Build the PATCH body for a mark-resolved edit. Notes are included only when
 * non-empty so we never overwrite server notes with a blank string, and are
 * truncated to the server's limit so the queue cannot poison itself. */
export function buildResolvePayload(opts?: {
  notes?: string | null;
}): ResolvePayload {
  const notes = opts?.notes?.trim().slice(0, NOTES_MAX_LENGTH);
  return notes ? { status: 'resolved', notes } : { status: 'resolved' };
}

/** A queued resolution photo — the on-device file uri to upload later (M5 β.2).
 * The file is uploaded (multipart) and then deleted on success. */
export interface PhotoPayload {
  localUri: string;
}

export function buildPhotoPayload(localUri: string): PhotoPayload {
  return { localUri };
}

/** Body sent to `PATCH /api/v1/defects/{id}` to propose an assessment. The
 * server requires the reason (422 without one) and refuses a `status` riding
 * alongside, so neither is optional or present here. */
export interface FieldAssessmentPayload {
  field_assessment: FieldAssessment;
  field_assessment_reason: string;
}

/** Body to withdraw an unreviewed proposal. An explicit null is the withdraw
 * signal on the server; omitting the key would be a no-op. A reason must NOT
 * travel with it — the server refuses that pairing (422). */
export interface WithdrawAssessmentPayload {
  field_assessment: null;
}

/** The server's bound on `field_assessment_reason` (`DefectUpdate`,
 * max_length=4000) — same reason as NOTES_MAX_LENGTH: trim on the device rather
 * than queue a 422. */
export const ASSESSMENT_REASON_MAX_LENGTH = 4000;

/** Why a reason is refused before it is queued, in the technician's words —
 * or null when it is acceptable. The server would refuse an empty reason with
 * a 422, which parks the item; better to say so before the tap lands. */
export function assessmentReasonProblem(reason: string | null | undefined): string | null {
  if (!reason || reason.trim().length === 0) {
    return 'Say why — the office confirms or rejects on the reason.';
  }
  return null;
}

/** Build the PATCH body for a proposal. Returns null when the reason is blank
 * so a caller cannot queue what the server will refuse. */
export function buildFieldAssessmentPayload(
  assessment: FieldAssessment,
  reason: string | null | undefined,
): FieldAssessmentPayload | null {
  if (assessmentReasonProblem(reason)) return null;
  return {
    field_assessment: assessment,
    field_assessment_reason: (reason as string).trim().slice(0, ASSESSMENT_REASON_MAX_LENGTH),
  };
}

export function buildWithdrawAssessmentPayload(): WithdrawAssessmentPayload {
  return { field_assessment: null };
}
