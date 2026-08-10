/**
 * Read the human-readable message out of an API error response.
 *
 * 🔴 WHY THIS EXISTS. The backend returns every error in the envelope defined by
 * `app/middleware/errors.py`:
 *
 *     { "error": { "code": "CONFLICT", "message": "...", "details": {} } }
 *
 * Six call sites read FastAPI's bare `.detail` instead. That key is never
 * present, so every one of them silently fell through to its generic fallback —
 * "Failed to accept quote", "Failed to onboard customer" — and the real reason
 * never reached the user.
 *
 * The first was found in #583, where a carefully worded 409 naming the exact
 * invoice ("Quote 12 is already invoiced as INV-00042 … Void that invoice to
 * reissue.") was replaced by "Failed to generate invoice". Fixing one hook left
 * five more, so this is the shared reader they all use.
 *
 * ⚠️ THE `?? fallback` SHAPE IS WHY IT WAS INVISIBLE. A missed parse and a
 * genuinely absent message render identically, so the bug cannot look like a
 * bug — the UI always shows *something* plausible. That is what makes a helper
 * worth more than six correct copies: there is one place to be wrong, and one
 * place that gets tested.
 */

/** The backend's error envelope, plus the bare `detail` some clients still send. */
type ApiErrorBody = {
  error?: { code?: string; message?: string; details?: unknown };
  /** FastAPI's default shape. Kept as a fallback for any endpoint or proxy
   *  that has not been moved onto the envelope. */
  detail?: unknown;
};

/**
 * The message to show a user, or `fallback` when the response carries none.
 *
 * Accepts `unknown` because `res.error` is untyped at every call site; narrowing
 * happens here rather than six times with six `as any` casts.
 */
export function apiErrorMessage(error: unknown, fallback: string): string {
  if (!error || typeof error !== 'object') return fallback;

  const body = error as ApiErrorBody;

  // The envelope first — this is what the platform actually returns.
  const enveloped = body.error?.message;
  if (typeof enveloped === 'string' && enveloped.trim()) return enveloped;

  // Bare `detail`, for anything not yet on the envelope. A non-string detail
  // (FastAPI sends an ARRAY for 422 validation errors) is not a user-facing
  // message, so it falls through rather than rendering "[object Object]".
  if (typeof body.detail === 'string' && body.detail.trim()) return body.detail;

  return fallback;
}

/** The stable error code, when the envelope carries one. Lets a caller branch
 *  on the kind of failure instead of matching on message text, which breaks the
 *  moment the wording is improved. */
export function apiErrorCode(error: unknown): string | undefined {
  if (!error || typeof error !== 'object') return undefined;
  const code = (error as ApiErrorBody).error?.code;
  return typeof code === 'string' && code ? code : undefined;
}
