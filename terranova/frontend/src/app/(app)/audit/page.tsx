'use client';

import { useState } from 'react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import {
  AuditLogForbiddenError,
  useAuditLogQuery,
  type AuditLogFilters,
} from '@/hooks/use-audit-log';

const PAGE_SIZE = 50;

// Curated lists for the filter selects. The backend accepts any string,
// but offering an unbounded text input would invite typos. Update when
// new resource types are added to the audit middleware extractor.
const RESOURCE_TYPES = [
  '',
  'site',
  'inspection',
  'defect',
  'asset',
  'organization',
  'defect-photo',
  'inspection-report',
  'site-inverter-data',
  'feedback',
];
// The verb-derived trio plus the defect status transitions a PATCH can name
// (backend `defect_service._TRANSITION_ACTIONS`). Without these a saved
// filter of `update` silently misses every dismissal — the one write that
// labels a finding "not real".
const ACTIONS = [
  '',
  'create',
  'update',
  'delete',
  'acknowledge',
  'work_order',
  'start_work',
  'resolve',
  'dismiss',
  'reopen',
  'field_assess',
  'withdraw_assessment',
  'review_assessment',
];

export default function AuditPage() {
  const [filters, setFilters] = useState<AuditLogFilters>({
    limit: PAGE_SIZE,
    offset: 0,
  });
  const { data, isLoading, error } = useAuditLogQuery(filters);

  const update = (patch: Partial<AuditLogFilters>) =>
    // Reset offset on filter change; preserve it on pagination.
    setFilters((prev) => ({
      ...prev,
      ...patch,
      offset: 'offset' in patch ? patch.offset! : 0,
    }));

  return (
    <PageShell>
      <PageHeader
        title="Audit log"
        description="Every authenticated change made in your organisation — admin-only, read-only."
      />

      <Filters filters={filters} onChange={update} />

      {isLoading ? (
        <SkeletonRows />
      ) : error instanceof AuditLogForbiddenError ? (
        <ForbiddenState />
      ) : error ? (
        <LoadError />
      ) : !data || data.items.length === 0 ? (
        <EmptyState />
      ) : (
        <>
          <Table items={data.items} />
          <Pagination
            total={data.total}
            limit={data.limit}
            offset={data.offset}
            onPage={(offset) => update({ offset })}
          />
        </>
      )}
    </PageShell>
  );
}

