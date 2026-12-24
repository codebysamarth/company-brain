import React, { useState } from "react";
import {
  Brain,
  Wrench,
  Clock,
  ChevronRight,
  ChevronDown,
} from "lucide-react";

export type AgentState = "idle" | "active" | "tool_pending" | "tool_done" | "completed" | "failed";

export interface AgentCardData {
  agent_id: string;
  agent_role: "RiskSpecialist" | "VendorSpecialist" | "AuditSpecialist" | string;
  state: AgentState;
  current_iteration?: number | null;
  max_iterations?: number | null;
  active_tool?: {
    name?: string | null;
    input?: Record<string, any>;
    output?: unknown;
    duration_ms?: number | null;
  };
  output_summary?: string | null;
  reasoning_log: string[];
  last_updated: string;
}

interface ComponentCardProps {
  data: AgentCardData;
  isSelected?: boolean;
  onSelect?: () => void;
}

export const ComponentCard: React.FC<ComponentCardProps> = ({
  data,
  isSelected = false,
  onSelect,
}) => {
  const [traceExpanded, setTraceExpanded] = useState(false);

  const getRoleMeta = (role: string) => {
    switch (role) {
      case "RiskSpecialist":
      case "RiskAssessmentSpecialist":
        return {
          title: "Risk Analysis Specialist",
          color: "text-rose-700 dark:text-rose-300 bg-rose-500/10 border-rose-500/30",
          desc: "Evaluates infrastructure vulnerabilities and scores impact",
        };
      case "VendorSpecialist":
      case "VendorEvaluationSpecialist":
        return {
          title: "Vendor Evaluation Specialist",
          color: "text-amber-800 dark:text-amber-300 bg-amber-500/10 border-amber-500/30",
          desc: "Calculates multi-criteria weighted supplier rankings",
        };
      case "AuditSpecialist":
      case "ComplianceAuditSpecialist":
        return {
          title: "Compliance Audit Specialist",
          color: "text-teal-700 dark:text-teal-300 bg-teal-500/10 border-teal-500/30",
          desc: "Validates sequential SOC2 and ISO evidence milestones",
        };
      case "Orchestrator":
      case "MasterWorkflowOrchestrator":
        return {
          title: "Master Workflow Orchestrator",
          color: "text-indigo-700 dark:text-indigo-300 bg-indigo-500/10 border-indigo-500/30",
          desc: "Directs sub-agent coordination and synthesizes outcomes",
        };
      default:
        return {
          title:
            role === "unknown"
              ? "Unknown Role"
              : role
                  .replace(/_/g, " ")
                  .replace(/([a-z])([A-Z])/g, "$1 $2")
                  .replace(/\b\w/g, (c) => c.toUpperCase())
                  .trim(),
          color: "text-cyan-700 dark:text-cyan-300 bg-cyan-500/10 border-cyan-500/30",
          desc: "Workflow agent node",
        };
    }
  };

  const getStateMeta = (state: AgentState) => {
    switch (state) {
      case "idle":
        return {
          label: "Idle — Waiting",
          badge: "bg-surface-elevated text-text-secondary border-border",
          dot: "bg-text-secondary",
        };
      case "active":
        return {
          label: "Active — Reasoning",
          badge: "bg-primary/10 text-primary border-primary/30",
          dot: "bg-primary animate-ping",
        };
      case "tool_pending":
        return {
          label: data.active_tool?.name
            ? `Tool Pending — ${data.active_tool.name}`
            : "Tool Pending — Unknown tool",
          badge: "bg-amber-500/10 text-amber-800 dark:text-amber-300 border-amber-500/30",
          dot: "bg-amber-500 animate-pulse",
        };
      case "tool_done":
        return {
          label:
            data.active_tool?.duration_ms !== undefined && data.active_tool?.duration_ms !== null
              ? `Tool Completed (${data.active_tool.duration_ms}ms)`
              : "Tool Completed (duration unknown)",
          badge: "bg-teal-500/10 text-teal-700 dark:text-teal-300 border-teal-500/30",
          dot: "bg-teal-500",
        };
      case "completed":
        return {
          label: "Completed",
          badge: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
          dot: "bg-emerald-500",
        };
      case "failed":
        return {
          label: "Execution Failed",
          badge: "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/30",
          dot: "bg-rose-500",
        };
    }
  };

  const roleMeta = getRoleMeta(data.agent_role);
  const stateMeta = getStateMeta(data.state);
  const latestThought =
    data.output_summary ||
    (data.reasoning_log.length > 0
      ? data.reasoning_log[data.reasoning_log.length - 1]
      : "Awaiting agent events.");

  const iterationText =
    data.current_iteration !== undefined && data.current_iteration !== null
      ? data.max_iterations
        ? `Iteration ${data.current_iteration} of ${data.max_iterations}`
        : `Iteration ${data.current_iteration}`
      : "Iteration unavailable";

  return (
    <article
      aria-label={`${roleMeta.title} (${data.agent_id})`}
      className={`group relative rounded-xl border p-4 sm:p-5 transition-all bg-surface text-text-primary shadow-xs ${
        isSelected
          ? "border-primary ring-2 ring-primary/40"
          : "border-border hover:border-border-hover"
      }`}
    >
      {/* Top Header: Role & Status */}
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2.5 pb-3 border-b border-border/60">
        <div className="space-y-1 min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${roleMeta.color}`}
            >
              <Brain className="w-3 h-3 shrink-0" aria-hidden="true" />
              <span>{roleMeta.title}</span>
            </span>
            <span
              className="font-mono text-[11px] text-text-secondary truncate max-w-[160px] sm:max-w-[200px]"
              title={data.agent_id}
            >
              {data.agent_id}
            </span>
          </div>
          <p className="text-xs text-text-secondary line-clamp-1">{roleMeta.desc}</p>
        </div>

        {/* Live State Badge */}
        <div className="shrink-0 self-start">
          <span
            role="status"
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium border ${stateMeta.badge}`}
          >
            <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${stateMeta.dot}`} aria-hidden="true" />
            <span>{stateMeta.label}</span>
          </span>
        </div>
      </div>

      {/* Middle: Iteration & Active Tool or Summary */}
      <div className="py-3.5 space-y-3 text-xs">
        <div className="flex items-center justify-between text-text-secondary">
          <span>Execution Step</span>
          <span className="font-mono text-text-primary font-medium">{iterationText}</span>
        </div>

        {data.active_tool ? (
          <div className="p-2.5 rounded-lg bg-surface-elevated border border-border/60 space-y-1.5">
            <div className="flex items-center justify-between font-mono text-[11px]">
              <span className="flex items-center gap-1.5 text-amber-800 dark:text-amber-300 font-medium">
                <Wrench className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{data.active_tool.name || "Unknown tool"}</span>
              </span>
              <span className="text-text-secondary">
                {data.active_tool.duration_ms !== undefined && data.active_tool.duration_ms !== null
                  ? `${data.active_tool.duration_ms}ms`
                  : "Duration unknown"}
              </span>
            </div>
            {data.active_tool.input && (
              <div className="text-[11px] text-text-secondary truncate font-mono">
                Input: {JSON.stringify(data.active_tool.input)}
              </div>
            )}
            {data.active_tool.output !== undefined && (
              <div className="text-[11px] text-emerald-700 dark:text-emerald-300 truncate font-mono">
                Output: {JSON.stringify(data.active_tool.output)}
              </div>
            )}
          </div>
        ) : (
          <div className="p-2.5 rounded-lg bg-surface-elevated/60 text-xs text-text-secondary line-clamp-2">
            {latestThought}
          </div>
        )}
      </div>

      {/* Inline Expandable Reasoning Trace (Requirement 6.6) */}
      <div className="border-t border-border/60 pt-2.5 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <span className="flex items-center gap-1 text-text-secondary">
            <Clock className="w-3 h-3" aria-hidden="true" />
            <span>Updated {data.last_updated}</span>
          </span>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setTraceExpanded((prev) => !prev)}
              aria-expanded={traceExpanded}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-border bg-surface-elevated text-text-primary hover:bg-surface-hover font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              {traceExpanded ? (
                <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
              )}
              <span>Reasoning Trace ({data.reasoning_log.length})</span>
            </button>

            {onSelect && (
              <button
                type="button"
                onClick={onSelect}
                aria-pressed={isSelected}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-md font-medium text-primary hover:bg-primary/10 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                <span>{isSelected ? "Hide Inspector" : "Inspect Details"}</span>
                <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            )}
          </div>
        </div>

        {traceExpanded && (
          <div
            aria-label={`Reasoning trace for ${roleMeta.title}`}
            className="p-2.5 rounded-lg bg-background border border-border font-mono text-[11px] max-h-40 overflow-y-auto space-y-1.5"
          >
            {data.reasoning_log.length === 0 ? (
              <p className="text-text-secondary font-sans">No reasoning entries recorded yet.</p>
            ) : (
              data.reasoning_log.map((entry, idx) => (
                <div key={idx} className="text-text-primary">
                  <span className="text-text-secondary mr-1.5">#{idx + 1}</span>
                  <span>{entry}</span>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </article>
  );
};
