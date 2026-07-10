'use client';

import { Download } from 'lucide-react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { type MyInvoice, useMyInvoicesQuery } from '@/hooks/use-my-invoices';
import { API_BASE_URL } from '@/lib/api';
import { useAppAuth } from '@/lib/auth';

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
  const { getToken } = useAppAuth();

  async function downloadPdf(inv: MyInvoice) {
    const token = await getToken();
    const res = await fetch(
      `${API_BASE_URL}/api/v1/invoices/mine/${inv.id}/pdf`,
      { headers: token ? { Authorization: `Bearer ${token}` } : {} },
    );
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${inv.number}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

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
              <TableHead className="text-right">PDF</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading ? (
              <TableRow>
                <TableCell colSpan={7} className="text-sm text-muted-foreground">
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
                  <TableCell className="text-right">
                    <Button
                      size="sm"
                      variant="outline"
                      data-testid={`invoice-pdf-${inv.id}`}
                      onClick={() => downloadPdf(inv)}
                    >
                      <Download className="h-4 w-4" />
                      PDF
                    </Button>
                  </TableCell>
                </TableRow>
              ))
            ) : (
              <TableRow>
                <TableCell
                  colSpan={7}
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
