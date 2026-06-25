/** Tiny SVG sparkline for the YoY trend.
 *
 * Hand-rolled to keep the bundle slim (no recharts dep). Mirrors the
 * production-sparkline.tsx pattern. Shows up only at 3+ data points
 * — a 2-point line is a slope, not a shape; the delta cards already
 * tell the 2-point story.
 */
'use client';

interface SparklinePoint {
  value: number;
  label: string;
}

interface Props {
  series: SparklinePoint[];
  width?: number;
  height?: number;
  ariaLabel: string;
  className?: string;
}

export function YoySparkline({
  series,
  width = 220,
  height = 56,
  ariaLabel,
  className,
}: Props) {
  if (series.length < 3) {
    return (
      <div
        className="rounded bg-muted/30 text-[10px] text-muted-foreground flex items-center justify-center"
        style={{ width, height }}
        data-testid="yoy-sparkline-placeholder"
      >
        Trend appears at 3+ inspections
      </div>
    );
  }

  const values = series.map((p) => p.value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = Math.max(0.001, max - min);
  const pad = 4;

  const x = (i: number) =>
    pad + (i / (series.length - 1)) * (width - 2 * pad);
  const y = (v: number) =>
    pad + (1 - (v - min) / range) * (height - 2 * pad);

  const path = series
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${x(i)},${y(p.value)}`)
    .join(' ');

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className={className}
      role="img"
      aria-label={ariaLabel}
      data-testid="yoy-sparkline"
    >
      <path
        d={path}
        fill="none"
        stroke="hsl(var(--primary))"
        strokeWidth={1.5}
      />
      {series.map((p, i) => (
        <circle
          key={p.label}
          cx={x(i)}
          cy={y(p.value)}
          r={2}
          fill="hsl(var(--primary))"
        >
          <title>{`${p.label}: ${p.value.toLocaleString()}`}</title>
        </circle>
      ))}
    </svg>
  );
}
