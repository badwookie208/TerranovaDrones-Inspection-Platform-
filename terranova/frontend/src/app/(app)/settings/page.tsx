'use client';

import { useQuery } from '@tanstack/react-query';
import { Upload } from 'lucide-react';
import { useRef } from 'react';
import { toast } from 'sonner';

import { AssignToSubOrgCard } from '@/components/assign-to-suborg-card';
import { OrgStructureCard } from '@/components/org-structure-card';
import { TeamCard } from '@/components/settings/team-card';
import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import {
  canEditData,
  useCurrentUser,
  useUpdateNotificationPreferencesMutation,
} from '@/hooks/use-current-user';
import { useOrgLogoUploadMutation } from '@/hooks/use-org-logo';
import { useApiClient } from '@/lib/api';
import { useAppAuth } from '@/lib/auth';
import { cn } from '@/lib/utils';
import { toPublicUrl } from '@/lib/storage-url';

interface OrgRead {
  id: string;
  name: string;
  slug: string;
  logo_url: string | null;
  settings: Record<string, unknown>;
}

function useMyOrgQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['organization', 'me'],
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/organizations/me');
      if (res.error) throw new Error('Failed to load organization');
      return res.data as OrgRead;
    },
  });
}

export default function SettingsPage() {
  const { email, mode } = useAppAuth();
  const { data: org, error: orgError } = useMyOrgQuery();
  const { data: me } = useCurrentUser();
  // Logo is org branding — a data write (admin/analyst/staff). Viewers see the
  // current logo read-only.
  const canWrite = canEditData(me);
  const uploadMutation = useOrgLogoUploadMutation();
  const inputRef = useRef<HTMLInputElement>(null);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      await uploadMutation.mutateAsync(file);
      toast.success('Logo updated — included on the next report cover');
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      if (inputRef.current) inputRef.current.value = '';
    }
  };

  const logoUrl = toPublicUrl(org?.logo_url);

  return (
    <PageShell>
      <PageHeader
        title="Settings"
        description="Organization and account configuration."
      />

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Organization</CardTitle>
          <CardDescription>
            The logo appears on the cover page of every PDF report you generate.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex items-start gap-6">
            <div className="flex h-24 w-24 shrink-0 items-center justify-center overflow-hidden rounded-md border border-border bg-muted/30">
              {logoUrl ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={logoUrl}
                  alt={`${org?.name ?? 'Organization'} logo`}
                  className="max-h-full max-w-full object-contain"
                />
              ) : (
                <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
                  No logo
                </span>
              )}
            </div>
            <div className="flex-1 space-y-3">
              {/* An em-dash for the org name is indistinguishable from "your
                  organisation has no name". `error` was never destructured, so
                  a failed fetch rendered as blank fields with no explanation. */}
              {orgError ? (
                <p
                  data-testid="org-load-error"
                  className="rounded border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive"
                >
                  Your organisation details couldn&apos;t be loaded. The fields
                  below are blank because of that, not because they are unset.
                </p>
              ) : null}
              <dl className="grid grid-cols-2 gap-y-2 text-sm">
                <dt className="text-muted-foreground">Name</dt>
                <dd>{org?.name ?? '—'}</dd>
                <dt className="text-muted-foreground">Slug</dt>
                <dd className="font-mono text-xs">{org?.slug ?? '—'}</dd>
              </dl>
              {canWrite ? (
                <>
                  <input
                    ref={inputRef}
                    type="file"
                    accept="image/png,image/jpeg,image/svg+xml,image/webp"
                    onChange={handleUpload}
                    className="hidden"
                  />
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => inputRef.current?.click()}
                    disabled={uploadMutation.isPending}
                  >
                    <Upload className="h-4 w-4" />
                    {uploadMutation.isPending
                      ? 'Uploading…'
                      : logoUrl
                        ? 'Replace logo'
                        : 'Upload logo'}
                  </Button>
                  <p className="text-xs text-muted-foreground">
                    PNG, JPG, SVG, or WebP · up to 5 MB.
                  </p>
                </>
              ) : null}
            </div>
          </div>
        </CardContent>
      </Card>

      <TeamCard />

      <OrgStructureCard />

      <AssignToSubOrgCard />

      <NotificationsCard />

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Account</CardTitle>
          <CardDescription>
            Identity is currently provided by <code>{mode}</code> auth.
          </CardDescription>
        </CardHeader>
        <CardContent className="text-sm">
          <dl className="grid grid-cols-2 gap-2">
            <dt className="text-muted-foreground">Signed-in email</dt>
            <dd>{email ?? '—'}</dd>
            <dt className="text-muted-foreground">Auth mode</dt>
            <dd>{mode}</dd>
          </dl>
        </CardContent>
      </Card>
    </PageShell>
  );
}

/**
 * Weekly-digest opt-out. The digest email is only sent to org admins
 * (weekly_digest.py), so the card is admin-only — showing it to a viewer who
 * never receives the email would be misleading. Reads/writes the caller's own
 * `weekly_digest_opt_in` via PATCH /users/me.
 */
function NotificationsCard() {
  const { data: me } = useCurrentUser();
  const prefs = useUpdateNotificationPreferencesMutation();

  // Only admins receive the digest — hide the control for everyone else.
  if (me && me.role !== 'admin') return null;

  const optIn = me?.weekly_digest_opt_in ?? true;
  const disabled = me === undefined || prefs.isPending;

  const handleToggle = async () => {
    try {
      await prefs.mutateAsync({ weekly_digest_opt_in: !optIn });
      toast.success(
        !optIn
          ? 'Weekly digest email turned on'
          : 'Weekly digest email turned off',
      );
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-lg">Notifications</CardTitle>
        <CardDescription>
          Control the emails Terranova sends you. In-app notifications always
          appear under Notifications.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="flex items-center justify-between gap-4">
          <div className="space-y-0.5">
            <p className="text-sm font-medium">Weekly digest email</p>
            <p className="text-xs text-muted-foreground">
              A Monday summary of new inspections, critical defects, and reports
              across your portfolio.
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={optIn}
            aria-label="Weekly digest email"
            data-testid="weekly-digest-toggle"
            onClick={handleToggle}
            disabled={disabled}
            className={cn(
              'relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors',
              optIn ? 'bg-primary' : 'bg-muted',
              disabled && 'cursor-not-allowed opacity-60',
            )}
          >
            <span
              className={cn(
                'inline-block h-4 w-4 transform rounded-full bg-white transition-transform',
                optIn ? 'translate-x-6' : 'translate-x-1',
              )}
            />
          </button>
        </div>
      </CardContent>
    </Card>
  );
}
