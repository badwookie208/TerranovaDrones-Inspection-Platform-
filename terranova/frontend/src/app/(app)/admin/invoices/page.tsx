'use client';

import { FilePlus } from 'lucide-react';
import { toast } from 'sonner';

import { StaffForbidden } from '@/components/admin/staff-forbidden';
import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { useCurrentUser } from '@/hooks/use-current-user';
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import {
  type InvoiceStatus,
  useAdminInvoicesQuery,
  useGenerateInvoiceFromQuoteMutation,
  useUpdateInvoiceStatusMutation,
} from '@/hooks/use-admin-invoices';
import { useQuotesListQuery } from '@/hooks/use-quotes';

const STATUS_VARIANT: Record<
  string,
  'default' | 'secondary' | 'destructive' | 'outline'
> = { draft: 'secondary', sent: 'default', paid: 'default', void: 'outline' };
const STATUSES: InvoiceStatus[] = ['draft', 'sent', 'paid', 'void'];

function money(v: string): string {
  const n = Number(v);
  return Number.isFinite(n)
    ? n.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
    : `$${v}`;
}

export default function AdminInvoicesPage() {
  const { data: me, isLoading: meLoading } = useCurrentUser();
  const { data: invoices } = useAdminInvoicesQuery();
  const { data: acceptedQuotesPage } = useQuotesListQuery({ status: 'accepted' });
  const acceptedQuotes = acceptedQuotesPage?.items ?? [];
  const setStatus = useUpdateInvoiceStatusMutation();
  const generate = useGenerateInvoiceFromQuoteMutation();

  const onGenerate = async (quoteId: number) => {
    try {
      await generate.mutateAsync(quoteId);
      toast.success('Invoice generated.');
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  const onStatus = async (id: number, status: InvoiceStatus) => {
    try {
      await setStatus.mutateAsync({ id, status });
      toast.success('Invoice updated.');
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  if (!meLoading && me && !me.is_platform_staff) return <StaffForbidden />;

  return (
    <PageShell>
      <PageHeader
        title="Invoices"
        description="Generate invoices from accepted quotes and record payment. Terranova staff only."
      />

      <Card data-testid="accepted-quotes-card">
        <CardHeader>
          <CardTitle className="text-lg">Accepted quotes to invoice</CardTitle>
          <CardDescription>
            Quotes the customer has accepted. Generate an invoice from one to
            bill it.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Quote</TableHead>
                <TableHead>Customer</TableHead>
                <TableHead>Total</TableHead>
                <TableHead className="text-right">Action</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {acceptedQuotes.length > 0 ? (
                acceptedQuotes.map((q) => (
                  <TableRow key={q.id} data-testid={`accepted-quote-${q.id}`}>
                    <TableCell className="font-mono text-xs">#{q.id}</TableCell>
                    <TableCell>{q.customer_company || q.customer_name}</TableCell>
                    <TableCell>{money(q.total_amount_usd)}</TableCell>
                    <TableCell className="text-right">
                      <Button
                        size="sm"
                        data-testid={`generate-invoice-${q.id}`}
                        disabled={generate.isPending}
                        onClick={() => onGenerate(q.id)}
                      >
                        <FilePlus className="h-4 w-4" />
                        Generate invoice
                      </Button>
                    </TableCell>
                  </TableRow>
                ))
              ) : (
                <TableRow>
                  <TableCell colSpan={4} className="text-sm text-muted-foreground">
                    No accepted quotes waiting to be invoiced.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <div className="rounded-md border border-border" data-testid="admin-invoices-table">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Invoice</TableHead>
              <TableHead>Customer</TableHead>
              <TableHead>Amount</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Set status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {invoices && invoices.length > 0 ? (
              invoices.map((inv) => (
                <TableRow key={inv.id} data-testid={`admin-invoice-${inv.id}`}>
                  <TableCell className="font-mono text-xs">{inv.number}</TableCell>
                  <TableCell>{inv.organization_name ?? '—'}</TableCell>
                  <TableCell>{money(inv.amount_total_usd)}</TableCell>
                  <TableCell>
                    <Badge variant={STATUS_VARIANT[inv.status] ?? 'secondary'}>
                      {inv.status}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-right">
                    <select
                      className="rounded-md border border-input bg-background px-2 py-1 text-sm"
                      data-testid={`invoice-status-${inv.id}`}
                      value={inv.status}
                      onChange={(e) =>
                        onStatus(inv.id, e.target.value as InvoiceStatus)
                      }
                    >
                      {STATUSES.map((s) => (
                        <option key={s} value={s}>
                          {s}
                        </option>
                      ))}
                    </select>
                  </TableCell>
                </TableRow>
              ))
            ) : (
              <TableRow>
                <TableCell
                  colSpan={5}
                  className="text-sm text-muted-foreground"
                  data-testid="admin-invoices-empty"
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
