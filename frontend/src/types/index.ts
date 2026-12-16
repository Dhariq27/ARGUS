export type Severity = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';
export type Strength = 'HIGH' | 'MEDIUM' | 'LOW';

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

export interface CaseProvider {
  provider_id: string;
  name: string;
  specialty: string | null;
  facility_id: string | null;
  location: string | null;
  final_risk: number | null;
  rule_risk: number | null;
  ml_risk: number | null;
  graph_risk: number | null;
  historical_risk: number | null;
  evidence_strength: Strength | null;
  triggered_rules: string[];
  ml_explanation: { feature: string; label: string; deviation: number; value: number; direction: string }[];
  exposure: number;
}

export interface RiskComponent { score: number; weight?: number; explanation: string }

export interface CaseDetail extends Case {
  providers: CaseProvider[];
  risk_components: Record<'rules' | 'ml' | 'graph' | 'historical' | 'final', RiskComponent>;
}

export interface Evidence {
  evidence_id: string;
  case_id: string;
  evidence_type: string;
  method: 'RULE' | 'ML' | 'GRAPH' | 'HISTORY' | 'PREDICTION' | 'TREND';
  title: string;
  description: string;
  source_table: string;
  source_ids: string[];
  source_fields: string[];
  metrics: Record<string, unknown>;
  severity: string;
  strength: number;
  provider_id: string | null;
}

export interface EvidenceRecords {
  source_table: string;
  total_ids: number;
  columns?: string[];
  rows: Record<string, unknown>[];
  note?: string;
}

export interface TimelineEvent {
  timeline_id: string;
  case_id: string;
  event_date: string;
  event_type: string;
  description: string;
  source_id: string | null;
  source_table: string | null;
}

export interface GraphNode {
  id: string;
  type: string;
  entity_id: string;
  label: string;
  role: 'core' | 'neighbor' | 'context' | 'evidence';
  risk: number | null;
  attrs: Record<string, unknown>;
  details: Record<string, unknown>;
  relationships: { type: string; other: string; direction: string; weight?: number }[];
}
export interface GraphEdge { id: string; source: string; target: string; type: string; weight?: number }
export interface GraphView {
  nodes: GraphNode[];
  edges: GraphEdge[];
  counts?: Record<string, number>;
  warning?: string;
  network?: { network_id: string; risk_score: number; summary: string; signals: string[] } | null;
}

export interface Brief {
  sections: Record<string, string[]>;
  generator: string;
  notice: string | null;
  created_at: string;
  created_by: string;
  markdown: string;
}

export interface AuditEntry {
  log_id: number;
  case_id: string | null;
  user_id: string;
  action: string;
  timestamp: string;
  notes: string | null;
  details: Record<string, unknown>;
}

export interface Funnel {
  raw_claims: number;
  rule_alerts: number;
  suspicious_claims: number;
  providers_with_alerts: number;
  cases: number;
  high_risk_cases: number;
  recommended_this_week: number;
}

export interface Dashboard {
  status: 'empty' | 'ready';
  message?: string;
  running?: boolean;
  run?: { run_id: number; dataset: string; as_of_date: string; finished_at: string | null };
  kpis?: {
    claims_analyzed: number; suspicious_claims: number; high_risk_cases: number; total_cases: number;
    potential_exposure: number; total_billed: number; providers: number; suspicious_networks: number;
  };
  funnel?: Funnel;
  trend?: { month: string; claims: number; billed: number; suspicious_claims: number; exposure: number }[];
  category_distribution?: { category: string; label: string; claims: number; amount: number }[];
  case_mean_future_risk?: Record<string, number>;
  future_risk_distribution?: Record<string, Record<string, number>>;
  severity_counts?: Record<string, number>;
  evidence_counts?: Record<string, number>;
  top_cases?: Case[];
  top_networks?: { network_id: string; risk_score: number; provider_ids: string[]; facility_ids: string[];
    member_count: number; total_billed: number; summary: string }[];
  data_completeness?: Record<string, number>;
}

export interface NetworkSummary {
  network_id: string; risk_score: number; provider_ids: string[]; facility_ids: string[]; ownership_groups: string[];
  member_count: number; claim_count: number; total_billed: number; density: number; signals: string[];
  summary: string; case_id: string | null;
}

export interface ReopenRequest {
  request_id: number; case_id: string; entity_name?: string | null; requested_by: string; reason: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED'; requested_at: string; decided_by: string | null;
  decided_at: string | null; decision_note: string | null;
}

export interface InvestigatorOption { investigator_id: string; name: string; title: string | null; email: string | null }

export interface RuleCondition { field: string; op: string; value: string }
export interface BuiltInRule {
  rule_key: string; name: string; description: string; weight: number | null; component: string;
  providers_triggered: number; claims_flagged: number;
}
export interface CustomRule {
  rule_id: number; rule_key: string; name: string; description: string; conditions: RuleCondition[];
  condition_text: string; min_claims: number; min_share: number; weight: number; active: boolean;
  created_by: string; created_at: string; updated_at: string; providers_triggered: number; claims_flagged: number;
  pending: boolean;
}
export interface RulesCatalogue {
  built_in: BuiltInRule[]; custom: CustomRule[]; stale_results: boolean;
  last_run: { run_id: number; dataset: string; finished_at: string | null } | null;
  fields: { field: string; label: string; type: 'number' | 'text' }[];
  operators: Record<'number' | 'text', string[]>;
}
export interface RulePreview {
  condition_text: string; matching_claims: number; matching_providers: number; triggered_providers: number;
  flagged_claims: number; flagged_amount: number; total_claims: number;
  top: { provider_id: string; claims: number; share: number; amount: number }[];
}
export type CustomRuleInput = Pick<CustomRule, 'name' | 'description' | 'conditions' | 'min_claims' | 'min_share' | 'weight' | 'active'>;

export interface TableReport {
  table: string; row_count: number; columns_detected: string[]; missing_columns: string[]; extra_columns: string[];
  missing_values: Record<string, number>; duplicate_rows: number; duplicate_keys: number;
  type_errors: Record<string, number>; errors: string[]; warnings: string[]; status: 'OK' | 'WARNING' | 'ERROR';
}
export interface ValidationReport {
  tables: Record<string, TableReport>; cross_table_warnings: string[]; errors: string[];
  data_quality_status: 'OK' | 'WARNING' | 'ERROR'; can_analyze: boolean; unrecognised_files?: string[];
}
