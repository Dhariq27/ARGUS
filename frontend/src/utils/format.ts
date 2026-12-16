export const fmtInt = (n: number | null | undefined) =>
  n === null || n === undefined || Number.isNaN(n) ? '–' : Math.round(n).toLocaleString('en-US');

export const fmtMoney = (n: number | null | undefined, compact = false) => {
  if (n === null || n === undefined || Number.isNaN(n)) return '–';
  if (compact && Math.abs(n) >= 1000) {
    return '$' + new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(n);
  }
  return '$' + Math.round(n).toLocaleString('en-US');
};

export const fmtScore = (n: number | null | undefined) =>
  n === null || n === undefined || Number.isNaN(n) ? '–' : Math.round(n).toString();

export const fmtPct = (n: number | null | undefined, digits = 0) =>
  n === null || n === undefined || Number.isNaN(n) ? '–' : `${(n * 100).toFixed(digits)}%`;

export const fmtDate = (s: string | null | undefined) => {
  if (!s) return '–';
  const d = new Date(s.length === 10 ? `${s}T00:00:00` : s);
  return Number.isNaN(d.getTime()) ? s : d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
};

export const fmtDateTime = (s: string | null | undefined) => {
  if (!s) return '–';
  const d = new Date(s.endsWith('Z') || s.includes('+') ? s : `${s}Z`);
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString('en-GB', {
    day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit',
  });
};

/** Risk band used for colour coding. Bands match backend severity tiers. */
export const riskBand = (score: number | null | undefined): 'crit' | 'high' | 'med' | 'low' => {
  const s = score ?? 0;
  if (s >= 85) return 'crit';
  if (s >= 70) return 'high';
  if (s >= 50) return 'med';
  return 'low';
};

export const RULE_LABELS: Record<string, string> = {
  duplicate_billing: 'Duplicate billing',
  excessive_utilization: 'Excessive utilization',
  upcoding: 'Upcoding',
  unbundling: 'Unbundling',
  phantom_services: 'Unsupported services',
  impossible_timing: 'Impossible timing',
  referral_concentration: 'Referral concentration',
  shared_ownership: 'Shared ownership',
  previous_investigation: 'Previous investigation',
};

export const ruleLabel = (r: string) => RULE_LABELS[r] ?? r.replace(/_/g, ' ');

export const STATUS_LABELS: Record<string, string> = {
  NEW: 'New', ASSIGNED: 'Assigned', UNDER_REVIEW: 'Under review', ESCALATED: 'Escalated to SIU',
  MONITORING: 'Monitoring', CLOSED: 'Closed', REOPENED: 'Reopened',
};

export const sentence = (s: string) => s.charAt(0) + s.slice(1).toLowerCase().replace(/_/g, ' ');

/** Adapts a number formatter to Recharts' Tooltip formatter signature (values arrive as number | string). */
export const tip = (f: (n: number) => string) => (v: unknown) => f(Number(v));

const REC_LABELS: Record<string, string> = {
  'PRIORITIZE FOR SIU REVIEW': 'Prioritize for SIU review',
  'REQUEST RECORDS / TARGETED REVIEW': 'Request records / targeted review',
  'MONITOR / REQUEST ADDITIONAL EVIDENCE': 'Monitor / request additional evidence',
};
export const recLabel = (r: string) => REC_LABELS[r] ?? sentence(r);
