'use client';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Badge } from '@/components/ui/badge';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useMyInvoicesQuery } from '@/hooks/use-my-invoices';

const STATUS_VARIANT: Record<
  string,
  'default' | 'secondary' | 'destructive' | 'outline'
> = {
  draft: 'secondary',
  sent: 'default',
  paid: 'default',
  void: 'outline',
};

function money(v: string): string {
  const n = Number(v);
  return Number.isFinite(n)
    ? n.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
    : `$${v}`;
}

function fmtDate(s: string | null): string {
  if (!s) return '—';
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString('en-US');
}

export default function CustomerInvoicesPage() {
  const { data: invoices, isLoading } = useMyInvoicesQuery();

  return (
    <PageShell>
      <PageHeader
        title="Invoices"
        description="Invoices for your account. Your inspection team records payment as it's received."
      />

      <div className="rounded-md border border-border" data-testid="customer-invoices-page">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Invoice</TableHead>
              <TableHead>Amount</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Issued</TableHead>
              <TableHead>Due</TableHead>
              <TableHead>Paid</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading ? (
              <TableRow>
                <TableCell colSpan={6} className="text-sm text-muted-foreground">
                  Loading…
                </TableCell>
              </TableRow>
            ) : invoices && invoices.length > 0 ? (
              invoices.map((inv) => (
                <TableRow key={inv.id} data-testid={`invoice-row-${inv.id}`}>
                  <TableCell className="font-mono text-xs">{inv.number}</TableCell>
                  <TableCell>{money(inv.amount_total_usd)}</TableCell>
                  <TableCell>
                    <Badge variant={STATUS_VARIANT[inv.status] ?? 'secondary'}>
                      {inv.status}
                    </Badge>
                  </TableCell>
                  <TableCell>{fmtDate(inv.issued_at)}</TableCell>
                  <TableCell>{fmtDate(inv.due_at)}</TableCell>
                  <TableCell>{fmtDate(inv.paid_at)}</TableCell>
                </TableRow>
              ))
            ) : (
              <TableRow>
                <TableCell
                  colSpan={6}
                  className="text-sm text-muted-foreground"
                  data-testid="invoices-empty"
                >
                  No invoices yet.
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </div>
    </PageShell>
  );
}
