/** Tiny SVG sparkline. Two lines: actual (solid foreground) vs expected
 * (dashed muted). No chart library — keeps the bundle slim. */
import type { ProductionPoint } from '@/hooks/use-correlation';

interface Props {
  series: ProductionPoint[];
  width?: number;
  height?: number;
  className?: string;
}

export function ProductionSparkline({
  series,
  width = 160,
  height = 40,
  className,
}: Props) {
  if (series.length < 2) {
    return (
      <div
        className="rounded bg-muted/30 text-[10px] text-muted-foreground flex items-center justify-center"
        style={{ width, height }}
      >
        n/a
      </div>
    );
  }

  const actualValues = series.map((p) => p.kw_output);
  const expectedValues = series
    .map((p) => p.expected_kw)
    .filter((v): v is number => v != null);

  const all = [...actualValues, ...expectedValues];
  const min = Math.min(...all);
  const max = Math.max(...all);
  const range = Math.max(0.001, max - min);
  const pad = 2;

  const x = (i: number) =>
    pad + (i / (series.length - 1)) * (width - 2 * pad);
  const y = (v: number) =>
    pad + (1 - (v - min) / range) * (height - 2 * pad);

  const actualPath = series
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${x(i)},${y(p.kw_output)}`)
    .join(' ');

  const expectedSeries = series.filter((p) => p.expected_kw != null);
  const expectedPath = expectedSeries
    .map(
      (p, i) =>
        `${i === 0 ? 'M' : 'L'}${x(series.indexOf(p))},${y(p.expected_kw as number)}`,
    )
    .join(' ');

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className={className}
      role="img"
      aria-label="Production sparkline: actual vs expected kW"
    >
      {expectedPath ? (
        <path
          d={expectedPath}
          fill="none"
          stroke="hsl(var(--muted-foreground))"
          strokeWidth={1}
          strokeDasharray="2 2"
          opacity={0.7}
        />
      ) : null}
      <path
        d={actualPath}
        fill="none"
        stroke="hsl(var(--primary))"
        strokeWidth={1.5}
      />
    </svg>
  );
}
