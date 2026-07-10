'use client';

import Image from 'next/image';
import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

import { Button } from '@/components/ui/button';
import { AUTH_DEV_BYPASS_ENABLED, useAppAuth } from '@/lib/auth';

/**
 * Layout for /pilots/* — the marketplace pilot self-service portal (Move #4
 * PR δ.3). A separate persona from the customer app and the field-tech view:
 * pilots authenticate as their own identity (backend `get_current_pilot`) and
 * only ever see their own dispatch queue.
 *
 * No customer sidebar/chrome — a bare shell with a sign-out. Auth gate mirrors
 * the field layout (redirect unsigned users to /dev-login or /sign-in).
 */
export default function PilotsLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { isLoaded, isSignedIn, signOut } = useAppAuth();

  useEffect(() => {
    if (!isLoaded) return;
    if (!isSignedIn) {
      router.replace(AUTH_DEV_BYPASS_ENABLED ? '/dev-login' : '/sign-in');
    }
  }, [isLoaded, isSignedIn, router]);

  if (!isLoaded || !isSignedIn) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <p className="text-sm text-muted-foreground">Loading…</p>
      </div>
    );
  }

  return (
    <div className="min-h-[100dvh] bg-background" data-testid="pilots-root">
      <header className="flex items-center justify-between border-b border-border px-4 py-3">
        <span className="flex items-center gap-2 text-sm font-semibold">
          <Image
            src="/logo.png"
            alt="Terranova Drones"
            width={22}
            height={22}
            className="shrink-0"
            priority
          />
          Terranova Drones · Pilot portal
        </span>
        <Button
          variant="outline"
          size="sm"
          data-testid="pilot-sign-out"
          onClick={() => void signOut()}
        >
          Sign out
        </Button>
      </header>
      <main className="mx-auto max-w-3xl px-4 py-6">{children}</main>
    </div>
  );
}
