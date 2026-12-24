import React, { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import {
  ShieldAlert,
  Plus,
  Search,
  ArrowUpDown,
  X,
  Pencil,
  Trash2,
  AlertCircle,
} from "lucide-react";
import { apiClient } from "../../lib/api-client";
import { queryClient } from "../../lib/query-client";
import { calculateRiskScore, getRiskLevel } from "../../lib/governance/risk-score";
import { validateRiskRegister } from "../../lib/validation/risk-register";
import { parseApiError } from "../../lib/error-handler";
import { useSessionStore } from "../../store/session-store";
import { PermissionGate } from "../PermissionGate";
import {
  RiskRegisterEntry,
  RiskMatrixResponse,
  RiskStatus,
} from "../../types/governance";

const IS_MOCK_MODE = import.meta.env?.VITE_USE_MOCK_ENGINE === "true";

const CANONICAL_WORKFLOW_TYPES = [
  "procurement_justification",
  "vendor_onboarding",
  "invoice_verification",
  "prompt_regression_test",
];

const MOCK_ONLY_WORKFLOW_TYPES = [
  "risk_assessment",
  "vendor_due_diligence",
  "audit_compliance",
];

const WORKFLOW_TYPE_OPTIONS = [
  "",
  ...CANONICAL_WORKFLOW_TYPES,
  ...(IS_MOCK_MODE ? MOCK_ONLY_WORKFLOW_TYPES : []),
];

interface RiskFormState {
  title: string;
  description: string;
  likelihood: number;
  impact: number;
  mitigation_strategy: string;
  risk_owner: string;
  status: RiskStatus;
  associated_workflow_type: string;
}

const DEFAULT_FORM_STATE: RiskFormState = {
  title: "",
  description: "",
  likelihood: 3,
  impact: 3,
  mitigation_strategy: "",
  risk_owner: "",
  status: "identified",
  associated_workflow_type: "",
};

export const RiskRegisterView: React.FC = () => {
  const session = useSessionStore();
  const draftKey = "risk-register-new-form";

  const [selectedCell, setSelectedCell] = useState<{ l: number; i: number } | null>(null);
  const [searchTerm, setSearchTerm] = useState("");
  const [severityFilter, setSeverityFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [workflowFilter, setWorkflowFilter] = useState<string>("");
  const [sortBy, setSortBy] = useState<"score" | "title" | "status" | "risk_owner" | "created_at">("score");
  const [sortOrder, setSortOrder] = useState<"desc" | "asc">("desc");
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingRiskId, setEditingRiskId] = useState<string | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const modalRef = useRef<HTMLDivElement | null>(null);

  const savedDraft = session.getFormData<RiskFormState>(draftKey);
  const [formData, setFormData] = useState<RiskFormState>({
    title: savedDraft?.title || "",
    description: savedDraft?.description || "",
    likelihood: savedDraft?.likelihood || 3,
    impact: savedDraft?.impact || 3,
    mitigation_strategy: savedDraft?.mitigation_strategy || "",
    risk_owner: savedDraft?.risk_owner || "",
    status: (savedDraft?.status as RiskStatus) || "identified",
    associated_workflow_type: savedDraft?.associated_workflow_type || "",
  });

  const [validationErrors, setValidationErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isModalOpen) {
        setIsModalOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isModalOpen]);

  useEffect(() => {
    if (!isModalOpen) return;
    const prevFocus = document.activeElement as HTMLElement | null;
    modalRef.current?.focus();
    return () => {
      prevFocus?.focus?.();
    };
  }, [isModalOpen]);

  const toggleSort = (col: "score" | "title" | "status" | "risk_owner") => {
    if (sortBy === col) {
      setSortOrder((prev) => (prev === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(col);
      setSortOrder(col === "score" ? "desc" : "asc");
    }
  };

  const { data: risks = [] } = useQuery({
    queryKey: ["governance", "risks", sortBy, sortOrder],
    queryFn: async () => {
      const res = await apiClient.get<RiskRegisterEntry[]>(
        `/governance/risks?sort_by=${sortBy}&order=${sortOrder}`
      );
      return res.data;
    },
    staleTime: 10_000,
  });

  const { data: matrixData } = useQuery({
    queryKey: ["governance", "risks", "matrix"],
    queryFn: async () => {
      const res = await apiClient.get<RiskMatrixResponse>("/governance/risks/matrix");
      return res.data;
    },
    staleTime: 10_000,
  });

  const saveMutation = useMutation({
    mutationFn: async (payload: RiskFormState) => {
      const body = {
        ...payload,
        associated_workflow_type: payload.associated_workflow_type.trim() || null,
      };
      if (editingRiskId) {
        const res = await apiClient.put<RiskRegisterEntry>(
          `/governance/risks/${editingRiskId}`,
          body
        );
        return res.data;
      }
      const res = await apiClient.post<RiskRegisterEntry>("/governance/risks", body);
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["governance", "risks"] });
      queryClient.invalidateQueries({ queryKey: ["governance", "risks", "matrix"] });
      if (!editingRiskId) {
        session.clearFormData(draftKey);
      }
      setIsModalOpen(false);
      setEditingRiskId(null);
      setFormData(DEFAULT_FORM_STATE);
      setApiError(null);
    },
    onError: (err: unknown) => {
      const parsed = parseApiError(err);
      setApiError(`HTTP ${parsed.statusCode}: ${parsed.message}`);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (riskId: string) => {
      await apiClient.delete(`/governance/risks/${riskId}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["governance", "risks"] });
      queryClient.invalidateQueries({ queryKey: ["governance", "risks", "matrix"] });
    },
    onError: (err: unknown) => {
      const parsed = parseApiError(err);
      setApiError(`HTTP ${parsed.statusCode}: ${parsed.message}`);
    },
  });

  const updateFormField = (field: keyof RiskFormState, value: unknown) => {
    const updated = { ...formData, [field]: value } as RiskFormState;
    setFormData(updated);
    if (!editingRiskId) {
      session.setFormData(draftKey, updated);
    }
  };

  const openCreateModal = () => {
    setEditingRiskId(null);
    setApiError(null);
    setValidationErrors({});
    const restored = session.getFormData<RiskFormState>(draftKey);
    setFormData(restored || DEFAULT_FORM_STATE);
    setIsModalOpen(true);
  };

  const openEditModal = (risk: RiskRegisterEntry) => {
    setEditingRiskId(risk.id);
    setApiError(null);
    setValidationErrors({});
    setFormData({
      title: risk.title,
      description: risk.description,
      likelihood: risk.likelihood,
      impact: risk.impact,
      mitigation_strategy: risk.mitigation_strategy,
      risk_owner: risk.risk_owner,
      status: risk.status,
      associated_workflow_type: risk.associated_workflow_type || "",
    });
    setIsModalOpen(true);
  };

  const handleSaveRisk = (e: React.FormEvent) => {
    e.preventDefault();
    const validation = validateRiskRegister(formData);
    if (!validation.isValid) {
      setValidationErrors(validation.errors);
      return;
    }
    setValidationErrors({});
    setApiError(null);
    saveMutation.mutate(formData);
  };

  const getCellRiskCount = (l: number, i: number) => {
    if (matrixData?.grid) {
      const cell = matrixData.grid.find((c) => c.likelihood === l && c.impact === i);
      return cell ? cell.risks.length : 0;
    }
    return risks.filter((r) => r.likelihood === l && r.impact === i).length;
  };

  const getCellBg = (score: number) => {
    if (score >= 17)
      return "bg-rose-500/15 border-rose-500/30 text-rose-700 dark:text-rose-300 hover:bg-rose-500/25";
    if (score >= 10)
      return "bg-amber-500/15 border-amber-500/30 text-amber-800 dark:text-amber-300 hover:bg-amber-500/25";
    if (score >= 5)
      return "bg-yellow-500/15 border-yellow-500/30 text-yellow-800 dark:text-yellow-300 hover:bg-yellow-500/25";
    return "bg-emerald-500/15 border-emerald-500/30 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-500/25";
  };

  const getSeverityBadge = (level: string) => {
    switch (level) {
      case "critical":
        return "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/30";
      case "high":
        return "bg-amber-500/10 text-amber-800 dark:text-amber-300 border-amber-500/30";
      case "medium":
        return "bg-yellow-500/10 text-yellow-800 dark:text-yellow-300 border-yellow-500/30";
      case "low":
      default:
        return "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30";
    }
  };

  const workflowTypesInData = useMemo(() => {
    const set = new Set<string>(WORKFLOW_TYPE_OPTIONS.filter(Boolean));
    risks.forEach((r) => r.associated_workflow_type && set.add(r.associated_workflow_type));
    return Array.from(set);
  }, [risks]);

  const filteredRisks = risks.filter((risk) => {
    if (selectedCell) {
      if (risk.likelihood !== selectedCell.l || risk.impact !== selectedCell.i) {
        return false;
      }
    }
    if (severityFilter !== "all" && risk.risk_level !== severityFilter) {
      return false;
    }
    if (statusFilter !== "all" && risk.status !== statusFilter) {
      return false;
    }
    if (workflowFilter && risk.associated_workflow_type !== workflowFilter) {
      return false;
    }
    if (searchTerm.trim()) {
      const q = searchTerm.toLowerCase();
      const matchTitle = risk.title.toLowerCase().includes(q);
      const matchDesc = risk.description.toLowerCase().includes(q);
      const matchOwner = risk.risk_owner.toLowerCase().includes(q);
      if (!matchTitle && !matchDesc && !matchOwner) return false;
    }
    return true;
  });

  const liveModalScore = calculateRiskScore(formData.likelihood, formData.impact);
  const liveModalLevel = getRiskLevel(liveModalScore);

  return (
    <div className="space-y-6">
      {/* 1. Matrix Heatmap Card */}
      <section
        aria-label="5 by 5 Risk Matrix"
        className="bg-card border border-border rounded-xl p-5 shadow-sm space-y-4"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-3">
          <div>
            <h2 className="text-sm font-semibold text-foreground flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-primary" aria-hidden="true" />
              <span>Interactive Risk Matrix (Likelihood × Impact)</span>
            </h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              Select any cell to filter the register table below by risk coordinates.
            </p>
          </div>

          {selectedCell && (
            <div className="flex items-center gap-2">
              <span className="text-xs font-mono font-medium text-primary bg-primary/10 px-2.5 py-1 rounded-md border border-primary/20">
                Filtered: L={selectedCell.l} × I={selectedCell.i} (Score: {selectedCell.l * selectedCell.i})
              </span>
              <button
                type="button"
                onClick={() => setSelectedCell(null)}
                className="text-xs text-muted-foreground hover:text-foreground flex items-center gap-1 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
              >
                <X className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Clear Filter</span>
              </button>
            </div>
          )}
        </div>

        <div className="flex flex-col items-center pt-1 overflow-x-auto">
          <div
            role="grid"
            aria-label="5 by 5 Risk Matrix"
            className="grid grid-cols-6 gap-2 w-full min-w-[420px] max-w-xl text-xs font-mono"
          >
            <div role="row" className="contents">
              <div
                role="columnheader"
                className="text-center text-[11px] text-muted-foreground font-semibold flex items-center justify-center"
              >
                Like \ Imp
              </div>
              {[1, 2, 3, 4, 5].map((impactVal) => (
                <div
                  key={`impact-header-${impactVal}`}
                  role="columnheader"
                  className="text-center text-[11px] text-muted-foreground font-medium py-1 bg-muted/40 rounded border border-border"
                >
                  Imp {impactVal}
                </div>
              ))}
            </div>

            {[5, 4, 3, 2, 1].map((likelihoodVal) => (
              <div key={`row-${likelihoodVal}`} role="row" className="contents">
                <div
                  role="rowheader"
                  className="flex items-center justify-center text-[11px] text-muted-foreground font-medium bg-muted/40 rounded border border-border"
                >
                  Like {likelihoodVal}
                </div>

                {[1, 2, 3, 4, 5].map((impactVal) => {
                  const score = likelihoodVal * impactVal;
                  const count = getCellRiskCount(likelihoodVal, impactVal);
                  const isSelected =
                    selectedCell?.l === likelihoodVal && selectedCell?.i === impactVal;

                  return (
                    <div key={`cell-${likelihoodVal}-${impactVal}`} role="gridcell">
                      <button
                        type="button"
                        onClick={() =>
                          setSelectedCell(
                            isSelected ? null : { l: likelihoodVal, i: impactVal }
                          )
                        }
                        aria-pressed={isSelected}
                        aria-label={`Likelihood ${likelihoodVal}, Impact ${impactVal}, Score ${score}, ${count} risks`}
                        className={`w-full h-11 rounded-lg border flex flex-col items-center justify-center transition-all cursor-pointer relative focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${getCellBg(
                          score
                        )} ${isSelected ? "ring-2 ring-primary scale-105 shadow-md z-10" : "opacity-95"}`}
                      >
                        <span className="text-[10px] font-mono">{score}</span>
                        {count > 0 ? (
                          <span className="text-xs font-bold font-mono px-1.5 rounded-full bg-background border border-current shadow-xs">
                            {count}
                          </span>
                        ) : (
                          <span className="text-[10px] text-muted-foreground font-mono" aria-hidden="true">
                            -
                          </span>
                        )}
                      </button>
                    </div>
                  );
                })}
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-center gap-4 text-xs font-medium pt-4 text-muted-foreground">
            <span className="flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded bg-emerald-500" aria-hidden="true" /> Low (1–4)
            </span>
            <span className="flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded bg-yellow-500" aria-hidden="true" /> Medium (5–9)
            </span>
            <span className="flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded bg-amber-500" aria-hidden="true" /> High (10–16)
            </span>
            <span className="flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded bg-rose-500" aria-hidden="true" /> Critical (17–25)
            </span>
          </div>
        </div>
      </section>

      {/* 2. Filter, Search & Add Risk Toolbar */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <label htmlFor="risk-search-input" className="sr-only">
              Search risks
            </label>
            <Search
              className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-2.5"
              aria-hidden="true"
            />
            <input
              id="risk-search-input"
              type="text"
              placeholder="Search risk title, owner..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="pl-8 pr-3 py-1.5 bg-card border border-border rounded-lg text-xs text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary w-52 sm:w-60"
            />
          </div>

          <div>
            <label htmlFor="risk-workflow-filter" className="sr-only">
              Filter by associated workflow type
            </label>
            <select
              id="risk-workflow-filter"
              value={workflowFilter}
              onChange={(e) => setWorkflowFilter(e.target.value)}
              className="px-2.5 py-1.5 bg-card border border-border rounded-lg text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
            >
              <option value="">All Workflow Types</option>
              {workflowTypesInData.map((wt) => (
                <option key={wt} value={wt}>
                  {wt}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="risk-status-filter" className="sr-only">
              Filter by lifecycle status
            </label>
            <select
              id="risk-status-filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-2.5 py-1.5 bg-card border border-border rounded-lg text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
            >
              <option value="all">All Statuses</option>
              <option value="identified">Identified</option>
              <option value="mitigating">Mitigating</option>
              <option value="resolved">Resolved</option>
              <option value="accepted">Accepted</option>
            </select>
          </div>

          <div
            role="group"
            aria-label="Filter by risk severity"
            className="flex flex-wrap items-center bg-card border border-border rounded-lg p-0.5 text-xs"
          >
            {["all", "critical", "high", "medium", "low"].map((sev) => (
              <button
                key={sev}
                type="button"
                onClick={() => setSeverityFilter(sev)}
                aria-pressed={severityFilter === sev}
                className={`px-2.5 py-1 rounded capitalize text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                  severityFilter === sev
                    ? "bg-muted text-foreground font-semibold"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {sev}
              </button>
            ))}
          </div>
        </div>

        <PermissionGate requiredPermission="governance:edit">
          <button
            type="button"
            onClick={openCreateModal}
            className="px-3.5 py-2 rounded-lg bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-medium flex items-center justify-center gap-1.5 transition-colors shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <Plus className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Add Risk Entry</span>
          </button>
        </PermissionGate>
      </div>

      {/* 3. Risk Register Table */}
      <div className="bg-card border border-border rounded-xl overflow-hidden shadow-sm">
        <div className="overflow-x-auto">
          {filteredRisks.length === 0 ? (
            <div className="py-12 text-center text-xs text-muted-foreground space-y-2">
              <p>No risk entries match the active criteria.</p>
              {selectedCell && (
                <button
                  type="button"
                  onClick={() => setSelectedCell(null)}
                  className="text-primary hover:underline text-xs font-medium"
                >
                  Clear 5×5 matrix filter
                </button>
              )}
            </div>
          ) : (
            <table className="w-full text-left text-xs text-foreground">
              <thead className="bg-muted/40 text-muted-foreground border-b border-border font-medium text-[11px]">
                <tr>
                  <th
                    scope="col"
                    aria-sort={sortBy === "title" ? (sortOrder === "desc" ? "descending" : "ascending") : "none"}
                    className="px-4 py-3"
                  >
                    <button
                      type="button"
                      onClick={() => toggleSort("title")}
                      className="flex items-center gap-1 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
                    >
                      <span>Risk Title &amp; Workflow</span>
                      <ArrowUpDown className="w-3 h-3" aria-hidden="true" />
                    </button>
                  </th>
                  <th scope="col" className="px-4 py-3">Coordinates</th>
                  <th
                    scope="col"
                    aria-sort={sortBy === "score" ? (sortOrder === "desc" ? "descending" : "ascending") : "none"}
                    className="px-4 py-3"
                  >
                    <button
                      type="button"
                      onClick={() => toggleSort("score")}
                      className="flex items-center gap-1 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
                    >
                      <span>Severity &amp; Score</span>
                      <ArrowUpDown className="w-3 h-3" aria-hidden="true" />
                    </button>
                  </th>
                  <th
                    scope="col"
                    aria-sort={sortBy === "status" ? (sortOrder === "desc" ? "descending" : "ascending") : "none"}
                    className="px-4 py-3"
                  >
                    <button
                      type="button"
                      onClick={() => toggleSort("status")}
                      className="flex items-center gap-1 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
                    >
                      <span>Status</span>
                      <ArrowUpDown className="w-3 h-3" aria-hidden="true" />
                    </button>
                  </th>
                  <th
                    scope="col"
                    aria-sort={sortBy === "risk_owner" ? (sortOrder === "desc" ? "descending" : "ascending") : "none"}
                    className="px-4 py-3"
                  >
                    <button
                      type="button"
                      onClick={() => toggleSort("risk_owner")}
                      className="flex items-center gap-1 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
                    >
                      <span>Owner</span>
                      <ArrowUpDown className="w-3 h-3" aria-hidden="true" />
                    </button>
                  </th>
                  <th scope="col" className="px-4 py-3">Mitigation Strategy</th>
                  <PermissionGate requiredPermission="governance:edit">
                    <th scope="col" className="px-4 py-3 text-right">Actions</th>
                  </PermissionGate>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredRisks.map((risk) => (
                  <tr key={risk.id} className="hover:bg-muted/30 transition-colors">
                    <td className="px-4 py-3">
                      <div className="font-semibold text-foreground">{risk.title}</div>
                      <div className="text-[11px] text-muted-foreground truncate max-w-xs">
                        {risk.description}
                      </div>
                      {risk.associated_workflow_type && (
                        <span className="inline-block mt-1 px-1.5 py-0.5 rounded bg-muted border border-border font-mono text-[10px] text-muted-foreground">
                          {risk.associated_workflow_type}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 font-mono text-muted-foreground whitespace-nowrap">
                      L={risk.likelihood} • I={risk.impact}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-bold text-foreground">{risk.score}</span>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-medium border uppercase ${getSeverityBadge(
                            risk.risk_level
                          )}`}
                        >
                          {risk.risk_level}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3 capitalize text-muted-foreground font-mono text-[11px]">
                      {risk.status}
                    </td>
                    <td className="px-4 py-3 font-medium text-foreground">{risk.risk_owner}</td>
                    <td className="px-4 py-3 text-muted-foreground text-[11px] max-w-xs truncate">
                      {risk.mitigation_strategy}
                    </td>
                    <PermissionGate requiredPermission="governance:edit">
                      <td className="px-4 py-3 text-right whitespace-nowrap space-x-1">
                        <button
                          type="button"
                          onClick={() => openEditModal(risk)}
                          aria-label={`Edit risk ${risk.title}`}
                          className="p-1.5 rounded text-muted-foreground hover:text-primary hover:bg-primary/10 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                        >
                          <Pencil className="w-3.5 h-3.5" aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          onClick={() => deleteMutation.mutate(risk.id)}
                          aria-label={`Delete risk ${risk.title}`}
                          className="p-1.5 rounded text-muted-foreground hover:text-rose-600 hover:bg-rose-500/10 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                        >
                          <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                        </button>
                      </td>
                    </PermissionGate>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* Add / Edit Risk Modal */}
      {isModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="risk-modal-title"
          className="fixed inset-0 z-50 flex items-start sm:items-center justify-center p-4 overflow-y-auto bg-background/80 backdrop-blur-sm"
        >
          <div
            ref={modalRef}
            tabIndex={-1}
            className="my-auto bg-card border border-border rounded-xl max-w-lg w-full p-6 shadow-2xl space-y-4 max-h-[90vh] overflow-y-auto focus:outline-none"
          >
            <div className="flex items-center justify-between border-b border-border pb-3">
              <h3
                id="risk-modal-title"
                className="text-sm font-semibold text-foreground flex items-center gap-2"
              >
                <ShieldAlert className="w-4 h-4 text-primary" aria-hidden="true" />
                <span>
                  {editingRiskId ? "Edit Risk Register Entry" : "Register New Enterprise Risk"}
                </span>
              </h3>
              <button
                type="button"
                onClick={() => setIsModalOpen(false)}
                aria-label="Close modal"
                className="p-1 rounded text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            {apiError && (
              <div
                role="alert"
                className="p-3 bg-rose-500/10 border border-rose-500/30 rounded-lg text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span>{apiError}</span>
              </div>
            )}

            <form onSubmit={handleSaveRisk} className="space-y-3.5 text-xs">
              <div>
                <label htmlFor="risk-title" className="font-medium text-foreground">
                  Risk Title
                </label>
                <input
                  id="risk-title"
                  type="text"
                  required
                  value={formData.title}
                  onChange={(e) => updateFormField("title", e.target.value)}
                  placeholder="e.g. Cloud API Token Rotation Failure"
                  className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                />
                {validationErrors.title && (
                  <p className="text-[11px] text-rose-600 dark:text-rose-400 mt-1">
                    {validationErrors.title}
                  </p>
                )}
              </div>

              <div>
                <label htmlFor="risk-description" className="font-medium text-foreground">
                  Description
                </label>
                <textarea
                  id="risk-description"
                  rows={2}
                  required
                  value={formData.description}
                  onChange={(e) => updateFormField("description", e.target.value)}
                  placeholder="Provide scope, root causes, and affected components..."
                  className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary resize-none"
                />
                {validationErrors.description && (
                  <p className="text-[11px] text-rose-600 dark:text-rose-400 mt-1">
                    {validationErrors.description}
                  </p>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="risk-likelihood" className="font-medium text-foreground">
                    Likelihood (1–5)
                  </label>
                  <select
                    id="risk-likelihood"
                    value={formData.likelihood}
                    onChange={(e) => updateFormField("likelihood", Number(e.target.value))}
                    className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                  >
                    {[1, 2, 3, 4, 5].map((v) => (
                      <option key={v} value={v}>
                        {v} -{" "}
                        {v === 1
                          ? "Rare"
                          : v === 2
                            ? "Unlikely"
                            : v === 3
                              ? "Moderate"
                              : v === 4
                                ? "Likely"
                                : "Definite"}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="risk-impact" className="font-medium text-foreground">
                    Impact (1–5)
                  </label>
                  <select
                    id="risk-impact"
                    value={formData.impact}
                    onChange={(e) => updateFormField("impact", Number(e.target.value))}
                    className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                  >
                    {[1, 2, 3, 4, 5].map((v) => (
                      <option key={v} value={v}>
                        {v} -{" "}
                        {v === 1
                          ? "Negligible"
                          : v === 2
                            ? "Minor"
                            : v === 3
                              ? "Moderate"
                              : v === 4
                                ? "Major"
                                : "Catastrophic"}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Calculated Risk Score Preview */}
              <div className="p-2.5 rounded-lg bg-muted/30 border border-border flex items-center justify-between">
                <span className="text-muted-foreground">Calculated Risk Score (L × I)</span>
                <div className="flex items-center gap-2">
                  <span className="font-mono font-bold text-foreground">{liveModalScore}</span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-medium border uppercase ${getSeverityBadge(
                      liveModalLevel
                    )}`}
                  >
                    {liveModalLevel}
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="risk-owner" className="font-medium text-foreground">
                    Risk Owner
                  </label>
                  <input
                    id="risk-owner"
                    type="text"
                    required
                    value={formData.risk_owner}
                    onChange={(e) => updateFormField("risk_owner", e.target.value)}
                    placeholder="e.g. Security Lead"
                    className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                  />
                  {validationErrors.risk_owner && (
                    <p className="text-[11px] text-rose-600 dark:text-rose-400 mt-1">
                      {validationErrors.risk_owner}
                    </p>
                  )}
                </div>
                <div>
                  <label htmlFor="risk-status" className="font-medium text-foreground">
                    Lifecycle Status
                  </label>
                  <select
                    id="risk-status"
                    value={formData.status}
                    onChange={(e) => updateFormField("status", e.target.value as RiskStatus)}
                    className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                  >
                    <option value="identified">Identified</option>
                    <option value="mitigating">Mitigating</option>
                    <option value="resolved">Resolved</option>
                    <option value="accepted">Accepted</option>
                  </select>
                </div>
              </div>

              <div>
                <label htmlFor="risk-workflow-type" className="font-medium text-foreground">
                  Associated Workflow Type (Optional)
                </label>
                <select
                  id="risk-workflow-type"
                  value={formData.associated_workflow_type}
                  onChange={(e) =>
                    updateFormField("associated_workflow_type", e.target.value)
                  }
                  className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                >
                  <option value="">None (General)</option>
                  {WORKFLOW_TYPE_OPTIONS.filter(Boolean).map((wt) => (
                    <option key={wt} value={wt}>
                      {wt}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="risk-mitigation" className="font-medium text-foreground">
                  Mitigation Strategy
                </label>
                <textarea
                  id="risk-mitigation"
                  rows={2}
                  required
                  value={formData.mitigation_strategy}
                  onChange={(e) => updateFormField("mitigation_strategy", e.target.value)}
                  placeholder="Document architectural controls, monitoring, and fallbacks..."
                  className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary resize-none"
                />
                {validationErrors.mitigation_strategy && (
                  <p className="text-[11px] text-rose-600 dark:text-rose-400 mt-1">
                    {validationErrors.mitigation_strategy}
                  </p>
                )}
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="px-3 py-1.5 rounded-lg border border-border text-foreground hover:bg-muted font-medium"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saveMutation.isPending}
                  className="px-4 py-1.5 rounded-lg bg-primary text-primary-foreground font-medium hover:bg-primary/90 shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  {saveMutation.isPending
                    ? "Saving..."
                    : editingRiskId
                      ? "Update Risk Entry"
                      : "Save Risk Entry"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
