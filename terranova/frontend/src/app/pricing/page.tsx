import Link from 'next/link';
import type { Metadata } from 'next';
import Image from 'next/image';
import { ArrowLeft, Mail, Sparkles, Sun, Zap } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

export const metadata: Metadata = {
  title: 'Pricing — Terranova Drones',
  description:
    'Transparent drone inspection pricing for solar PV (size-tiered) and substations (flat). Public, no sales cycle.',
};

// Mirrors app/services/pricing.py::_SOLAR_MW_BRACKETS — keep in sync.
//
// These are MARGINAL rates: each applies only to the MW inside its own band,
// the way income-tax brackets do. The previous table listed a single flat
// per-site fee per band, which meant crossing a band boundary could make a
// bigger site cost LESS than a smaller one.
const SOLAR_TIERS: ReadonlyArray<{ band: string; rate: string }> = [
  { band: 'First 10 MW',    rate: '$160 / MW' },
  { band: 'Next 10 – 50',   rate: '$100 / MW' },
  { band: 'Next 50 – 100',  rate: '$70 / MW' },
  { band: 'Next 100 – 250', rate: '$45 / MW' },
  // Held at the screening rate since 2026-10-19 so a full census is never
  // priced below a screening scan of the same site (it was $30).
  { band: 'Above 250 MW',   rate: '$60 / MW' },
];

// Mirrors app/services/pricing.py::_SCREENING_MW_RATE + the shared $2,800
// floor — keep in sync. Owner decision 2026-10-19.
const SCREENING_RATE = '$60 / MW';
const SCREENING_MIN = '$2,800';

