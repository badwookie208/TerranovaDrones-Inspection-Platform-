'use client';

import Image from 'next/image';

import { NavLinks } from '@/components/nav-links';
import { ThemeToggle } from '@/components/theme-toggle';
import { UserMenu } from '@/components/user-menu';

/**
 * Desktop navigation. Hidden below `lg` — see `MobileNav` for the drawer that
 * takes over there. The nav entries themselves live in `nav-links.tsx` so the
 * two surfaces cannot drift apart.
 */
export function Sidebar() {
  return (
    <aside className="hidden lg:flex h-screen w-60 shrink-0 flex-col border-r border-border bg-card">
      <div className="flex items-center gap-2 px-6 py-5">
        <Image
          src="/logo.png"
          alt="Terranova Drones"
          width={28}
          height={28}
          className="shrink-0"
          priority
        />
        <span className="font-semibold tracking-tight">Terranova Drones</span>
      </div>

      <nav className="flex-1 space-y-1 px-3">
        <NavLinks />
      </nav>

      <div className="border-t border-border p-3 space-y-1">
        <UserMenu />
        <ThemeToggle />
      </div>
    </aside>
  );
}
