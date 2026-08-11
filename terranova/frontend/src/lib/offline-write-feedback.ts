'use client';

import { toast } from 'sonner';

/**
 * Tell the user what actually happened to a write.
 *
 * 🔴 THE BUG THIS EXISTS TO PREVENT. `performJsonMutationOrQueue` catches ANY
 * fetch failure — a dropped connection, a VPN blip, CORS, the backend being
 * down — writes the request to IndexedDB, and RESOLVES. So every caller's
 * `onSuccess` ran, and every one of them showed a green "saved" toast over a
 * change the server never received. On the defect review surface that means an
 * analyst marks a defect resolved, sees confirmation, and the server still
 * says `new`.
 *
 * ⭐ Centralised deliberately. Three call sites each wrote their own success
 * toast, so fixing them one at a time would leave the next caller to reinvent
 * the same mistake — the exact pattern that produced the bug. There is one
 * place that decides how a write is reported.
 *
 * The queued message is a WARNING, not a success: the work is not lost, but it
 * is not done either, and the distinction is the whole point.
 */
export function notifyWriteResult(
  result: { queuedOffline?: true } | undefined,
  savedMessage: string,
): void {
  if (result?.queuedOffline) {
    toast.warning(`${savedMessage} — saved on this device only`, {
      description:
        'The connection dropped, so this has not reached the server yet. It ' +
        'will sync automatically — keep this browser open until the pending ' +
        'banner clears.',
      // Longer than a normal toast: this one asks the user to do something
      // (stay put), so it must outlast a glance.
      duration: 10_000,
    });
    return;
  }
  toast.success(savedMessage);
}
