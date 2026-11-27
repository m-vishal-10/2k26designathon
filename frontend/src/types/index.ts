export type Decision = "approve" | "recapture" | "live_verification" | "human_review" | "reject";
export type ReviewStatus =
  | "approved"
  | "rejected"
  | "pending_review"
  | "recapture_requested"
  | "live_verification"
  | "none";
export type AgentStatus = "clear" | "suspicious" | "high_risk" | "inconclusive" | "unavailable" | "error" | "skipped";
export type EvidenceKind = "model_prediction" | "heuristic" | "rule" | "simulated" | "unavailable";

export interface Reviewer {
  reviewer_id: string;
  role: "analyst" | "reviewer" | "senior_reviewer";
  display_name: string;
}

export interface EvidenceItem {
  signal: string;
  kind: EvidenceKind;
  description: string;
  value?: unknown;
  risk?: number | null;
  artifact_id?: string | null;
  timestamp_s?: number | null;
}

export interface AgentResult {
  id: string;
  agent_name: string;
  phase: string;
  risk_score: number;
  confidence: number;
  status: AgentStatus;
  evidence: EvidenceItem[];
  reasons: string[];
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  details: Record<string, any>;
  execution_time_ms: number;
  model_version: string;
  created_at: string;
}

export interface Contribution {
  agent: string;
  label: string;
  weight: number;
  effective_weight: number;
  risk: number;
  adjusted_risk: number;
  confidence: number;
  contribution: number;
  availability: "available" | "skipped_not_required" | "missing" | "failed";
  evidence_kinds: Record<string, number>;
  note: string;
}

export interface PolicyRule {
  rule: string;
  description: string;
  effect: string;
}

export interface Explanation {
  summary: string;
  decision_label: string;
  primary_reason: string;
  drivers: string[];
  negative_findings: string[];
  positive_findings: string[];
  missing_evidence: string[];
  policy_rules: PolicyRule[];
  chart_label: string;
}

export interface Assessment {
  id: string;
  version: number;
  stage: string;
  base_score: number;
  final_score: number;
  decision: Decision;
  decision_label: string;
  evidence_quality: number;
  contributions: Contribution[];
  overrides: PolicyRule[];
  explanation: Explanation;
  weights: Record<string, number>;
  is_final: boolean;
  created_at: string;
}

export interface ChallengeAction {
  step: number;
  action: string;
  instruction: string;
}

export interface Challenge {
  challenge_id: string;
  status: "issued" | "passed" | "failed" | "expired";
  actions: ChallengeAction[];
  spoken_number: string | null;
  trigger_reasons: string[];
  issued_at: string;
  expires_at: string;
  validation_mode: "live_camera" | "simulated" | null;
  result: { risk?: number; confidence?: number; outcome?: string; reasons?: string[]; simulated?: boolean };
  submitted_at: string | null;
}

export interface SessionSummary {
  session_id: string;
  applicant_name: string;
  applicant_id: string;
  status: string;
  decision: Decision | null;
  decision_label: string | null;
  review_status: ReviewStatus;
  risk_score: number | null;
  risk_category: string;
  primary_reason: string | null;
  submitted_at: string;
  completed_at: string | null;
  source: "live" | "synthetic";
  scenario: string | null;
  document_type: string;
}

export interface AgentProgress {
  state: "pending" | "queued_skip" | "running" | "done" | "skipped" | "failed" | "awaiting_input";
  label?: string;
  status?: AgentStatus;
  risk?: number;
  confidence?: number;
  time_ms?: number;
  headline?: string;
  reason?: string;
  challenge_id?: string;
  mode?: string;
}

export interface Progress {
  phase?: string;
  current?: string | null;
  agents?: Record<string, AgentProgress>;
  updated_at?: string;
  error?: string;
}

export interface TraceStep {
  agent: string;
  action: string;
  reason: string;
  status?: AgentStatus;
  risk?: number;
  confidence?: number;
  time_ms?: number;
  at: string;
}

export interface Trace {
  started_at?: string;
  plan?: { agent: string; execute: boolean | null; reason: string }[];
  steps?: TraceStep[];
  executed?: { agent: string; reason: string }[];
  skipped?: { agent: string; reason: string }[];
  adaptive_triggers?: { agent: string; reason: string; at: string; challenge_id?: string; sessions?: string[] }[];
  intermediate_scores?: { stage: string; score: number; base: number; decision: Decision; at: string }[];
  final?: { score: number; decision: Decision; explanation: string; at: string };
  retroactive_escalation?: { by_session: string; at: string; cluster_id: string; reason: string };
}

