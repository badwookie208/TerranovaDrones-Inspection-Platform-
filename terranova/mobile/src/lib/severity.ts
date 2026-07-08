/** Defect-severity presentation, shared by the map, the faults list, and the
 * detail sheet. Severity is 1 (low) … 5 (critical); 0/unknown falls back to a
 * grey neutral. Pure + testable. */

const SEVERITY_COLORS = [
  '#9ca3af', // 0 / unknown
  '#22c55e', // 1 low
  '#84cc16', // 2 minor
  '#eab308', // 3 moderate
  '#f97316', // 4 high
  '#ef4444', // 5 critical
];

const SEVERITY_LABELS = [
  'Unknown',
  'Low',
  'Minor',
  'Moderate',
  'High',
  'Critical',
];

export function severityColor(n: number): string {
  return SEVERITY_COLORS[n] ?? SEVERITY_COLORS[0];
}

export function severityLabel(n: number): string {
  return SEVERITY_LABELS[n] ?? `Severity ${n}`;
}
