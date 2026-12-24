// Contract: Governance Templates (Risk Register, Vendor Evaluation, Audit Checklist)

// ==================== RISK REGISTER ====================

export type RiskLevel = "low" | "medium" | "high" | "critical";

export type RiskStatus = "identified" | "mitigating" | "resolved" | "accepted";

export interface RiskRegisterEntry {
  id: string;
  title: string;
  description: string;
  likelihood: 1 | 2 | 3 | 4 | 5;
  impact: 1 | 2 | 3 | 4 | 5;
  score: number; // likelihood * impact (1-25)
  risk_level: RiskLevel;
  mitigation_strategy: string;
  risk_owner: string;
  status: RiskStatus;
  associated_workflow_type?: string | null;
  created_at: string;
  updated_at: string;
}

export interface RiskRegisterCreate {
  title: string;
  description: string;
  likelihood: 1 | 2 | 3 | 4 | 5;
  impact: 1 | 2 | 3 | 4 | 5;
  mitigation_strategy: string;
  risk_owner: string;
  status?: RiskStatus;
  associated_workflow_type?: string | null;
}

export interface RiskMatrixCell {
  likelihood: number;
  impact: number;
  score: number;
  risk_level: RiskLevel;
  risks: RiskRegisterEntry[];
}

export interface RiskMatrixResponse {
  grid: RiskMatrixCell[];
}

// ==================== VENDOR EVALUATION ====================

export interface VendorScores {
  compliance: number; // 0-100
  cost_competitiveness: number; // 0-100
  technical_capability: number; // 0-100
  reliability: number; // 0-100
}

export interface VendorWeights {
  compliance: number;
  cost_competitiveness: number;
  technical_capability: number;
  reliability: number;
  // Sum of all weights must equal 100
}

export interface VendorEvaluationTemplate {
  id: string;
  session_id: string;
  vendor_name: string;
  compliance_score: number;
  cost_score: number;
  capability_score: number;
  reliability_score: number;
  weight_compliance: number;
  weight_cost: number;
  weight_capability: number;
  weight_reliability: number;
  weighted_total: number;
  recommendation?: string | null;
  evaluator_id?: string | null;
  completed: boolean;
  created_at: string;
}

export interface VendorEvaluationCreate {
  session_id: string;
  vendor_name: string;
  scores: VendorScores;
  weights?: VendorWeights;
  recommendation?: string | null;
  completed?: boolean;
}

export interface VendorRankedItem {
  rank: number;
  vendor_name: string;
  evaluation_id: string;
  weighted_total: number;
  scores: VendorScores;
  recommendation?: string | null;
}

export interface VendorSessionSummary {
  session_id: string;
  evaluations_count: number;
  rankings: VendorRankedItem[];
}

// ==================== AUDIT CHECKLIST ====================

export type AuditChecklistStatus = "in_progress" | "completed";

export type AuditItemStatus = "pending" | "completed";

export interface AuditChecklistItem {
  id: string;
  checklist_id: string;
  item_order: number;
  description: string;
  required_evidence_type: string;
  assignee: string;
  is_sequential: boolean;
  completion_status: AuditItemStatus;
  completed_by?: string | null;
  completed_at?: string | null;
  evidence_attachment?: string | null;
}

export interface AuditChecklist {
  id: string;
  template_name: string;
  workflow_instance_id?: string | null;
  status: AuditChecklistStatus;
  completion_percentage: number;
  created_at: string;
  completed_at?: string | null;
  items: AuditChecklistItem[];
}

export interface AuditChecklistCreate {
  template_name: string;
  workflow_instance_id?: string | null;
  items: {
    order: number;
    description: string;
    required_evidence_type: string;
    assignee: string;
    is_sequential: boolean;
  }[];
}

export interface AuditChecklistItemComplete {
  evidence_attachment: string;
}
