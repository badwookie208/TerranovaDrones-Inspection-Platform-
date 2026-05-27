/** Severity-to-color mapping shared by the map (Deck.gl) and UI badges. */

export type Severity = 1 | 2 | 3 | 4 | 5;

// Hex strings (UI rendering)
export const SEVERITY_HEX: Record<Severity, string> = {
  1: '#6b7280', // grey
  2: '#84cc16', // green
  3: '#f59e0b', // yellow/amber
  4: '#ea580c', // orange
  5: '#dc2626', // red
};

// RGBA tuples for Deck.gl (last component is alpha 0–255)
export const SEVERITY_RGBA: Record<Severity, [number, number, number, number]> = {
  1: [107, 114, 128, 200],
  2: [132, 204, 22, 220],
  3: [245, 158, 11, 230],
  4: [234, 88, 12, 235],
  5: [220, 38, 38, 240],
};

export function clampSeverity(s: number): Severity {
  if (s <= 1) return 1;
  if (s >= 5) return 5;
  return Math.round(s) as Severity;
}
