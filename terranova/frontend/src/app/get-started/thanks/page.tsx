import Link from 'next/link';
import type { Metadata } from 'next';
import Image from 'next/image';
import { ArrowLeft, Mail, Sparkles } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

export const metadata: Metadata = {
  title: 'Request received — Terranova',
  description: 'Your free-first-inspection request has been received.',
};

export default function GetStartedThanksPage() {
  return (
    <div
      className="min-h-screen bg-background text-foreground"
      data-testid="get-started-thanks-page"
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
              <Link href="/pricing">Pricing</Link>
            </Button>
            <Button asChild variant="ghost" size="sm">
              <Link href="/sign-in">Sign in</Link>
            </Button>
          </nav>
        </div>
      </header>

      <section className="mx-auto max-w-3xl px-6 py-16 lg:py-20">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2 text-primary">
              <Sparkles className="h-5 w-5" />
              <span className="text-xs uppercase tracking-wider">
                Request received
              </span>
            </div>
            <CardTitle className="mt-2 text-2xl">
              Thanks — we&apos;ll be in touch within two business days.
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-sm text-muted-foreground">
            <p>
              Your free-first-inspection request is in. We&apos;ll reply from
              the founder&apos;s email address with a date proposal, a brief
              scope confirmation, and what to expect on the day of the flight.
            </p>
            <p>
              In the meantime, you can read more about how the platform works
              on the{' '}
              <Link href="/" className="text-foreground underline">
                home page
              </Link>{' '}
              or browse{' '}
              <Link href="/pricing" className="text-foreground underline">
                pricing
              </Link>{' '}
              for what comes after the free flight.
            </p>
            <div className="pt-2">
              <Button asChild variant="outline">
                <Link href="/">
                  <ArrowLeft className="h-4 w-4" />
                  Back to home
                </Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      </section>

      <footer className="border-t">
        <div className="mx-auto flex max-w-6xl flex-col gap-4 px-6 py-8 text-sm text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
          <span>&copy; Terranova Drones</span>
          <div className="flex flex-wrap items-center gap-4">
            <Link href="/pricing" className="hover:text-foreground">
              Pricing
            </Link>
            <Link href="/help" className="hover:text-foreground">
              Help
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
