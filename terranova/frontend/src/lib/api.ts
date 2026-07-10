'use client';

/**
 * Typed API client wrapper around the backend's OpenAPI spec.
 *
 * Token is fetched on every request via useAppAuth().getToken(). In dev mode
 * that returns `dev-<email>`; in Clerk mode it returns a real JWT.
 */
import createClient from 'openapi-fetch';
import { useMemo } from 'react';

import { useAppAuth } from '@/lib/auth';
import type { paths } from '@/types/api';

export type ApiClient = ReturnType<typeof createClient<paths>>;

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';

export function useApiClient(): ApiClient {
  const { getToken } = useAppAuth();

  return useMemo(() => {
    const client = createClient<paths>({ baseUrl: API_BASE_URL });

    client.use({
      async onRequest({ request }) {
        const token = await getToken();
        if (token) request.headers.set('Authorization', `Bearer ${token}`);
        return request;
      },
    });

    return client;
  }, [getToken]);
}

/**
 * API client for the pilot self-service portal (Move #4 PR δ.3).
 *
 * Pilots authenticate through the backend's `get_current_pilot` dependency
 * (auth Model A), which — in dev-bypass mode — expects a `dev-pilot-<email>`
 * token rather than the shared app's `dev-<email>`. In Clerk mode the pilot's
 * real JWT already resolves to their Pilot row on the backend, so it passes
 * through unchanged. Only the dev token is rewritten.
 */
export function usePilotApiClient(): ApiClient {
  const { getToken, mode } = useAppAuth();

  return useMemo(() => {
    const client = createClient<paths>({ baseUrl: API_BASE_URL });

    client.use({
      async onRequest({ request }) {
        let token = await getToken();
        if (
          token &&
          mode === 'dev' &&
          token.startsWith('dev-') &&
          !token.startsWith('dev-pilot-')
        ) {
          token = `dev-pilot-${token.slice('dev-'.length)}`;
        }
        if (token) request.headers.set('Authorization', `Bearer ${token}`);
        return request;
      },
    });

    return client;
  }, [getToken, mode]);
}
