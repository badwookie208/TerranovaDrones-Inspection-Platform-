'use client';

import { useQuery } from '@tanstack/react-query';
import { Network, Plus } from 'lucide-react';
import { useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { useCurrentUser } from '@/hooks/use-current-user';
import {
  useCreateSubOrgMutation,
  useSubOrgsQuery,
} from '@/hooks/use-org-hierarchy';
import { useApiClient } from '@/lib/api';

interface OrgRead {
  id: string;
  name: string;
  slug: string;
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

/** Derive a URL-safe slug from a display name (server enforces ^[a-z0-9-]+$). */
function slugify(name: string): string {
  return name
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

export function OrgStructureCard() {
  const { data: org } = useMyOrgQuery();
  const { data: me } = useCurrentUser();
  const { data: subOrgs, isLoading } = useSubOrgsQuery(org?.id);
  const create = useCreateSubOrgMutation(org?.id);
  const [name, setName] = useState('');

  const isAdmin = me?.role === 'admin';

  const onCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    const slug = slugify(trimmed);
    if (!trimmed || !slug) {
      toast.error('Enter a name with at least one letter or number.');
      return;
    }
    try {
      await create.mutateAsync({ name: trimmed, slug });
      toast.success(`Created sub-organization “${trimmed}”`);
      setName('');
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  return (
    <Card data-testid="org-structure-card">
      <CardHeader>
        <div className="flex items-center gap-2">
          <Network className="h-5 w-5 text-primary" />
          <CardTitle className="text-lg">Organization structure</CardTitle>
        </div>
        <CardDescription>
          Group your sites into sub-organizations (by region or asset, say).
          Each sub-org&apos;s data stays separate but rolls up to{' '}
          {org?.name ?? 'your organization'}.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <ul
          className="divide-y divide-border rounded-md border border-border"
          data-testid="sub-org-list"
        >
          {isLoading ? (
            <li className="px-3 py-2 text-sm text-muted-foreground">Loading…</li>
          ) : subOrgs && subOrgs.length > 0 ? (
            subOrgs.map((s) => (
              <li
                key={s.id}
                className="flex items-center justify-between px-3 py-2 text-sm"
              >
                <span>{s.name}</span>
                <span className="font-mono text-xs text-muted-foreground">
                  {s.slug}
                </span>
              </li>
            ))
          ) : (
            <li
              className="px-3 py-2 text-sm text-muted-foreground"
              data-testid="sub-org-empty"
            >
              No sub-organizations yet.
            </li>
          )}
        </ul>

        {isAdmin && (
          <form
            onSubmit={onCreate}
            className="flex items-end gap-2"
            data-testid="create-sub-org-form"
          >
            <div className="flex-1">
              <label
                className="mb-1 block text-xs text-muted-foreground"
                htmlFor="sub-org-name"
              >
                New sub-organization
              </label>
              <Input
                id="sub-org-name"
                data-testid="sub-org-name-input"
                placeholder="e.g. Permian"
                value={name}
                maxLength={255}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <Button
              type="submit"
              size="sm"
              disabled={create.isPending || !name.trim()}
            >
              <Plus className="h-4 w-4" />
              {create.isPending ? 'Creating…' : 'Add'}
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
