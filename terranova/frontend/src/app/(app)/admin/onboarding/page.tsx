'use client';

import { Suspense, useEffect, useState, type FormEvent } from 'react';
import { useSearchParams } from 'next/navigation';
import { toast } from 'sonner';

import { StaffForbidden } from '@/components/admin/staff-forbidden';
import { useCurrentUser } from '@/hooks/use-current-user';
import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Button } from '@/components/ui/button';
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  type OnboardCustomerResult,
  slugify,
  useOnboardCustomerMutation,
} from '@/hooks/use-onboarding';

function OnboardForm() {
  const params = useSearchParams();
  const onboard = useOnboardCustomerMutation();
  const [result, setResult] = useState<OnboardCustomerResult | null>(null);

  // Prefill from query params so a "Convert to customer" link on the leads
  // inbox can deep-link here with the prospect's details.
  const [orgName, setOrgName] = useState('');
  const [slug, setSlug] = useState('');
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  // True once the user edits the slug by hand — stops auto-derivation.
  const [slugTouched, setSlugTouched] = useState(false);

  useEffect(() => {
    const on = params.get('org_name') ?? '';
    const em = params.get('email') ?? '';
    const nm = params.get('name') ?? '';
    if (on) setOrgName(on);
    if (on) setSlug(slugify(on));
    if (em) setEmail(em);
    if (nm) setName(nm);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const leadIdRaw = params.get('lead_id');
  const leadId = leadIdRaw ? Number(leadIdRaw) : null;

  const onOrgName = (v: string) => {
    setOrgName(v);
    if (!slugTouched) setSlug(slugify(v));
  };

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    try {
      const res = await onboard.mutateAsync({
        org_name: orgName,
        slug,
        primary_email: email,
        primary_name: name,
        lead_id: Number.isFinite(leadId) ? leadId : null,
      });
      setResult(res);
      toast.success(
        res.invited
          ? 'Customer onboarded and invited.'
          : 'Customer onboarded (invite not sent — see below).',
      );
    } catch (err) {
      toast.error((err as Error).message);
    }
  }

  if (result) {
    return (
      <Card data-testid="onboard-result">
        <CardHeader>
          <CardTitle className="text-lg">
            {result.organization.name} is set up
          </CardTitle>
          <CardDescription>
            Org <span className="font-mono">{result.organization.slug}</span> ·
            admin <span className="font-mono">{result.primary_user_email}</span>
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          {result.invited ? (
            <p className="text-muted-foreground" data-testid="onboard-invited">
              An invitation email was sent. Once they accept and sign in, their
              account links automatically and they can view their data.
            </p>
          ) : (
            <p
              className="rounded-md border border-amber-500/40 bg-amber-500/5 p-3 text-amber-700 dark:text-amber-400"
              data-testid="onboard-not-invited"
            >
              The org + admin were created, but the invitation was not sent
              {result.invite_error ? ` (${result.invite_error})` : ''}. Invite
              them from Clerk, or retry once Clerk is configured.
            </p>
          )}
          <Button variant="outline" onClick={() => setResult(null)}>
            Onboard another
          </Button>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-lg">New customer</CardTitle>
        <CardDescription>
          Creates the org + their admin user and emails an invitation. They get
          view-only portal access once they accept.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          onSubmit={handleSubmit}
          className="space-y-5"
          data-testid="onboard-form"
        >
          <div className="grid gap-2">
            <Label htmlFor="org_name">Company name</Label>
            <Input
              id="org_name"
              data-testid="onboard-org-name"
              required
              maxLength={255}
              value={orgName}
              onChange={(e) => onOrgName(e.target.value)}
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="slug">
              Slug{' '}
              <span className="text-muted-foreground">
                (lowercase, letters/numbers/hyphens)
              </span>
            </Label>
            <Input
              id="slug"
              data-testid="onboard-slug"
              required
              pattern="[a-z0-9-]+"
              maxLength={255}
              value={slug}
              onChange={(e) => {
                setSlugTouched(true);
                setSlug(e.target.value);
              }}
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="email">Primary admin email</Label>
            <Input
              id="email"
              data-testid="onboard-email"
              type="email"
              required
              maxLength={256}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="name">
              Admin name <span className="text-muted-foreground">(optional)</span>
            </Label>
            <Input
              id="name"
              data-testid="onboard-name"
              maxLength={255}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <Button
            type="submit"
            data-testid="onboard-submit"
            disabled={onboard.isPending}
          >
            {onboard.isPending ? 'Onboarding…' : 'Onboard customer'}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

export default function AdminOnboardingPage() {
  const { data: me, isLoading: meLoading } = useCurrentUser();

  if (!meLoading && me && !me.is_platform_staff) return <StaffForbidden />;

  return (
    <PageShell>
      <PageHeader
        title="Onboard a customer"
        description="Provision a new customer's org + admin and send their invite. Terranova staff only."
      />
      <Suspense fallback={null}>
        <OnboardForm />
      </Suspense>
    </PageShell>
  );
}
