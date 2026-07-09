'use client';

import { useQuery } from '@tanstack/react-query';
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
import { useCurrentUser } from '@/hooks/use-current-user';
import {
  useMoveSiteMutation,
  useMoveUserMutation,
  useOrgUsersQuery,
  useSubOrgsQuery,
} from '@/hooks/use-org-hierarchy';
import { useSitesQuery } from '@/hooks/use-sites';
import { useApiClient } from '@/lib/api';

interface OrgRead {
  id: string;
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

const SELECT_CLASS =
  'flex-1 rounded-md border border-input bg-background px-2 py-1.5 text-sm';

export function AssignToSubOrgCard() {
  const { data: org } = useMyOrgQuery();
  const { data: me } = useCurrentUser();
  const { data: subOrgs } = useSubOrgsQuery(org?.id);
  const { data: sitesPage } = useSitesQuery();
  const { data: users } = useOrgUsersQuery();
  const moveSite = useMoveSiteMutation();
  const moveUser = useMoveUserMutation();

  const [siteId, setSiteId] = useState('');
  const [siteTarget, setSiteTarget] = useState('');
  const [userId, setUserId] = useState('');
  const [userTarget, setUserTarget] = useState('');

  // Only meaningful for an admin once at least one sub-org exists.
  if (me?.role !== 'admin' || !subOrgs || subOrgs.length === 0) return null;

  const sites = sitesPage?.items ?? [];
  const targetOptions = subOrgs.map((s) => (
    <option key={s.id} value={s.id}>
      {s.name}
    </option>
  ));

  const onMoveSite = async () => {
    if (!siteId || !siteTarget) {
      toast.error('Pick a site and a sub-organization.');
      return;
    }
    try {
      await moveSite.mutateAsync({ siteId, organizationId: siteTarget });
      toast.success('Site moved.');
      setSiteId('');
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  const onMoveUser = async () => {
    if (!userId || !userTarget) {
      toast.error('Pick a user and a sub-organization.');
      return;
    }
    try {
      await moveUser.mutateAsync({ userId, organizationId: userTarget });
      toast.success('User moved.');
      setUserId('');
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  return (
    <Card data-testid="assign-suborg-card">
      <CardHeader>
        <CardTitle className="text-lg">Assign to a sub-organization</CardTitle>
        <CardDescription>
          Move a site or a person into one of your sub-organizations.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div
          className="flex flex-wrap items-end gap-2"
          data-testid="move-site-form"
        >
          <select
            className={SELECT_CLASS}
            data-testid="move-site-select"
            value={siteId}
            onChange={(e) => setSiteId(e.target.value)}
          >
            <option value="">Select a site…</option>
            {sites.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          <select
            className={SELECT_CLASS}
            data-testid="move-site-target"
            value={siteTarget}
            onChange={(e) => setSiteTarget(e.target.value)}
          >
            <option value="">Move to…</option>
            {targetOptions}
          </select>
          <Button
            size="sm"
            data-testid="move-site-submit"
            disabled={moveSite.isPending || !siteId || !siteTarget}
            onClick={onMoveSite}
          >
            Move site
          </Button>
        </div>

        <div
          className="flex flex-wrap items-end gap-2"
          data-testid="move-user-form"
        >
          <select
            className={SELECT_CLASS}
            data-testid="move-user-select"
            value={userId}
            onChange={(e) => setUserId(e.target.value)}
          >
            <option value="">Select a person…</option>
            {(users ?? []).map((u) => (
              <option key={u.id} value={u.id}>
                {u.full_name || u.email}
              </option>
            ))}
          </select>
          <select
            className={SELECT_CLASS}
            data-testid="move-user-target"
            value={userTarget}
            onChange={(e) => setUserTarget(e.target.value)}
          >
            <option value="">Move to…</option>
            {targetOptions}
          </select>
          <Button
            size="sm"
            data-testid="move-user-submit"
            disabled={moveUser.isPending || !userId || !userTarget}
            onClick={onMoveUser}
          >
            Move person
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
