import { VendorScores } from "../../types/governance";

export interface VendorEvaluationFormData {
  vendor_name: string;
  scores: {
    compliance?: number | null;
    cost_competitiveness?: number | null;
    technical_capability?: number | null;
    reliability?: number | null;
  };
  recommendation?: string;
  requireRecommendation?: boolean;
}

export interface ValidationResult {
  isValid: boolean;
  errors: Record<string, string>;
}

export function validateVendorEvaluation(
  data: VendorEvaluationFormData
): ValidationResult {
  const errors: Record<string, string> = {};

  if (!data.vendor_name?.trim()) {
    errors.vendor_name = "Vendor name is required";
  }

  const { scores } = data;
  if (!scores) {
    errors.general = "Scores object is required";
    return { isValid: false, errors };
  }

  const scoreFields: (keyof VendorScores)[] = [
    "compliance",
    "cost_competitiveness",
    "technical_capability",
    "reliability",
  ];

  for (const field of scoreFields) {
    const val = scores[field];
    if (val === undefined || val === null || Number.isNaN(val)) {
      errors[field] = `${field.replace(/_/g, " ")} score is required`;
    } else if (val < 0 || val > 100) {
      errors[field] = "Score must be between 0 and 100";
    }
  }

  if (data.requireRecommendation && !data.recommendation?.trim()) {
    errors.recommendation = "Overall recommendation is required";
  }

  return {
    isValid: Object.keys(errors).length === 0,
    errors,
  };
}
