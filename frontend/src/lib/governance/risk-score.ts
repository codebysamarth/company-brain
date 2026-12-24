import { RiskLevel } from "../../types/governance";

export function calculateRiskScore(likelihood: number, impact: number): number {
  if (likelihood < 1 || likelihood > 5 || impact < 1 || impact > 5) {
    throw new Error("Likelihood and impact must be integers between 1 and 5.");
  }
  return likelihood * impact;
}

export function getRiskLevel(score: number): RiskLevel {
  if (score <= 4) return "low";
  if (score <= 9) return "medium";
  if (score <= 16) return "high";
  return "critical";
}
