'use client';

import { useState } from 'react';
import {
  ClipboardList,
  Download,
  FileSpreadsheet,
  FileText,
  Receipt,
} from 'lucide-react';
import { toast } from 'sonner';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  useDocumentsQuery,
  type DocumentKind,
  type DocumentRow,
} from '@/hooks/use-documents';
import { API_BASE_URL } from '@/lib/api';
import { useAppAuth } from '@/lib/auth';
import { toPublicUrl } from '@/lib/storage-url';
import { cn } from '@/lib/utils';

const KIND_META: Record<
  DocumentKind,
  { label: string; icon: typeof FileText }
> = {
  report: { label: 'Report', icon: FileText },
  invoice: { label: 'Invoice', icon: Receipt },
  quote: { label: 'Quote', icon: FileSpreadsheet },
  punch_list: { label: 'Punch list', icon: ClipboardList },
};

/**
 * `KIND_META[kind]` for a kind the frontend knows, and a neutral entry for one
 * it does not.
 *
 * 🔴 This used to be a bare `KIND_META[doc.kind].icon`, which throws
 * `Cannot read properties of undefined` and white-screens the WHOLE documents
 * page for one unrecognised row. The backend owns this enum and deploys
 * independently of the frontend, so a new document kind shipping backend-first
 * is enough to do it — not a hypothetical, given the two services have sat as
 * much as a week apart.
 *
 * Falling back keeps every other document readable and degrades the unknown one
 * to a generic icon and its raw kind as a label.
 */
function kindMeta(kind: DocumentKind): { label: string; icon: typeof FileText } {
  return KIND_META[kind] ?? { label: String(kind), icon: FileText };
}

const FILTERS: Array<{ value: DocumentKind | 'all'; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'report', label: 'Reports' },
  { value: 'punch_list', label: 'Punch lists' },
  { value: 'invoice', label: 'Invoices' },
  { value: 'quote', label: 'Quotes' },
];

function fmtDate(s: string): string {
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString('en-US');
}

export default function DocumentsPage() {
  const { data, isLoading, error } = useDocumentsQuery();
  const { getToken } = useAppAuth();
  const [filter, setFilter] = useState<DocumentKind | 'all'>('all');
  const [search, setSearch] = useState('');
  const [downloading, setDownloading] = useState<string | null>(null);

  const items = data?.items ?? [];
  const q = search.trim().toLowerCase();
  const shown = items
    .filter((d) => filter === 'all' || d.kind === filter)
    .filter(
      (d) =>
        !q ||
        d.title.toLowerCase().includes(q) ||
        (d.site_name ?? '').toLowerCase().includes(q),
    );

  // A stable per-row key (the download_url is unique per document).
  const rowKey = (d: DocumentRow) => `${d.kind}:${d.download_url}`;

  async function download(doc: DocumentRow) {
    setDownloading(rowKey(doc));
    try {
      if (doc.download_kind === 'object_url') {
        // Stored object-store URL — resolve to a public HTTP URL and open it.
        const url = toPublicUrl(doc.download_url);
        if (!url) {
          toast.error("This document isn't available to download yet.");
          return;
        }
        window.open(url, '_blank', 'noopener,noreferrer');
      } else {
        // Render-on-demand /api route — bearer blob fetch (mirrors /invoices).
        const token = await getToken();
        const res = await fetch(`${API_BASE_URL}${doc.download_url}`, {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        });
        if (!res.ok) {
          toast.error('Download failed. Please try again.');
          return;
        }
        const blob = await res.blob();
        const objUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = objUrl;
        a.download = `${doc.title}.pdf`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(objUrl);
      }
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setDownloading(null);
    }
  }

  return (
    <PageShell>
      <PageHeader
        title="Documents"
        description="Every report, punch list, invoice, and quote for your portfolio in one place."
      />

      <Input
        type="search"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        placeholder="Search by title or site…"
        className="max-w-sm"
        data-testid="documents-search"
        aria-label="Search documents"
      />

      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Filter by type">
        {FILTERS.map((f) => (
          <button
            key={f.value}
            type="button"
            role="tab"
            aria-selected={filter === f.value}
            onClick={() => setFilter(f.value)}
            className={cn(
              'rounded-full border px-3 py-1 text-sm transition-colors',
              filter === f.value
                ? 'border-primary bg-primary text-primary-foreground'
                : 'border-border text-muted-foreground hover:bg-secondary/60',
            )}
          >
            {f.label}
          </button>
        ))}
      </div>

      {isLoading ? (
        <ul className="space-y-2">
          {[1, 2, 3, 4, 5].map((i) => (
            <li
              key={i}
              className="h-16 animate-pulse rounded-lg border border-border bg-card/50"
            />
          ))}
        </ul>
      ) : error ? (
        <div className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">
          {(error as Error).message}
        </div>
      ) : shown.length === 0 ? (
        <DocumentsEmptyState hasAny={items.length > 0} />
      ) : (
        <ul className="space-y-2" role="list" data-testid="documents-list">
          {shown.map((doc) => {
            const Icon = kindMeta(doc.kind).icon;
            return (
              <li
                key={rowKey(doc)}
                className="flex items-center gap-3 rounded-lg border border-border bg-card p-3"
              >
                <Icon className="h-5 w-5 shrink-0 text-muted-foreground" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{doc.title}</p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {kindMeta(doc.kind).label}
                    {doc.version != null ? ` · v${doc.version}` : ''}
                    {doc.site_name ? ` · ${doc.site_name}` : ''} ·{' '}
                    {fmtDate(doc.date)}
                  </p>
                </div>
                {doc.status ? (
                  <Badge variant="secondary" className="hidden capitalize sm:inline-flex">
                    {doc.status}
                  </Badge>
                ) : null}
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => download(doc)}
                  disabled={downloading === rowKey(doc)}
                  aria-label={`Download ${doc.title}`}
                >
                  <Download className="h-4 w-4" />
                  {downloading === rowKey(doc) ? 'Opening…' : 'Download'}
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </PageShell>
  );
}

function DocumentsEmptyState({ hasAny }: { hasAny: boolean }) {
  return (
    <div className="rounded-lg border border-dashed border-border bg-card/40 p-12 text-center text-sm text-muted-foreground">
      {hasAny
        ? 'No documents match your search or filter.'
        : "Your reports, punch lists, invoices, and quotes will appear here as your inspection coordinator produces them."}
    </div>
  );
}
