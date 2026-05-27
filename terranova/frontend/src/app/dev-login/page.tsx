'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Sun, User as UserIcon } from 'lucide-react';

import { AUTH_DEV_BYPASS_ENABLED, setDevUserEmail } from '@/lib/auth';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

const SEEDED_EMAILS = [
  { email: 'admin@terranova.dev', role: 'admin' },
  { email: 'analyst@terranova.dev', role: 'analyst' },
];

export default function DevLoginPage() {
  const router = useRouter();
  const [custom, setCustom] = useState('');

  if (!AUTH_DEV_BYPASS_ENABLED) {
    return (
      <div className="flex min-h-screen items-center justify-center p-6">
        <Card className="max-w-md">
          <CardHeader>
            <CardTitle>Dev login disabled</CardTitle>
            <CardDescription>
              NEXT_PUBLIC_AUTH_DEV_BYPASS is not set to <code>true</code>.
              Sign in via Clerk instead.
            </CardDescription>
          </CardHeader>
        </Card>
      </div>
    );
  }

  const login = (email: string) => {
    setDevUserEmail(email);
    router.push('/dashboard');
  };

  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <Card className="w-full max-w-md">
        <CardHeader>
          <div className="flex items-center gap-2 text-primary">
            <Sun className="h-5 w-5" />
            <span className="text-xs uppercase tracking-wider">Terranova · Dev</span>
          </div>
          <CardTitle className="mt-2">Dev sign in</CardTitle>
          <CardDescription>
            Clerk is bypassed in this build. Pick a seeded user, or type any
            email present in the backend, and the API client will send{' '}
            <code>Authorization: Bearer dev-&lt;email&gt;</code>.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            <Label className="text-xs uppercase tracking-wider text-muted-foreground">
              Seeded users
            </Label>
            {SEEDED_EMAILS.map(({ email, role }) => (
              <Button
                key={email}
                variant="outline"
                onClick={() => login(email)}
                className="w-full justify-between"
              >
                <span className="flex items-center gap-2">
                  <UserIcon className="h-4 w-4" />
                  {email}
                </span>
                <span className="text-xs text-muted-foreground">{role}</span>
              </Button>
            ))}
          </div>

          <div className="space-y-2 pt-2">
            <Label htmlFor="custom-email" className="text-xs uppercase tracking-wider text-muted-foreground">
              Custom email
            </Label>
            <div className="flex gap-2">
              <Input
                id="custom-email"
                type="email"
                placeholder="someone@example.com"
                value={custom}
                onChange={(e) => setCustom(e.target.value)}
              />
              <Button
                onClick={() => custom && login(custom)}
                disabled={!custom.includes('@')}
              >
                Sign in
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
