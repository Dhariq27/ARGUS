import type {
  AuditEntry, Brief, Case, ClaimsView, Evidence, EvidenceRecords, Finding, GraphView, Investigator, Meta, MyCase,
  ProviderProfile, ReopenRequest, Review, TimelineEvent, Verdict, Workspace,
} from '../types';

// Talks only to /api/investigator/* (scoped to the signed-in investigator). Never to the admin endpoints.
const BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '') + '/api/investigator';
const SESSION_KEY = 'csi.session';

export interface Session { token: string; expires_at: number; investigator: Investigator }

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

// The session (a signed token, no case data) is kept so an installed app stays signed in for the shift.
export const session = {
  get(): Session | null {
    try {
      const s = JSON.parse(localStorage.getItem(SESSION_KEY) || 'null') as Session | null;
      return s && s.expires_at * 1000 > Date.now() ? s : null;
    } catch {
      return null;
    }
  },
  set(s: Session) {
    try { localStorage.setItem(SESSION_KEY, JSON.stringify(s)); } catch { /* private mode: session lasts this tab */ }
  },
  clear() {
    try { localStorage.removeItem(SESSION_KEY); } catch { /* ignore */ }
  },
};

let onUnauthorized: () => void = () => {};
export const setUnauthorizedHandler = (fn: () => void) => { onUnauthorized = fn; };

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const s = session.get();
  const headers = new Headers(init.headers);
  if (s) headers.set('Authorization', `Bearer ${s.token}`);
  if (init.body) headers.set('Content-Type', 'application/json');
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, { ...init, headers, cache: 'no-store' });
  } catch {
    throw new ApiError(0, navigator.onLine ? 'Cannot reach the ARGUS server.' : 'You are offline.');
  }
  const text = await res.text();
  let body: unknown = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = null; }
  if (!res.ok) {
    const detail = (body as { detail?: string } | null)?.detail;
    if (res.status === 401 && path !== '/login' && path !== '/register') onUnauthorized();
    throw new ApiError(res.status, detail || `Request failed (${res.status})`);
  }
  return body as T;
}

const send = (method: string, data: unknown): RequestInit => ({ method, body: JSON.stringify(data) });
const c = (id: string) => `/cases/${encodeURIComponent(id)}`;

export const api = {
  login: (username: string, password: string) =>
    request<Session>('/login', send('POST', { username, password })),
  register: (name: string, email: string, password: string) =>
    request<Session>('/register', send('POST', { name, email, password })),
  me: () => request<Investigator>('/me'),
  meta: () => request<Meta>('/meta'),
  myCases: () => request<{ items: MyCase[] }>('/cases'),
  workspace: (id: string) => request<Workspace>(c(id)),
  evidence: (id: string) => request<{ items: Evidence[] }>(`${c(id)}/evidence`),
  evidenceRecords: (evidenceId: string) =>
    request<EvidenceRecords>(`/evidence/${encodeURIComponent(evidenceId)}/records`),
  claims: (id: string) => request<ClaimsView>(`${c(id)}/claims`),
  provider: (id: string, providerId: string) =>
    request<ProviderProfile>(`${c(id)}/providers/${encodeURIComponent(providerId)}`),
  timeline: (id: string) => request<{ items: TimelineEvent[] }>(`${c(id)}/timeline`),
  network: (id: string) => request<GraphView>(`${c(id)}/network`),
  brief: (id: string) => request<{ brief: Brief | null }>(`${c(id)}/brief`),
  generateBrief: (id: string) => request<{ brief: Brief }>(`${c(id)}/brief`, { method: 'POST' }),
  activity: (id: string) => request<{ items: AuditEntry[] }>(`${c(id)}/activity`),
  action: (id: string, body: { action: string; notes?: string; closure_outcome?: string }) =>
    request<{ case: Case; audit: AuditEntry[] }>(`${c(id)}/actions`, send('POST', body)),
  review: (id: string, evidenceId: string, verdict: Verdict | null, note?: string) =>
    request<{ review: Review | null }>(`${c(id)}/evidence/${encodeURIComponent(evidenceId)}/review`,
      send('PUT', { verdict, note })),
  requestReopen: (id: string, reason: string) =>
    request<{ request: ReopenRequest }>(`${c(id)}/reopen-request`, send('POST', { reason })),
  addFinding: (id: string, body: { category: string; summary: string; evidence_ids?: string[]; claim_ids?: string[] }) =>
    request<{ finding: Finding }>(`${c(id)}/findings`, send('POST', body)),
};
