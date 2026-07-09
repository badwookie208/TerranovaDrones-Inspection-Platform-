'use client';

import { useQuery } from '@tanstack/react-query';
import { Upload } from 'lucide-react';
import { useRef } from 'react';
import { toast } from 'sonner';

import { AssignToSubOrgCard } from '@/components/assign-to-suborg-card';
import { OrgStructureCard } from '@/components/org-structure-card';
import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { useOrgLogoUploadMutation } from '@/hooks/use-org-logo';
import { useApiClient } from '@/lib/api';
import { useAppAuth } from '@/lib/auth';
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
  const { data: org } = useMyOrgQuery();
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
              <dl className="grid grid-cols-2 gap-y-2 text-sm">
                <dt className="text-muted-foreground">Name</dt>
                <dd>{org?.name ?? '—'}</dd>
                <dt className="text-muted-foreground">Slug</dt>
                <dd className="font-mono text-xs">{org?.slug ?? '—'}</dd>
              </dl>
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
            </div>
          </div>
        </CardContent>
      </Card>

      <OrgStructureCard />

      <AssignToSubOrgCard />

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
