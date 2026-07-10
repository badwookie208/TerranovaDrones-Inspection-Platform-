import Link from 'next/link';
import Image from 'next/image';
import { ArrowLeft } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

/**
 * Custom 404 page replacing Next.js's bare default.
 *
 * Renders without the authenticated `(app)/layout.tsx` shell so it
 * works for both signed-in and signed-out visitors (e.g. customer
 * bookmarks an old URL after a route rename, or someone hits a
 * mistyped path before signing in). Same `min-h-screen items-center`
 * centering pattern as the auth + dev-login pages.
 *
 * Customer-onboarding newcomer-assessment-2026-06-28 S3.3.
 */
export default function NotFound() {
  return (
    <div
      className="flex min-h-screen items-center justify-center p-6"
      data-testid="terranova-404"
    >
      <Card className="w-full max-w-md">
        <CardHeader>
          <div className="flex items-center gap-2 text-primary">
            <Image
              src="/logo.png"
              alt="Terranova Drones"
              width={20}
              height={20}
              className="shrink-0"
            />
            <span className="text-xs uppercase tracking-wider">Terranova Drones</span>
          </div>
          <CardTitle className="mt-2">Page not found</CardTitle>
          <CardDescription>
            We couldn&apos;t find what you were looking for. The link may have
            changed, or the page may have been moved.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          <Button asChild className="w-full">
            <Link href="/dashboard">
              <ArrowLeft className="h-4 w-4" />
              Go to your dashboard
            </Link>
          </Button>
          <Button asChild variant="outline" className="w-full">
            <Link href="/help">Get help</Link>
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
