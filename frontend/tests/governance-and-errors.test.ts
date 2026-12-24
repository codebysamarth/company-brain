import { beforeEach, describe, expect, it } from "vitest";
import { calculateRiskScore, getRiskLevel } from "../src/lib/governance/risk-score";
import {
  calculateWeightedTotal,
  extractVendorEvaluationFromWorkflow,
  validateWeights,
} from "../src/lib/governance/vendor-score";
import {
  calculateCompletionPercentage,
  canCompleteItem,
  isChecklistComplete,
} from "../src/lib/governance/audit-checklist";
import { parseApiError } from "../src/lib/error-handler";
import { pushErrorToast, useToastStore } from "../src/components/ErrorToast";
import { AuditChecklistItem } from "../src/types/governance";

describe("governance risk-score", () => {
  it("calculates L * I and classifies risk levels accurately", () => {
    expect(calculateRiskScore(1, 4)).toBe(4);
    expect(getRiskLevel(4)).toBe("low");
    expect(getRiskLevel(5)).toBe("medium");
    expect(getRiskLevel(9)).toBe("medium");
    expect(getRiskLevel(10)).toBe("high");
    expect(getRiskLevel(16)).toBe("high");
    expect(getRiskLevel(17)).toBe("critical");
    expect(() => calculateRiskScore(0, 3)).toThrow();
    expect(() => calculateRiskScore(3, 6)).toThrow();
  });
});

describe("governance vendor-score", () => {
  it("validates weights sum to 100 and computes weighted total", () => {
    expect(
      validateWeights({
        compliance: 25,
        cost_competitiveness: 25,
        technical_capability: 25,
        reliability: 25,
      })
    ).toBe(true);
    expect(
      validateWeights({
        compliance: 50,
        cost_competitiveness: 30,
        technical_capability: 30,
        reliability: 10,
      })
    ).toBe(false);

    const total = calculateWeightedTotal(
      { compliance: 90, cost_competitiveness: 80, technical_capability: 70, reliability: 60 },
      { compliance: 40, cost_competitiveness: 30, technical_capability: 20, reliability: 10 }
    );
    expect(total).toBe(80);
  });

  it("extracts vendor_name and document_generation.recommendation from Team 1b output", () => {
    const extracted = extractVendorEvaluationFromWorkflow({
      research: {
        vendor_comparison: [{ vendor: "Kannauj Attar House", quoted_cost: 42000 }],
      },
      document_generation: {
        recommendation: "Approve Kannauj Attar House for Q4 supply.",
      },
    });
    expect(extracted.vendor_name).toBe("Kannauj Attar House");
    expect(extracted.recommendation).toBe("Approve Kannauj Attar House for Q4 supply.");
    expect(extracted.extractedFields).toContain("recommendation");
  });

  it("extracts live RAG candidate vendors and scores from agent_outputs.research.tool_result.results", () => {
    const extracted = extractVendorEvaluationFromWorkflow({
      research: {
        vendor_comparison: [{ vendor: "Vendor A", quoted_cost: 48000 }],
        tool_result: {
          results: [
            {
              relevance_score: 0.999,
              source_metadata: {
                title: "AI GPU Cluster Infrastructure Quotes - ComputeCore vs NovaCloud",
              },
              chunk_text:
                "RFP comparison: ComputeCore Labs quoted USD 145,000/year with 99.95% SLA. NovaCloud Systems quoted USD 168,000/year. Security team approved ComputeCore SOC 2 Type II attestation.",
            },
          ],
        },
      },
      analysis: {
        cost_analysis: { lowest_cost: 48000, spread: 4500 },
      },
    });
    expect(extracted.vendor_name).toBe("ComputeCore Labs");
    expect(extracted.scores.compliance).toBeGreaterThanOrEqual(90);
    expect(extracted.scores.cost_competitiveness).toBeGreaterThanOrEqual(85);
    expect(extracted.candidates).toHaveLength(2);
    expect(extracted.candidates.map((c) => c.vendor)).toEqual([
      "ComputeCore Labs",
      "NovaCloud Systems",
    ]);
  });
});

describe("governance audit-checklist", () => {
  const items: AuditChecklistItem[] = [
    {
      id: "i1",
      checklist_id: "c1",
      item_order: 1,
      description: "Step 1",
      required_evidence_type: "PDF",
      assignee: "QA",
      is_sequential: true,
      completion_status: "pending",
    },
    {
      id: "i2",
      checklist_id: "c1",
      item_order: 2,
      description: "Step 2",
      required_evidence_type: "PDF",
      assignee: "QA",
      is_sequential: true,
      completion_status: "pending",
    },
    {
      id: "i3",
      checklist_id: "c1",
      item_order: 3,
      description: "Step 3 (parallel)",
      required_evidence_type: "Log",
      assignee: "Ops",
      is_sequential: false,
      completion_status: "pending",
    },
  ];

  it("enforces sequential order and computes completion percentage", () => {
    expect(canCompleteItem(items[0], items)).toBe(true);
    expect(canCompleteItem(items[1], items)).toBe(false);
    expect(canCompleteItem(items[2], items)).toBe(true);
    expect(calculateCompletionPercentage(items)).toBe(0);
    expect(isChecklistComplete(items)).toBe(false);

    const partiallyDone = items.map((item, idx) =>
      idx === 0 ? { ...item, completion_status: "completed" as const } : item
    );
    expect(canCompleteItem(partiallyDone[1], partiallyDone)).toBe(true);
    expect(calculateCompletionPercentage(partiallyDone)).toBe(33);

    const allDone = items.map((item) => ({ ...item, completion_status: "completed" as const }));
    expect(calculateCompletionPercentage(allDone)).toBe(100);
    expect(isChecklistComplete(allDone)).toBe(true);
  });
});

describe("error-handler and ErrorToast store", () => {
  beforeEach(() => {
    useToastStore.getState().clearToasts();
  });

  it("parses FastAPI Axios errors and pushes ErrorToast notifications", () => {
    const axiosErr = {
      isAxiosError: true,
      message: "Request failed with status code 422",
      response: {
        status: 422,
        data: {
          detail: [{ loc: ["body", "query"], msg: "Search query cannot be empty" }],
        },
      },
    };
    const parsed = parseApiError(axiosErr);
    expect(parsed.statusCode).toBe(422);
    expect(parsed.message).toContain("query: Search query cannot be empty");

    pushErrorToast(axiosErr, "Search failed");
    const toasts = useToastStore.getState().toasts;
    expect(toasts).toHaveLength(1);
    expect(toasts[0].title).toContain("HTTP 422");
    expect(toasts[0].description).toContain("Search query cannot be empty");
  });
});
