import { cn } from '@/lib/utils';

/**
 * Fill + foreground per severity level.
 *
 * 🔴 EVERY LEVEL USED `text-white`, AND THREE OF THE FIVE FAILED WCAG AA.
 * Measured against the fills in `tailwind.config.ts` at 12px bold (needs 4.5:1):
 *
 *   1 Info     #6b7280   white 4.85  ✅
 *   2 Low      #82cb15   white 2.00  ❌   black 10.52
 *   3 Medium   #f59f0a   white 2.14  ❌   black  9.82
 *   4 High     #ea640b   white 3.32  ❌   black  6.32
 *   5 Critical #dc2828   white 4.80  ✅
 *
 * Low and Medium were effectively illegible — white on lime, white on amber.
 *
 * ⚠️ The two that PASSED were the two extremes, which is the worst possible
 * distribution: eyeballing Info and Critical shows no problem at all.
 *
 * ⭐ THE LABEL IS WHAT KEEPS THIS BADGE FROM BEING COLOUR-ONLY. It renders
 * "3 · Medium", so a reader who cannot separate amber from orange still gets
 * the level — unless the text is unreadable, which removes the encoding and its
 * mitigation together.
 *
 * ⚠️ FILLS DELIBERATELY UNCHANGED: `tailwind.config.ts` says they match the PDF
 * report's CSS. This is a foreground fix only.
 *
 * ⚠️ Fixed black/white rather than a theme token: the FILL does not respond to
 * the theme, so the text must not either. `text-foreground` would invert to
 * white-on-lime in dark mode and reintroduce exactly this bug.
 */
const COLORS: Record<number, string> = {
  1: 'bg-severity-1 text-white',
  2: 'bg-severity-2 text-black',
  3: 'bg-severity-3 text-black',
  4: 'bg-severity-4 text-black',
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
