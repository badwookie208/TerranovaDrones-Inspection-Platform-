'use client';

import { useState, type FormEvent } from 'react';
import { UserPlus } from 'lucide-react';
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
  useInviteMemberMutation,
  useManageMemberMutation,
  useTeamQuery,
  type MemberRole,
  type TeamMember,
} from '@/hooks/use-team';
import { cn } from '@/lib/utils';

const ROLES: MemberRole[] = ['admin', 'analyst', 'viewer', 'field_tech'];

function roleLabel(r: MemberRole): string {
  return r === 'field_tech' ? 'Field tech' : r.charAt(0).toUpperCase() + r.slice(1);
}

/**
 * Team management — admin only (the endpoints are require_role("admin")). An
 * admin lists their org's members, invites teammates, changes roles, and
 * deactivates/reactivates. Backend enforces org-scoping + the last-admin
 * lockout guard; the UI surfaces those errors as toasts.
 */
export function TeamCard() {
  const { data: me } = useCurrentUser();
  const { data: members = [], isLoading } = useTeamQuery();
  const invite = useInviteMemberMutation();
  const manage = useManageMemberMutation();

  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [role, setRole] = useState<MemberRole>('viewer');

  // Endpoints are admin-only — hide the whole card for non-admins.
  if (me && me.role !== 'admin') return null;

  const onInvite = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = email.trim();
    if (!trimmed) return;
    try {
      const res = await invite.mutateAsync({
        email: trimmed,
        full_name: name.trim() || undefined,
        role,
      });
      toast.success(
        res.invited
          ? `Invitation sent to ${res.user.email}`
          : `${res.user.email} added — invite email pending (resend from Clerk).`,
      );
      setEmail('');
      setName('');
      setRole('viewer');
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  const changeRole = async (m: TeamMember, next: MemberRole) => {
    if (next === m.role) return;
    try {
      await manage.mutateAsync({ userId: m.id, role: next });
      toast.success(`${m.email} is now ${roleLabel(next)}`);
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  const toggleActive = async (m: TeamMember) => {
    try {
      await manage.mutateAsync({ userId: m.id, is_active: !m.is_active });
      toast.success(m.is_active ? `${m.email} deactivated` : `${m.email} reactivated`);
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-lg">Team</CardTitle>
        <CardDescription>
          Invite teammates and manage their roles. Deactivated members can&apos;t
          sign in but keep their history.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <form
          onSubmit={onInvite}
          className="flex flex-col gap-2 sm:flex-row sm:items-end"
          data-testid="invite-form"
        >
          <div className="flex-1 space-y-1">
            <label className="text-xs text-muted-foreground" htmlFor="invite-email">
              Email
            </label>
            <Input
              id="invite-email"
              type="email"
              required
              placeholder="teammate@company.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div className="flex-1 space-y-1">
            <label className="text-xs text-muted-foreground" htmlFor="invite-name">
              Name (optional)
            </label>
            <Input
              id="invite-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs text-muted-foreground" htmlFor="invite-role">
              Role
            </label>
            <select
              id="invite-role"
              value={role}
              onChange={(e) => setRole(e.target.value as MemberRole)}
              className="h-9 rounded-md border border-input bg-background px-2 text-sm"
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {roleLabel(r)}
                </option>
              ))}
            </select>
          </div>
          <Button type="submit" disabled={invite.isPending}>
            <UserPlus className="h-4 w-4" />
            {invite.isPending ? 'Inviting…' : 'Invite'}
          </Button>
        </form>

        {isLoading ? (
          <ul className="space-y-2">
            {[1, 2, 3].map((i) => (
              <li key={i} className="h-12 animate-pulse rounded-md bg-muted/40" />
            ))}
          </ul>
        ) : (
          <ul className="divide-y divide-border" data-testid="team-list">
            {members.map((m) => {
              const isSelf = me?.id === m.id;
              return (
                <li
                  key={m.id}
                  className={cn(
                    'flex items-center gap-3 py-3',
                    !m.is_active && 'opacity-60',
                  )}
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">
                      {m.full_name || m.email}
                      {isSelf ? ' (you)' : ''}
                      {!m.is_active ? ' · deactivated' : ''}
                    </p>
                    <p className="truncate text-xs text-muted-foreground">
                      {m.email}
                    </p>
                  </div>
                  <select
                    aria-label={`Role for ${m.email}`}
                    value={m.role}
                    disabled={manage.isPending || !m.is_active}
                    onChange={(e) => changeRole(m, e.target.value as MemberRole)}
                    className="h-8 rounded-md border border-input bg-background px-2 text-sm disabled:opacity-50"
                  >
                    {ROLES.map((r) => (
                      <option key={r} value={r}>
                        {roleLabel(r)}
                      </option>
                    ))}
                  </select>
                  {/* Don't let an admin lock themselves out in one click. */}
                  {!isSelf ? (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={manage.isPending}
                      onClick={() => toggleActive(m)}
                    >
                      {m.is_active ? 'Deactivate' : 'Reactivate'}
                    </Button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
