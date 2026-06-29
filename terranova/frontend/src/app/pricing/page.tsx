import Link from 'next/link';
import type { Metadata } from 'next';
import { ArrowLeft, Compass, Mail, Sparkles, Sun, Zap } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

export const metadata: Metadata = {
  title: 'Pricing — Terranova',
  description:
    'Flat-fee drone inspection pricing for solar PV and substations. Public, transparent, no sales cycle.',
};

export default function PricingPage() {
  return (
    <div
      className="min-h-screen bg-background text-foreground"
      data-testid="pricing-page"
    >
      <header className="border-b">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <Link href="/" className="flex items-center gap-2 text-primary">
            <Compass className="h-5 w-5" />
            <span className="text-sm font-semibold tracking-tight">
              Terranova
            </span>
          </Link>
          <nav className="flex items-center gap-2">
            <Button asChild variant="ghost" size="sm">
              <Link href="/sign-in">Sign in</Link>
            </Button>
            <Button asChild size="sm">
              <Link href="/sign-up">Get started</Link>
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
        <div className="mx-auto grid max-w-6xl gap-6 px-6 py-16 md:grid-cols-2">
          <Card data-testid="pricing-tier-solar">
            <CardHeader>
              <div className="flex items-center gap-2 text-primary">
                <Sun className="h-5 w-5" />
                <span className="text-xs uppercase tracking-wider">
                  Solar PV
                </span>
              </div>
              <CardTitle className="mt-2 text-2xl">
                <span data-testid="solar-per-mw-price">$4 / MW / year</span>
                <span className="block text-base font-normal text-muted-foreground">
                  +{' '}
                  <span data-testid="solar-per-inspection-price">
                    $1,500 / inspection
                  </span>
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 text-sm text-muted-foreground">
              <p>
                Dashboard, audit log, multi-tenant isolation, daily backups,
                and support included. No setup fee. No demo gate.
              </p>
              <div className="rounded-md border bg-background p-4">
                <p className="text-xs uppercase tracking-wider text-primary">
                  Example
                </p>
                <p className="mt-1 text-foreground">
                  50 MW portfolio · 2 flights / year
                </p>
                <p className="mt-1 text-2xl font-semibold text-foreground">
                  $3,200 / year
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  (50 × $4 + 2 × $1,500)
                </p>
              </div>
              <Button asChild className="w-full">
                <Link href="/sign-up">Get started</Link>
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
                <Link href="/sign-up">Get started</Link>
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
                Your inspection crew, using our desktop operator app. The
                crew flies; we host your dashboard and reports. Your plant
                data stays in your environment.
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
              href="mailto:hello@terranovadronesplatform.com"
              className="inline-flex items-center gap-1 hover:text-foreground"
            >
              <Mail className="h-3.5 w-3.5" />
              hello@terranovadronesplatform.com
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
