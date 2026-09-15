/** Retry policy for the outbound mutation queue.
 *
 * Pure — no DB, no native, no API import — so the jest harness can exercise it
 * on plain Node. `sync.ts` pulls in the SQLite driver and the API client, so
 * nothing that lives in there is reachable from a test; this is the module that
 * holds the decision, and `drainOutbox` only acts on it.
 *
 * WHY THIS EXISTS. The drain used to `catch {}` every failure identically,
 * increment an `attempts` counter nothing read, and `break`. That is correct
 * for "no signal" — everything after will fail too, and stopping preserves
 * FIFO order. It is wrong for a rejection the server will never accept: the
 * poisoned item sits at the head of the queue and blocks every later resolve
 * and photo, for every site, permanently — while the optimistic mirror keeps
 * showing a green tick over work the office will never receive.
 *
 * `attempts` is now READ, by `isExhausted`: a transient failure that keeps
 * recurring (a photo whose file the OS purged) is stuck rather than unlucky,
 * and blocks the queue exactly like a refusal unless it is eventually parked
 * too.
 */

/** What to do with a failed outbox item. */
export type OutboxFailureKind =
  /** The server refused it and will refuse it again. Park it and move on. */
  | 'permanent'
  /** Offline, timeout, or a server-side blip. Keep it queued, stop draining. */
  | 'transient';

/** HTTP statuses that are 4xx but genuinely worth retrying.
 *
 *  - 408 request timeout, 429 rate limited: both say "later", not "never".
 *  - 401 unauthenticated: ⚠️ the important one. Clerk session tokens are
 *    short-lived and `getToken()` refreshes over the network, so on weak signal
 *    a push can leave with a stale or absent token and the backend answers 401
 *    ("Missing bearer token" / "Invalid token"). Parking on 401 would set aside
 *    the technician's ENTIRE queue in one pass — park-and-continue means every
 *    remaining item meets the same 401 — over a routine token refresh. The
 *    remedy for 401 is re-authenticating, not abandoning the work.
 *
 * 403 is deliberately NOT here: that is a settled answer about this caller and
 * this record, and retrying it forever is what jammed the queue to begin with. */
const RETRYABLE_CLIENT_STATUSES = new Set([401, 408, 429]);

/** Transient failures retry forever, which is right for "no signal" and wrong
 * for an item that can never succeed — a photo whose file the OS purged
 * rejects with a network-shaped error every time, and would block the queue
 * behind it indefinitely and silently, which is the original bug wearing a
 * different status code. After this many tries an item is parked so the rest
 * can move. Generous on purpose: a genuinely offline week must not discard a
 * day's work. */
export const MAX_TRANSIENT_ATTEMPTS = 8;

/** True once a transient failure has recurred often enough to be treated as
 * stuck. `attempts` is the count BEFORE this failure is recorded. */
export function isExhausted(attempts: number): boolean {
  return attempts + 1 >= MAX_TRANSIENT_ATTEMPTS;
}

/** Read an HTTP status off an unknown thrown value.
 *
 * Duck-typed on purpose: this module must not import `api.ts` (which reaches
 * for `fetch` and env config) to stay testable, and a thrown value in JS is
 * `unknown` regardless. A `fetch` network rejection is a plain `TypeError` with
 * no status, which is exactly the "transient" case. */
export function httpStatusOf(err: unknown): number | undefined {
  if (typeof err !== 'object' || err === null) return undefined;
  const status = (err as { status?: unknown }).status;
  return typeof status === 'number' && Number.isFinite(status)
    ? status
    : undefined;
}

/** Classify a failed push.
 *
 * ⚠️ Defaults to `transient`. An unknown failure must keep the technician's
 * work queued rather than park it — parking is the lossy direction, and the
 * whole point of this change is to stop quietly discarding field verdicts. */
export function classifyOutboxFailure(err: unknown): OutboxFailureKind {
  const status = httpStatusOf(err);
  if (status === undefined) return 'transient';
  if (status >= 400 && status < 500 && !RETRYABLE_CLIENT_STATUSES.has(status)) {
    return 'permanent';
  }
  return 'transient';
}

/** The server's own sentence for a refusal, if it sent one.
 *
 * The backend's error envelope is `{"error": {"code", "message", "details"}}`
 * and `message` is written for a person (e.g. "This finding was dismissed by
 * the office; only the office can reopen it."). Duck-typed off the thrown
 * value's `body` string, like `httpStatusOf`; anything unparseable yields
 * undefined and the generic wording below is used. Bounded so a runaway body
 * cannot become a banner. */
