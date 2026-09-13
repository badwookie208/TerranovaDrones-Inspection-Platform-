/** Minimal API client for the field app. Every call carries the Clerk session
 * token; screens get it from useAuth().getToken() and pass it in. The offline
 * layer (M3) will wrap this with the SQLite mirror + sync queue. */

export const API_BASE_URL = process.env.EXPO_PUBLIC_API_BASE_URL ?? '';

/** An HTTP failure, carrying the status as a FIELD rather than only inside the
 * message.
 *
 * 🔑 The outbox has to tell a permanent rejection (the server will never accept
 * this item) from a transient one (no signal, server restarting). Before this
 * the status existed only as text inside `message`, so the only way to classify
 * a failure was to parse prose — and the drain didn't, treating every failure
 * as transient and stopping the queue on the first one forever. */
export class ApiError extends Error {
  readonly status: number;
  readonly body: string;

  constructor(message: string, status: number, body: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.body = body;
  }
}

async function failure(
  method: string,
  path: string,
  res: Response,
): Promise<ApiError> {
  // Include the server's error detail (e.g. Clerk "Invalid token" vs "User not
  // provisioned") so failures are diagnosable instead of a bare status code.
  const body = await res.text().catch(() => '');
  const detail = body ? `: ${body.slice(0, 300)}` : '';
  return new ApiError(
    `${method} ${path} failed (HTTP ${res.status})${detail}`,
    res.status,
    body,
  );
}

export async function apiGet<T>(path: string, token: string | null): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw await failure('GET', path, res);
  return (await res.json()) as T;
}

/** PATCH with a JSON body. Used by the outbound sync queue (M3 β.3) to replay
 * queued field edits (e.g. mark-resolved) once back online. */
export async function apiPatch<T>(
  path: string,
  body: unknown,
  token: string | null,
): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw await failure('PATCH', path, res);
  return (await res.json()) as T;
}

/** Multipart file upload. Used by the outbound queue (M5 β.2) to replay a
 * queued resolution photo to POST /defects/{id}/photos once back online. In
 * React Native, FormData accepts a `{ uri, name, type }` file part — the type
 * cast bridges the browser FormData typings. Do NOT set Content-Type; fetch
 * adds the multipart boundary. */
export async function apiUpload<T>(
  path: string,
  fileUri: string,
  token: string | null,
  opts?: { filename?: string; contentType?: string },
): Promise<T> {
  const form = new FormData();
  form.append('file', {
    uri: fileUri,
    name: opts?.filename ?? 'photo.jpg',
    type: opts?.contentType ?? 'image/jpeg',
  } as unknown as Blob);
  const res = await fetch(`${API_BASE_URL}${path}`, {
    method: 'POST',
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: form,
  });
  if (!res.ok) throw await failure('POST', path, res);
  return (await res.json()) as T;
}
