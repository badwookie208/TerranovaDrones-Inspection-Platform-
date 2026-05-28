import { cn } from '@/lib/utils';

const COLORS: Record<number, string> = {
  1: 'bg-severity-1 text-white',
  2: 'bg-severity-2 text-white',
  3: 'bg-severity-3 text-white',
  4: 'bg-severity-4 text-white',
  5: 'bg-severity-5 text-white',
};

const LABELS: Record<number, string> = {
  1: 'Info',
  2: 'Low',
  3: 'Medium',
  4: 'High',
  5: 'Critical',
};

export function SeverityBadge({ level }: { level: number }) {
  const safe = Math.max(1, Math.min(5, level));
  return (
    <span
      className={cn(
        'inline-flex items-center justify-center rounded-full px-2 py-0.5 text-xs font-semibold',
        COLORS[safe],
      )}
      title={`Severity ${safe} — ${LABELS[safe]}`}
    >
      {safe} · {LABELS[safe]}
    </span>
  );
}
