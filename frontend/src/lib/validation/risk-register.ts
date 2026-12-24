export interface RiskRegisterFormData {
  title: string;
  description: string;
  likelihood: number | null;
  impact: number | null;
  mitigation_strategy: string;
  risk_owner: string;
  status: string;
}

export interface ValidationResult {
  isValid: boolean;
  errors: Record<string, string>;
}

export function validateRiskRegister(data: RiskRegisterFormData): ValidationResult {
  const errors: Record<string, string> = {};

  if (!data.title?.trim()) errors.title = "Title is required";
  if (!data.description?.trim()) errors.description = "Description is required";
  if (!data.likelihood || data.likelihood < 1 || data.likelihood > 5) {
    errors.likelihood = "Likelihood must be between 1 and 5";
  }
  if (!data.impact || data.impact < 1 || data.impact > 5) {
    errors.impact = "Impact must be between 1 and 5";
  }
  if (!data.mitigation_strategy?.trim()) {
    errors.mitigation_strategy = "Mitigation strategy is required";
  }
  if (!data.risk_owner?.trim()) errors.risk_owner = "Risk owner is required";
  if (!data.status?.trim()) errors.status = "Status is required";

  return {
    isValid: Object.keys(errors).length === 0,
    errors,
  };
}
