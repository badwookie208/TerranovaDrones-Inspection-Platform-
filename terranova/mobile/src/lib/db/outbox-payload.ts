/** Pure payload builders for the outbound mutation queue (M3 β.3). Kept free of
 * any DB/native import so they're unit-testable on plain Node (this is the
 * module the jest harness exercises). */

/** The kinds of offline edits the field app can queue. v1 has one: resolving a
 * defect. Widen this union as M5 adds more field mutations. */
export type OutboxOp = 'resolve';

/** Body sent to `PATCH /api/v1/defects/{id}` to mark a defect resolved. The
 * backend stamps `resolved_at` server-side on the status transition, so we only
 * send `status` (+ optional notes). */
export interface ResolvePayload {
  status: 'resolved';
  notes?: string;
}

/** Build the PATCH body for a mark-resolved edit. Notes are included only when
 * non-empty so we never overwrite server notes with a blank string. */
export function buildResolvePayload(opts?: {
  notes?: string | null;
}): ResolvePayload {
  const notes = opts?.notes?.trim();
  return notes ? { status: 'resolved', notes } : { status: 'resolved' };
}
