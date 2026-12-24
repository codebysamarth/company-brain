import React, { useEffect, useMemo, useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import {
  Building2,
  Sliders,
  Award,
  AlertCircle,
  CheckCircle2,
  Sparkles,
  Plus,
  Lock,
  Workflow,
  FileText,
} from "lucide-react";
import { apiClient } from "../../lib/api-client";
import { queryClient } from "../../lib/query-client";
import {
  CandidateVendorOption,
  calculateWeightedTotal,
  extractVendorEvaluationFromWorkflow,
  validateWeights,
} from "../../lib/governance/vendor-score";
import { validateVendorEvaluation } from "../../lib/validation/vendor-evaluation";
import { parseApiError } from "../../lib/error-handler";
import { useWorkflowList } from "../../hooks/useWorkflows";
import { useSessionStore } from "../../store/session-store";
import { PermissionGate } from "../PermissionGate";
import {
  VendorEvaluationTemplate,
  VendorScores,
  VendorWeights,
  VendorSessionSummary,
} from "../../types/governance";

type NullableScores = {
  compliance: number | null;
  cost_competitiveness: number | null;
  technical_capability: number | null;
  reliability: number | null;
};

const EMPTY_SCORES: NullableScores = {
  compliance: null,
  cost_competitiveness: null,
  technical_capability: null,
  reliability: null,
};

function generateSessionId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `eval-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export const VendorEvaluationView: React.FC = () => {
  const session = useSessionStore();
  const draftKey = "vendor-evaluation-draft";
  const { data: workflows = [] } = useWorkflowList();

  const savedDraft = session.getFormData<{
    session_id?: string;
    vendor_name?: string;
    scores?: NullableScores;
    recommendation?: string;
    weights?: VendorWeights;
  }>(draftKey);

  const [selectedSessionId, setSelectedSessionId] = useState<string>(
    () => savedDraft?.session_id || generateSessionId()
  );
  const [newSessionInput, setNewSessionInput] = useState<string>("");

  const [weights, setWeights] = useState<VendorWeights>(
    savedDraft?.weights || {
      compliance: 25,
      cost_competitiveness: 25,
      technical_capability: 25,
      reliability: 25,
    }
  );

  const [vendorName, setVendorName] = useState<string>(savedDraft?.vendor_name || "");
  const [scores, setScores] = useState<NullableScores>(savedDraft?.scores || EMPTY_SCORES);
  const [recommendation, setRecommendation] = useState<string>(
    savedDraft?.recommendation || ""
  );
  const [selectedWorkflowId, setSelectedWorkflowId] = useState<string>("");
  const [workflowNote, setWorkflowNote] = useState<string | null>(null);
  const [candidateVendors, setCandidateVendors] = useState<CandidateVendorOption[]>([]);
  const [formError, setFormError] = useState<string | null>(null);

  // Fetch all evaluations to discover real persisted sessions
  const { data: allEvaluations = [] } = useQuery({
    queryKey: ["governance", "vendor-evaluations"],
    queryFn: async () => {
      const res = await apiClient.get<VendorEvaluationTemplate[]>(
        "/governance/vendor-evaluations"
      );
      return res.data;
    },
    staleTime: 10_000,
  });

  const existingSessionIds = useMemo(() => {
    const ids = new Set<string>();
    allEvaluations.forEach((ev) => ev.session_id && ids.add(ev.session_id));
    if (selectedSessionId) ids.add(selectedSessionId);
    return Array.from(ids);
  }, [allEvaluations, selectedSessionId]);

  // If user has no evaluations yet in current generated session, default to first existing session once loaded
  useEffect(() => {
    if (
      !savedDraft?.session_id &&
      allEvaluations.length > 0 &&
      !allEvaluations.some((e) => e.session_id === selectedSessionId)
    ) {
      setSelectedSessionId(allEvaluations[0].session_id);
    }
  }, [allEvaluations, savedDraft?.session_id, selectedSessionId]);

  const { data: sessionSummary } = useQuery({
    queryKey: ["governance", "vendor-summary", selectedSessionId],
    queryFn: async () => {
      if (!selectedSessionId) return null;
      try {
        const res = await apiClient.get<VendorSessionSummary>(
          `/governance/vendor-evaluations/session/${encodeURIComponent(selectedSessionId)}/summary`
        );
        return res.data;
      } catch {
        return null;
      }
    },
    enabled:
      !!selectedSessionId &&
      allEvaluations.some((e) => e.session_id === selectedSessionId && e.completed),
    staleTime: 10_000,
  });

  const completedWorkflowsWithOutput = useMemo(
    () =>
      workflows.filter(
        (w) =>
          w.status === "completed" ||
          (w.output && Object.keys(w.output).length > 0)
      ),
    [workflows]
  );

  const persistDraft = (
    next: Partial<{
      session_id: string;
      vendor_name: string;
      scores: NullableScores;
      recommendation: string;
      weights: VendorWeights;
    }>
  ) => {
    session.setFormData(draftKey, {
      session_id: next.session_id ?? selectedSessionId,
      vendor_name: next.vendor_name ?? vendorName,
      scores: next.scores ?? scores,
      recommendation: next.recommendation ?? recommendation,
      weights: next.weights ?? weights,
    });
  };

  const totalWeight =
    weights.compliance +
    weights.cost_competitiveness +
    weights.technical_capability +
    weights.reliability;

  const isWeightValid = validateWeights(weights);

  const allScoresProvided =
    scores.compliance !== null &&
    scores.cost_competitiveness !== null &&
    scores.technical_capability !== null &&
    scores.reliability !== null &&
    !Number.isNaN(scores.compliance) &&
    !Number.isNaN(scores.cost_competitiveness) &&
    !Number.isNaN(scores.technical_capability) &&
    !Number.isNaN(scores.reliability);

  const liveScore =
    isWeightValid && allScoresProvided
      ? calculateWeightedTotal(scores as VendorScores, weights)
      : null;

  const submitMutation = useMutation({
    mutationFn: async () => {
      const payload = {
        session_id: selectedSessionId.trim(),
        vendor_name: vendorName.trim(),
        scores: {
          compliance: Number(scores.compliance),
          cost_competitiveness: Number(scores.cost_competitiveness),
          technical_capability: Number(scores.technical_capability),
          reliability: Number(scores.reliability),
        },
        weights: {
          compliance: weights.compliance,
          cost_competitiveness: weights.cost_competitiveness,
          technical_capability: weights.technical_capability,
          reliability: weights.reliability,
        },
        recommendation: recommendation.trim(),
        completed: true,
      };

      const res = await apiClient.post<VendorEvaluationTemplate>(
        "/governance/vendor-evaluations",
        payload
      );
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["governance", "vendor-summary"] });
      queryClient.invalidateQueries({ queryKey: ["governance", "vendor-evaluations"] });
      setVendorName("");
      setScores(EMPTY_SCORES);
      setRecommendation("");
      setWorkflowNote(null);
      setFormError(null);
      persistDraft({
        session_id: selectedSessionId,
        vendor_name: "",
        scores: EMPTY_SCORES,
        recommendation: "",
      });
    },
    onError: (err: unknown) => {
      const parsed = parseApiError(err);
      setFormError(`HTTP ${parsed.statusCode}: ${parsed.message}`);
    },
  });

  const handleScoreChange = (field: keyof VendorScores, rawValue: string) => {
    const parsedVal = rawValue === "" ? null : Number(rawValue);
    const updated = { ...scores, [field]: parsedVal };
    setScores(updated);
    persistDraft({ scores: updated });
  };

  const handleWeightChange = (field: keyof VendorWeights, val: number) => {
    const updated = { ...weights, [field]: Number.isNaN(val) ? 0 : val };
    setWeights(updated);
    persistDraft({ weights: updated });
  };

  const handleSelectCandidate = (candidate: CandidateVendorOption) => {
    setVendorName(candidate.vendor);
    setScores(candidate.scores);
    setRecommendation(candidate.recommendation);
    persistDraft({
      vendor_name: candidate.vendor,
      scores: candidate.scores,
      recommendation: candidate.recommendation,
    });
  };

  const handleApplyWorkflowOutput = async (wfId: string) => {
    setSelectedWorkflowId(wfId);
    if (!wfId) {
      setWorkflowNote(null);
      setCandidateVendors([]);
      return;
    }
    let wf = completedWorkflowsWithOutput.find((w) => w.id === wfId);
    if (!wf) return;

    if (!wf.output || Object.keys(wf.output).length === 0) {
      try {
        const res = await apiClient.get<typeof wf>(
          `/workflows/${encodeURIComponent(wfId)}`
        );
        if (res.data) {
          wf = res.data;
        }
      } catch {
        setWorkflowNote("Could not load workflow output details.");
        return;
      }
    }
    if (!wf) return;

    const extracted = extractVendorEvaluationFromWorkflow(wf.output);
    const paramVendor =
      typeof wf.input_parameters?.vendor_name === "string"
        ? wf.input_parameters.vendor_name
        : "";
    const nextName = extracted.vendor_name || paramVendor || vendorName;
    const nextScores: NullableScores = {
      compliance: extracted.scores.compliance ?? scores.compliance,
      cost_competitiveness:
        extracted.scores.cost_competitiveness ?? scores.cost_competitiveness,
      technical_capability:
        extracted.scores.technical_capability ?? scores.technical_capability,
      reliability: extracted.scores.reliability ?? scores.reliability,
    };
    const nextRec = extracted.recommendation || recommendation;

    setCandidateVendors(extracted.candidates);
    setVendorName(nextName);
    setScores(nextScores);
    setRecommendation(nextRec);
    persistDraft({
      vendor_name: nextName,
      scores: nextScores,
      recommendation: nextRec,
    });

    if (extracted.extractedFields.length > 0) {
      setWorkflowNote(
        `Populated from workflow ${wf.id}: ${extracted.extractedFields.join(", ")}. Complete any remaining empty fields manually.`
      );
    } else {
      setWorkflowNote(
        `Workflow ${wf.id} output did not contain matching vendor score fields; fields remain neutral/empty.`
      );
    }
  };

  const handleCreateSession = (e: React.FormEvent) => {
    e.preventDefault();
    const id = newSessionInput.trim() || generateSessionId();
    setSelectedSessionId(id);
    setNewSessionInput("");
    persistDraft({ session_id: id });
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedSessionId.trim()) {
      setFormError("Please select or create an evaluation session first.");
      return;
    }
    if (!isWeightValid) {
      setFormError(
        `Total criterion weight must equal exactly 100%. Currently: ${totalWeight}%.`
      );
      return;
    }
    const validation = validateVendorEvaluation({
      vendor_name: vendorName,
      scores,
      recommendation,
      requireRecommendation: true,
    });
    if (!validation.isValid) {
      setFormError(Object.values(validation.errors)[0] || "Validation failed");
      return;
    }
    setFormError(null);
    submitMutation.mutate();
  };

  const rankings = sessionSummary?.rankings || [];

  return (
    <div className="space-y-6">
      {/* Session Selector & Management */}
      <section
        aria-label="Evaluation session selection"
        className="bg-card border border-border rounded-xl p-5 shadow-sm space-y-3"
      >
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-foreground">
              Evaluation Cohort Session
            </h2>
            <p className="text-xs text-muted-foreground">
              Select an existing procurement session or start a new session to compare multiple vendors side-by-side.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="vendor-session-select" className="sr-only">
              Active Evaluation Session
            </label>
            <select
              id="vendor-session-select"
              value={selectedSessionId}
              onChange={(e) => {
                setSelectedSessionId(e.target.value);
                persistDraft({ session_id: e.target.value });
              }}
              className="bg-background border border-border text-foreground text-xs rounded-lg px-3 py-1.5 font-mono focus:outline-none focus:ring-2 focus:ring-primary"
            >
              {existingSessionIds.map((id) => (
                <option key={id} value={id}>
                  Session: {id}
                </option>
              ))}
            </select>

            <PermissionGate requiredPermission="governance:edit">
              <form onSubmit={handleCreateSession} className="flex items-center gap-1.5">
                <label htmlFor="new-session-id" className="sr-only">
                  New session identifier
                </label>
                <input
                  id="new-session-id"
                  type="text"
                  value={newSessionInput}
                  onChange={(e) => setNewSessionInput(e.target.value)}
                  placeholder="Optional custom session ID"
                  className="px-2.5 py-1.5 bg-background border border-border rounded-lg text-xs text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary w-44"
                />
                <button
                  type="submit"
                  className="px-3 py-1.5 rounded-lg border border-border bg-surface-elevated hover:bg-surface-hover text-foreground text-xs font-medium inline-flex items-center gap-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>New Session</span>
                </button>
              </form>
            </PermissionGate>
          </div>
        </div>
      </section>

      {/* Weight Distribution Engine (Edit gated) */}
      <PermissionGate
        requiredPermission="governance:edit"
        fallback={
          <div
            role="status"
            className="p-4 rounded-xl bg-surface border border-border text-xs text-text-secondary flex items-center gap-2"
          >
            <Lock className="w-4 h-4 text-muted-foreground shrink-0" aria-hidden="true" />
            <span>
              Read-only view: Your role has `governance:view` permission. Contact an Operator or Administrator to submit or modify vendor evaluations.
            </span>
          </div>
        }
      >
        <section
          aria-label="Configure criteria weights"
          className="bg-card border border-border rounded-xl p-5 shadow-sm space-y-4"
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-3">
            <div>
              <h2 className="text-sm font-semibold text-foreground flex items-center gap-2">
                <Sliders className="w-4 h-4 text-primary" aria-hidden="true" />
                <span>Step 1: Configure Criteria Weights</span>
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Weights across all 4 criteria must sum to exactly 100%.
              </p>
            </div>

            <span
              role="status"
              className={`px-3 py-1 rounded-full text-xs font-medium border flex items-center gap-1.5 ${
                isWeightValid
                  ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
                  : "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/30"
              }`}
            >
              {isWeightValid ? (
                <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <AlertCircle className="w-3.5 h-3.5" aria-hidden="true" />
              )}
              <span>
                Total Weight: {totalWeight}% {isWeightValid ? "(Valid)" : "(Must equal 100%)"}
              </span>
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-xs">
            {[
              {
                key: "compliance" as const,
                label: "Compliance & Security",
                desc: "SOC2, ISO, and privacy posture",
              },
              {
                key: "cost_competitiveness" as const,
                label: "Cost Competitiveness",
                desc: "Pricing and contractual flexibility",
              },
              {
                key: "technical_capability" as const,
                label: "Technical Capability",
                desc: "API integrations, latency, features",
              },
              {
                key: "reliability" as const,
                label: "Operational Reliability",
                desc: "SLA track record, uptime, support",
              },
            ].map((item) => (
              <div
                key={item.key}
                className="bg-muted/30 p-3.5 rounded-lg border border-border space-y-2"
              >
                <div className="flex justify-between font-medium text-foreground">
                  <label htmlFor={`weight-${item.key}`}>{item.label}</label>
                  <span className="font-mono font-bold text-primary">
                    {weights[item.key]}%
                  </span>
                </div>
                <input
                  id={`weight-${item.key}`}
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={weights[item.key]}
                  onChange={(e) =>
                    handleWeightChange(item.key, parseInt(e.target.value, 10))
                  }
                  className="w-full accent-primary cursor-pointer"
                />
                <p className="text-[11px] text-muted-foreground">{item.desc}</p>
              </div>
            ))}
          </div>
        </section>
      </PermissionGate>

      {/* Main Grid: Scoring Form (Left) & Comparison + Report (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <PermissionGate requiredPermission="governance:edit">
          <section
            aria-label="Score candidate vendor"
            className="lg:col-span-5 bg-card border border-border rounded-xl p-5 shadow-sm space-y-4"
          >
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div>
                <h3 className="text-sm font-semibold text-foreground flex items-center gap-2">
                  <Building2 className="w-4 h-4 text-primary" aria-hidden="true" />
                  <span>Step 2: Score Candidate Vendor</span>
                </h3>
                <p className="text-xs text-muted-foreground">
                  Enter marks (0–100) and recommendation, or populate from workflow output.
                </p>
              </div>
            </div>

            {/* Workflow Output Pre-population (Requirement 8.5) */}
            <div className="p-3 rounded-lg bg-muted/25 border border-border space-y-2 text-xs">
              <label
                htmlFor="vendor-workflow-source"
                className="font-medium text-foreground flex items-center gap-1.5"
              >
                <Workflow className="w-3.5 h-3.5 text-primary" aria-hidden="true" />
                <span>Pre-populate from Completed Workflow Output</span>
              </label>
              <select
                id="vendor-workflow-source"
                value={selectedWorkflowId}
                onChange={(e) => handleApplyWorkflowOutput(e.target.value)}
                className="w-full bg-background border border-border rounded-lg px-3 py-1.5 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary font-mono"
              >
                <option value="">-- Select workflow with output (optional) --</option>
                {completedWorkflowsWithOutput.map((wf) => (
                  <option key={wf.id} value={wf.id} title={wf.id}>
                    {wf.workflow_type.replace(/_/g, " ")} · #{wf.id.slice(0, 8)}
                  </option>
                ))}
              </select>
              {workflowNote && (
                <p className="text-[11px] text-primary">{workflowNote}</p>
              )}
              {candidateVendors.length > 0 && (
                <div className="pt-1 space-y-1">
                  <div className="text-[11px] font-medium text-muted-foreground">
                    Detected Candidate Vendors (click to switch):
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {candidateVendors.map((cand) => {
                      const isSelected = vendorName.trim() === cand.vendor;
                      return (
                        <button
                          key={cand.vendor}
                          type="button"
                          onClick={() => handleSelectCandidate(cand)}
                          className={`px-2.5 py-1 rounded-md text-[11px] font-medium border transition-colors ${
                            isSelected
                              ? "bg-primary text-primary-foreground border-primary"
                              : "bg-background text-foreground border-border hover:bg-muted"
                          }`}
                        >
                          {cand.vendor}
                          {typeof cand.quoted_cost === "number"
                            ? ` · $${cand.quoted_cost.toLocaleString()}`
                            : ""}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>

            {formError && (
              <div
                role="alert"
                className="p-3 bg-rose-500/10 border border-rose-500/30 rounded-lg text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span>{formError}</span>
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4 text-xs">
              <div>
                <label htmlFor="vendor-name-input" className="font-medium text-foreground">
                  Vendor / Supplier Name
                </label>
                <input
                  id="vendor-name-input"
                  type="text"
                  required
                  value={vendorName}
                  onChange={(e) => {
                    setVendorName(e.target.value);
                    persistDraft({ vendor_name: e.target.value });
                  }}
                  placeholder="Enter vendor name"
                  className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary text-xs"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {[
                  { key: "compliance" as const, label: "Compliance (0–100)" },
                  { key: "cost_competitiveness" as const, label: "Cost Competitiveness (0–100)" },
                  { key: "technical_capability" as const, label: "Technical Capability (0–100)" },
                  { key: "reliability" as const, label: "Reliability (0–100)" },
                ].map((field) => (
                  <div key={field.key} className="space-y-1">
                    <label
                      htmlFor={`score-${field.key}`}
                      className="font-medium text-foreground flex items-center justify-between gap-2"
                    >
                      <span>{field.label}</span>
                      <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-primary/10 text-primary border border-primary/20">
                        Weight: {weights[field.key]}%
                      </span>
                    </label>
                    <input
                      id={`score-${field.key}`}
                      type="number"
                      min={0}
                      max={100}
                      required
                      value={scores[field.key] ?? ""}
                      onChange={(e) => handleScoreChange(field.key, e.target.value)}
                      placeholder="0–100"
                      className="w-full px-3 py-2 bg-background border border-border rounded-lg font-mono text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary text-xs"
                    />
                  </div>
                ))}
              </div>

              <div>
                <label
                  htmlFor="vendor-recommendation-input"
                  className="font-medium text-foreground"
                >
                  Overall Evaluator Recommendation
                </label>
                <textarea
                  id="vendor-recommendation-input"
                  rows={2}
                  required
                  value={recommendation}
                  onChange={(e) => {
                    setRecommendation(e.target.value);
                    persistDraft({ recommendation: e.target.value });
                  }}
                  placeholder="Provide procurement recommendation and rationale..."
                  className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary resize-none text-xs"
                />
              </div>

              <div className="p-3.5 bg-muted/30 rounded-lg border border-border flex items-center justify-between">
                <div>
                  <div className="text-[11px] text-muted-foreground">
                    Weighted Total Preview
                  </div>
                  <div className="text-lg font-bold font-mono text-foreground">
                    {liveScore !== null ? `${liveScore} / 100` : "— / 100"}
                  </div>
                </div>
                <span
                  className={`px-2.5 py-1 rounded-full text-xs font-medium border ${
                    liveScore === null
                      ? "bg-muted text-muted-foreground border-border"
                      : liveScore >= 80
                        ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
                        : liveScore >= 60
                          ? "bg-amber-500/10 text-amber-800 dark:text-amber-300 border-amber-500/30"
                          : "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/30"
                  }`}
                >
                  {liveScore === null
                    ? "Incomplete"
                    : liveScore >= 80
                      ? "Preferred Tier"
                      : liveScore >= 60
                        ? "Acceptable Tier"
                        : "Unfavorable Tier"}
                </span>
              </div>

              <button
                type="submit"
                disabled={!isWeightValid || !allScoresProvided || submitMutation.isPending}
                className="w-full py-2.5 px-4 bg-primary hover:bg-primary/90 disabled:opacity-50 text-primary-foreground font-medium text-xs rounded-lg transition-colors flex items-center justify-center gap-2 shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                {submitMutation.isPending ? "Recording Score..." : "Record Vendor Evaluation"}
              </button>
            </form>
          </section>
        </PermissionGate>

        {/* Side-by-Side Comparison & Summary Report (Span full width if viewer) */}
        <section
          aria-label="Vendor comparison and summary report"
          className="lg:col-span-7 bg-card border border-border rounded-xl p-5 shadow-sm space-y-5 flex flex-col"
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-border pb-3">
            <div>
              <h3 className="text-sm font-semibold text-foreground flex items-center gap-2">
                <Award className="w-4 h-4 text-primary" aria-hidden="true" />
                <span>Step 3: Side-by-Side Comparison & Summary Report</span>
              </h3>
              <p className="text-xs text-muted-foreground">
                Session <span className="font-mono text-foreground">{selectedSessionId}</span> —{" "}
                {rankings.length} vendor(s) evaluated
              </p>
            </div>
          </div>

          {rankings.length === 0 ? (
            <div className="py-16 text-center text-xs text-muted-foreground space-y-2">
              <Building2 className="w-8 h-8 mx-auto text-muted-foreground" aria-hidden="true" />
              <p>No vendor evaluations recorded yet for this session.</p>
              <p className="text-[11px]">
                Submit candidate vendors to generate side-by-side comparisons, rankings, and the summary report.
              </p>
            </div>
          ) : (
            <>
              {/* Side-by-Side Comparison Table (Requirement 8.3) */}
              <div className="overflow-x-auto border border-border rounded-lg">
                <table className="w-full text-left text-xs">
                  <thead className="bg-muted/40 text-muted-foreground border-b border-border text-[11px]">
                    <tr>
                      <th scope="col" className="px-3 py-2.5">Criterion</th>
                      {rankings.map((v) => (
                        <th scope="col" key={v.evaluation_id} className="px-3 py-2.5 font-semibold text-foreground">
                          #{v.rank} {v.vendor_name}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    <tr>
                      <th scope="row" className="px-3 py-2 font-medium text-muted-foreground">
                        Weighted Total
                      </th>
                      {rankings.map((v) => (
                        <td key={v.evaluation_id} className="px-3 py-2 font-mono font-bold text-primary">
                          {v.weighted_total} / 100
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <th scope="row" className="px-3 py-2 font-medium text-muted-foreground">
                        Compliance
                      </th>
                      {rankings.map((v) => (
                        <td key={v.evaluation_id} className="px-3 py-2 font-mono">
                          {v.scores.compliance}
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <th scope="row" className="px-3 py-2 font-medium text-muted-foreground">
                        Cost Competitiveness
                      </th>
                      {rankings.map((v) => (
                        <td key={v.evaluation_id} className="px-3 py-2 font-mono">
                          {v.scores.cost_competitiveness}
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <th scope="row" className="px-3 py-2 font-medium text-muted-foreground">
                        Technical Capability
                      </th>
                      {rankings.map((v) => (
                        <td key={v.evaluation_id} className="px-3 py-2 font-mono">
                          {v.scores.technical_capability}
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <th scope="row" className="px-3 py-2 font-medium text-muted-foreground">
                        Reliability
                      </th>
                      {rankings.map((v) => (
                        <td key={v.evaluation_id} className="px-3 py-2 font-mono">
                          {v.scores.reliability}
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <th scope="row" className="px-3 py-2 font-medium text-muted-foreground">
                        Recommendation
                      </th>
                      {rankings.map((v) => (
                        <td key={v.evaluation_id} className="px-3 py-2 text-text-secondary">
                          {v.recommendation || "None recorded"}
                        </td>
                      ))}
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* Ranked Summary Report (Requirement 8.4) */}
              <div className="space-y-3">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                  <FileText className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Evaluation Summary Report</span>
                </h4>
                {rankings.map((item, idx) => {
                  const isWinner = idx === 0;
                  return (
                    <article
                      key={item.evaluation_id}
                      className={`p-4 rounded-xl border space-y-2 ${
                        isWinner
                          ? "bg-primary/5 border-primary/40"
                          : "bg-card border-border"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-border">
                        <div className="flex items-center gap-2.5">
                          <span
                            className={`w-6 h-6 rounded-full flex items-center justify-center font-mono text-xs font-bold ${
                              isWinner
                                ? "bg-primary text-primary-foreground"
                                : "bg-muted text-muted-foreground"
                            }`}
                          >
                            #{item.rank}
                          </span>
                          <span className="font-semibold text-sm text-foreground">
                            {item.vendor_name}
                          </span>
                          {isWinner && (
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-primary/10 text-primary border border-primary/30 inline-flex items-center gap-1">
                              <Sparkles className="w-3 h-3" aria-hidden="true" />
                              Top Ranked
                            </span>
                          )}
                        </div>
                        <span className="text-sm font-bold font-mono text-foreground">
                          {item.weighted_total} / 100
                        </span>
                      </div>
                      <p className="text-xs text-text-secondary">
                        <strong className="text-foreground">Evaluator Recommendation:</strong>{" "}
                        {item.recommendation || "No recommendation recorded"}
                      </p>
                    </article>
                  );
                })}
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
};
