'use client';

/**
 * Who is making an offline-queued write, and what credential proves it.
 *
 * ⭐ ONE COPY. This logic existed verbatim in three hooks — `use-site-detail`,
 * `use-bulk-defects` and `use-defect-photo` each carried their own
 * `resolveAuthToken`. Adding owner resolution to three copies is how the next
 * divergence starts, and this module has already produced two bugs of exactly
 * that shape today.
 *
 * 🔴 THE OWNER ID IS PERSISTED; THE TOKEN NEVER IS. The queue used to store a
 * live bearer token per item, which sat in IndexedDB across sign-out and was
 * replayed verbatim — so on a shared tablet one tech's queued writes could be
 * sent, and audit-logged, under a token belonging to someone who was no longer
 * at the device. The queue now records only WHO enqueued a write and mints a
 * fresh credential at replay time.
 */

const DEV_EMAIL_KEY = 'terranova:dev_user_email';

function devBypassEnabled(): boolean {
  return process.env.NEXT_PUBLIC_AUTH_DEV_BYPASS === 'true';
}

/* eslint-disable @typescript-eslint/no-explicit-any */
function clerk(): any {
  return typeof window === 'undefined' ? undefined : (window as any).Clerk;
}
/* eslint-enable @typescript-eslint/no-explicit-any */

/**
 * A stable identifier for the signed-in user, safe to persist.
 *
 * Returns `null` when nobody is signed in. `null` is a real owner value: items
 * enqueued with no identity only ever replay for a caller that also has none,
 * so they can never be attributed to a signed-in person by accident.
 */
export function resolveQueueOwnerId(): string | null {
  if (devBypassEnabled()) {
    return typeof localStorage === 'undefined'
      ? null
      : localStorage.getItem(DEV_EMAIL_KEY);
  }
  // Clerk's user id, not the email: it does not change when a user updates
  // their address, so a queued item stays attributable across that edit.
  return clerk()?.user?.id ?? null;
}

/** Mint a credential for the CURRENT session. Never stored. */
export async function resolveQueueToken(): Promise<string | null> {
  if (devBypassEnabled()) {
    const email =
      typeof localStorage === 'undefined' ? null : localStorage.getItem(DEV_EMAIL_KEY);
    return email ? `dev-${email}` : null;
  }
  return (await clerk()?.session?.getToken?.()) ?? null;
}

/** Both at once, for the enqueue path. */
export async function resolveQueueIdentity(): Promise<{
  ownerId: string | null;
  token: string | null;
}> {
  return { ownerId: resolveQueueOwnerId(), token: await resolveQueueToken() };
}
