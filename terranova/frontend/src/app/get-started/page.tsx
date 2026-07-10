'use client';

import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import Image from 'next/image';
import { ArrowLeft, Mail, Sparkles } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { API_BASE_URL } from '@/lib/api';

type Vertical = 'solar' | 'substation' | 'both';
type SubmitState = 'idle' | 'submitting' | 'error';

export default function GetStartedPage() {
  const router = useRouter();
  const [submitState, setSubmitState] = useState<SubmitState>('idle');
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitState('submitting');
    setErrorMessage(null);

    const formData = new FormData(event.currentTarget);
    const capacityRaw = formData.get('capacity_mw');
    const payload = {
      name: String(formData.get('name') ?? '').trim(),
      email: String(formData.get('email') ?? '').trim(),
      vertical: String(formData.get('vertical') ?? '') as Vertical,
      capacity_mw:
        capacityRaw && String(capacityRaw).trim() !== ''
          ? Number(capacityRaw)
          : null,
      location: String(formData.get('location') ?? '').trim(),
      description: String(formData.get('description') ?? '').trim(),
    };

    try {
      const res = await fetch(
        `${API_BASE_URL}/api/v1/leads/free-flight-request`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        },
      );
      if (res.status === 429) {
        setSubmitState('error');
        setErrorMessage(
          'Too many submissions from this network in a short window. Please wait a minute and try again.',
        );
        return;
      }
      if (!res.ok) {
        setSubmitState('error');
        setErrorMessage(
          process.env.NODE_ENV === 'production'
            ? "We couldn't record your request. Please try again, or email us directly at hello@terranovadronesplatform.com."
            : `API returned ${res.status}: ${await res.text()}`,
        );
        return;
      }
      router.push('/get-started/thanks');
    } catch (err) {
      setSubmitState('error');
      setErrorMessage(
        process.env.NODE_ENV === 'production'
          ? "We couldn't reach the server. Check your connection and try again."
          : `Network error: ${err instanceof Error ? err.message : String(err)}`,
      );
    }
  }

  return (
    <div
      className="min-h-screen bg-background text-foreground"
      data-testid="get-started-page"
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

      <section className="mx-auto max-w-3xl px-6 py-12 lg:py-16">
        <div className="mb-6 flex items-center gap-2 text-primary">
          <Sparkles className="h-5 w-5" />
          <span className="text-xs uppercase tracking-wider">
            Free first inspection
          </span>
        </div>
        <h1 className="text-3xl font-semibold tracking-tight lg:text-4xl">
          Request your free inspection.
        </h1>
        <p className="mt-3 text-base text-muted-foreground">
          Tell us about your site. We&apos;ll follow up within two business
          days to confirm a date and walk through what we&apos;ll deliver.
          No credit card. No subscription.
        </p>

        <Card className="mt-8">
          <CardHeader>
            <CardTitle className="text-lg">Site details</CardTitle>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={handleSubmit}
              className="space-y-5"
              data-testid="get-started-form"
            >
              <div className="grid gap-2">
                <Label htmlFor="name">Your name</Label>
                <Input
                  id="name"
                  name="name"
                  required
                  maxLength={256}
                  autoComplete="name"
                />
              </div>

              <div className="grid gap-2">
                <Label htmlFor="email">Work email</Label>
                <Input
                  id="email"
                  name="email"
                  type="email"
                  required
                  maxLength={256}
                  autoComplete="email"
                />
              </div>

              <fieldset className="grid gap-2">
                <legend className="text-sm font-medium">Vertical</legend>
                <div className="flex flex-wrap gap-4 text-sm">
                  <label className="inline-flex items-center gap-2">
                    <input
                      type="radio"
                      name="vertical"
                      value="solar"
                      required
                      defaultChecked
                    />
                    Solar PV
                  </label>
                  <label className="inline-flex items-center gap-2">
                    <input type="radio" name="vertical" value="substation" />
                    Substation
                  </label>
                  <label className="inline-flex items-center gap-2">
                    <input type="radio" name="vertical" value="both" />
                    Both
                  </label>
                </div>
              </fieldset>

              <div className="grid gap-2">
                <Label htmlFor="capacity_mw">
                  Site capacity, MW{' '}
                  <span className="text-muted-foreground">
                    (skip for pure-substation)
                  </span>
                </Label>
                <Input
                  id="capacity_mw"
                  name="capacity_mw"
                  type="number"
                  inputMode="decimal"
                  min={0}
                  step="any"
                />
              </div>

              <div className="grid gap-2">
                <Label htmlFor="location">Site location</Label>
                <Input
                  id="location"
                  name="location"
                  required
                  placeholder="City, State"
                  maxLength={256}
                />
              </div>

              <div className="grid gap-2">
                <Label htmlFor="description">Tell us about your site</Label>
                <Textarea
                  id="description"
                  name="description"
                  required
                  rows={5}
                  maxLength={4096}
                  placeholder="Portfolio size, current vendor (if any), what you'd most like to learn from a free inspection."
                />
              </div>

              {errorMessage && (
                <div
                  className="rounded-md border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive"
                  data-testid="get-started-error"
                >
                  {errorMessage}
                </div>
              )}

              <Button
                type="submit"
                size="lg"
                className="w-full"
                disabled={submitState === 'submitting'}
                data-testid="get-started-submit"
              >
                {submitState === 'submitting'
                  ? 'Submitting…'
                  : 'Request free first inspection'}
              </Button>
            </form>
          </CardContent>
        </Card>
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
