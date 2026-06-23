'use client';

import { useQuery } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface AuditLogEntry {
  id: number;
  timestamp: string;
  organization_id: string;
  user_id: string | null;
  actor_type: string;
  actor_label: string | null;
  method: string;
  path: string;
  resource_type: string | null;
  resource_id: string | null;
  action: string;
  status_code: number;
  request_id: string | null;
  extra: Record<string, unknown>;
}

export interface AuditLogPage {
  items: AuditLogEntry[];
  total: number;
  limit: number;
  offset: number;
}

export interface AuditLogFilters {
  since?: string;
  until?: string;
  resource_type?: string;
  action?: string;
  limit?: number;
  offset?: number;
}

// Thrown when the backend returns 403 — admin role required. Caught by
// the page renderer to swap in a role-gated message.
export class AuditLogForbiddenError extends Error {
  constructor() {
    super('Admin access required to view the audit log.');
    this.name = 'AuditLogForbiddenError';
  }
}

export function useAuditLogQuery(filters: AuditLogFilters = {}) {
  const api = useApiClient();
  const { since, until, resource_type, action, limit = 50, offset = 0 } = filters;

  return useQuery({
    queryKey: [
      'audit-log',
      { since, until, resource_type, action, limit, offset },
    ],
    queryFn: async (): Promise<AuditLogPage> => {
      const query: Record<string, string | number> = { limit, offset };
      if (since) query.since = since;
      if (until) query.until = until;
      if (resource_type) query.resource_type = resource_type;
      if (action) query.action = action;
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/audit-log', {
        params: { query },
      });
      if (res.error) {
        if (res.response?.status === 403) throw new AuditLogForbiddenError();
        throw new Error('Failed to load audit log');
      }
      return res.data as AuditLogPage;
    },
  });
}
