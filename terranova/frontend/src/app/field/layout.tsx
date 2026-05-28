'use client';

import { useTheme } from 'next-themes';
import { useEffect } from 'react';
import { useRouter } from 'next/navigation';

import { OnlineStatusBanner } from '@/components/field/online-status-banner';
import { AUTH_DEV_BYPASS_ENABLED, useAppAuth } from '@/lib/auth';
import { registerServiceWorker } from '@/lib/sw-register';

/**
 * Layout for /field/* — the mobile field-tech view.
 *
 * Differences from (app)/layout:
 *  - No sidebar. Phones don't have the screen real estate.
 *  - Forces light theme for outdoor readability. The (app) layout's dark
 *    default looks bad on a bright sunny site.
 *  - Auth gate is the same — redirects unsigned users to /dev-login or /sign-in.
 *  - Registers the service worker so GET /api/v1/* responses get cached for
 *    offline use, and renders an online-status banner that tracks the
 *    IndexedDB mutation queue.
 */
export default function FieldLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { isLoaded, isSignedIn } = useAppAuth();
  const { setTheme, theme } = useTheme();

  // Remember the user's previous theme so we can restore it when they leave
  // /field/*. Force light while inside.
  useEffect(() => {
    const prev = theme;
    setTheme('light');
    void registerServiceWorker();
    return () => {
      if (prev) setTheme(prev);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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
    <div className="field-root min-h-[100dvh] bg-background">
      <OnlineStatusBanner />
      {children}
    </div>
  );
}
