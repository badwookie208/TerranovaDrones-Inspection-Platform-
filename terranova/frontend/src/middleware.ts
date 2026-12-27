import { NextResponse, type NextRequest } from 'next/server';
import { clerkMiddleware, createRouteMatcher } from '@clerk/nextjs/server';

const DEV_BYPASS = process.env.NEXT_PUBLIC_AUTH_DEV_BYPASS === 'true';

const isProtectedRoute = createRouteMatcher([
  '/dashboard(.*)',
  '/sites(.*)',
  '/inspections(.*)',
  '/reports(.*)',
  '/settings(.*)',
  '/field(.*)',
  '/pilots(.*)',
]);

// Construct once; if dev bypass is on we never call it.
// @clerk/nextjs 6+: `protect` hangs off `auth` itself and is async — await it.
const clerk = clerkMiddleware(async (auth, req) => {
  if (isProtectedRoute(req)) await auth.protect();
});

export default function middleware(req: NextRequest) {
  if (DEV_BYPASS) return NextResponse.next();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  return clerk(req, {} as any);
}

export const config = {
  matcher: ['/((?!.*\\..*|_next).*)', '/', '/(api|trpc)(.*)'],
};