function Filters({
  filters,
  onChange,
}: {
  filters: AuditLogFilters;
  onChange: (patch: Partial<AuditLogFilters>) => void;
}) {
  return (
    <div className="grid grid-cols-1 gap-3 rounded-lg border border-border bg-card/40 p-4 sm:grid-cols-4">
      <label className="flex flex-col text-xs text-muted-foreground">
        Since
        <input
          type="datetime-local"
          value={filters.since ?? ''}
          onChange={(e) => onChange({ since: e.target.value || undefined })}
          className="mt-1 rounded border border-border bg-background px-2 py-1 text-sm text-foreground"
        />
      </label>
      <label className="flex flex-col text-xs text-muted-foreground">
        Until
        <input
          type="datetime-local"
          value={filters.until ?? ''}
          onChange={(e) => onChange({ until: e.target.value || undefined })}
          className="mt-1 rounded border border-border bg-background px-2 py-1 text-sm text-foreground"
        />
      </label>
      <label className="flex flex-col text-xs text-muted-foreground">
        Resource type
        <select
          value={filters.resource_type ?? ''}
          onChange={(e) =>
            onChange({ resource_type: e.target.value || undefined })
          }
          className="mt-1 rounded border border-border bg-background px-2 py-1 text-sm text-foreground"
        >
          {RESOURCE_TYPES.map((rt) => (
            <option key={rt} value={rt}>
              {rt || '(any)'}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col text-xs text-muted-foreground">
        Action
        <select
          value={filters.action ?? ''}
          onChange={(e) => onChange({ action: e.target.value || undefined })}
          className="mt-1 rounded border border-border bg-background px-2 py-1 text-sm text-foreground"
        >
          {ACTIONS.map((a) => (
            <option key={a} value={a}>
              {a || '(any)'}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

function Table({ items }: { items: ReturnType<typeof useAuditLogQuery>['data'] extends infer T ? (T extends { items: infer I } ? I : never) : never }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full text-sm">
        <thead className="bg-secondary/40 text-left text-xs uppercase text-muted-foreground">
          <tr>
            <th className="px-3 py-2 font-medium">Timestamp</th>
            <th className="px-3 py-2 font-medium">Actor</th>
            <th className="px-3 py-2 font-medium">Method</th>
            <th className="px-3 py-2 font-medium">Action</th>
            <th className="px-3 py-2 font-medium">Resource</th>
            <th className="px-3 py-2 font-medium">Status</th>
            <th className="px-3 py-2 font-medium">Path</th>
            <th className="px-3 py-2 font-medium">Details</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {items.map((row) => (
            <tr key={row.id} className="hover:bg-secondary/20">
              <td className="px-3 py-2 font-mono text-xs">
                {formatTimestamp(row.timestamp)}
              </td>
              <td className="px-3 py-2">{row.actor_label ?? row.actor_type}</td>
              <td className="px-3 py-2 font-mono text-xs">{row.method}</td>
              <td className="px-3 py-2">{row.action}</td>
              <td className="px-3 py-2 text-xs">
                {row.resource_type ?? '—'}
                {row.resource_id ? (
                  <span className="ml-1 font-mono text-muted-foreground">
                    {row.resource_id.slice(0, 8)}
                  </span>
                ) : null}
              </td>
              <td className="px-3 py-2 font-mono text-xs">{row.status_code}</td>
              <td className="px-3 py-2 font-mono text-xs text-muted-foreground">
                {row.path}
              </td>
              <td className="px-3 py-2 text-xs">
                <ExtraCell extra={row.extra} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * What the row actually recorded. Since #861 a defect PATCH's row carries the
 * status transition, what was requested, and the field-assessment moves; the
 * column existed before that and was always `{}`, which is why the table
 * never showed it. Collapsed by default so the table stays scannable.
 */
function ExtraCell({ extra }: { extra: unknown }) {
  if (!extra || typeof extra !== 'object') return <span className="text-muted-foreground">—</span>;
  const entries = Object.entries(extra as Record<string, unknown>);
  if (entries.length === 0) return <span className="text-muted-foreground">—</span>;
  return (
    <details data-testid="audit-extra">
      <summary className="cursor-pointer text-muted-foreground">
        {entries.length} {entries.length === 1 ? 'detail' : 'details'}
      </summary>
      <dl className="mt-1 grid grid-cols-[max-content_1fr] gap-x-2 gap-y-0.5 font-mono">
        {entries.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted-foreground">{k}</dt>
            <dd className="break-all">{Array.isArray(v) ? v.join(', ') : v === null ? 'null' : String(v)}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

function formatTimestamp(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toISOString().replace('T', ' ').slice(0, 19) + ' UTC';
  } catch {
    return iso;
  }
}

function Pagination({
  total,
  limit,
  offset,
  onPage,
}: {
  total: number;
  limit: number;
  offset: number;
  onPage: (offset: number) => void;
}) {
  const start = offset + 1;
  const end = Math.min(offset + limit, total);
  const hasPrev = offset > 0;
  const hasNext = offset + limit < total;
  return (
    <div className="flex items-center justify-between text-xs text-muted-foreground">
      <span>
        {total === 0 ? '0 of 0' : `${start}–${end} of ${total}`}
      </span>
      <div className="flex gap-2">
        <button
          type="button"
          disabled={!hasPrev}
          onClick={() => onPage(Math.max(0, offset - limit))}
          className="rounded border border-border px-3 py-1 disabled:opacity-40"
        >
          Prev
        </button>
        <button
          type="button"
          disabled={!hasNext}
          onClick={() => onPage(offset + limit)}
          className="rounded border border-border px-3 py-1 disabled:opacity-40"
        >
          Next
        </button>
      </div>
    </div>
  );
}

function SkeletonRows() {
  return (
    <div className="space-y-2">
      {[1, 2, 3, 4, 5].map((i) => (
        <div
          key={i}
          className="h-10 animate-pulse rounded border border-border bg-card/50"
        />
      ))}
    </div>
  );
}

function ForbiddenState() {
  return (
    <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-8 text-center text-sm">
      <p className="font-medium">Admin access required.</p>
      <p className="mt-2 text-muted-foreground">
        The audit log is only visible to organisation admins. Contact your
        administrator if you need access.
      </p>
    </div>
  );
}

function LoadError() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">
      {isDev
        ? 'Failed to load the audit log. Check the backend is running and AUTH_DEV_BYPASS is on.'
        : "We couldn't load the audit log. Please try again, or contact your inspection coordinator if this persists."}
    </div>
  );
}

function EmptyState() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div className="rounded-lg border border-dashed border-border bg-card/40 p-12 text-center text-sm text-muted-foreground">
      {isDev ? (
        <>No audit-log entries yet. POST / PATCH / DELETE a record to seed one.</>
      ) : (
        <>
          No activity in this range yet. Audit entries are recorded
          automatically whenever someone in your organisation changes data
          via the platform.
        </>
      )}
    </div>
  );
}
