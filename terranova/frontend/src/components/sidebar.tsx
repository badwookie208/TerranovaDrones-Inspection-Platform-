'use client';

import Image from 'next/image';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  Bell,
  ClipboardList,
  Banknote,
  FileSpreadsheet,
  FileText,
  FolderArchive,
  HelpCircle,
  History,
  Inbox,
  LayoutDashboard,
  Plane,
  Receipt,
  Settings,
  Sun,
  UserPlus,
  Zap,
} from 'lucide-react';

import { cn } from '@/lib/utils';
import { ThemeToggle } from '@/components/theme-toggle';
import { UserMenu } from '@/components/user-menu';
import { useCurrentUser } from '@/hooks/use-current-user';
import { useIsPilotQuery } from '@/hooks/use-pilot-portal';
import { useUnreadNotificationsCountQuery } from '@/hooks/use-notifications';

const NAV_ITEM_CLASS =
  'flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors';

type NavItem = {
  href: string;
  label: string;
  icon: typeof LayoutDashboard;
  // Roles that may see this entry. Undefined = visible to everyone.
  // Hiding (vs. 403-on-click) per the fresh-hire UX bar in
  // docs/scoping/strategic-direction-2026-06-23.md.
  roles?: ReadonlyArray<'admin' | 'analyst' | 'viewer' | 'field_tech'>;
  // Terranova platform staff only (cross-org tooling). Gated on
  // is_platform_staff, NOT `role` — those endpoints are require_staff, so a
  // customer-org admin must not see the entry (it would 403 on click).
  staffOnly?: boolean;
};

const NAV: ReadonlyArray<NavItem> = [
  { href: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { href: '/notifications', label: 'Notifications', icon: Bell },
  { href: '/sites', label: 'Sites', icon: Sun },
  { href: '/substations', label: 'Substations', icon: Zap },
  { href: '/inspections', label: 'Inspections', icon: ClipboardList },
  { href: '/reports', label: 'Reports', icon: FileText },
  { href: '/documents', label: 'Documents', icon: FolderArchive },
  { href: '/quotes', label: 'My quotes', icon: FileSpreadsheet },
  { href: '/admin/leads', label: 'Leads', icon: Inbox, staffOnly: true },
  { href: '/admin/quotes', label: 'Quotes', icon: FileSpreadsheet, staffOnly: true },
  { href: '/admin/invoices', label: 'Billing', icon: Banknote, staffOnly: true },
  { href: '/admin/onboarding', label: 'Onboard', icon: UserPlus, staffOnly: true },
  { href: '/invoices', label: 'Invoices', icon: Receipt },
  { href: '/audit', label: 'Audit log', icon: History, roles: ['admin'] },
  { href: '/settings', label: 'Settings', icon: Settings },
  { href: '/help', label: 'Help', icon: HelpCircle },
];

export function Sidebar() {
  const pathname = usePathname();
  const { data: user } = useCurrentUser();
  const { data: isPilot } = useIsPilotQuery();
  const { data: unreadCount = 0 } = useUnreadNotificationsCountQuery();
  const role = user?.role;
  const isStaff = user?.is_platform_staff ?? false;

  // While the user is loading, omit role/staff-gated entries — better to
  // briefly hide and reveal than to flash a forbidden 403 panel for
  // viewers who clicked through.
  const visibleNav = NAV.filter((item) => {
    if (item.staffOnly && !isStaff) return false;
    if (item.roles !== undefined) {
      return role !== undefined && item.roles.includes(role);
    }
    return true;
  });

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
        {visibleNav.map(({ href, label, icon: Icon }) => {
          const active = pathname === href || pathname.startsWith(href + '/');
          const showBadge = href === '/notifications' && unreadCount > 0;
          return (
            <Link
              key={href}
              href={href}
              className={cn(
                NAV_ITEM_CLASS,
                active
                  ? 'bg-secondary text-foreground'
                  : 'text-muted-foreground hover:bg-secondary/60 hover:text-foreground',
              )}
            >
              <Icon className="h-4 w-4" />
              <span className="flex-1">{label}</span>
              {showBadge && (
                <span
                  data-testid="nav-notifications-badge"
                  aria-label={`${unreadCount} unread notifications`}
                  className="ml-auto min-w-5 rounded-full bg-primary px-1.5 py-0.5 text-center text-xs font-semibold text-primary-foreground"
                >
                  {unreadCount > 99 ? '99+' : unreadCount}
                </span>
              )}
            </Link>
          );
        })}

        {/* Pilot portal — shown only for accounts that are also marketplace
            pilots (gated on /pilot/me). The portal is a separate persona
            surface with its own layout, so this is the one link into it from
            the customer app. */}
        {isPilot && (
          <Link
            href="/pilots"
            data-testid="nav-pilot-portal"
            className={cn(
              NAV_ITEM_CLASS,
              pathname.startsWith('/pilots')
                ? 'bg-secondary text-foreground'
                : 'text-muted-foreground hover:bg-secondary/60 hover:text-foreground',
            )}
          >
            <Plane className="h-4 w-4" />
            Pilot portal
          </Link>
        )}
      </nav>

      <div className="border-t border-border p-3 space-y-1">
        <UserMenu />
        <ThemeToggle />
      </div>
    </aside>
  );
}
