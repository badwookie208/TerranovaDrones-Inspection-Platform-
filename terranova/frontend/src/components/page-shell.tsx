import { cn } from '@/lib/utils';

/** Padded scrollable shell for "normal" pages. Site-detail bypasses this. */
export function PageShell({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className="h-full overflow-y-auto">
      <div className={cn('mx-auto max-w-7xl px-6 py-8 space-y-6', className)}>
        {children}
      </div>
    </div>
  );
}
