'use client';

import { useEffect } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  Activity,
  Lock,
  Mail,
  ShieldCheck,
  Sun,
  Zap,
} from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { AUTH_DEV_BYPASS_ENABLED, useAppAuth } from '@/lib/auth';

export default function Home() {
  const router = useRouter();
  const { isSignedIn, isLoaded } = useAppAuth();

  useEffect(() => {
    if (!isLoaded) return;
    if (isSignedIn) {
      router.replace('/dashboard');
    } else if (AUTH_DEV_BYPASS_ENABLED) {
      router.replace('/dev-login');
    }
  }, [isLoaded, isSignedIn, router]);

  // Landing markup always SSRs — signed-out visitors see it as the public
  // product surface, signed-in / dev-bypass users see it briefly before
  // the useEffect redirect fires after client hydration. The brief flash
  // is acceptable; the alternative (server-rendering Loading…) makes the
  // landing un-indexable + unverifiable by Playwright pre-hydration.
  return (
    <div
      className="min-h-screen bg-background text-foreground"
      data-testid="landing-page"
    >
      <header className="border-b">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-2 text-primary">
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
          </div>
          <nav className="flex items-center gap-2">
            <Button asChild variant="ghost" size="sm">
              <Link href="/pricing">Pricing</Link>
            </Button>
            <Button asChild variant="ghost" size="sm">
              <Link href="/sign-in">Sign in</Link>
            </Button>
            <Button asChild size="sm">
              <Link href="/get-started">Request an inspection</Link>
            </Button>
          </nav>
        </div>
      </header>

      <section className="mx-auto max-w-6xl px-6 py-16 lg:py-24">
        <Badge
          variant="secondary"
          className="mb-6"
          data-testid="landing-founder-chip"
        >
          Built by a 10-year solar field service tech · Part 107 pilot
        </Badge>
        <h1
          className="text-4xl font-semibold tracking-tight lg:text-5xl"
          data-testid="landing-hero-headline"
        >
          Solar drone inspections,
          <br className="hidden sm:inline" /> built by field techs.
        </h1>
        <p className="mt-4 max-w-2xl text-lg text-muted-foreground">
          We fly your site and hand back findings ranked by dollars recovered —
          hot spots caught before they cost you a truck roll, and reports your
          asset team can act on the same day. You just sign in and read them.
        </p>
        <div
          className="mt-8 max-w-2xl rounded-lg border border-primary/30 bg-primary/5 p-4"
          data-testid="landing-substation-wedge"
        >
          <div className="flex items-center gap-2 text-primary">
            <Zap className="h-4 w-4" />
            <span className="text-xs font-semibold uppercase tracking-wider">
              Substations too
            </span>
          </div>
          <p className="mt-2 text-sm text-muted-foreground">
            NERC CIP-aware substation inspections with a deliberately small cloud
            footprint — we process the raw plant imagery on-site and sync only
            ranked findings and reports to your portal. A posture full-cloud
            platforms can&apos;t match.
          </p>
        </div>
        <div className="mt-8 flex flex-wrap gap-3">
          <Button asChild size="lg">
            <Link href="/get-started">Request an inspection</Link>
          </Button>
          <Button asChild size="lg" variant="outline">
            <Link href="/pricing">See pricing</Link>
          </Button>
          <Button asChild size="lg" variant="ghost">
            <Link href="/help">Talk to the founder</Link>
          </Button>
        </div>
      </section>

      <section
        className="border-t bg-muted/30"
        data-testid="landing-pillars"
      >
        <div className="mx-auto grid max-w-6xl gap-6 px-6 py-16 md:grid-cols-3">
          <Card data-testid="landing-pillar-solar">
            <CardHeader>
              <div className="flex items-center gap-2 text-primary">
                <Sun className="h-5 w-5" />
                <span className="text-xs uppercase tracking-wider">
                  Solar PV
                </span>
              </div>
              <CardTitle className="mt-2 text-xl">
                Thermal inspection ranked by dollars
              </CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">
              IEC TS 62446-3 thermal classification end-to-end: we fly the site,
              build the orthomosaic, detect defects, and rank findings by
              financial impact. The highest-recovery findings sit at the top of
              your dashboard — not buried in a 200-page PDF.
            </CardContent>
          </Card>

          <Card data-testid="landing-pillar-substation">
            <CardHeader>
              <div className="flex items-center gap-2 text-primary">
                <Zap className="h-5 w-5" />
                <span className="text-xs uppercase tracking-wider">
                  Substation
                </span>
              </div>
              <CardTitle className="mt-2 text-xl">
                NERC CIP-aware substation inspections
              </CardTitle>
            </CardHeader>
            <CardContent
              className="text-sm text-muted-foreground"
              data-testid="landing-nerc-cip-copy"
            >
              Asset classifications honored per-bay. Audit log retained. Bay
              queue ranked by max severity so the worst bay is walked first. Raw
              plant imagery is processed on-site; only findings and reports reach
              your portal.
            </CardContent>
          </Card>

          <Card data-testid="landing-pillar-data">
            <CardHeader>
              <div className="flex items-center gap-2 text-primary">
                <Lock className="h-5 w-5" />
                <span className="text-xs uppercase tracking-wider">
                  Data handling
                </span>
              </div>
              <CardTitle className="mt-2 text-xl">
                Controlled local processing
              </CardTitle>
            </CardHeader>
            <CardContent
              className="text-sm text-muted-foreground"
              data-testid="landing-operator-data-copy"
            >
              We run the inspection on our desktop operator app on-site. Raw
              thermal imagery, asset hierarchies, and full audit logs are
              processed locally — only ranked findings and the customer report
              sync to the portal you sign in to. A minimal cloud footprint by
              design.
            </CardContent>
          </Card>
        </div>
      </section>

      <section className="border-t">
        <div className="mx-auto max-w-6xl px-6 py-16">
          <div className="grid gap-8 md:grid-cols-2">
            <div>
              <div className="flex items-center gap-2 text-primary">
                <Activity className="h-5 w-5" />
                <span className="text-xs uppercase tracking-wider">
                  How it works
                </span>
              </div>
              <h2 className="mt-2 text-2xl font-semibold tracking-tight">
                We fly the inspection. You see the results.
              </h2>
              <p className="mt-4 text-sm text-muted-foreground">
                Our Part 107 crew flies your site with our desktop operator app.
                It handles flight planning, thermal capture, defect detection,
                and report generation on-site. When the flight is done, ranked
                findings and the customer report sync to your dashboard here. You
                don&apos;t operate anything, and you don&apos;t wait in a
                processing queue.
              </p>
            </div>
            <div className="rounded-lg border bg-muted/30 p-6 text-sm text-muted-foreground">
              <div className="flex items-center gap-2 text-primary">
                <ShieldCheck className="h-5 w-5" />
                <span className="text-xs uppercase tracking-wider">
                  Compliance posture
                </span>
              </div>
              <ul className="mt-4 list-disc space-y-2 pl-5">
                <li>NERC CIP asset classifications honored at the bay level</li>
                <li>Multi-tenant isolation enforced at every API endpoint</li>
                <li>Audit log of every authenticated mutation, 90-day retention</li>
                <li>Rate-limited per-IP; backups offsite weekly</li>
              </ul>
            </div>
          </div>
        </div>
      </section>

      <footer className="border-t">
        <div className="mx-auto flex max-w-6xl flex-col gap-4 px-6 py-8 text-sm text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2 text-primary">
            <Image
              src="/logo.png"
              alt="Terranova Drones"
              width={20}
              height={20}
              className="shrink-0"
            />
            <span className="font-semibold">Terranova Drones</span>
            <span className="text-muted-foreground">
              · Drone inspections for solar and substations
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <Link href="/pricing" className="hover:text-foreground">
              Pricing
            </Link>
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
