import Image from 'next/image';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

/**
 * Terranova is a proprietary managed service — there is no self-serve sign-up.
 * Customers don't operate the software; Terranova flies the inspections and
 * provisions portal access. This page used to render Clerk's <SignUp> widget;
 * it's now an invite-only notice so any inbound /sign-up link (old bookmarks,
 * the Clerk sign-in widget's footer, external references) lands somewhere
 * sensible instead of a dead registration form. The real access control lives
 * in the backend (a Clerk account with no provisioned User row gets no access)
 * plus restricted sign-ups in the Clerk dashboard.
 */
export default function SignUpPage() {
  return (
    <div
      className="flex min-h-screen flex-col items-center justify-center gap-6 bg-background p-6"
      data-testid="sign-up-page"
    >
      <Link
        href="/"
        className="flex items-center gap-2 text-primary"
        data-testid="auth-chrome-brand"
      >
        <Image
          src="/logo.png"
          alt="Terranova Drones"
          width={24}
          height={24}
          className="shrink-0"
          priority
        />
        <span className="text-sm font-semibold tracking-tight">Terranova Drones</span>
      </Link>

      <Card className="w-full max-w-md" data-testid="sign-up-invite-only">
        <CardHeader>
          <CardTitle className="text-xl">Access is by invitation</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4 text-sm text-muted-foreground">
          <p>
            Terranova Drones is a managed inspection service — we fly your site
            and deliver the findings to a portal we set up for you. There&apos;s
            no self-serve sign-up; your account is created when we onboard you.
          </p>
          <p>
            New here? Request an inspection and we&apos;ll get you set up. Already
            a customer? Sign in with the account we provisioned.
          </p>
          <div className="flex flex-wrap gap-3 pt-1">
            <Button asChild>
              <Link href="/get-started">Request an inspection</Link>
            </Button>
            <Button asChild variant="outline">
              <Link href="/sign-in">Sign in</Link>
            </Button>
          </div>
        </CardContent>
      </Card>

      <Link
        href="/"
        className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
        data-testid="auth-chrome-back-home"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Back to home
      </Link>
    </div>
  );
}
