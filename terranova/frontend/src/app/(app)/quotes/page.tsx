'use client';

import { useState } from 'react';
import { FileText, PenLine } from 'lucide-react';
import { toast } from 'sonner';

import { API_BASE_URL } from '@/lib/api';
import { useAppAuth } from '@/lib/auth';
import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useCurrentUser } from '@/hooks/use-current-user';
import {
  type MyQuote,
  useAcceptQuoteMutation,
  useMyQuotesQuery,
} from '@/hooks/use-my-quotes';

const STATUS_VARIANT: Record<
  string,
  'default' | 'secondary' | 'destructive' | 'outline'
> = {
  draft: 'secondary',
  sent: 'default',
  accepted: 'default',
  declined: 'destructive',
  expired: 'outline',
};

function money(v: string): string {
  const n = Number(v);
  return Number.isFinite(n)
    ? n.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
    : `$${v}`;
}

export default function CustomerQuotesPage() {
  const { data: user } = useCurrentUser();
  const { data: quotes, isLoading, error } = useMyQuotesQuery();
  const accept = useAcceptQuoteMutation();
  const { getToken } = useAppAuth();

  const [active, setActive] = useState<MyQuote | null>(null);
  const [signature, setSignature] = useState('');

  const isAdmin = user?.role === 'admin';

  // Let a customer read the actual quote (line items, scope, expiry) before
  // e-signing — the /quotes list only shows the total. Streams the org-scoped
  // customer PDF (GET /quotes/mine/{id}/pdf); mirrors the invoices download.
  async function viewQuotePdf(q: MyQuote) {
    const token = await getToken();
    const res = await fetch(
      `${API_BASE_URL}/api/v1/quotes/mine/${q.id}/pdf`,
      { headers: token ? { Authorization: `Bearer ${token}` } : {} },
    );
    if (!res.ok) {
      toast.error('Could not load the quote PDF. Please try again.');
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `quote-${q.id}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  const onSign = async () => {
    if (!active) return;
    const name = signature.trim();
    if (!name) {
      toast.error('Type your full name to sign.');
      return;
    }
    try {
      await accept.mutateAsync({ quoteId: active.id, signatureName: name });
      toast.success('Quote accepted — thank you.');
      setActive(null);
      setSignature('');
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  return (
    <PageShell>
      <PageHeader
        title="Quotes"
        description="Quotes your inspection team has prepared for you. Review and accept when you're ready."
      />

      <div className="rounded-md border border-border" data-testid="customer-quotes-page">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Quote</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Total</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Action</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading ? (
              <TableRow>
                <TableCell colSpan={5} className="text-sm text-muted-foreground">
                  Loading…
                </TableCell>
              </TableRow>
            ) : quotes && quotes.length > 0 ? (
              quotes.map((q) => (
                <TableRow key={q.id} data-testid={`quote-row-${q.id}`}>
                  <TableCell className="font-mono text-xs">#{q.id}</TableCell>
                  <TableCell className="capitalize">{q.vertical}</TableCell>
                  <TableCell>{money(q.total_amount_usd)}</TableCell>
                  <TableCell>
                    <Badge variant={STATUS_VARIANT[q.status] ?? 'secondary'}>
                      {q.status}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex items-center justify-end gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        data-testid={`view-quote-pdf-${q.id}`}
                        onClick={() => viewQuotePdf(q)}
                      >
                        <FileText className="h-4 w-4" />
                        View PDF
                      </Button>
                      {q.status === 'accepted' && q.signature_name ? (
                        <span className="text-xs text-muted-foreground">
                          Signed by {q.signature_name}
                        </span>
                      ) : q.status === 'sent' && isAdmin ? (
                        <Button
                          size="sm"
                          data-testid={`accept-quote-${q.id}`}
                          onClick={() => {
                            setActive(q);
                            setSignature('');
                          }}
                        >
                          <PenLine className="h-4 w-4" />
                          Review &amp; sign
                        </Button>
                      ) : (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))
            ) : (
              <TableRow>
                <TableCell
                  colSpan={5}
                  className="text-sm text-muted-foreground"
                  data-testid="quotes-empty"
                >
                  {/* A failed fetch is not an absence of quotes — `error`
                      was never read, so an outage looked like "nothing has
                      been sent to you yet". */}
                  {error ? (
                    <>
                      Quotes couldn&apos;t be loaded. This does not mean none
                      were sent — try reloading.
                    </>
                  ) : (
                    <>
                      No quotes yet. Your inspection team will share one here
                      when it&apos;s ready.
                    </>
                  )}
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </div>

      <Sheet
        open={active !== null}
        onOpenChange={(o) => {
          if (!o) setActive(null);
        }}
      >
        <SheetContent data-testid="sign-quote-sheet">
          <SheetHeader>
            <SheetTitle>Accept quote #{active?.id}</SheetTitle>
            <SheetDescription>
              {active ? money(active.total_amount_usd) : ''} ·{' '}
              <span className="capitalize">{active?.vertical}</span> inspection.
              By typing your full name below you accept this quote.
            </SheetDescription>
          </SheetHeader>
          <div className="space-y-4 p-4">
            {active && (
              <Button
                variant="outline"
                size="sm"
                className="w-full"
                data-testid="sign-sheet-view-pdf"
                onClick={() => viewQuotePdf(active)}
              >
                <FileText className="h-4 w-4" />
                View full quote (PDF)
              </Button>
            )}
            <p className="text-xs text-muted-foreground">
              Review the full quote before signing — line items, scope, and
              expiry are in the PDF.
            </p>
            <div className="space-y-1.5">
              <Label htmlFor="signature">Full name (your signature)</Label>
              <Input
                id="signature"
                data-testid="signature-input"
                placeholder="e.g. Jane Buyer"
                value={signature}
                maxLength={256}
                onChange={(e) => setSignature(e.target.value)}
              />
            </div>
            <div className="flex justify-end gap-2">
              <SheetClose asChild>
                <Button variant="outline" size="sm">
                  Cancel
                </Button>
              </SheetClose>
              <Button
                size="sm"
                data-testid="sign-submit"
                disabled={accept.isPending || !signature.trim()}
                onClick={onSign}
              >
                {accept.isPending ? 'Signing…' : 'Accept & sign'}
              </Button>
            </div>
          </div>
        </SheetContent>
      </Sheet>
    </PageShell>
  );
}
