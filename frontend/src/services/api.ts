import type {
  AuditEntry, Brief, Case, CaseDetail, CustomRule, CustomRuleInput, Dashboard, Evidence, EvidenceRecords, GraphView,
  InvestigatorOption, NetworkSummary, ReopenRequest, RuleCondition, RulePreview, RulesCatalogue, TimelineEvent,
  ValidationReport,
} from '../types';

const BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '');
export const CURRENT_USER = 'investigator.demo';

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, init);
  } catch {
    throw new ApiError(0, 'Cannot reach the ARGUS API. Check that the backend is running on port 8000.');
  }
  const text = await res.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  if (!res.ok) {
    const detail = (body as { detail?: string } | null)?.detail;
    throw new ApiError(res.status, detail || `Request failed (${res.status})`);
  }
  return body as T;
}

const json = (method: string, data: unknown): RequestInit => ({
  method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
});

export const api = {
  health: () => request<{ status: string; database: boolean; llm_configured: boolean; xgboost_available: boolean;
    analysis_running: boolean }>('/api/health'),
  dashboard: () => request<Dashboard>('/api/dashboard'),
  analyze: (source: 'demo' | 'uploaded') =>
    request<{ run_id: number; status: string; cases: number; funnel: Record<string, number>; timings_s: Record<string, number> }>(
      '/api/analyze', json('POST', { source, user_id: CURRENT_USER })),
  analysisStatus: () => request<{ running: boolean; latest: { status: string; dataset: string; error: string | null;
    finished_at: string | null; as_of_date: string | null } | null }>('/api/analysis/status'),
  upload: (files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    return request<{ upload_report: ValidationReport; staged_tables: Record<string, number>; staged_can_analyze: boolean;
      staged_quality: string }>('/api/upload', { method: 'POST', body: fd });
  },
  uploadStatus: () => request<{ staged_tables: Record<string, number>; staged_can_analyze: boolean;
    report?: ValidationReport }>('/api/upload/status'),
  clearUpload: () => request<{ cleared: boolean }>('/api/upload', { method: 'DELETE' }),
  cases: (params: Record<string, string | number | boolean | undefined>) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '' && v !== false) q.set(k, String(v));
    });
    return request<{ total: number; items: Case[] }>(`/api/cases?${q.toString()}`);
  },
  caseFilters: () => request<{ specialties: string[]; locations: string[]; facilities: string[]; providers: string[];
    statuses: string[]; closure_outcomes: string[] }>('/api/cases/filters'),
  case: (id: string, logView = false) =>
    request<CaseDetail>(`/api/cases/${encodeURIComponent(id)}?log_view=${logView}&user_id=${CURRENT_USER}`),
  evidence: (id: string, logView = false) =>
    request<{ items: Evidence[] }>(`/api/cases/${encodeURIComponent(id)}/evidence?log_view=${logView}&user_id=${CURRENT_USER}`),
  evidenceRecords: (evidenceId: string) => request<EvidenceRecords>(`/api/evidence/${encodeURIComponent(evidenceId)}/records`),
  timeline: (id: string) => request<{ items: TimelineEvent[] }>(`/api/cases/${encodeURIComponent(id)}/timeline`),
  caseNetwork: (id: string) => request<GraphView>(`/api/cases/${encodeURIComponent(id)}/network`),
  brief: (id: string) => request<{ brief: Brief | null }>(`/api/cases/${encodeURIComponent(id)}/brief`),
  generateBrief: (id: string) =>
    request<{ brief: Brief }>(`/api/cases/${encodeURIComponent(id)}/brief`, json('POST', { user_id: CURRENT_USER })),
  decision: (id: string, body: { action: string; notes?: string; assignee?: string; closure_outcome?: string }) =>
    request<{ case: Case; audit: AuditEntry[] }>(`/api/cases/${encodeURIComponent(id)}/decision`,
      json('POST', { ...body, user_id: CURRENT_USER })),
  audit: (id: string) => request<{ items: AuditEntry[] }>(`/api/cases/${encodeURIComponent(id)}/audit`),
  networks: () => request<{ items: NetworkSummary[] }>('/api/networks'),
  network: (id: string) => request<GraphView & { network: NetworkSummary }>(`/api/networks/${encodeURIComponent(id)}`),
  providerGraph: (id: string) => request<GraphView>(`/api/graph/provider/${encodeURIComponent(id)}`),
  investigators: () => request<{ items: InvestigatorOption[] }>('/api/investigators'),
  reopenRequests: (params: { status?: string; case_id?: string }) => {
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]);
    return request<{ items: ReopenRequest[] }>(`/api/reopen-requests?${q.toString()}`);
  },
  decideReopen: (id: number, decision: 'approve' | 'reject', note?: string) =>
    request<{ request: ReopenRequest; case?: Case }>(`/api/reopen-requests/${id}/${decision}`,
      json('POST', { note, user_id: CURRENT_USER })),
  rules: () => request<RulesCatalogue>('/api/rules'),
  createRule: (body: CustomRuleInput) => request<{ rule: CustomRule }>('/api/rules/custom', json('POST', body)),
  updateRule: (id: number, body: CustomRuleInput) => request<{ rule: CustomRule }>(`/api/rules/custom/${id}`, json('PUT', body)),
  setRuleActive: (id: number, active: boolean) =>
    request<{ rule: CustomRule }>(`/api/rules/custom/${id}`, json('PATCH', { active })),
  deleteRule: (id: number) => request<{ deleted: boolean }>(`/api/rules/custom/${id}`, { method: 'DELETE' }),
  previewRule: (body: { conditions: RuleCondition[]; min_claims: number; min_share: number }) =>
    request<RulePreview>('/api/rules/custom/preview', json('POST', body)),
  analytics: () => request<Record<string, unknown>>('/api/analytics'),
  modelPerformance: () => request<Record<string, unknown>>('/api/model-performance'),
};
