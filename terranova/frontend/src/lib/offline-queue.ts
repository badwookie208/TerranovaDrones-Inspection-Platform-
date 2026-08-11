'use client';

/**
 * Offline mutation queue.
 *
 * When a network mutation (PATCH defect status / notes, POST defect photo)
 * fails because the device is offline, we serialize the request into
 * IndexedDB and return a synthetic success to the caller so the UI doesn't
 * block. On `window.online`, we drain the queue in FIFO order.
 *
 * Limitations:
 *   - Last-write-wins. No conflict detection: if a defect's status changed
 *     server-side while a tech was offline, the replayed PATCH overwrites.
 *     Acceptable for a single-tech-per-defect workflow; flag for review
 *     if multi-tech collaboration matters.
 *   - Photo uploads are stored as ArrayBuffer; large files balloon
 *     IndexedDB usage. The 20 MB per-photo cap on the backend bounds it.
 */
import { openDB, type IDBPDatabase } from 'idb';

const DB_NAME = 'terranova-offline';
//: Bumped to 2 to drop v1 records, which stored a bearer token. See `upgrade`.
const DB_VERSION = 2;
const STORE = 'mutations';

export type MutationKind = 'patch-defect' | 'upload-defect-photo' | 'other';

export interface QueuedMutation {
  id?: number;
  kind: MutationKind;
  url: string;
  method: 'POST' | 'PATCH' | 'DELETE' | 'PUT';
  /**
   * WHO enqueued this — never their credential.
   *
   * 🔴 THIS FIELD REPLACES `authToken`, WHICH PUT A LIVE BEARER TOKEN AT REST.
   * Two separate problems came from storing it:
   *
   *   1. The raw token sat in IndexedDB, readable from devtools by anyone with
   *      the device, and survived sign-out — nothing ever cleared this store.
   *   2. Replay re-sent it verbatim, so on a shared field tablet Tech A's
   *      queued writes could land under A's token while B was the signed-in
   *      user. The server records A; the person at the keyboard is B. For a
   *      platform that has to produce an audit trail, that is corruption, not
   *      just untidiness.
   *
   * Replay now resolves a FRESH token from the live session and only replays
   * items whose owner matches the current user, so a queued write can never be
   * sent under someone else's identity.
   */
  ownerId: string | null;
  jsonBody?: string;
  formFile?: {
    name: string;
    contentType: string;
    buffer: ArrayBuffer;
  };
  createdAt: number;
  /** human-readable hint used by the banner ("status → resolved", "photo for INV1") */
  label?: string;
}

/**
 * How many credential-bearing records the v1 → v2 upgrade discarded.
 *
 * Owner decision, 2026-08-11: legacy items are DROPPED rather than replayed.
 * They carry a token being removed and record no owner, so replaying them
 * would attribute one person's edits to whoever happens to be signed in — the
 * exact defect this change exists to close. Dropping loses at most the writes
 * queued before this deploy, and the count is surfaced rather than swallowed:
 * a silent discard would be the same class of lie as the success toast that
 * #632 removed.
 */
let _discardedLegacyCount = 0;

export function takeDiscardedLegacyCount(): number {
  const n = _discardedLegacyCount;
  _discardedLegacyCount = 0;
  return n;
}

let _db: IDBPDatabase | null = null;

async function db(): Promise<IDBPDatabase> {
  if (_db) return _db;
  _db = await openDB(DB_NAME, DB_VERSION, {
    upgrade(d, oldVersion, _newVersion, tx) {
      if (!d.objectStoreNames.contains(STORE)) {
        d.createObjectStore(STORE, { keyPath: 'id', autoIncrement: true });
        return;
      }
      // v1 records stored a bearer token and no owner. Both facts make them
      // unusable: the credential must not persist, and without an owner a
      // replay would be attributed to whoever is signed in now. Discard them,
      // counting so the UI can say it happened.
      if (oldVersion < 2) {
        const store = tx.objectStore(STORE);
        void store.getAll().then((rows: QueuedMutation[]) => {
          _discardedLegacyCount = rows.length;
          return store.clear();
        });
      }
    },
  });
  return _db;
}

export async function enqueueMutation(
  m: Omit<QueuedMutation, 'id' | 'createdAt'>,
): Promise<number> {
  const d = await db();
  return (await d.add(STORE, { ...m, createdAt: Date.now() })) as number;
}

export async function pendingCount(ownerId: string | null): Promise<number> {
  try {
    const rows = (await (await db()).getAll(STORE)) as QueuedMutation[];
    return rows.filter((m) => m.ownerId === ownerId).length;
  } catch {
    return 0;
  }
}

export async function listPending(): Promise<QueuedMutation[]> {
  const d = await db();
  return (await d.getAll(STORE)) as QueuedMutation[];
}

