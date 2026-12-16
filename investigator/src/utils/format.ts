// Display helpers. Presentation only: all scoring and decisions come from the backend.

const dash = '–';

export const fmtInt = (n: number | null | undefined) =>
  n === null || n === undefined || Number.isNaN(n) ? dash : Math.round(n).toLocaleString('en-US');

export const fmtMoney = (n: number | null | undefined, compact = false) => {
  if (n === null || n === undefined || Number.isNaN(n)) return dash;
  if (compact && Math.abs(n) >= 1000) {
    return '$' + new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(n);
  }
  return '$' + Math.round(n).toLocaleString('en-US');
};

export const fmtScore = (n: number | null | undefined) =>
  n === null || n === undefined || Number.isNaN(n) ? dash : Math.round(n).toString();

export const fmtDate = (s: string | null | undefined) => {
  if (!s) return dash;
  const d = new Date(s.length === 10 ? `${s}T00:00:00` : s);
  return Number.isNaN(d.getTime()) ? s : d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
};

/** Backend timestamps are naive UTC. */
export const parseUtc = (s: string) => new Date(s.endsWith('Z') || s.includes('+') ? s : `${s}Z`);

export const fmtDateTime = (s: string | null | undefined) => {
  if (!s) return dash;
  const d = parseUtc(s);
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
};

export const fmtAgo = (s: string | null | undefined, now = Date.now()) => {
  if (!s) return dash;
  const mins = Math.round((now - parseUtc(s).getTime()) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  const h = Math.round(mins / 60);
  if (h < 24) return `${h} h ago`;
  const d = Math.round(h / 24);
  return d < 14 ? `${d} d ago` : fmtDate(s);
};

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
export const statusLabel = (s: string) => STATUS_LABELS[s] ?? sentence(s);

export const sentence = (s: string) => s.charAt(0) + s.slice(1).toLowerCase().replace(/_/g, ' ');

const REC_LABELS: Record<string, string> = {
  'PRIORITIZE FOR SIU REVIEW': 'Prioritize for SIU review',
  'REQUEST RECORDS / TARGETED REVIEW': 'Request records / targeted review',
  'MONITOR / REQUEST ADDITIONAL EVIDENCE': 'Monitor / request additional evidence',
};
export const recLabel = (r: string) => REC_LABELS[r] ?? sentence(r);

export const METHOD_LABEL: Record<string, string> = {
  RULE: 'Rule', ML: 'ML anomaly', GRAPH: 'Graph', HISTORY: 'History', PREDICTION: 'Forecast', TREND: 'Trend',
};

export const VERDICT_LABEL: Record<string, string> = {
  CONFIRMED: 'Confirmed', DISPUTED: 'Disputed', NEEDS_RECORDS: 'Needs records',
};
