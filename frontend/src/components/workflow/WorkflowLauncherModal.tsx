import React, { useEffect, useRef, useState } from "react";
import {
  X,
  Play,
  ShieldAlert,
  Building2,
  FileCheck2,
  ChevronDown,
  ChevronRight,
  AlertCircle,
  Briefcase,
  Receipt,
  FlaskConical,
} from "lucide-react";
import { parseApiError } from "../../lib/error-handler";
import { useAuthStore } from "../../store/auth-store";

interface WorkflowLauncherModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (workflowType: string, parameters: Record<string, any>) => Promise<void>;
  isSubmitting: boolean;
}

interface WorkflowField {
  key: string;
  label: string;
  type: "text" | "number" | "select" | "checkbox";
  placeholder?: string;
  options?: string[];
}

interface WorkflowTypeMeta {
  id: string;
  title: string;
  badge: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
  defaultParams: Record<string, any>;
  fields: WorkflowField[];
  mockOnly?: boolean;
  requiresTriggerAll?: boolean;
}

const IS_MOCK_MODE = import.meta.env?.VITE_USE_MOCK_ENGINE === "true";

export const CANONICAL_WORKFLOW_TYPES: WorkflowTypeMeta[] = [
  {
    id: "procurement_justification",
    title: "Procurement Justification",
    badge: "Team 1b",
    description:
      "Queries Company Brain knowledge base for approved vendors, compares pricing, and generates procurement justification.",
    icon: Briefcase,
    defaultParams: {
      query: "Approved vendor list sandalwood oil pricing",
      budget_limit: 200000,
    },
    fields: [
      { key: "query", label: "Knowledge Base Search Query", type: "text", placeholder: "e.g. GPU cluster vendor pricing and quotes" },
      { key: "budget_limit", label: "Budget Limit", type: "number", placeholder: "200000" },
    ],
  },
  {
    id: "vendor_onboarding",
    title: "Vendor Onboarding",
    badge: "Team 1b",
    description:
      "Verifies compliance documents, runs policy compliance checks, and routes vendor approval.",
    icon: Building2,
    defaultParams: {
      vendor_name: "Kannauj Attar House",
      category: "Raw Ingredients",
    },
    fields: [
      { key: "vendor_name", label: "Vendor / Supplier Name", type: "text", placeholder: "e.g. Kannauj Attar House" },
      { key: "category", label: "Supply Category", type: "text", placeholder: "e.g. Raw Ingredients" },
    ],
  },
  {
    id: "invoice_verification",
    title: "Invoice Verification",
    badge: "Team 1b",
    description:
      "Extracts invoice totals, cross-references purchase orders, and flags pricing or quantity anomalies.",
    icon: Receipt,
    defaultParams: {
      invoice_number: "INV-2026-0042",
      purchase_order: "PO-2026-118",
    },
    fields: [
      { key: "invoice_number", label: "Invoice Number", type: "text", placeholder: "INV-2026-0042" },
      { key: "purchase_order", label: "Purchase Order Ref", type: "text", placeholder: "PO-2026-118" },
    ],
  },
  {
    id: "prompt_regression_test",
    title: "Prompt Regression Test",
    badge: "Admin Suite",
    description:
      "Generates prompt test cases, executes regression suites, and compares quality deltas.",
    icon: FlaskConical,
    requiresTriggerAll: true,
    defaultParams: {
      prompt_suite: "contract_summarization",
    },
    fields: [
      { key: "prompt_suite", label: "Prompt Suite", type: "text", placeholder: "contract_summarization" },
    ],
  },
];

const MOCK_WORKFLOW_TYPES: WorkflowTypeMeta[] = [
  {
    id: "risk_assessment",
    title: "Risk Assessment",
    badge: "Mock Simulation",
    mockOnly: true,
    description:
      "Analyzes organizational cloud infrastructure, computes likelihood and impact coordinates, and flags critical exposures.",
    icon: ShieldAlert,
    defaultParams: {
      scope: "Enterprise_Cloud_Infrastructure",
      risk_threshold: 12,
      priority: "high",
    },
    fields: [
      { key: "scope", label: "Assessment Scope", type: "text", placeholder: "e.g. Production_Cluster_US_East" },
      { key: "risk_threshold", label: "Risk Tolerance Threshold (1-25)", type: "number", placeholder: "12" },
      { key: "priority", label: "Analysis Priority", type: "select", options: ["low", "medium", "high", "critical"] },
    ],
  },
  {
    id: "audit_compliance",
    title: "Audit Compliance Verification",
    badge: "Mock Simulation",
    mockOnly: true,
    description:
      "Dispatches audit agents to systematically verify sequential policy milestones with cryptographic evidence validation.",
    icon: FileCheck2,
    defaultParams: {
      framework: "SOC2_Type_II",
      enforce_strict_sequential: true,
    },
    fields: [
      { key: "framework", label: "Target Compliance Framework", type: "select", options: ["SOC2_Type_II", "ISO_27001", "NIST_CSF", "HIPAA"] },
      { key: "enforce_strict_sequential", label: "Enforce Sequential Steps", type: "checkbox" },
    ],
  },
];

