/** Minimal API client for the field app. Every call carries the Clerk session
 * token; screens get it from useAuth().getToken() and pass it in. The offline
 * layer (M3) will wrap this with the SQLite mirror + sync queue. */

export const API_BASE_URL = process.env.EXPO_PUBLIC_API_BASE_URL ?? '';

export async function apiGet<T>(path: string, token: string | null): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error(`GET ${path} failed (HTTP ${res.status})`);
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
  if (!res.ok) throw new Error(`PATCH ${path} failed (HTTP ${res.status})`);
  return (await res.json()) as T;
}