export default function PricingPage() {
  return (
    <div
      className="min-h-screen bg-background text-foreground"
      data-testid="pricing-page"
    >
      <header className="border-b">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <Link href="/" className="flex items-center gap-2 text-primary">
            <Image
              src="/logo.png"
              alt="Terranova Drones"
              width={24}
              height={24}
              className="shrink-0"
              priority
            />
            <span className="text-sm font-semibold tracking-tight">
              Terranova Drones
            </span>
          </Link>
          <nav className="flex items-center gap-2">
            <Button asChild variant="ghost" size="sm">
              <Link href="/sign-in">Sign in</Link>
            </Button>
            <Button asChild size="sm">
              <Link href="/get-started">Request an inspection</Link>
            </Button>
          </nav>
        </div>
      </header>

      <section className="mx-auto max-w-6xl px-6 py-16 lg:py-20">
        <h1 className="text-4xl font-semibold tracking-tight lg:text-5xl">
          Flat-fee pricing.
          <br className="hidden sm:inline" /> No sales cycle.
        </h1>
        <p className="mt-4 max-w-2xl text-lg text-muted-foreground">
          We publish prices because we want you to know if we fit your budget
          before you spend an hour on a demo. Every other inspection platform
          hides this behind &quot;contact sales&quot; — we won&apos;t.
        </p>
      </section>

      <section className="border-t bg-muted/30" data-testid="pricing-tiers">
        <div className="mx-auto grid max-w-6xl gap-6 px-6 py-16 md:grid-cols-2 lg:grid-cols-3">
          <Card data-testid="pricing-tier-screening">
            <CardHeader>
              <div className="flex items-center gap-2 text-primary">
                <Sun className="h-5 w-5" />
                <span className="text-xs uppercase tracking-wider">
                  Solar PV · Thermal screening
                </span>
              </div>
              <CardTitle className="mt-2 text-2xl">
                <span data-testid="screening-per-mw-price">{SCREENING_RATE} per scan</span>
                <span className="block text-base font-normal text-muted-foreground">
                  billed on the MW actually flown and delivered · minimum {SCREENING_MIN} per scan · no platform fee
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 text-sm text-muted-foreground">
              <p>
                A <strong>human-verified list of warm modules</strong> in the
                flown area: each finding with its temperature difference and
                stated uncertainty, paired thermal and visible crops, a GPS
                marker inside a stated ±15&nbsp;m disc, a map, a spreadsheet,
                and a statement of what was not screened. Where your DC
                schedule is on file, each finding names its circuit.
              </p>
              <p>
                <strong>This is a triage list, not a census.</strong> It does
                not count modules, estimate lost production, or inspect areas
                outside the flown footprint. It is what you send a crew out
                with between full inspections.
              </p>
              <p data-testid="screening-example">
                Example: a 100 MW scan is $6,000; a single 4 MW block is the
                {SCREENING_MIN} minimum. The minimum applies to anything under
                about 47 MW flown. MW here is the rated capacity of the panels
                in the flown blocks (modules × module watts), the basis the
                industry prices on.
              </p>
            </CardContent>
          </Card>
          <Card data-testid="pricing-tier-solar">
            <CardHeader>
              <div className="flex items-center gap-2 text-primary">
                <Sun className="h-5 w-5" />
                <span className="text-xs uppercase tracking-wider">
                  Solar PV
                </span>
              </div>
              <CardTitle className="mt-2 text-2xl">
                <span data-testid="solar-per-mw-price">$6 / MW / year</span>
                <span className="block text-base font-normal text-muted-foreground">
                  + $1,200 per inspection, plus the per-MW rate below
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 text-sm text-muted-foreground">
              <div
                className="rounded-md border bg-background"
                data-testid="solar-tier-table"
              >
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b text-xs uppercase tracking-wider text-muted-foreground">
                      <th className="px-3 py-2 text-left font-medium">
                        Capacity band
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        Rate on MW in that band
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {SOLAR_TIERS.map((tier) => (
                      <tr key={tier.band} className="border-b last:border-b-0">
                        <td className="px-3 py-2 text-foreground">{tier.band}</td>
                        <td className="px-3 py-2 text-right font-semibold text-foreground">
                          {tier.rate}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p>
                Rates are <strong>marginal</strong> — each applies only to the
                MW inside its own band, so a larger site is never charged the
                first-band rate on all of it. Big sites still get the volume
                discount on what they pay per MW all-in, because flight-day
                and analysis cost is mostly fixed; the above-250 rate is held
                at the screening rate so a full inspection is never priced
                below a screening scan of the same site.
                Minimum $2,800 per inspection. Dashboard, audit log,
                multi-tenant isolation, daily backups, and support included.
                No setup fee. No demo gate.
              </p>
              {/* Named on the page for the first time 2026-09-01. We have
                  measured plane-of-array irradiance on every flight since the
                  beginning and the page never said so, while a competitor sells
                  the same measurement as a paid add-on. A differentiator the
                  customer cannot see is not a differentiator. */}
              <p>
                <strong>Plane-of-array irradiance is measured on site</strong>{" "}
                with a calibrated handheld pyranometer on every flight — not
                modelled, not pulled from satellite — and a flight that misses
                the IEC TS 62446-3 §6.2 conditions floor does not become a
                report. Included at no charge.
              </p>
              <p>
                <strong>Commissioning &amp; acceptance inspections</strong> are
                flown to IEC-grade ground sample distance and carry a signed
                conditions and conformance statement: the instrument and its
                calibration certificate, readings taken during the capture
                window, and an explicit disclosure of anything not conforming.
                Priced at the rates above with a 21% uplift on the per-MW
                component — the measured flight-time cost of the tighter
                capture — plus $450 for the conformance package.
              </p>
              <div className="rounded-md border bg-background p-4">
                <p className="text-xs uppercase tracking-wider text-primary">
                  Example
                </p>
                <p className="mt-1 text-foreground">
                  50 MW portfolio · 2 flights / year
                </p>
                <p className="mt-1 text-2xl font-semibold text-foreground">
                  $13,900 / year
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  (50 × $6) + 2 × ($1,200 + 10 × $160 + 40 × $100)
                </p>
              </div>
              <Button asChild className="w-full">
                <Link href="/get-started">Request an inspection</Link>
              </Button>
            </CardContent>
          </Card>

          <Card data-testid="pricing-tier-substation">
            <CardHeader>
              <div className="flex items-center gap-2 text-primary">
                <Zap className="h-5 w-5" />
                <span className="text-xs uppercase tracking-wider">
                  Substation
                </span>
              </div>
              <CardTitle className="mt-2 text-2xl">
                <span data-testid="substation-platform-fee">
                  $2,400 / year platform fee
                </span>
                <span className="block text-base font-normal text-muted-foreground">
                  +{' '}
                  <span data-testid="substation-per-inspection-price">
                    $3,500 / substation flown
                  </span>
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 text-sm text-muted-foreground">
              <p>
                Includes NERC CIP asset classification, audit log with 90-day
                retention, dashboard, support. Compliance services (CIP
                audit-prep workflows) billed separately by scope.
              </p>
              <div className="rounded-md border bg-background p-4">
                <p className="text-xs uppercase tracking-wider text-primary">
                  Example
                </p>
                <p className="mt-1 text-foreground">
                  4 substations flown / year
                </p>
                <p className="mt-1 text-2xl font-semibold text-foreground">
                  $16,400 / year
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  ($2,400 + 4 × $3,500)
                </p>
              </div>
              <Button asChild className="w-full">
                <Link href="/get-started">Request an inspection</Link>
              </Button>
            </CardContent>
          </Card>
        </div>
      </section>

      <section className="border-t" data-testid="pricing-free-flight">
        <div className="mx-auto max-w-6xl px-6 py-16">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2 text-primary">
                <Sparkles className="h-5 w-5" />
                <span className="text-xs uppercase tracking-wider">
                  Free first inspection
                </span>
              </div>
              <CardTitle className="mt-2 text-2xl">
                Try Terranova on us, before you commit a dollar.
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 text-sm text-muted-foreground">
              <p>
                Solar (5 MW+) or substation (any size) inspection. We fly your
                site, deliver the report, walk you through the findings on a
                call. No subscription required to claim it. No card on file.
              </p>
              <p>
                We can&apos;t do every site for free — the qualification gate
                is a quick conversation to confirm capacity, location, and
                vertical. Message us with your site details.
              </p>
              <Button asChild className="w-fit">
                <Link href="/get-started">Request free first inspection</Link>
              </Button>
            </CardContent>
          </Card>
        </div>
      </section>

      <section className="border-t bg-muted/30">
        <div className="mx-auto max-w-6xl px-6 py-16">
          <h2 className="text-2xl font-semibold tracking-tight">
            Common questions
          </h2>
          <div className="mt-6 grid gap-6 md:grid-cols-2">
            <div>
              <h3 className="text-base font-semibold">
                What&apos;s included in the platform fee?
              </h3>
              <p className="mt-2 text-sm text-muted-foreground">
                Dashboard, audit log, multi-tenant isolation, daily backups,
                support. No per-seat charges. No per-report fees.
              </p>
            </div>
            <div>
              <h3 className="text-base font-semibold">
                Who runs the inspection?
              </h3>
              <p className="mt-2 text-sm text-muted-foreground">
                We do. Terranova&apos;s Part 107 crew flies your site with our
                operator app and delivers ranked findings and reports to your
                portal. Raw imagery is processed on-site; only findings and
                reports reach the cloud. You never operate anything.
              </p>
            </div>
            <div>
              <h3 className="text-base font-semibold">
                Can I change inspection count mid-year?
              </h3>
              <p className="mt-2 text-sm text-muted-foreground">
                Yes. Inspections are billed as they happen, not pre-paid.
                The $/inspection rate is the same whether you fly once or
                ten times.
              </p>
            </div>
            <div>
              <h3 className="text-base font-semibold">
                Do I have to sign a multi-year contract?
              </h3>
              <p className="mt-2 text-sm text-muted-foreground">
                No. The platform fee is annual; renew or cancel each year.
                If you want a multi-year discount, ask the founder.
              </p>
            </div>
          </div>
        </div>
      </section>

      <footer className="border-t">
        <div className="mx-auto flex max-w-6xl flex-col gap-4 px-6 py-8 text-sm text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
          <Link
            href="/"
            className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to home
          </Link>
          <div className="flex flex-wrap items-center gap-4">
            <Link href="/help" className="hover:text-foreground">
              Help
            </Link>
            <Link href="/sign-in" className="hover:text-foreground">
              Sign in
            </Link>
            <a
              href="mailto:info@terranovadrones.com"
              className="inline-flex items-center gap-1 hover:text-foreground"
            >
              <Mail className="h-3.5 w-3.5" />
              info@terranovadrones.com
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
