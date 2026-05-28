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
