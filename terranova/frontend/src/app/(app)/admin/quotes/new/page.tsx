'use client';

import { useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Plus, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import {
  QUICK_ADD_TEMPLATES,
  QuoteForbiddenError,
  type QuoteCreatePayload,
  type QuoteInputs,
  type QuoteLineItemCreate,
  type SolarQuoteInputs,
  type SubstationQuoteInputs,
  type Vertical,
  useCreateQuoteMutation,
} from '@/hooks/use-quotes';

// Local mirror of the locked tier-base formulas (D9 revised + D10).
// Pinned against the backend by a Playwright assertion: create a quote
// with known inputs and confirm the returned tier_base equals what this
// function says. If those diverge, the form lies about what the rep
// will pay.
//
// Solar formula (D9 revised 2026-06-30 evening): size-tier per-inspection
// rate + $6/MW/yr platform fee. Substation (D10) stays flat.

function travelSurcharge(miles: number): number {
  if (Number.isNaN(miles) || miles < 50) return 0;
  if (miles <= 200) return 500;
  if (miles <= 500) return 1000;
  // long-haul tail: $1000 base + $0.50/mi over 500
  return 1000 + (miles - 500) * 0.5;
}

function solarPerInspectionRate(mw: number): number {
  if (mw < 10) return 2800;
  if (mw < 50) return 2200;
  if (mw < 100) return 1800;
  if (mw < 250) return 1500;
  return 1200;
}

function computeTierBase(inputs: QuoteInputs): number {
  if (inputs.vertical === 'solar') {
    const years = inputs.years ?? 1;
    const subscription = (inputs.mw || 0) * 6 * years;
    const rate = solarPerInspectionRate(inputs.mw || 0);
    const perInspection = (inputs.inspections_per_year || 0) * rate;
    return subscription + perInspection + travelSurcharge(inputs.travel_distance_miles || 0);
  }
  const flights =
    (inputs.substations || 0) *
    (inputs.inspections_per_year || 0) *
    3500;
  return 2400 + flights + travelSurcharge(inputs.travel_distance_miles || 0);
}

const _DEFAULT_SOLAR: SolarQuoteInputs = {
  vertical: 'solar',
  mw: 0,
  inspections_per_year: 1,
  travel_distance_miles: 0,
  years: 1,
  acreage: null,
  panel_count: null,
  array_type: null,
  vendor_mix: null,
};

const _DEFAULT_SUBSTATION: SubstationQuoteInputs = {
  vertical: 'substation',
  substations: 1,
  inspections_per_year: 1,
  travel_distance_miles: 0,
  years: 1,
  bay_count: null,
  voltage_class: null,
  nerc_cip_scope: null,
};

function formatUsd(amount: number): string {
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(amount);
}

export default function NewQuotePage() {
  const router = useRouter();
  const mutation = useCreateQuoteMutation();

  const [vertical, setVertical] = useState<Vertical>('solar');
  const [solar, setSolar] = useState<SolarQuoteInputs>(_DEFAULT_SOLAR);
  const [substation, setSubstation] = useState<SubstationQuoteInputs>(_DEFAULT_SUBSTATION);

  const [customer, setCustomer] = useState({
    name: '',
    email: '',
    company: '',
    location: '',
  });
  const [lineItems, setLineItems] = useState<QuoteLineItemCreate[]>([]);
  const [totalOverride, setTotalOverride] = useState('');
  const [expiresInDays, setExpiresInDays] = useState('');
  const [notes, setNotes] = useState('');
  const [submitError, setSubmitError] = useState<string | null>(null);

  const activeInputs: QuoteInputs = vertical === 'solar' ? solar : substation;
  const tierBase = useMemo(() => computeTierBase(activeInputs), [activeInputs]);
  const lineItemsSum = useMemo(
    () =>
      lineItems.reduce((acc, it) => acc + (parseFloat(it.amount_usd) || 0), 0),
    [lineItems],
  );
  const computedTotal = tierBase + lineItemsSum;
  const overrideNum = parseFloat(totalOverride);
  const effectiveTotal = totalOverride && !Number.isNaN(overrideNum) ? overrideNum : computedTotal;

  function addLineItem(label: string) {
    setLineItems((prev) => [...prev, { label, amount_usd: '0.00' }]);
  }

  function updateLineItem(idx: number, patch: Partial<QuoteLineItemCreate>) {
    setLineItems((prev) =>
      prev.map((it, i) => (i === idx ? { ...it, ...patch } : it)),
    );
  }

  function removeLineItem(idx: number) {
    setLineItems((prev) => prev.filter((_, i) => i !== idx));
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitError(null);

    const payload: QuoteCreatePayload = {
      customer_name: customer.name.trim(),
      customer_email: customer.email.trim().toLowerCase(),
      customer_company: customer.company.trim() || null,
      customer_location: customer.location.trim(),
      inputs: activeInputs,
      line_items: lineItems
        .filter((it) => it.label.trim() !== '')
        .map((it) => ({
          label: it.label.trim(),
          amount_usd: parseFloat(it.amount_usd || '0').toFixed(2),
        })),
      total_amount_usd: totalOverride && !Number.isNaN(overrideNum)
        ? overrideNum.toFixed(2)
        : null,
      expires_in_days: expiresInDays ? parseInt(expiresInDays, 10) : null,
      notes: notes.trim() || null,
    };

    try {
      const quote = await mutation.mutateAsync(payload);
      router.push(`/admin/quotes/${quote.id}`);
    } catch (err) {
      if (err instanceof QuoteForbiddenError) {
        setSubmitError('Admin access is required to create quotes.');
      } else if (process.env.NODE_ENV !== 'production') {
        setSubmitError((err as Error).message);
      } else {
        setSubmitError("We couldn't save this quote. Please try again, or contact support if this persists.");
      }
    }
  }

  const templates = QUICK_ADD_TEMPLATES[vertical];

  return (
    <div className="container mx-auto max-w-4xl px-4 py-6 space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">New quote</h1>
        <p className="text-sm text-muted-foreground mt-1">
          Fill in the site details, add any line items, and download the
          quote PDF for the customer.
        </p>
      </header>

      <form onSubmit={handleSubmit} className="space-y-6" data-testid="quote-form">
        {/* Customer info */}
        <Card>
          <CardHeader>
            <CardTitle>Customer</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <Label htmlFor="customer-name">Name</Label>
              <Input
                id="customer-name"
                required
                value={customer.name}
                onChange={(e) => setCustomer((c) => ({ ...c, name: e.target.value }))}
              />
            </div>
            <div>
              <Label htmlFor="customer-email">Email</Label>
              <Input
                id="customer-email"
                type="email"
                required
                value={customer.email}
                onChange={(e) => setCustomer((c) => ({ ...c, email: e.target.value }))}
              />
            </div>
            <div>
              <Label htmlFor="customer-company">Company (optional)</Label>
              <Input
                id="customer-company"
                value={customer.company}
                onChange={(e) => setCustomer((c) => ({ ...c, company: e.target.value }))}
              />
            </div>
            <div className="sm:col-span-2">
              <Label htmlFor="customer-location">Location</Label>
              <Input
                id="customer-location"
                placeholder="City, State"
                required
                value={customer.location}
                onChange={(e) => setCustomer((c) => ({ ...c, location: e.target.value }))}
              />
            </div>
          </CardContent>
        </Card>

        {/* Vertical picker */}
        <Card>
          <CardHeader>
            <CardTitle>Vertical</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="flex gap-2" data-testid="vertical-picker">
              <Button
                type="button"
                variant={vertical === 'solar' ? 'default' : 'outline'}
                onClick={() => setVertical('solar')}
              >
                Solar
              </Button>
              <Button
                type="button"
                variant={vertical === 'substation' ? 'default' : 'outline'}
                onClick={() => setVertical('substation')}
              >
                Substation
              </Button>
            </div>
          </CardContent>
        </Card>

        {/* Solar or substation inputs */}
        {vertical === 'solar' ? (
          <SolarInputsCard solar={solar} setSolar={setSolar} />
        ) : (
          <SubstationInputsCard substation={substation} setSubstation={setSubstation} />
        )}

        {/* Line items */}
        <Card>
          <CardHeader>
            <CardTitle>Line items</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap gap-2" data-testid="quick-add-templates">
              {templates.map((label) => (
                <Button
                  key={label}
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => addLineItem(label)}
                >
                  <Plus className="h-3.5 w-3.5 mr-1.5" />
                  {label}
                </Button>
              ))}
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => addLineItem('')}
              >
                <Plus className="h-3.5 w-3.5 mr-1.5" />
                Custom
              </Button>
            </div>

            <div className="space-y-3" data-testid="line-items-list">
              {lineItems.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No line items yet. Tap a template above or Custom to add one.
                </p>
              ) : (
                lineItems.map((it, idx) => (
                  <div
                    key={idx}
                    className="rounded-md border p-3 space-y-2"
                    data-testid="line-item-row"
                  >
                    <div className="grid gap-3 sm:grid-cols-[1fr_140px_auto] sm:items-end">
                      <div>
                        <Label htmlFor={`line-label-${idx}`}>Label</Label>
                        <Input
                          id={`line-label-${idx}`}
                          value={it.label}
                          onChange={(e) =>
                            updateLineItem(idx, { label: e.target.value })
                          }
                        />
                      </div>
                      <div>
                        <Label htmlFor={`line-amount-${idx}`}>Amount (USD)</Label>
                        <Input
                          id={`line-amount-${idx}`}
                          type="number"
                          step="0.01"
                          value={it.amount_usd}
                          onChange={(e) =>
                            updateLineItem(idx, { amount_usd: e.target.value })
                          }
                        />
                      </div>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => removeLineItem(idx)}
                        aria-label="Remove line item"
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </CardContent>
        </Card>

        {/* Breakdown + override */}
        <Card>
          <CardHeader>
            <CardTitle>Total</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Tier base</span>
              <span data-testid="breakdown-tier-base">{formatUsd(tierBase)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Line items</span>
              <span data-testid="breakdown-line-items">{formatUsd(lineItemsSum)}</span>
            </div>
            <div className="flex justify-between border-t pt-2 font-medium">
              <span>Computed total</span>
              <span data-testid="breakdown-computed-total">{formatUsd(computedTotal)}</span>
            </div>
            <div className="grid gap-2 pt-3 sm:grid-cols-2 sm:items-end">
              <div>
                <Label htmlFor="total-override">Override total (optional)</Label>
                <Input
                  id="total-override"
                  type="number"
                  step="0.01"
                  placeholder={computedTotal.toFixed(2)}
                  value={totalOverride}
                  onChange={(e) => setTotalOverride(e.target.value)}
                />
              </div>
              <div>
                <Label htmlFor="expires-in-days">Expires in (days)</Label>
                <Input
                  id="expires-in-days"
                  type="number"
                  min="1"
                  max="365"
                  placeholder="60"
                  value={expiresInDays}
                  onChange={(e) => setExpiresInDays(e.target.value)}
                />
              </div>
            </div>
            <div className="flex justify-between border-t pt-3 text-base font-semibold">
              <span>Effective total</span>
              <span data-testid="breakdown-effective-total">{formatUsd(effectiveTotal)}</span>
            </div>
          </CardContent>
        </Card>

        {/* Notes */}
        <Card>
          <CardHeader>
            <CardTitle>Internal notes (not shown on PDF)</CardTitle>
          </CardHeader>
          <CardContent>
            <Textarea
              rows={3}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Anything the team should know about this deal."
            />
          </CardContent>
        </Card>

        {submitError && (
          <div
            className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
            data-testid="submit-error"
          >
            {submitError}
          </div>
        )}

        <div className="flex justify-end gap-2">
          <Button
            type="submit"
            disabled={mutation.isPending}
            data-testid="submit-quote"
          >
            {mutation.isPending ? 'Saving…' : 'Save quote'}
          </Button>
        </div>
      </form>
    </div>
  );
}

function SolarInputsCard({
  solar,
  setSolar,
}: {
  solar: SolarQuoteInputs;
  setSolar: React.Dispatch<React.SetStateAction<SolarQuoteInputs>>;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Solar site</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-2" data-testid="solar-inputs">
        <NumField label="System size (MW)" value={solar.mw} step={0.1} min={0}
          onChange={(v) => setSolar((s) => ({ ...s, mw: v }))} required />
        <NumField label="Inspections per year" value={solar.inspections_per_year} min={1}
          onChange={(v) => setSolar((s) => ({ ...s, inspections_per_year: Math.max(1, v) }))} required />
        <NumField label="Travel distance (miles)" value={solar.travel_distance_miles} min={0}
          onChange={(v) => setSolar((s) => ({ ...s, travel_distance_miles: v }))} required />
        <NumField label="Years (contract length)" value={solar.years ?? 1} min={1}
          onChange={(v) => setSolar((s) => ({ ...s, years: Math.max(1, v) }))} />
        <NumField label="Acreage (descriptive)" value={solar.acreage ?? 0} step={0.1} min={0}
          onChange={(v) => setSolar((s) => ({ ...s, acreage: v || null }))} />
        <NumField label="Panel count (descriptive)" value={solar.panel_count ?? 0} min={0}
          onChange={(v) => setSolar((s) => ({ ...s, panel_count: v || null }))} />
        <SelectField label="Array type (descriptive)" value={solar.array_type ?? ''}
          options={[['', '—'], ['tracker', 'Tracker'], ['fixed', 'Fixed']]}
          onChange={(v) => setSolar((s) => ({ ...s, array_type: (v as 'tracker' | 'fixed') || null }))} />
        <SelectField label="Vendor mix (descriptive)" value={solar.vendor_mix ?? ''}
          options={[['', '—'], ['single', 'Single vendor'], ['multi', 'Multi vendor']]}
          onChange={(v) => setSolar((s) => ({ ...s, vendor_mix: (v as 'single' | 'multi') || null }))} />
      </CardContent>
    </Card>
  );
}

function SubstationInputsCard({
  substation,
  setSubstation,
}: {
  substation: SubstationQuoteInputs;
  setSubstation: React.Dispatch<React.SetStateAction<SubstationQuoteInputs>>;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Substation site</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-2" data-testid="substation-inputs">
        <NumField label="Number of substations" value={substation.substations} min={1}
          onChange={(v) => setSubstation((s) => ({ ...s, substations: Math.max(1, v) }))} required />
        <NumField label="Inspections per year" value={substation.inspections_per_year} min={1}
          onChange={(v) => setSubstation((s) => ({ ...s, inspections_per_year: Math.max(1, v) }))} required />
        <NumField label="Travel distance (miles)" value={substation.travel_distance_miles} min={0}
          onChange={(v) => setSubstation((s) => ({ ...s, travel_distance_miles: v }))} required />
        <NumField label="Years (contract length)" value={substation.years ?? 1} min={1}
          onChange={(v) => setSubstation((s) => ({ ...s, years: Math.max(1, v) }))} />
        <NumField label="Bay count (descriptive)" value={substation.bay_count ?? 0} min={0}
          onChange={(v) => setSubstation((s) => ({ ...s, bay_count: v || null }))} />
        <SelectField label="Voltage class (descriptive)" value={substation.voltage_class ?? ''}
          options={[['', '—'], ['mv', 'MV (<69kV)'], ['hv', 'HV (69-230kV)'], ['ehv', 'EHV (>230kV)']]}
          onChange={(v) => setSubstation((s) => ({ ...s, voltage_class: (v as 'mv' | 'hv' | 'ehv') || null }))} />
        <SelectField label="NERC CIP scope (descriptive)" value={substation.nerc_cip_scope ?? ''}
          options={[['', '—'], ['none', 'None'], ['ceii', 'CEII'], ['bcsi', 'BCSI']]}
          onChange={(v) => setSubstation((s) => ({ ...s, nerc_cip_scope: (v as 'none' | 'ceii' | 'bcsi') || null }))} />
      </CardContent>
    </Card>
  );
}

function NumField({
  label,
  value,
  onChange,
  step = 1,
  min,
  required,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  step?: number;
  min?: number;
  required?: boolean;
}) {
  const id = label.replace(/[^a-z0-9]+/gi, '-').toLowerCase();
  return (
    <div>
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        type="number"
        step={step}
        min={min}
        required={required}
        value={value}
        onChange={(e) => onChange(parseFloat(e.target.value) || 0)}
      />
    </div>
  );
}

function SelectField({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: ReadonlyArray<[string, string]>;
  onChange: (v: string) => void;
}) {
  const id = label.replace(/[^a-z0-9]+/gi, '-').toLowerCase();
  return (
    <div>
      <Label htmlFor={id}>{label}</Label>
      <select
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
      >
        {options.map(([v, l]) => (
          <option key={v} value={v}>{l}</option>
        ))}
      </select>
    </div>
  );
}
