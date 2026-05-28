import { SEVERITY_HEX } from '@/lib/severity-colors';

const LABELS = {
  1: 'Info',
  2: 'Low',
  3: 'Medium',
  4: 'High',
  5: 'Critical',
} as const;

export function SeverityLegend() {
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
