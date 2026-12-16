import { describe, expect, it } from 'vitest';
import { fmtMoney, recLabel, riskBand, ruleLabel } from './format';

describe('format utils', () => {
  it('maps scores to the same bands as backend severity tiers', () => {
    expect(riskBand(92)).toBe('crit');
    expect(riskBand(70)).toBe('high');
    expect(riskBand(55)).toBe('med');
    expect(riskBand(10)).toBe('low');
    expect(riskBand(null)).toBe('low');
  });
  it('formats money and labels', () => {
    expect(fmtMoney(1234.4)).toBe('$1,234');
    expect(fmtMoney(1_500_000, true)).toBe('$1.5M');
    expect(ruleLabel('phantom_services')).toBe('Unsupported services');
    expect(recLabel('PRIORITIZE FOR SIU REVIEW')).toBe('Prioritize for SIU review');
  });
});