export interface EvidenceFile {
  document_id: string;
  kind: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface ReviewerActionRecord {
  id: string;
  reviewer_id: string;
  reviewer_role: string;
  action: string;
  reason: string | null;
  previous_decision: string | null;
  new_status: string;
  is_override: boolean;
  created_at: string;
}

export interface AuditEntry {
  id: string;
  actor: string;
  event_type: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface SessionDetail extends SessionSummary {
  applicant: {
    applicant_id: string;
    full_name: string;
    date_of_birth: string;
    document_type: string;
    document_number: string;
    phone: string;
    email: string;
  };
  device: {
    device_id: string;
    ip_address: string;
    user_agent: string | null;
    metadata: Record<string, unknown>;
    synthetic_metadata: boolean;
  } | null;
  evidence_quality: number | null;
  verification_ms: number | null;
  progress: Progress;
  trace: Trace;
  agent_results: AgentResult[];
  assessments: Assessment[];
  final_assessment_id: string | null;
  evidence_files: EvidenceFile[];
  challenges: Challenge[];
  reviewer_actions: ReviewerActionRecord[];
  ground_truth: { label: string; type: string } | null;
  audit_log?: AuditEntry[];
}

export interface StatusResponse {
  session_id: string;
  status: string;
  progress: Progress;
  decision: Decision | null;
  risk_score: number | null;
  challenge: Challenge | null;
}

export interface DemoScenario {
  id: string;
  title: string;
  expected: Decision;
  expected_label: string;
  description: string;
  ground_truth: { label: string; type: string };
  applicant: {
    full_name: string;
    date_of_birth: string;
    phone: string;
    email: string;
    document_type: "pan" | "aadhaar" | "generic";
    document_number: string;
  };
  device: { device_id: string; ip_address: string; user_agent: string };
  files: { document?: string; selfie?: string; video?: string };
}

export interface GraphNode {
  id: string;
  type: "applicant" | "device" | "ip" | "phone" | "email" | "document";
  label: string;
  cluster_id: string;
  degree: number;
  applicant_id?: string;
  session_id?: string;
  risk?: number | null;
  decision?: Decision | null;
  review_status?: ReviewStatus;
  flagged?: boolean;
  ground_truth?: string | null;
  sessions?: string[];
  summary?: SessionSummary;
}

export interface GraphCluster {
  cluster_id: string;
  size: number;
  applicants: string[];
  flagged_count: number;
  shared_identifier_types: string[];
  hub_identifiers: [string, string, number][];
  risk: number;
  components: Record<string, number>;
}

export interface GraphPayload {
  nodes: GraphNode[];
  edges: { source: string; target: string; relation: string }[];
  clusters: GraphCluster[];
  stats: { clusters: number; suspicious_clusters: number; applicants_in_clusters: number };
}

export interface Evaluation {
  available: boolean;
  disclaimer: string;
  message?: string;
  dataset?: string;
  labelled_sessions?: number;
  genuine?: number;
  fraud?: number;
  positive_definition?: string;
  retroactive_escalations?: number;
  confusion_matrix?: { tp: number; fp: number; tn: number; fn: number };
  accuracy?: number | null;
  precision?: number | null;
  recall?: number | null;
  f1?: number | null;
  false_positive_rate?: number | null;
  false_negative_rate?: number | null;
  false_rejection_rate?: number | null;
  genuine_auto_approval_rate?: number | null;
  genuine_friction_rate?: number | null;
  by_fraud_type?: { type: string; total: number; flagged: number; recall: number | null; decisions: Record<string, number> }[];
  decision_matrix?: Record<string, Record<string, number>>;
  agents?: {
    agent: string;
    label: string;
    target_fraud_types: string[];
    runs: number;
    available_rate: number | null;
    skipped: number;
    avg_time_ms: number;
    roc_auc: number | null;
    precision_at_50: number | null;
    recall_at_50: number | null;
    false_positive_rate_at_50: number | null;
  }[];
}

export interface Dashboard {
  totals: {
    sessions: number;
    decided: number;
    approved: number;
    under_review: number;
    recapture: number;
    rejected: number;
    high_risk: number;
    avg_verification_ms: number | null;
    live_sessions: number;
  };
  decision_distribution: { decision: Decision; label: string; count: number }[];
  risk_distribution: { bucket: string; count: number }[];
  trend: ({ date: string; total: number } & Record<Decision, number>)[];
  agents: { agent: string; label: string; runs: number; avg_time_ms: number; flag_rate: number | null; unavailable: number; skipped: number }[];
  recent_suspicious: SessionSummary[];
  fraud_metrics: Partial<Evaluation>;
}

export interface SystemStatus {
  weights: Record<string, number>;
  capabilities: { name: string; available: boolean; kind: EvidenceKind; detail: string }[];
  agents: { name: string; version: string; description: string }[];
  limits: Record<string, number>;
}
