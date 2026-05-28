'use client';

import { LogOut, User as UserIcon } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { useAppAuth } from '@/lib/auth';

export function UserMenu() {
  const { email, signOut, mode } = useAppAuth();
  return (
    <div className="space-y-2 px-2 pt-2 pb-1">
      <div className="flex items-center gap-2 px-1 text-xs text-muted-foreground">
        <UserIcon className="h-3.5 w-3.5" />
        <span className="truncate">{email ?? '(signed out)'}</span>
      </div>
      <div className="px-1 text-[10px] uppercase tracking-wider text-muted-foreground/70">
        Auth: {mode}
      </div>
      <Button
        variant="ghost"
        size="sm"
        onClick={() => void signOut()}
        className="w-full justify-start gap-2"
      >
        <LogOut className="h-4 w-4" />
        <span className="text-xs">Sign out</span>
      </Button>
    </div>
  );
}
