import { SEVERITY_HEX } from '@/lib/severity-colors';

const LABELS = {
  1: 'Info',
  2: 'Low',
  3: 'Medium',
  4: 'High',
  5: 'Critical',
} as const;

interface Props {
  /**
   * `panel` — the floating map-overlay box used at `lg` and above. Unchanged.
   * `plain` — no box chrome, wrapping horizontally, for the mobile options
   * sheet.
   *
   * Below `lg` this is the one piece of the old control column that is not a
   * control at all: nothing here changes the map. It is reference material,
   * read once, so it is the last section of the sheet rather than a permanent
   * ~100px panel sitting on top of the imagery it describes.
   */
  variant?: 'panel' | 'plain';
}

export function SeverityLegend({ variant = 'panel' }: Props = {}) {
  if (variant === 'plain') {
    return (
      <ul
        className="flex flex-wrap gap-x-4 gap-y-2 text-sm"
        aria-label="Defect severity legend"
      >
        {([5, 4, 3, 2, 1] as const).map((s) => (
          <li key={s} className="flex items-center gap-2">
            <span
              className="inline-block h-3 w-3 shrink-0 rounded-full"
              style={{ background: SEVERITY_HEX[s] }}
              aria-hidden
            />
            <span>
              {s} · {LABELS[s]}
            </span>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <div
      className="rounded-md border border-border/60 bg-background/80 px-3 py-2 backdrop-blur shadow-sm"
      aria-label="Defect severity legend"
    >
      <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
        Severity
      </p>
      <ul className="flex flex-col gap-1 text-xs">
        {([5, 4, 3, 2, 1] as const).map((s) => (
          <li key={s} className="flex items-center gap-2">
            <span
              className="inline-block h-2.5 w-2.5 rounded-full"
              style={{ background: SEVERITY_HEX[s] }}
              aria-hidden
            />
            <span>
              {s} · {LABELS[s]}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