export function getAvailableWorkflowTypes(mockMode: boolean = IS_MOCK_MODE): WorkflowTypeMeta[] {
  return mockMode
    ? [...CANONICAL_WORKFLOW_TYPES, ...MOCK_WORKFLOW_TYPES]
    : CANONICAL_WORKFLOW_TYPES;
}

export const WorkflowLauncherModal: React.FC<WorkflowLauncherModalProps> = ({
  isOpen,
  onClose,
  onSubmit,
  isSubmitting,
}) => {
  const userPermissions = useAuthStore((s) => s.user?.permissions ?? []);
  const canTriggerAll = userPermissions.includes("workflows:trigger_all");
  const workflowTypes = getAvailableWorkflowTypes(IS_MOCK_MODE);

  const [selectedType, setSelectedType] = useState<string>("procurement_justification");
  const [formFields, setFormFields] = useState<Record<string, any>>({
    query: "Approved vendor list sandalwood oil pricing",
    budget_limit: 200000,
  });
  const [isAdvancedJsonOpen, setIsAdvancedJsonOpen] = useState(false);
  const [jsonText, setJsonText] = useState(
    JSON.stringify(
      { query: "Approved vendor list sandalwood oil pricing", budget_limit: 200000 },
      null,
      2
    )
  );
  const [validationError, setValidationError] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isOpen) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, onClose]);

  useEffect(() => {
    if (!isOpen) return;
    const prevFocus = document.activeElement as HTMLElement | null;
    dialogRef.current?.focus();
    return () => {
      prevFocus?.focus?.();
    };
  }, [isOpen]);

  if (!isOpen) return null;

  const currentTypeMeta = workflowTypes.find((w) => w.id === selectedType) || workflowTypes[0];

  const handleTypeSelect = (typeId: string) => {
    const meta = workflowTypes.find((w) => w.id === typeId);
    if (meta?.requiresTriggerAll && !canTriggerAll) {
      setValidationError(
        `Workflow '${meta.title}' requires 'workflows:trigger_all' permission (Administrator only).`
      );
      return;
    }
    setSelectedType(typeId);
    if (meta) {
      setFormFields(meta.defaultParams);
      setJsonText(JSON.stringify(meta.defaultParams, null, 2));
    }
    setValidationError(null);
  };

  const handleFieldChange = (key: string, value: any) => {
    const updated = { ...formFields, [key]: value };
    setFormFields(updated);
    setJsonText(JSON.stringify(updated, null, 2));
    setValidationError(null);
  };

  const handleJsonChange = (text: string) => {
    setJsonText(text);
    try {
      const parsed = JSON.parse(text);
      setFormFields(parsed);
      setValidationError(null);
    } catch {
      setValidationError("Invalid JSON format. Please ensure syntax is correct.");
    }
  };

  const handleLaunch = async (e: React.FormEvent) => {
    e.preventDefault();
    setValidationError(null);

    let finalParams = formFields;
    if (isAdvancedJsonOpen) {
      try {
        finalParams = JSON.parse(jsonText);
      } catch {
        setValidationError("Please fix JSON errors before launching.");
        return;
      }
    }

    try {
      await onSubmit(selectedType, finalParams);
      onClose();
    } catch (err: any) {
      const parsed = parseApiError(err);
      setValidationError(`HTTP ${parsed.statusCode}: ${parsed.message} (${parsed.description})`);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="launcher-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-background/80 backdrop-blur-sm"
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        className="w-full max-w-2xl bg-surface border border-border rounded-xl shadow-card overflow-hidden flex flex-col max-h-[90vh] focus:outline-none"
      >
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-border/60">
          <div>
            <h2 id="launcher-modal-title" className="text-base font-semibold text-text-primary">
              Launch New Workflow
            </h2>
            <p className="text-xs text-text-secondary">
              Select an autonomous workflow template and configure execution parameters.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="p-1.5 rounded-lg text-text-secondary hover:text-text-primary hover:bg-surface-elevated transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        {/* Form Body */}
        <form id="workflow-launcher-form" onSubmit={handleLaunch} className="flex-1 overflow-y-auto p-6 space-y-6 text-xs">
          {validationError && (
            <div
              role="alert"
              className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-rose-700 dark:text-rose-300 flex items-center gap-2"
            >
              <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{validationError}</span>
            </div>
          )}

          {/* 1. Workflow Type Selection */}
          <div className="space-y-2.5">
            <span className="font-medium text-text-primary block">
              1. Choose Workflow Purpose
            </span>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {workflowTypes.map((type) => {
                const Icon = type.icon;
                const isSelected = selectedType === type.id;
                const isLocked = Boolean(type.requiresTriggerAll && !canTriggerAll);
                return (
                  <button
                    key={type.id}
                    type="button"
                    aria-pressed={isSelected}
                    aria-disabled={isLocked}
                    onClick={() => handleTypeSelect(type.id)}
                    className={`p-3.5 rounded-lg border text-left transition-all flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                      isLocked
                        ? "border-border bg-muted/30 opacity-60 cursor-not-allowed"
                        : isSelected
                          ? "border-primary bg-primary/10 ring-1 ring-primary/30"
                          : "border-border hover:border-border-hover bg-surface-elevated/40"
                    }`}
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between">
                        <Icon
                          className={`w-4 h-4 ${
                            isSelected ? "text-primary" : "text-text-secondary"
                          }`}
                          aria-hidden="true"
                        />
                        <span className="text-[10px] font-medium text-text-secondary px-1.5 py-0.5 rounded bg-surface">
                          {type.badge}
                        </span>
                      </div>
                      <div className="font-semibold text-text-primary text-xs">{type.title}</div>
                      <p className="text-[11px] text-text-secondary leading-relaxed line-clamp-2">
                        {type.description}
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* 2. Structured Parameters Input */}
          <div className="space-y-3 pt-2 border-t border-border/60">
            <span className="font-medium text-text-primary block">
              2. Parameter Configuration
            </span>

            <div className="space-y-3 bg-surface-elevated/50 p-4 rounded-lg">
              {currentTypeMeta.fields.map((field) => {
                const inputId = `wf-param-${field.key}`;
                return (
                  <div key={field.key} className="space-y-1">
                    {field.type !== "checkbox" && (
                      <label htmlFor={inputId} className="text-[11px] font-medium text-text-secondary block">
                        {field.label}
                      </label>
                    )}
                    {field.type === "select" ? (
                      <select
                        id={inputId}
                        value={formFields[field.key] || ""}
                        onChange={(e) => handleFieldChange(field.key, e.target.value)}
                        className="w-full bg-surface border border-border rounded-lg px-3 py-2 text-text-primary text-xs focus:outline-none focus:ring-2 focus:ring-primary"
                      >
                        {field.options?.map((opt: string) => (
                          <option key={opt} value={opt}>
                            {opt}
                          </option>
                        ))}
                      </select>
                    ) : field.type === "checkbox" ? (
                      <label htmlFor={inputId} className="flex items-center gap-2 cursor-pointer pt-1">
                        <input
                          id={inputId}
                          type="checkbox"
                          checked={!!formFields[field.key]}
                          onChange={(e) => handleFieldChange(field.key, e.target.checked)}
                          className="rounded border-border text-primary focus:ring-primary"
                        />
                        <span className="text-xs text-text-primary">{field.label}</span>
                      </label>
                    ) : (
                      <input
                        id={inputId}
                        type={field.type}
                        placeholder={field.placeholder || ""}
                        value={formFields[field.key] ?? ""}
                        onChange={(e) =>
                          handleFieldChange(
                            field.key,
                            field.type === "number" ? Number(e.target.value) : e.target.value
                          )
                        }
                        className="w-full bg-surface border border-border rounded-lg px-3 py-2 text-text-primary text-xs focus:outline-none focus:ring-2 focus:ring-primary"
                      />
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* 3. Advanced JSON Parameters Accordion */}
          <div className="border border-border/60 rounded-lg overflow-hidden">
            <button
              type="button"
              aria-expanded={isAdvancedJsonOpen}
              onClick={() => setIsAdvancedJsonOpen(!isAdvancedJsonOpen)}
              className="w-full px-4 py-2.5 bg-surface-elevated/40 hover:bg-surface-elevated flex items-center justify-between text-text-secondary transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              <span className="font-medium text-[11px]">
                Advanced: Inspect or Modify Raw JSON Parameters
              </span>
              {isAdvancedJsonOpen ? (
                <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
              )}
            </button>
            {isAdvancedJsonOpen && (
              <div className="p-3 bg-surface-elevated/20 border-t border-border/60">
                <label htmlFor="wf-advanced-json" className="sr-only">
                  Raw JSON workflow parameters
                </label>
                <textarea
                  id="wf-advanced-json"
                  rows={4}
                  value={jsonText}
                  onChange={(e) => handleJsonChange(e.target.value)}
                  className="w-full bg-surface border border-border rounded-lg p-2.5 font-mono text-xs text-text-primary focus:outline-none focus:ring-2 focus:ring-primary resize-none"
                />
              </div>
            )}
          </div>
        </form>

        {/* Footer */}
        <div className="flex items-center justify-between px-6 py-4 border-t border-border/60 bg-surface-elevated/30">
          <div className="text-[11px] text-text-secondary">
            Spawns domain agents and streams live telemetry
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="px-3.5 py-2 rounded-lg border border-border text-text-primary hover:bg-surface-elevated font-medium transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              form="workflow-launcher-form"
              disabled={isSubmitting}
              className="px-4 py-2 rounded-lg bg-primary text-primary-foreground font-medium hover:bg-primary/90 flex items-center gap-2 shadow-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              <Play className="w-3.5 h-3.5 fill-current" aria-hidden="true" />
              <span>{isSubmitting ? "Starting..." : "Launch Workflow"}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
