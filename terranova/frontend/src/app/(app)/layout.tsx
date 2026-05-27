'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';

import { FeedbackWidget } from '@/components/feedback/feedback-widget';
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
  return (
    <div className="flex h-screen">
      <Sidebar />
      <main className="flex-1 overflow-hidden">{children}</main>
      <FeedbackWidget />
    </div>
  );
}
