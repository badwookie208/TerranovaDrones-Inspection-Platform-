import { severityColor, severityLabel } from './severity';

describe('severity', () => {
  it('labels 1–5', () => {
    expect(severityLabel(1)).toBe('Low');
    expect(severityLabel(5)).toBe('Critical');
  });

  it('falls back for unknown severity', () => {
    expect(severityLabel(0)).toBe('Unknown');
    expect(severityLabel(9)).toBe('Severity 9');
    expect(severityColor(0)).toBe(severityColor(99)); // both the grey fallback
  });

  it('maps 5 to red and 1 to green', () => {
    expect(severityColor(5)).toBe('#ef4444');
    expect(severityColor(1)).toBe('#22c55e');
  });
});
