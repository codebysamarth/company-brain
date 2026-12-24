import React, { useEffect, useMemo, useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import {
  FileCheck2,
  Lock,
  Unlock,
  CheckCircle2,
  AlertCircle,
  Plus,
  User,
  Clock,
  X,
  Trash2,
} from "lucide-react";
import { apiClient } from "../../lib/api-client";
import { queryClient } from "../../lib/query-client";
import { canCompleteItem } from "../../lib/governance/audit-checklist";
import { parseApiError } from "../../lib/error-handler";
import { useWorkflowList } from "../../hooks/useWorkflows";
import { useSessionStore } from "../../store/session-store";
import { PermissionGate } from "../PermissionGate";
import { AuditChecklist, AuditChecklistItem } from "../../types/governance";

interface NewChecklistItemDraft {
  order: number;
  description: string;
  required_evidence_type: string;
  assignee: string;
  is_sequential: boolean;
}

const DEFAULT_STARTER_ITEMS: NewChecklistItemDraft[] = [
  {
    order: 1,
    description: "",
    required_evidence_type: "",
    assignee: "",
    is_sequential: true,
  },
];

interface AuditCreateDraft {
  templateName: string;
  associatedWorkflowId: string;
  draftItems: NewChecklistItemDraft[];
}

interface AuditEvidenceDraft {
  evidenceInputs: Record<string, string>;
  evidenceAbsentFlags: Record<string, boolean>;
}

const AUDIT_CREATE_DRAFT_KEY = "audit-checklist-create-draft";
const AUDIT_EVIDENCE_DRAFT_KEY = "audit-checklist-evidence-draft";

export const AuditChecklistView: React.FC = () => {
  const session = useSessionStore();
  const { data: workflows = [] } = useWorkflowList();
  const savedCreateDraft = session.getFormData<AuditCreateDraft>(AUDIT_CREATE_DRAFT_KEY);
  const savedEvidenceDraft = session.getFormData<AuditEvidenceDraft>(AUDIT_EVIDENCE_DRAFT_KEY);

  const [selectedChecklistId, setSelectedChecklistId] = useState<string>("");
  const [evidenceInputs, setEvidenceInputs] = useState<Record<string, string>>(
    savedEvidenceDraft?.evidenceInputs || {}
  );
  const [evidenceAbsentFlags, setEvidenceAbsentFlags] = useState<Record<string, boolean>>(
    savedEvidenceDraft?.evidenceAbsentFlags || {}
  );
  const [blockedAlert, setBlockedAlert] = useState<string | null>(null);

  // Configurable checklist creation modal state (restored from session-store)
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [templateName, setTemplateName] = useState(savedCreateDraft?.templateName || "");
  const [associatedWorkflowId, setAssociatedWorkflowId] = useState(
    savedCreateDraft?.associatedWorkflowId || ""
  );
  const [draftItems, setDraftItems] = useState<NewChecklistItemDraft[]>(
    savedCreateDraft?.draftItems && savedCreateDraft.draftItems.length > 0
      ? savedCreateDraft.draftItems
      : DEFAULT_STARTER_ITEMS
  );
  const [createError, setCreateError] = useState<string | null>(null);

  useEffect(() => {
    session.setFormData(AUDIT_CREATE_DRAFT_KEY, {
      templateName,
      associatedWorkflowId,
      draftItems,
    });
  }, [templateName, associatedWorkflowId, draftItems]);

  useEffect(() => {
    session.setFormData(AUDIT_EVIDENCE_DRAFT_KEY, {
      evidenceInputs,
      evidenceAbsentFlags,
    });
  }, [evidenceInputs, evidenceAbsentFlags]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isCreateOpen) {
        setIsCreateOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isCreateOpen]);

  const { data: checklists = [] } = useQuery({
    queryKey: ["governance", "checklists"],
    queryFn: async () => {
      const res = await apiClient.get<AuditChecklist[]>("/governance/audit-checklists");
      return res.data;
    },
    staleTime: 10_000,
  });

  useEffect(() => {
    if (!selectedChecklistId && checklists.length > 0) {
      setSelectedChecklistId(checklists[0].id);
    }
  }, [checklists, selectedChecklistId]);

  const { data: activeChecklist } = useQuery({
    queryKey: ["governance", "checklist", selectedChecklistId],
    queryFn: async () => {
      if (!selectedChecklistId) return null;
      const res = await apiClient.get<AuditChecklist>(
        `/governance/audit-checklists/${selectedChecklistId}`
      );
      return res.data;
    },
    enabled: !!selectedChecklistId,
    staleTime: 5_000,
  });

  const completeMutation = useMutation({
    mutationFn: async ({
      itemId,
      evidence,
      evidenceAbsent,
    }: {
      itemId: string;
      evidence: string;
      evidenceAbsent: boolean;
    }) => {
      if (!selectedChecklistId) return;
      const body = evidenceAbsent
        ? { evidence_attachment: null, evidence_absent: true }
        : { evidence_attachment: evidence.trim(), evidence_absent: false };
      const res = await apiClient.post<AuditChecklist>(
        `/governance/audit-checklists/${selectedChecklistId}/items/${itemId}/complete`,
        body
      );
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["governance", "checklist", selectedChecklistId] });
      queryClient.invalidateQueries({ queryKey: ["governance", "checklists"] });
      setBlockedAlert(null);
    },
    onError: (err: unknown) => {
      const parsed = parseApiError(err);
      setBlockedAlert(`HTTP ${parsed.statusCode}: ${parsed.message}`);
    },
  });

  const createChecklistMutation = useMutation({
    mutationFn: async () => {
      const payload = {
        template_name: templateName.trim(),
        workflow_instance_id: associatedWorkflowId.trim() || null,
        items: draftItems.map((item) => ({
          order: Number(item.order),
          description: item.description.trim(),
          required_evidence_type: item.required_evidence_type.trim(),
          assignee: item.assignee.trim(),
          is_sequential: item.is_sequential,
        })),
      };

      const res = await apiClient.post<AuditChecklist>(
        "/governance/audit-checklists",
        payload
      );
      return res.data;
    },
    onSuccess: (newChecklist) => {
      queryClient.invalidateQueries({ queryKey: ["governance", "checklists"] });
      if (newChecklist) setSelectedChecklistId(newChecklist.id);
      session.clearFormData(AUDIT_CREATE_DRAFT_KEY);
      setIsCreateOpen(false);
      setTemplateName("");
      setAssociatedWorkflowId("");
      setDraftItems(DEFAULT_STARTER_ITEMS);
      setCreateError(null);
    },
    onError: (err: unknown) => {
      const parsed = parseApiError(err);
      setCreateError(`HTTP ${parsed.statusCode}: ${parsed.message}`);
    },
  });

  const items = useMemo(
    () =>
      (activeChecklist?.items || [])
        .slice()
        .sort((a, b) => a.item_order - b.item_order),
    [activeChecklist?.items]
  );

  const completionPercentage = activeChecklist?.completion_percentage || 0;

  const nextAvailableStep = items.find(
    (item) => item.completion_status !== "completed" && canCompleteItem(item, items)
  );

  const handleAttemptComplete = (item: AuditChecklistItem) => {
    if (!canCompleteItem(item, items)) {
      const blocker = items.find(
        (prev) =>
          prev.is_sequential &&
          prev.item_order < item.item_order &&
          prev.completion_status !== "completed"
      );
      setBlockedAlert(
        `Action Blocked: "${item.description}" cannot be completed yet. Sequential step #${
          blocker?.item_order ?? "prior"
        } must be completed first.`
      );
      return;
    }

    const isAbsent = !!evidenceAbsentFlags[item.id];
    const evidence = (evidenceInputs[item.id] || "").trim();

    if (!isAbsent && !evidence) {
      setBlockedAlert(
        `Evidence required for Step #${item.item_order}: enter an actual evidence reference/hash, or explicitly mark evidence as absent.`
      );
      return;
    }

    setBlockedAlert(null);
    completeMutation.mutate({
      itemId: item.id,
      evidence,
      evidenceAbsent: isAbsent,
    });
  };

  const handleAddDraftItem = () => {
    const nextOrder =
      draftItems.length > 0 ? Math.max(...draftItems.map((i) => i.order)) + 1 : 1;
    setDraftItems((prev) => [
      ...prev,
      {
        order: nextOrder,
        description: "",
        required_evidence_type: "",
        assignee: "",
        is_sequential: true,
      },
    ]);
  };

  const handleCreateSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!templateName.trim()) {
      setCreateError("Template name is required.");
      return;
    }
    if (draftItems.length === 0) {
      setCreateError("At least one checklist item is required.");
      return;
    }
    const orders = draftItems.map((i) => Number(i.order));
    if (orders.some((o) => !Number.isInteger(o) || o < 1)) {
      setCreateError("Item order numbers must be positive integers.");
      return;
    }
    if (new Set(orders).size !== orders.length) {
      setCreateError("Item order numbers must be unique.");
      return;
    }
    if (
      draftItems.some(
        (i) =>
          !i.description.trim() ||
          !i.required_evidence_type.trim() ||
          !i.assignee.trim()
      )
    ) {
      setCreateError("Every item requires description, evidence type, and assignee.");
      return;
    }
    setCreateError(null);
    createChecklistMutation.mutate();
  };

  return (
    <div className="space-y-6">
      {/* 1. Header & Checklist Switcher */}
      <section
        aria-label="Audit checklist controls"
        className="bg-card border border-border rounded-xl p-5 shadow-sm space-y-4"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-4">
          <div>
            <h2 className="text-sm font-semibold text-foreground flex items-center gap-2">
              <FileCheck2 className="w-4 h-4 text-primary" aria-hidden="true" />
              <span>Audit Compliance Checklists</span>
            </h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              Configurable verification checklists with sequential dependency enforcement and authentic evidence tracking.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {checklists.length > 0 && (
              <>
                <label htmlFor="audit-checklist-select" className="sr-only">
                  Select audit checklist
                </label>
                <select
                  id="audit-checklist-select"
                  value={selectedChecklistId}
                  onChange={(e) => setSelectedChecklistId(e.target.value)}
                  className="bg-card border border-border text-foreground text-xs rounded-lg px-3 py-1.5 focus:outline-none focus:ring-2 focus:ring-primary font-mono"
                >
                  {checklists.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.template_name} ({c.completion_percentage}% done)
                    </option>
                  ))}
                </select>
              </>
            )}

            <PermissionGate requiredPermission="governance:edit">
              <button
                type="button"
                onClick={() => setIsCreateOpen(true)}
                className="px-3 py-1.5 rounded-lg bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-medium flex items-center gap-1.5 transition-colors shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                <span>New Checklist</span>
              </button>
            </PermissionGate>
          </div>
        </div>

        {/* Overall Completion Progress & Associated Workflow */}
        {activeChecklist && (
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="space-y-0.5">
                <span className="font-medium text-foreground block">
                  Audit Progress: {completionPercentage}% Completed (
                  {items.filter((i) => i.completion_status === "completed").length} of {items.length} steps)
                </span>
                <span className="text-[11px] text-muted-foreground font-mono">
                  Associated Workflow:{" "}
                  {activeChecklist.workflow_instance_id
                    ? activeChecklist.workflow_instance_id
                    : "None (Standalone)"}
                </span>
              </div>
              <span
                className={`px-2.5 py-0.5 rounded-full text-[11px] font-medium border uppercase ${
                  activeChecklist.status === "completed"
                    ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
                    : "bg-cyan-500/10 text-cyan-700 dark:text-cyan-300 border-cyan-500/30"
                }`}
              >
                {activeChecklist.status.replace("_", " ")}
              </span>
            </div>

            <div
              role="progressbar"
              aria-valuenow={completionPercentage}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Audit checklist completion percentage"
              className="w-full h-2 rounded-full bg-muted border border-border overflow-hidden"
            >
              <div
                className="h-full bg-primary transition-all duration-300 rounded-full"
                style={{ width: `${completionPercentage}%` }}
              />
            </div>
          </div>
        )}
      </section>

      {/* Completion Summary Card when 100% Complete (Requirement 9.5) */}
      {activeChecklist?.status === "completed" && (
        <section
          aria-label="Audit completion summary"
          className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs space-y-1.5"
        >
          <div className="flex items-center gap-2 font-semibold text-emerald-700 dark:text-emerald-300">
            <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
            <span>Audit Checklist Completed</span>
          </div>
          <p className="text-foreground">
            Template <strong>{activeChecklist.template_name}</strong> completed all {items.length} verification steps
            {activeChecklist.completed_at
              ? ` on ${new Date(activeChecklist.completed_at).toLocaleString()}`
              : ""}
            .
          </p>
        </section>
      )}

      {/* Blocked Dependency / Validation Alert */}
      {blockedAlert && (
        <div
          role="alert"
          className="p-4 bg-amber-500/10 border border-amber-500/30 rounded-xl text-xs text-amber-800 dark:text-amber-300 flex items-start justify-between gap-3"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <div className="font-semibold">Action Blocked or Validation Required</div>
              <div className="text-[11px] text-foreground mt-0.5">{blockedAlert}</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setBlockedAlert(null)}
            className="text-amber-800 dark:text-amber-300 hover:underline text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* 2. Checklist Steps Container */}
      <section
        aria-label="Checklist verification steps"
        className="bg-card border border-border rounded-xl overflow-hidden shadow-sm"
      >
        <div className="p-4 border-b border-border flex flex-col sm:flex-row sm:items-center justify-between gap-1 text-xs">
          <span className="font-semibold text-foreground">
            Verification Steps ({items.length} Total)
          </span>
          <span className="text-muted-foreground text-[11px]">
            Sequential items require preceding sequential steps to finish first
          </span>
        </div>

        <div className="divide-y divide-border">
          {items.length === 0 ? (
            <div className="py-16 text-center text-xs text-muted-foreground space-y-2 px-4">
              <FileCheck2 className="w-8 h-8 mx-auto text-muted-foreground" aria-hidden="true" />
              <p>No audit checklists found.</p>
              <PermissionGate requiredPermission="governance:edit">
                <button
                  type="button"
                  onClick={() => setIsCreateOpen(true)}
                  className="px-3.5 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-medium shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  Create Configurable Checklist
                </button>
              </PermissionGate>
            </div>
          ) : (
            items.map((item) => {
              const isDone = item.completion_status === "completed";
              const canComplete = canCompleteItem(item, items);
              const isLocked = !isDone && !canComplete;
              const isNextStep = nextAvailableStep?.id === item.id;
              const isAbsent = !!evidenceAbsentFlags[item.id];

              const blocker = isLocked
                ? items.find(
                    (prev) =>
                      prev.is_sequential &&
                      prev.item_order < item.item_order &&
                      prev.completion_status !== "completed"
                  )
                : null;

              return (
                <article
                  key={item.id}
                  className={`p-4 sm:p-5 transition-all flex flex-col lg:flex-row lg:items-center justify-between gap-4 ${
                    isDone
                      ? "bg-muted/10"
                      : isNextStep
                        ? "bg-primary/5 ring-1 ring-primary/30"
                        : "bg-card"
                  }`}
                >
                  <div className="flex items-start gap-3.5 max-w-2xl">
                    <div className="pt-0.5">
                      {isDone ? (
                        <div
                          className="w-6 h-6 rounded-full bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center text-emerald-700 dark:text-emerald-300"
                          aria-label="Completed"
                        >
                          <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
                        </div>
                      ) : isLocked ? (
                        <div
                          className="w-6 h-6 rounded-full bg-muted border border-border flex items-center justify-center text-muted-foreground"
                          title={`Locked: Waiting for Step #${blocker?.item_order || "prior"}`}
                          aria-label="Locked by sequential dependency"
                        >
                          <Lock className="w-3.5 h-3.5" aria-hidden="true" />
                        </div>
                      ) : (
                        <div
                          className="w-6 h-6 rounded-full bg-cyan-500/10 border border-cyan-500/30 flex items-center justify-center text-cyan-700 dark:text-cyan-300"
                          aria-label="Ready to complete"
                        >
                          <Unlock className="w-3.5 h-3.5" aria-hidden="true" />
                        </div>
                      )}
                    </div>

                    <div className="space-y-1.5 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-foreground">
                          Step #{item.item_order}
                        </span>

                        {isNextStep && (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-primary text-primary-foreground">
                            Next Action Required
                          </span>
                        )}

                        {item.is_sequential ? (
                          <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-purple-500/10 text-purple-700 dark:text-purple-300 border border-purple-500/30">
                            Sequential
                          </span>
                        ) : (
                          <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-muted text-muted-foreground border border-border">
                            Parallel
                          </span>
                        )}

                        <span className="text-[11px] text-muted-foreground">
                          Required Evidence:{" "}
                          <strong className="text-foreground">{item.required_evidence_type}</strong>
                        </span>
                      </div>

                      <div className="text-sm font-medium text-foreground leading-snug">
                        {item.description}
                      </div>

                      {isLocked && blocker && (
                        <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-800 dark:text-amber-300 font-medium">
                          <Lock className="w-3 h-3 shrink-0" aria-hidden="true" />
                          <span>
                            Waiting for sequential Step #{blocker.item_order} ({blocker.description})
                          </span>
                        </div>
                      )}

                      <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                        <span className="flex items-center gap-1">
                          <User className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>Assignee: {item.assignee}</span>
                        </span>
                        {isDone && item.completed_by && (
                          <span className="font-mono text-[11px]">
                            Completed by: {item.completed_by}
                          </span>
                        )}
                        {isDone && item.completed_at && (
                          <span className="text-emerald-700 dark:text-emerald-300 flex items-center gap-1">
                            <Clock className="w-3.5 h-3.5" aria-hidden="true" />
                            <span>{new Date(item.completed_at).toLocaleString()}</span>
                          </span>
                        )}
                      </div>

                      {isDone && (
                        <div className="text-[11px] font-mono text-muted-foreground bg-muted/40 p-2 rounded-lg border border-border break-all max-w-lg">
                          Evidence:{" "}
                          {item.evidence_attachment ? (
                            <span className="text-primary font-semibold">
                              {item.evidence_attachment}
                            </span>
                          ) : (
                            <span className="text-amber-800 dark:text-amber-300">
                              Absent (explicitly completed without evidence)
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Actions & Evidence Input */}
                  <div className="flex flex-col items-stretch sm:items-end gap-2 shrink-0">
                    {!isDone ? (
                      <PermissionGate
                        requiredPermission="governance:edit"
                        fallback={
                          <span className="text-[11px] text-muted-foreground font-mono">
                            Pending verification (read-only)
                          </span>
                        }
                      >
                        <div className="space-y-1.5">
                          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                            <label htmlFor={`evidence-${item.id}`} className="sr-only">
                              Evidence for step {item.item_order}
                            </label>
                            <input
                              id={`evidence-${item.id}`}
                              type="text"
                              disabled={isLocked || isAbsent}
                              placeholder={
                                isLocked
                                  ? "Locked by prerequisite"
                                  : isAbsent
                                    ? "Marked as absent"
                                    : "Enter URL, doc ID, or hash"
                              }
                              value={evidenceInputs[item.id] || ""}
                              onChange={(e) =>
                                setEvidenceInputs((prev) => ({
                                  ...prev,
                                  [item.id]: e.target.value,
                                }))
                              }
                              className="px-3 py-1.5 bg-background border border-border rounded-lg text-xs text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-50 disabled:cursor-not-allowed w-full sm:w-52"
                            />
                            <button
                              type="button"
                              onClick={() => handleAttemptComplete(item)}
                              disabled={completeMutation.isPending}
                              aria-disabled={isLocked}
                              className={`px-3.5 py-1.5 rounded-lg text-xs font-medium flex items-center justify-center gap-1.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                                isLocked
                                  ? "bg-muted text-muted-foreground border border-border opacity-75"
                                  : isNextStep
                                    ? "bg-primary hover:bg-primary/90 text-primary-foreground font-semibold"
                                    : "bg-muted hover:bg-muted/80 text-foreground border border-border"
                              }`}
                            >
                              <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                              <span>Sign & Verify</span>
                            </button>
                          </div>

                          <label className="flex items-center gap-1.5 text-[11px] text-muted-foreground cursor-pointer">
                            <input
                              type="checkbox"
                              disabled={isLocked}
                              checked={isAbsent}
                              onChange={(e) =>
                                setEvidenceAbsentFlags((prev) => ({
                                  ...prev,
                                  [item.id]: e.target.checked,
                                }))
                              }
                              className="rounded border-border text-primary focus:ring-primary"
                            />
                            <span>Mark evidence as absent (no artifact attached)</span>
                          </label>
                        </div>
                      </PermissionGate>
                    ) : (
                      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30">
                        <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Verified Complete</span>
                      </span>
                    )}
                  </div>
                </article>
              );
            })
          )}
        </div>
      </section>

      {/* Configurable Audit Checklist Creation Modal */}
      {isCreateOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="create-checklist-title"
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-background/80 backdrop-blur-sm"
        >
          <div className="bg-card border border-border rounded-xl max-w-2xl w-full p-6 shadow-2xl space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <h3
                id="create-checklist-title"
                className="text-sm font-semibold text-foreground flex items-center gap-2"
              >
                <FileCheck2 className="w-4 h-4 text-primary" aria-hidden="true" />
                <span>Create Configurable Audit Checklist</span>
              </h3>
              <button
                type="button"
                onClick={() => setIsCreateOpen(false)}
                aria-label="Close modal"
                className="p-1 rounded text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            {createError && (
              <div
                role="alert"
                className="p-3 bg-rose-500/10 border border-rose-500/30 rounded-lg text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span>{createError}</span>
              </div>
            )}

            <form onSubmit={handleCreateSubmit} className="space-y-4 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="chk-template-name" className="font-medium text-foreground">
                    Template Name
                  </label>
                  <input
                    id="chk-template-name"
                    type="text"
                    required
                    value={templateName}
                    onChange={(e) => setTemplateName(e.target.value)}
                    placeholder="e.g. Q4 Procurement Compliance Audit"
                    className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                  />
                </div>

                <div>
                  <label htmlFor="chk-workflow-select" className="font-medium text-foreground">
                    Associated Workflow (Optional)
                  </label>
                  <select
                    id="chk-workflow-select"
                    value={associatedWorkflowId}
                    onChange={(e) => setAssociatedWorkflowId(e.target.value)}
                    className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground focus:outline-none focus:ring-2 focus:ring-primary font-mono"
                  >
                    <option value="">None (Standalone checklist)</option>
                    {workflows.map((w) => (
                      <option key={w.id} value={w.id} title={w.id}>
                        {w.workflow_type.replace(/_/g, " ")} · #{w.id.slice(0, 8)} — {w.status}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-foreground">
                    Checklist Items ({draftItems.length})
                  </span>
                  <button
                    type="button"
                    onClick={handleAddDraftItem}
                    className="px-2.5 py-1 rounded-lg border border-border bg-surface-elevated hover:bg-surface-hover text-foreground font-medium inline-flex items-center gap-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  >
                    <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Add Step</span>
                  </button>
                </div>

                {draftItems.map((item, idx) => (
                  <div
                    key={idx}
                    className="p-3 rounded-lg bg-muted/20 border border-border space-y-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-foreground">
                        Item #{idx + 1}
                      </span>
                      {draftItems.length > 1 && (
                        <button
                          type="button"
                          onClick={() =>
                            setDraftItems((prev) => prev.filter((_, i) => i !== idx))
                          }
                          aria-label={`Remove item ${idx + 1}`}
                          className="p-1 rounded text-rose-600 hover:bg-rose-500/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                        >
                          <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                        </button>
                      )}
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
                      <div>
                        <label htmlFor={`item-order-${idx}`} className="text-[11px] text-muted-foreground">
                          Order
                        </label>
                        <input
                          id={`item-order-${idx}`}
                          type="number"
                          min={1}
                          required
                          value={item.order}
                          onChange={(e) => {
                            const val = Number(e.target.value);
                            setDraftItems((prev) =>
                              prev.map((d, i) => (i === idx ? { ...d, order: val } : d))
                            );
                          }}
                          className="w-full mt-0.5 px-2.5 py-1.5 bg-background border border-border rounded text-foreground font-mono focus:outline-none focus:ring-2 focus:ring-primary"
                        />
                      </div>

                      <div className="sm:col-span-3">
                        <label htmlFor={`item-desc-${idx}`} className="text-[11px] text-muted-foreground">
                          Description
                        </label>
                        <input
                          id={`item-desc-${idx}`}
                          type="text"
                          required
                          value={item.description}
                          onChange={(e) =>
                            setDraftItems((prev) =>
                              prev.map((d, i) =>
                                i === idx ? { ...d, description: e.target.value } : d
                              )
                            )
                          }
                          placeholder="Verification step description"
                          className="w-full mt-0.5 px-2.5 py-1.5 bg-background border border-border rounded text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 items-center">
                      <div>
                        <label htmlFor={`item-ev-${idx}`} className="text-[11px] text-muted-foreground">
                          Required Evidence Type
                        </label>
                        <input
                          id={`item-ev-${idx}`}
                          type="text"
                          required
                          value={item.required_evidence_type}
                          onChange={(e) =>
                            setDraftItems((prev) =>
                              prev.map((d, i) =>
                                i === idx
                                  ? { ...d, required_evidence_type: e.target.value }
                                  : d
                              )
                            )
                          }
                          placeholder="e.g. PDF Report, Log URL"
                          className="w-full mt-0.5 px-2.5 py-1.5 bg-background border border-border rounded text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                        />
                      </div>

                      <div>
                        <label htmlFor={`item-assignee-${idx}`} className="text-[11px] text-muted-foreground">
                          Assignee
                        </label>
                        <input
                          id={`item-assignee-${idx}`}
                          type="text"
                          required
                          value={item.assignee}
                          onChange={(e) =>
                            setDraftItems((prev) =>
                              prev.map((d, i) =>
                                i === idx ? { ...d, assignee: e.target.value } : d
                              )
                            )
                          }
                          placeholder="e.g. Compliance Lead"
                          className="w-full mt-0.5 px-2.5 py-1.5 bg-background border border-border rounded text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                        />
                      </div>

                      <label className="flex items-center gap-2 pt-4 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={item.is_sequential}
                          onChange={(e) =>
                            setDraftItems((prev) =>
                              prev.map((d, i) =>
                                i === idx ? { ...d, is_sequential: e.target.checked } : d
                              )
                            )
                          }
                          className="rounded border-border text-primary focus:ring-primary"
                        />
                        <span>Sequential dependency</span>
                      </label>
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
                <button
                  type="button"
                  onClick={() => setIsCreateOpen(false)}
                  className="px-3 py-1.5 rounded-lg border border-border text-foreground hover:bg-muted font-medium"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={createChecklistMutation.isPending}
                  className="px-4 py-1.5 rounded-lg bg-primary text-primary-foreground font-medium hover:bg-primary/90 shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  {createChecklistMutation.isPending ? "Creating..." : "Create Checklist"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
