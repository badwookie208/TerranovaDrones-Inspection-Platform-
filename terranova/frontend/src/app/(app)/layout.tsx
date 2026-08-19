'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';

import { FeedbackWidget } from '@/components/feedback/feedback-widget';
import { OnlineStatusBanner } from '@/components/field/online-status-banner';
import { MobileNav } from '@/components/mobile-nav';
import { Sidebar } from '@/components/sidebar';
import { AUTH_DEV_BYPASS_ENABLED, useAppAuth } from '@/lib/auth';

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { isLoaded, isSignedIn } = useAppAuth();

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

  // No padding wrapper — pages opt into their own. The site-detail page
  // wants the full main area for the map.
  //
  // 🔴 OnlineStatusBanner IS NOT DECORATION — IT IS THE ONLY CODE THAT DRAINS
  // THE OFFLINE QUEUE. `replayQueue()` is called from nowhere else in the app.
  // It was mounted only in `app/field/layout.tsx`, so a defect update made HERE
  // during a network blip went to IndexedDB, was confirmed to the analyst with
  // a green toast, and then had no route back to the server: the desktop app
  // never replayed and never showed a pending count. Mounting it gives those
  // writes somewhere to go and makes them visible while they wait.
  //
  // It renders nothing when online with an empty queue, so the layout is
  // unchanged in the normal case.
  return (
    <div className="flex h-screen flex-col">
      <OnlineStatusBanner />
      {/* Below `lg` the Sidebar is `hidden` and this is the only navigation. */}
      <MobileNav />
      <div className="flex min-h-0 flex-1">
        <Sidebar />
        <main className="flex-1 overflow-hidden">{children}</main>
      </div>
      <FeedbackWidget />
    </div>
  );
}
