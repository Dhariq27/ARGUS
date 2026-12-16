import { describe, expect, it } from 'vitest';
import { fmtAgo, fmtMoney, parseUtc, riskBand, statusLabel } from './format';

describe('format helpers', () => {
  it('parses naive backend timestamps as UTC', () => {
    expect(parseUtc('2026-10-08T10:00:00').toISOString()).toBe('2026-10-08T10:00:00.000Z');
  });
  it('describes assignment age relative to now', () => {
    const now = Date.parse('2026-10-08T12:00:00Z');
    expect(fmtAgo('2026-10-08T11:59:40', now)).toBe('just now');
    expect(fmtAgo('2026-10-08T11:15:00', now)).toBe('45 min ago');
    expect(fmtAgo('2026-10-08T07:00:00', now)).toBe('5 h ago');
    expect(fmtAgo('2026-10-05T12:00:00', now)).toBe('3 d ago');
  });
  it('bands risk like the backend severity tiers', () => {
    expect([90, 75, 55, 10].map(riskBand)).toEqual(['crit', 'high', 'med', 'low']);
  });
  it('formats money and status', () => {
    expect(fmtMoney(354718, true)).toBe('$354.7K');
    expect(statusLabel('UNDER_REVIEW')).toBe('Under review');
  });
});
