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
const DB_VERSION = 1;
const STORE = 'mutations';

export type MutationKind = 'patch-defect' | 'upload-defect-photo' | 'other';

export interface QueuedMutation {
  id?: number;
  kind: MutationKind;
  url: string;
  method: 'POST' | 'PATCH' | 'DELETE' | 'PUT';
  authToken: string | null;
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

let _db: IDBPDatabase | null = null;

async function db(): Promise<IDBPDatabase> {
  if (_db) return _db;
  _db = await openDB(DB_NAME, DB_VERSION, {
    upgrade(d) {
      if (!d.objectStoreNames.contains(STORE)) {
        d.createObjectStore(STORE, { keyPath: 'id', autoIncrement: true });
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

export async function pendingCount(): Promise<number> {
  try {
    const d = await db();
    return d.count(STORE);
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
}

export async function replayQueue(): Promise<ReplayResult> {
  const items = await listPending();
  let succeeded = 0;
  let failed = 0;
  for (const m of items) {
    try {
      const ok = await replayOne(m);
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
  return { attempted: items.length, succeeded, failed };
}

async function replayOne(m: QueuedMutation): Promise<boolean> {
  const headers: Record<string, string> = {};
  if (m.authToken) headers['Authorization'] = `Bearer ${m.authToken}`;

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
  authToken: string | null;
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
      authToken: args.authToken,
      jsonBody,
      label: args.label,
    });
    return { queued: true, id };
  }
}

export async function performFileUploadOrQueue(args: {
  url: string;
  authToken: string | null;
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
      authToken: args.authToken,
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
