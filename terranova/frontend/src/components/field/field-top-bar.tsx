'use client';

import { ArrowLeft } from 'lucide-react';
import Link from 'next/link';

import { Button } from '@/components/ui/button';

interface Props {
  siteName: string;
  defectCount: number;
}

export function FieldTopBar({ siteName, defectCount }: Props) {
  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-border bg-card px-3 shadow-sm">
      <Button asChild size="icon" variant="ghost" className="h-11 w-11" aria-label="Back to sites">
        <Link href="/sites">
          <ArrowLeft className="h-5 w-5" />
        </Link>
      </Button>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold leading-tight">{siteName}</p>
        <p className="text-[11px] text-muted-foreground">
          {defectCount} defect{defectCount === 1 ? '' : 's'} · Field view
        </p>
      </div>
    </header>
  );
}
