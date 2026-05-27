'use client';

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ReactQueryDevtools } from '@tanstack/react-query-devtools';
import { ClerkProvider } from '@clerk/nextjs';
import { ThemeProvider } from 'next-themes';
import { useEffect, useState, type ReactNode } from 'react';

import { AUTH_DEV_BYPASS_ENABLED, DevAuthProvider, useAppAuth } from '@/lib/auth';
import { Toaster } from '@/components/ui/toaster';
import { captureError, identify, initAnalytics, resetAnalytics } from '@/lib/analytics';

function AnalyticsBoot() {
  const { email, mode, isLoaded, isSignedIn } = useAppAuth();

  useEffect(() => {
    void initAnalytics();
    const onError = (e: ErrorEvent) =>
      captureError(e.error ?? new Error(e.message), { kind: 'error_event' });
    const onRejection = (e: PromiseRejectionEvent) =>
      captureError(e.reason, { kind: 'unhandled_rejection' });
    window.addEventListener('error', onError);
    window.addEventListener('unhandledrejection', onRejection);
    return () => {
      window.removeEventListener('error', onError);
      window.removeEventListener('unhandledrejection', onRejection);
    };
  }, []);

  useEffect(() => {
    if (!isLoaded) return;
    if (isSignedIn && email) identify(email, { auth_mode: mode });
    else resetAnalytics();
  }, [isLoaded, isSignedIn, email, mode]);

  return null;
}

export function AppProviders({ children }: { children: ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            refetchOnWindowFocus: false,
            retry: 1,
          },
        },
      }),
  );

  const inner = (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider
        attribute="class"
        defaultTheme="dark"
        enableSystem
        disableTransitionOnChange
      >
        <AnalyticsBoot />
        {children}
        <Toaster />
        {process.env.NODE_ENV === 'development' ? (
          <ReactQueryDevtools initialIsOpen={false} />
        ) : null}
      </ThemeProvider>
    </QueryClientProvider>
  );

  if (AUTH_DEV_BYPASS_ENABLED) {
    return <DevAuthProvider>{inner}</DevAuthProvider>;
  }

  return <ClerkProvider>{inner}</ClerkProvider>;
}