export async function dropMutation(id: number): Promise<void> {
  const d = await db();
  await d.delete(STORE, id);
}

export interface ReplayResult {
  attempted: number;
  succeeded: number;
  failed: number;
  /** Items belonging to a DIFFERENT user, deliberately left untouched. */
  skipped: number;
}

/**
 * Drain the queue as *this* user.
 *
 * ⚠️ IDENTITY IS SUPPLIED BY THE CALLER, NOT STORED. `ownerId` selects which
 * items belong to the signed-in user and `getToken` mints a credential at the
 * moment of replay. Items belonging to anyone else are left alone — a queued
 * write must never be re-sent under a different person's identity, which is
 * what storing the token per-item allowed.
 *
 * `skipped` counts other users' items so a caller can tell "nothing to do"
 * apart from "nothing of yours to do".
 */
export async function replayQueue(auth: {
  ownerId: string | null;
  getToken: () => Promise<string | null>;
}): Promise<ReplayResult> {
  const all = await listPending();
  const items = all.filter((m) => m.ownerId === auth.ownerId);
  const skipped = all.length - items.length;

  // One token for the whole drain: it is minted now, from the live session,
  // rather than read from disk.
  let token: string | null = null;
  if (items.length > 0) {
    try {
      token = await auth.getToken();
    } catch {
      // No credential means nothing can be replayed as this user. Report the
      // items as failed rather than dropping them.
      return { attempted: items.length, succeeded: 0, failed: items.length, skipped };
    }
  }

  let succeeded = 0;
  let failed = 0;
  for (const m of items) {
    try {
      const ok = await replayOne(m, token);
      if (ok) {
        if (m.id !== undefined) await dropMutation(m.id);
        succeeded++;
      } else {
        failed++;
      }
    } catch {
      failed++;
    }
  }
  return { attempted: items.length, succeeded, failed, skipped };
}

async function replayOne(m: QueuedMutation, token: string | null): Promise<boolean> {
  const headers: Record<string, string> = {};
  if (token) headers['Authorization'] = `Bearer ${token}`;

  let body: BodyInit | undefined;
  if (m.formFile) {
    const form = new FormData();
    const blob = new Blob([m.formFile.buffer], { type: m.formFile.contentType });
    form.append('file', blob, m.formFile.name);
    body = form;
  } else if (m.jsonBody !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = m.jsonBody;
  }

  const res = await fetch(m.url, { method: m.method, headers, body });
  return res.ok;
}

/**
 * Try a JSON mutation, falling back to enqueue on network error.
 * Returns { queued: true } if it was queued, { queued: false, response } if
 * the call went through.
 */
export async function performJsonMutationOrQueue(args: {
  url: string;
  method: QueuedMutation['method'];
  /** Used for THIS attempt only — never written to disk. */
  authToken: string | null;
  /** Who to attribute the write to if it has to be queued. */
  ownerId: string | null;
  body: unknown;
  kind: MutationKind;
  label?: string;
}): Promise<
  | { queued: true; id: number }
  | { queued: false; response: Response }
> {
  const jsonBody = JSON.stringify(args.body);
  try {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (args.authToken) headers['Authorization'] = `Bearer ${args.authToken}`;
    const res = await fetch(args.url, {
      method: args.method,
      headers,
      body: jsonBody,
    });
    return { queued: false, response: res };
  } catch {
    const id = await enqueueMutation({
      kind: args.kind,
      url: args.url,
      method: args.method,
      ownerId: args.ownerId,
      jsonBody,
      label: args.label,
    });
    return { queued: true, id };
  }
}

export async function performFileUploadOrQueue(args: {
  url: string;
  /** Used for THIS attempt only — never written to disk. */
  authToken: string | null;
  /** Who to attribute the upload to if it has to be queued. */
  ownerId: string | null;
  file: File;
  kind: MutationKind;
  label?: string;
}): Promise<
  | { queued: true; id: number }
  | { queued: false; response: Response }
> {
  try {
    const form = new FormData();
    form.append('file', args.file, args.file.name);
    const headers: Record<string, string> = {};
    if (args.authToken) headers['Authorization'] = `Bearer ${args.authToken}`;
    const res = await fetch(args.url, { method: 'POST', headers, body: form });
    return { queued: false, response: res };
  } catch {
    const buffer = await args.file.arrayBuffer();
    const id = await enqueueMutation({
      kind: args.kind,
      url: args.url,
      method: 'POST',
      ownerId: args.ownerId,
      formFile: {
        name: args.file.name,
        contentType: args.file.type || 'application/octet-stream',
        buffer,
      },
      label: args.label,
    });
    return { queued: true, id };
  }
}
