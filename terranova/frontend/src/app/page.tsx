'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';

import { AUTH_DEV_BYPASS_ENABLED, useAppAuth } from '@/lib/auth';

export default function Home() {
  const router = useRouter();
  const { isSignedIn, isLoaded } = useAppAuth();

  useEffect(() => {
    if (!isLoaded) return;
    if (isSignedIn) {
      router.replace('/dashboard');
    } else if (AUTH_DEV_BYPASS_ENABLED) {
      router.replace('/dev-login');
    } else {
      router.replace('/sign-in');
    }
  }, [isLoaded, isSignedIn, router]);

  return (
    <div className="flex min-h-screen items-center justify-center">
      <p className="text-sm text-muted-foreground">Loading…</p>
    </div>
  );
}