export function serverMessageOf(err: unknown): string | undefined {
  if (typeof err !== 'object' || err === null) return undefined;
  const body = (err as { body?: unknown }).body;
  if (typeof body !== 'string' || body.length === 0) return undefined;
  try {
    const parsed = JSON.parse(body) as { error?: { message?: unknown } };
    const msg = parsed?.error?.message;
    if (typeof msg === 'string' && msg.trim().length > 0) {
      return msg.trim().slice(0, 200);
    }
  } catch {
    // Not JSON — nothing to quote.
  }
  return undefined;
}

/** A short, plain-language reason for a parked item, for the technician —
 * never a raw status code or a stack.
 *
 * `serverMessage` is the backend's own sentence, when it sent one. It is used
 * for the two statuses whose meaning depends on WHY: a 409 is "the office has
 * already ruled on this" or "you are resolving something you flagged", and
 * only the server knows which; a 422 is "what was wrong with the details". */
export function describeParkedFailure(
  status: number | undefined,
  serverMessage?: string,
): string {
  switch (status) {
    // NB: 401 never reaches here — it is retryable (an expired session is not
    // a refusal). Saying "not allowed" for a token refresh would be false.
    case 403:
      return 'you are not allowed to change this defect';
    case 404:
      return 'this defect is no longer assigned to you';
    case 409:
      return serverMessage
        ? `it conflicts with what the office has already decided: ${serverMessage}`
        : 'it conflicts with what the office has already decided';
    case 413:
      return 'the photo was too large';
    case 415:
      return 'that file type is not accepted';
    case 422:
      return serverMessage
        ? `the server rejected the details: ${serverMessage}`
        : 'the server rejected the details';
    default:
      return 'the server rejected it';
  }
}

/** Reason for an item parked after repeated transient failures rather than a
 * refusal — a different thing, and the technician should not be told the
 * server rejected work it never actually saw. */
export const EXHAUSTED_REASON = 'it could not be sent after repeated tries';

/** Ops whose 409 means "the office has already answered": the server's row IS
 * the resolution, and the queued item's intent is moot. A proposal refused
 * because the office dismissed the finding first, or a withdrawal refused
 * because the office reviewed it first, should not sit parked forever — a
 * retry re-sends the same body and meets the same 409, and nothing a
 * technician can do makes it succeed. The re-pull (cursor reset) shows them
 * the office's actual answer on the finding itself. A parked RESOLVE is
 * different: that is work only the device holds. */
const OPS_SUPERSEDED_BY_A_409 = new Set(['field-assessment']);

/** What the drain should do with one failed item. */
export interface OutboxOutcome {
  /** `park` sets the row aside and lets the queue move; `defer` leaves it
   * queued and stops the drain to preserve FIFO order; `discard` drops the
   * row because the server's own state has superseded it (see
   * OPS_SUPERSEDED_BY_A_409) — the mirror must still re-pull. */
  action: 'park' | 'defer' | 'discard';
  /** Whether to keep draining after this item. Only a permanent refusal is
   * safe to step over — anything network-shaped means the rest will fail too. */
  keepDraining: boolean;
  status: number | undefined;
  /** Plain-language reason, set only when parking. */
  reason: string | null;
}

/** The whole per-item decision, as one pure function.
 *
 * 🔑 This exists so the branch logic is TESTABLE. `drainOutbox` lives in
 * `sync.ts`, which imports the native SQLite driver and is therefore
 * unreachable from a plain-Node jest run — so a loop that decided for itself
 * would be the untested heart of this change. The loop now only executes what
 * this returns.
 *
 * @param attempts the row's attempt count BEFORE this failure.
 * @param op the outbox op, for the one status whose meaning depends on it. */
export function decideOutboxOutcome(
  err: unknown,
  attempts: number,
  op?: string,
): OutboxOutcome {
  const status = httpStatusOf(err);
  if (status === 409 && op !== undefined && OPS_SUPERSEDED_BY_A_409.has(op)) {
    return {
      action: 'discard',
      keepDraining: true,
      status,
      reason: describeParkedFailure(status, serverMessageOf(err)),
    };
  }
  if (classifyOutboxFailure(err) === 'permanent') {
    return {
      action: 'park',
      keepDraining: true,
      status,
      reason: describeParkedFailure(status, serverMessageOf(err)),
    };
  }
  if (isExhausted(attempts)) {
    return {
      action: 'park',
      keepDraining: false,
      status,
      reason: EXHAUSTED_REASON,
    };
  }
  return { action: 'defer', keepDraining: false, status, reason: null };
}

/** The banner a technician sees when items could not be sent. Names the count
 * and says plainly that the work did NOT reach the office — the failure this
 * whole change exists to stop hiding. */
export function parkedBannerText(parked: number): string | null {
  if (parked <= 0) return null;
  return parked === 1
    ? '1 update could not be sent to the office and still needs attention.'
    : `${parked} updates could not be sent to the office and still need attention.`;
}
