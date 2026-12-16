export type Severity = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';
export type Strength = 'HIGH' | 'MEDIUM' | 'LOW';
export type Verdict = 'CONFIRMED' | 'DISPUTED' | 'NEEDS_RECORDS';

export interface Investigator { investigator_id: string; name: string; title: string | null }

export interface Case {
  case_id: string;
  entity_type: 'PROVIDER' | 'NETWORK';
  entity_id: string;
  entity_name: string | null;
  risk_score: number;
  priority_score: number;
  potential_exposure: number;
  member_impact: number;
  severity: Severity;
  evidence_strength: Strength;
  confidence: Strength;
  status: string;
  recommendation: string;
  recommendation_reason: string | null;
  future_risk_30: number;
  future_risk_60: number;
  future_risk_90: number;
  rule_risk: number;
  ml_risk: number;
  graph_risk: number;
  historical_risk: number;
  categories: string[];
  provider_ids: string[];
  network_id: string | null;
  specialty: string | null;
  location: string | null;
  facility_id: string | null;
  recommended_this_week: boolean;
  assigned_to: string | null;
  closure_outcome: string | null;
  first_signal_date: string | null;
  created_at: string;
  updated_at: string;
}

export interface MyCase extends Case {
  assigned_at: string | null;
  is_new: boolean;
  progress: { reviewed: number; total: number };
  findings: number;
  reopen_status: ReopenStatus | null;
}

export type ReopenStatus = 'PENDING' | 'APPROVED' | 'REJECTED';
export interface ReopenRequest {
  request_id: number; case_id: string; requested_by: string; reason: string; status: ReopenStatus;
  requested_at: string; decided_by: string | null; decided_at: string | null; decision_note: string | null;
}

export interface CaseProvider {
  provider_id: string; name: string; specialty: string | null; facility_id: string | null; location: string | null;
  final_risk: number | null; rule_risk: number | null; ml_risk: number | null; graph_risk: number | null;
  historical_risk: number | null; evidence_strength: Strength | null; triggered_rules: string[];
  ml_explanation: { feature: string; label: string; deviation: number; value: number; direction: string }[];
  exposure: number;
}

export interface RiskComponent { score: number; weight?: number; explanation: string }

export interface Review { evidence_id: string; verdict: Verdict; note: string | null; reviewed_by: string; reviewed_at: string }
export interface Finding {
  finding_id: number; category: string; summary: string; evidence_ids: string[]; claim_ids: string[];
  created_by: string; created_at: string;
}
export interface NextStep { key: string; text: string; tab?: string; action?: string; evidence_id?: string }
export interface RelatedCase {
  case_id: string; entity_name: string | null; risk_score: number; severity: string; status: string; reason: string;
  assignment: 'you' | 'other' | 'unassigned';
}

export interface Workspace extends Case {
  providers: CaseProvider[];
  risk_components: Record<'rules' | 'ml' | 'graph' | 'historical' | 'final', RiskComponent>;
  assigned_at: string | null;
  reviews: Record<string, Review>;
  findings: Finding[];
  next_steps: NextStep[];
  related_cases: RelatedCase[];
  reopen_requests: ReopenRequest[];
}

export interface Evidence {
  evidence_id: string; case_id: string; evidence_type: string;
  method: 'RULE' | 'ML' | 'GRAPH' | 'HISTORY' | 'PREDICTION' | 'TREND';
  title: string; description: string; source_table: string; source_ids: string[]; source_fields: string[];
  metrics: Record<string, unknown>; severity: string; strength: number; provider_id: string | null;
}

export interface EvidenceRecords {
  source_table: string; total_ids: number; columns?: string[]; rows: Record<string, unknown>[]; note?: string;
}

export interface TimelineEvent {
  timeline_id: string; case_id: string; event_date: string; event_type: string; description: string;
  source_id: string | null; source_table: string | null;
}

export interface GraphNode {
  id: string; type: string; entity_id: string; label: string; role: 'core' | 'neighbor' | 'context' | 'evidence';
  risk: number | null; attrs: Record<string, unknown>; details: Record<string, unknown>;
  relationships: { type: string; other: string; direction: string; weight?: number }[];
}
export interface GraphEdge { id: string; source: string; target: string; type: string; weight?: number }
export interface GraphView {
  nodes: GraphNode[]; edges: GraphEdge[]; counts?: Record<string, number>; warning?: string;
  network?: { network_id: string; risk_score: number; summary: string; signals: string[] } | null;
}

export interface Brief {
  sections: Record<string, string[]>; generator: string; notice: string | null; created_at: string;
  created_by: string; markdown: string;
}

export interface AuditEntry {
  log_id: number; case_id: string | null; user_id: string; action: string; timestamp: string;
  notes: string | null; details: Record<string, unknown>;
}

export interface FlaggedClaim {
  claim_id: string; provider_id: string; member_id: string; service_date: string; procedure_code: string;
  claim_amount: number; quantity: number; status: string; facility_id: string | null;
  referral_provider_id: string | null; rules: string[]; details: string[]; amount_at_risk: number;
  member: { age: number | null; gender: string | null; location: string | null; enrollment_date: string | null } | null;
}
export interface ClaimsView {
  total_flagged_claims: number; shown: number; amount_at_risk: number;
  by_rule: { rule: string; claims: number; amount_at_risk: number }[];
  top_members: { member_id: string; flagged_claims: number; location?: string | null; age?: number | null }[];
  items: FlaggedClaim[];
}

export interface ProviderProfile {
  provider: { provider_id: string; name: string; specialty: string; location: string | null; facility_id: string | null;
    ownership_group: string | null; years_experience: number | null };
  facility: { facility_id: string; name: string; facility_type: string | null; location: string | null;
    ownership_group: string | null } | null;
  scores: Record<string, unknown> | null;
  claims: { count: number; billed: number; top_procedures: Record<string, number>;
    monthly: { month: string; claims: number; billed: number }[] };
  flags: { rule: string; claims: number; amount_at_risk: number }[];
  investigations: { investigation_id: string; opened_date: string | null; status: string | null; outcome: string | null;
    severity: string | null; investigator_notes: string | null }[];
  cases: string[];
}

export interface Meta { closure_outcomes: string[]; finding_categories: string[]; verdicts: Verdict[] }
