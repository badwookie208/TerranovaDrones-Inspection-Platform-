'use client';

import { useState } from 'react';
import Image from 'next/image';
import { Menu } from 'lucide-react';

import { NavLinks } from '@/components/nav-links';
import { ThemeToggle } from '@/components/theme-toggle';
import { UserMenu } from '@/components/user-menu';
import { Button } from '@/components/ui/button';
import {
  Sheet,
  SheetContent,
  SheetTitle,
} from '@/components/ui/sheet';

/**
 * Navigation below `lg`, where `Sidebar` is `hidden`.
 *
 * 🔴 Until this existed the app had NO navigation on a phone at all. The
 * sidebar is `hidden lg:flex` and nothing replaced it, so every one of the 17
 * destinations was reachable only by typing a URL. That is not a cosmetic
 * problem, which is why this landed before any layout polish.
 *
 * Deliberately a drawer rather than a bottom tab bar: the nav is 17 entries and
 * role-dependent, so a fixed set of tabs would either hide most of it or change
 * shape per user. A drawer shows the same list the desktop sidebar does.
 */
export function MobileNav() {
  const [open, setOpen] = useState(false);

  return (
    <header className="lg:hidden flex items-center gap-2 border-b border-border bg-card px-3 py-2">
      <Button
        variant="ghost"
        size="icon"
        aria-label="Open navigation"
        data-testid="mobile-nav-trigger"
        onClick={() => setOpen(true)}
      >
        <Menu className="h-5 w-5" />
      </Button>

      <Image
        src="/logo.png"
        alt="Terranova Drones"
        width={24}
        height={24}
        className="shrink-0"
      />
      <span className="font-semibold tracking-tight">Terranova Drones</span>

      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent
          side="left"
          data-testid="mobile-nav-drawer"
          className="flex w-72 flex-col gap-0 p-0"
        >
          {/* Radix requires a title on dialog content for screen readers. It is
              visually redundant beside the header above, so it is present but
              visually hidden rather than omitted. */}
          <SheetTitle className="sr-only">Navigation</SheetTitle>

          {/* Closing on navigation is not optional: the drawer sits above the
              page, so without it the user taps a link and appears to go
              nowhere. */}
          <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
            <NavLinks testIdSuffix="-mobile" onNavigate={() => setOpen(false)} />
          </nav>

          <div className="space-y-1 border-t border-border p-3">
            <UserMenu />
            <ThemeToggle />
          </div>
        </SheetContent>
      </Sheet>
    </header>
  );
}
