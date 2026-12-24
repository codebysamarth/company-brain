import React, { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Play,
  Square,
  Copy,
  Check,
  Activity,
  AlertCircle,
  Clock,
  WifiOff,
  AlertTriangle,
  ShieldAlert,
  RefreshCw,
  Bell,
  BellOff,
  RotateCcw,
} from "lucide-react";
import {
  useCreateWorkflow,
  useWorkflowList,
  useWorkflowState,
  useCancelWorkflow,
  useResumeWorkflow,
  useRestartWorkflow,
} from "../hooks/useWorkflows";
import { useWorkflowStream } from "../hooks/useWorkflowStream";
import { useSessionStore } from "../store/session-store";
import { useActivityStore } from "../store/activity-store";
import { apiClient } from "../lib/api-client";
import { parseApiError } from "../lib/error-handler";
import { ComponentCardGrid } from "../components/ComponentCardGrid";
import { AgentCardData, AgentState } from "../components/ComponentCard";
import { ConnectionStatusIndicator } from "../components/ConnectionStatusIndicator";
import { PermissionGate } from "../components/PermissionGate";
import { WorkflowLauncherModal } from "../components/workflow/WorkflowLauncherModal";
import { AgentInspectorDrawer } from "../components/workflow/AgentInspectorDrawer";
import { RiskRegisterEntry } from "../types/governance";

export function getInitialAgentsForWorkflow(type?: string): AgentCardData[] {
  const makeAgent = (id: string, role: string, maxIter: number | null = null): AgentCardData => ({
    agent_id: id,
    agent_role: role,
    state: "idle",
    current_iteration: null,
    max_iterations: maxIter,
    reasoning_log: [],
    last_updated: "Waiting",
  });

  switch (type) {
    case "procurement_justification":
      return [
        makeAgent("agent-research-01", "research"),
        makeAgent("agent-analysis-01", "analysis"),
        makeAgent("agent-docgen-01", "document_generation"),
      ];
    case "vendor_onboarding":
      return [
        makeAgent("agent-compliance-01", "compliance"),
        makeAgent("agent-docverify-01", "document_verification"),
        makeAgent("agent-approval-01", "approval_routing"),
      ];
    case "invoice_verification":
      return [
        makeAgent("agent-extract-01", "data_extraction"),
        makeAgent("agent-xref-01", "cross_referencing"),
        makeAgent("agent-anomaly-01", "anomaly_detection"),
      ];
    case "prompt_regression_test":
      return [
        makeAgent("agent-testgen-01", "test_generation"),
        makeAgent("agent-testexec-01", "test_execution"),
        makeAgent("agent-compare-01", "comparison"),
      ];
    case "vendor_due_diligence":
      return [
        makeAgent("agent-vendor-01", "VendorSpecialist"),
        makeAgent("agent-orchestrator-01", "Orchestrator"),
      ];
    case "audit_compliance":
      return [
        makeAgent("agent-audit-01", "AuditSpecialist"),
        makeAgent("agent-orchestrator-01", "Orchestrator"),
      ];
    case "risk_assessment":
      return [
        makeAgent("agent-risk-01", "RiskSpecialist"),
        makeAgent("agent-orchestrator-01", "Orchestrator"),
      ];
    default:
      return [];
  }
}

function resolveRoleOutput(role: string, out: Record<string, any>): unknown {
  if (out[role] !== undefined) return out[role];
  switch (role) {
    case "research":
      return out.vendor_comparison || out.search
        ? { vendor_comparison: out.vendor_comparison, search: out.search }
        : undefined;
    case "analysis":
      return out.cost_analysis ? { cost_analysis: out.cost_analysis } : undefined;
    case "document_generation":
      return out.recommendation ? { recommendation: out.recommendation } : undefined;
    case "compliance":
      return out.compliance_check ?? (out.compliance_status ? { compliance_status: out.compliance_status } : undefined);
    case "document_verification":
      return out.verified_documents ? { verified_documents: out.verified_documents } : undefined;
    case "approval_routing":
      return out.approval_chain ? { approval_chain: out.approval_chain } : undefined;
    default:
      return undefined;
  }
}

export function hydrateCompletedWorkflowAgents(
  baseCards: AgentCardData[],
  out: Record<string, any>,
  updatedAt: string
): AgentCardData[] {
  const formattedTime = new Date(updatedAt).toLocaleTimeString();
  return baseCards.map((c) => {
    const agentOutput = resolveRoleOutput(c.agent_role, out);
    const hasLogs = c.reasoning_log.length > 0;
    const hasIter = c.current_iteration !== null && c.current_iteration !== undefined;
    if (agentOutput || c.state === "completed") {
      return {
        ...c,
        state: "completed" as AgentState,
        current_iteration: hasIter ? c.current_iteration : 1,
        reasoning_log: hasLogs
          ? c.reasoning_log
          : agentOutput
            ? [`Completed '${c.agent_role}': ${JSON.stringify(agentOutput).slice(0, 140)}`]
            : [`Completed '${c.agent_role}'`],
        last_updated: c.last_updated === "Waiting" ? formattedTime : c.last_updated,
      };
    }
    return c;
  });
}

export const WorkflowPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const urlWorkflowId = searchParams.get("id");
  const shouldLaunch = searchParams.get("launch") === "true";

  const session = useSessionStore();
  const activity = useActivityStore();
  const { data: workflowsData } = useWorkflowList();
  const workflows = useMemo(() => workflowsData ?? [], [workflowsData]);
  const createMutation = useCreateWorkflow();
  const cancelMutation = useCancelWorkflow();
  const resumeMutation = useResumeWorkflow();
  const restartMutation = useRestartWorkflow();

  const savedWfId =
    typeof session.navigationState?.activeWorkflowId === "string"
      ? session.navigationState.activeWorkflowId
      : "";
  const savedTab = session.navigationState?.workflowTab;
  const initialTab: "topology" | "trace" | "output" =
    savedTab === "trace" || savedTab === "output" ? savedTab : "topology";

  const [activeWorkflowId, setActiveWorkflowId] = useState<string>(urlWorkflowId || savedWfId || "");
  const { data: currentWorkflow } = useWorkflowState(activeWorkflowId);
  const { connectionState, connectionError, retryConnection } =
    useWorkflowStream(activeWorkflowId);

  const [isLauncherOpen, setIsLauncherOpen] = useState(false);
  const [selectedAgent, setSelectedAgent] = useState<AgentCardData | null>(null);
  const [activeTab, setActiveTab] = useState<"topology" | "trace" | "output">(initialTab);
  const [elapsedSeconds, setElapsedSeconds] = useState<number>(0);
  const [copiedId, setCopiedId] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  // Fetch Risk Register entries to show risks associated with this workflow_type (Req 7.6)
  const { data: allRisks = [] } = useQuery({
    queryKey: ["governance", "risks"],
    queryFn: async () => {
      try {
        const res = await apiClient.get<RiskRegisterEntry[]>("/governance/risks");
        return res.data;
      } catch {
        return [];
      }
    },
    staleTime: 15_000,
  });

  const associatedRisks = useMemo(() => {
    if (!currentWorkflow?.workflow_type) return [];
    return allRisks.filter(
      (r) => r.associated_workflow_type === currentWorkflow.workflow_type
    );
  }, [allRisks, currentWorkflow?.workflow_type]);

  const getInitialAgents = (type?: string): AgentCardData[] => getInitialAgentsForWorkflow(type);

  const [agentCards, setAgentCards] = useState<AgentCardData[]>([]);

  useEffect(() => {
    if (shouldLaunch) {
      setIsLauncherOpen(true);
      const next = new URLSearchParams(searchParams);
      next.delete("launch");
      setSearchParams(next, { replace: true });
    }
  }, [shouldLaunch, searchParams, setSearchParams]);

  useEffect(() => {
    if (urlWorkflowId) {
      if (activeWorkflowId !== urlWorkflowId) {
        setActiveWorkflowId(urlWorkflowId);
      }
      session.setNavigationState("activeWorkflowId", urlWorkflowId);
    } else if (!activeWorkflowId && !isLauncherOpen && !shouldLaunch && workflows.length > 0) {
      setActiveWorkflowId(workflows[0].id);
      setSearchParams({ id: workflows[0].id });
      session.setNavigationState("activeWorkflowId", workflows[0].id);
    }
  }, [urlWorkflowId, workflows, activeWorkflowId, isLauncherOpen, shouldLaunch, setSearchParams]);

  useEffect(() => {
    session.setNavigationState("workflowTab", activeTab);
  }, [activeTab]);

  // Reduce workflow events into ComponentCard state machines without inventing execution facts
  useEffect(() => {
    if (!activeWorkflowId) {
      setAgentCards([]);
      return;
    }

    const wfEvents = activity.events
      .filter((e) => e.workflow_id === activeWorkflowId)
      .slice()
      .reverse();

    const baseCards = getInitialAgents(currentWorkflow?.workflow_type);

    if (wfEvents.length === 0) {
      if (currentWorkflow?.status === "completed" && currentWorkflow.output) {
        const out = currentWorkflow.output as Record<string, any>;
        setAgentCards(hydrateCompletedWorkflowAgents(baseCards, out, currentWorkflow.updated_at));
      } else {
        setAgentCards(baseCards);
      }
      return;
    }

    const updated = baseCards.map((c) => ({ ...c, reasoning_log: [...c.reasoning_log] }));

    for (const event of wfEvents) {
      let card = updated.find((c) => c.agent_role === event.agent_role);
      if (!card) {
        card = {
          agent_id:
            (event.payload as Record<string, any>)?.agent_id ||
            `agent-${event.agent_role.toLowerCase()}`,
          agent_role: event.agent_role,
          state: "idle",
          current_iteration: null,
          max_iterations: null,
          reasoning_log: [],
          last_updated: new Date(event.timestamp).toLocaleTimeString(),
        };
        updated.push(card);
      }

      switch (event.event_type) {
        case "agent_started": {
          const p = event.payload as {
            iteration?: number;
            snapshot?: boolean;
            status?: string;
          };
          card.state = "active";
          if (typeof p.iteration === "number") {
            card.current_iteration = p.iteration;
          }
          if (p.snapshot) {
            card.reasoning_log.push(
              `Snapshot attached (${p.status || "running"}${typeof p.iteration === "number" ? `, step ${p.iteration}` : ""})`
            );
          } else if (typeof p.iteration === "number") {
            card.reasoning_log.push(`Started iteration ${p.iteration}`);
          } else {
            card.reasoning_log.push("Agent started");
          }
          break;
        }
        case "tool_invoked": {
          const p = event.payload as { tool_name?: string; input_parameters?: any };
          card.state = "tool_pending";
          card.active_tool = {
            name: p.tool_name ?? null,
            input: p.input_parameters,
          };
          card.reasoning_log.push(
            p.tool_name ? `Invoked tool: ${p.tool_name}` : "Invoked tool (name unavailable)"
          );
          break;
        }
        case "tool_result_received": {
          const p = event.payload as {
            tool_name?: string;
            output?: unknown;
            duration_ms?: number;
          };
          card.state = "tool_done";
          const resolvedToolName = p.tool_name ?? card.active_tool?.name ?? null;
          card.active_tool = {
            name: resolvedToolName,
            input: card.active_tool?.input,
            output: p.output,
            duration_ms: typeof p.duration_ms === "number" ? p.duration_ms : null,
          };
          const durationText =
            typeof p.duration_ms === "number" ? `${p.duration_ms}ms` : "duration unknown";
          card.reasoning_log.push(
            `Tool '${resolvedToolName || "unknown"}' completed (${durationText})`
          );
          break;
        }
        case "agent_completed": {
          const p = event.payload as {
            output_summary?: string;
            iterations_total?: number;
          };
          card.state = "completed";
          if (typeof p.iterations_total === "number") {
            card.current_iteration = p.iterations_total;
          }
          if (p.output_summary) {
            card.output_summary = p.output_summary;
            card.reasoning_log.push(p.output_summary);
          } else {
            card.reasoning_log.push("Agent completed (no output summary provided)");
          }
          break;
        }
        case "state_transitioned": {
          const p = event.payload as {
            from_state?: string;
            to_state?: string;
            from_node?: string;
            to_node?: string;
          };
          card.reasoning_log.push(
            `Transitioned ${p.from_state || p.from_node || "unknown"} → ${
              p.to_state || p.to_node || "unknown"
            }`
          );
          break;
        }
        case "workflow_completed": {
          updated.forEach((c) => {
            if (c.state !== "failed") c.state = "completed";
          });
          break;
        }
        case "workflow_failed": {
          const p = event.payload as { error?: string };
          card.state = "failed";
          card.reasoning_log.push(
            p.error ? `Execution failed: ${p.error}` : "Execution halted due to workflow error"
          );
          break;
        }
      }

      card.last_updated = new Date(event.timestamp).toLocaleTimeString();
    }

    if (currentWorkflow?.status === "completed") {
      const out = (currentWorkflow.output as Record<string, any>) || {};
      setAgentCards(
        hydrateCompletedWorkflowAgents(updated, out, currentWorkflow.updated_at)
      );
    } else {
      setAgentCards(updated);
    }
  }, [
    activity.events,
    activeWorkflowId,
    currentWorkflow?.workflow_type,
    currentWorkflow?.status,
    currentWorkflow?.output,
    currentWorkflow?.updated_at,
  ]);

  useEffect(() => {
    if (currentWorkflow?.status === "running") {
      const startTime = new Date(currentWorkflow.created_at).getTime();
      const interval = setInterval(() => {
        setElapsedSeconds(Math.max(0, Math.floor((Date.now() - startTime) / 1000)));
      }, 1000);
      return () => clearInterval(interval);
    } else if (
      currentWorkflow?.status === "completed" ||
      currentWorkflow?.status === "failed" ||
      currentWorkflow?.status === "cancelled"
    ) {
      if (currentWorkflow.created_at && currentWorkflow.updated_at) {
        const start = new Date(currentWorkflow.created_at).getTime();
        const end = new Date(currentWorkflow.updated_at).getTime();
        setElapsedSeconds(Math.max(0, Math.floor((end - start) / 1000)));
      }
    }
  }, [currentWorkflow?.status, currentWorkflow?.created_at, currentWorkflow?.updated_at]);

  useEffect(() => {
    if (selectedAgent) {
      const match = agentCards.find((c) => c.agent_id === selectedAgent.agent_id);
      if (match && match !== selectedAgent) setSelectedAgent(match);
    }
  }, [agentCards, selectedAgent]);

  const handleLaunchSubmit = async (type: string, params: Record<string, any>) => {
    const created = await createMutation.mutateAsync({
      workflow_type: type,
      input_parameters: params,
    });
    setActiveWorkflowId(created.id);
    setSearchParams({ id: created.id });
    setAgentCards(getInitialAgents(type));
    setSelectedAgent(null);
    session.addWorkflowSubscription(created.id);
  };

  const handleCancel = async (targetId: string = activeWorkflowId) => {
    if (!targetId) return;
    setActionError(null);
    try {
      await cancelMutation.mutateAsync(targetId);
    } catch (err) {
      const parsed = parseApiError(err);
      setActionError(`HTTP ${parsed.statusCode}: ${parsed.message} (${parsed.description})`);
    }
  };

  const handleResume = async (targetId: string = activeWorkflowId) => {
    if (!targetId) return;
    setActionError(null);
    try {
      await resumeMutation.mutateAsync(targetId);
      setActiveWorkflowId(targetId);
      setSearchParams({ id: targetId });
      session.addWorkflowSubscription(targetId);
    } catch (err) {
      const parsed = parseApiError(err);
      setActionError(`HTTP ${parsed.statusCode}: ${parsed.message} (${parsed.description})`);
    }
  };

  const handleRestart = async (targetId: string = activeWorkflowId) => {
    if (!targetId) return;
    setActionError(null);
    try {
      const restarted = await restartMutation.mutateAsync(targetId);
      setActiveWorkflowId(restarted.id);
      setSearchParams({ id: restarted.id });
      setAgentCards(getInitialAgents(restarted.workflow_type));
      setSelectedAgent(null);
      session.addWorkflowSubscription(restarted.id);
    } catch (err) {
      const parsed = parseApiError(err);
      setActionError(`HTTP ${parsed.statusCode}: ${parsed.message} (${parsed.description})`);
    }
  };

  const copyWorkflowId = () => {
    if (!activeWorkflowId) return;
    navigator.clipboard.writeText(activeWorkflowId);
    setCopiedId(true);
    setTimeout(() => setCopiedId(false), 2000);
  };

  const isSubscribed = activeWorkflowId
    ? session.activeWorkflowSubscriptions.includes(activeWorkflowId)
    : false;

  const toggleSubscription = () => {
    if (!activeWorkflowId) return;
    if (isSubscribed) {
      session.removeWorkflowSubscription(activeWorkflowId);
    } else {
      session.addWorkflowSubscription(activeWorkflowId);
    }
  };

  const formatTimer = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
  };

  const formatWorkflowName = (type?: string) => {
    switch (type) {
      case "procurement_justification":
        return "Procurement Justification";
      case "vendor_onboarding":
        return "Vendor Onboarding";
      case "invoice_verification":
        return "Invoice Verification";
      case "prompt_regression_test":
        return "Prompt Regression Test";
      case "risk_assessment":
        return "Risk Assessment";
      case "vendor_due_diligence":
        return "Vendor Due Diligence";
      case "audit_compliance":
        return "Audit Compliance Verification";
      default:
        return type || "Multi-Agent Workflow";
    }
  };

  const activeEvents = activity.events.filter((e) => e.workflow_id === activeWorkflowId);

  const getStageStatus = (stageNum: number) => {
    if (!currentWorkflow) return "pending";
    if (currentWorkflow.status === "completed") return "done";
    if (currentWorkflow.status === "failed" || currentWorkflow.status === "cancelled") {
      return stageNum === 3 ? "failed" : stageNum < 3 ? "done" : "pending";
    }
    const hasToolEvents = activeEvents.some(
      (e) => e.event_type === "tool_invoked" || e.event_type === "tool_result_received"
    );
    if (stageNum === 1) return "done";
    if (stageNum === 2) return hasToolEvents ? "done" : "active";
    if (stageNum === 3) return hasToolEvents ? "active" : "pending";
    return "pending";
  };

  return (
    <div className="space-y-6">
      {/* 1. Header & Primary Action */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground flex items-center gap-2">
            Workflow Monitor
          </h1>
          <p className="text-xs sm:text-sm text-muted-foreground mt-1">
            Observe autonomous specialist execution, live tool dispatch, and verification milestones.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {workflows.length > 0 && (
            <>
              <label htmlFor="workflow-run-selector" className="sr-only">
                Select workflow run
              </label>
              <select
                id="workflow-run-selector"
                value={activeWorkflowId}
                onChange={(e) => {
                  setActiveWorkflowId(e.target.value);
                  setSearchParams({ id: e.target.value });
                  setSelectedAgent(null);
                }}
                className="bg-card border border-border text-foreground text-xs rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-primary font-mono max-w-full"
              >
                {workflows.map((w) => (
                  <option key={w.id} value={w.id}>
                    {formatWorkflowName(w.workflow_type)} · #{w.id.slice(0, 8)} — {w.status}
                  </option>
                ))}
              </select>
            </>
          )}

          <PermissionGate requiredPermission="workflows:trigger">
            <button
              type="button"
              onClick={() => setIsLauncherOpen(true)}
              className="px-3.5 py-2 rounded-lg bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-medium flex items-center gap-2 transition-colors shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              <Play className="w-3.5 h-3.5 fill-current" aria-hidden="true" />
              <span>New Workflow</span>
            </button>
          </PermissionGate>
        </div>
      </div>

      {/* 2. Active Run Operational Banner */}
      {currentWorkflow ? (
        <section
          aria-label="Selected workflow status"
          className="bg-card border border-border rounded-xl p-5 shadow-sm space-y-4"
        >
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-base text-foreground">
                  {formatWorkflowName(currentWorkflow.workflow_type)}
                </span>
                <span
                  className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${
                    currentWorkflow.status === "running"
                      ? "bg-cyan-500/10 text-cyan-700 dark:text-cyan-300 border-cyan-500/30 animate-pulse"
                      : currentWorkflow.status === "completed"
                        ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
                        : currentWorkflow.status === "failed" || currentWorkflow.status === "cancelled"
                          ? "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/30"
                          : "bg-muted text-muted-foreground border-border"
                  }`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      currentWorkflow.status === "running"
                        ? "bg-cyan-500"
                        : currentWorkflow.status === "completed"
                          ? "bg-emerald-500"
                          : currentWorkflow.status === "failed" || currentWorkflow.status === "cancelled"
                            ? "bg-rose-500"
                            : "bg-slate-400"
                    }`}
                    aria-hidden="true"
                  />
                  {currentWorkflow.status === "running"
                    ? "Running"
                    : currentWorkflow.status === "completed"
                      ? "Completed"
                      : currentWorkflow.status === "failed"
                        ? "Failed"
                        : currentWorkflow.status === "cancelled"
                          ? "Cancelled"
                          : currentWorkflow.status}
                </span>
              </div>

              <div className="flex items-center gap-2 text-xs text-muted-foreground font-mono">
                <span>Run ID:</span>
                <span
                  className="text-foreground bg-muted px-2 py-0.5 rounded border border-border"
                  title={currentWorkflow.id}
                >
                  #{currentWorkflow.id.slice(0, 8)}
                </span>
                <button
                  type="button"
                  onClick={copyWorkflowId}
                  aria-label="Copy full workflow run ID"
                  className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-muted transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  title={`Copy full ID: ${currentWorkflow.id}`}
                >
                  {copiedId ? (
                    <Check className="w-3.5 h-3.5 text-emerald-500" aria-hidden="true" />
                  ) : (
                    <Copy className="w-3.5 h-3.5" aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <div className="flex items-center gap-1.5 bg-muted/50 px-3 py-1.5 rounded-lg border border-border text-xs font-mono text-foreground">
                <Clock className="w-3.5 h-3.5 text-muted-foreground" aria-hidden="true" />
                <span>Elapsed: {formatTimer(elapsedSeconds)}</span>
              </div>

              <ConnectionStatusIndicator state={connectionState} />

              <button
                type="button"
                onClick={toggleSubscription}
                className="px-2.5 py-1.5 rounded-lg border border-border bg-surface-elevated hover:bg-surface-hover text-xs text-foreground font-medium flex items-center gap-1.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                aria-pressed={isSubscribed}
              >
                {isSubscribed ? (
                  <>
                    <Bell className="w-3.5 h-3.5 text-primary" aria-hidden="true" />
                    <span>Subscribed</span>
                  </>
                ) : (
                  <>
                    <BellOff className="w-3.5 h-3.5 text-muted-foreground" aria-hidden="true" />
                    <span>Subscribe</span>
                  </>
                )}
              </button>

              {currentWorkflow.status === "running" && (
                <PermissionGate requiredPermission="workflows:cancel">
                  <button
                    type="button"
                    onClick={() => handleCancel(currentWorkflow.id)}
                    disabled={cancelMutation.isPending}
                    className="px-3 py-1.5 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/30 text-rose-700 dark:text-rose-300 text-xs font-medium flex items-center gap-1.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  >
                    <Square className="w-3 h-3 fill-current" aria-hidden="true" />
                    <span>Cancel Run</span>
                  </button>
                </PermissionGate>
              )}

              {(currentWorkflow.status === "failed" || currentWorkflow.status === "cancelled") && (
                <PermissionGate requiredPermission="workflows:trigger">
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => handleResume(currentWorkflow.id)}
                      disabled={resumeMutation.isPending}
                      className="px-3 py-1.5 rounded-lg bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/30 text-cyan-700 dark:text-cyan-300 text-xs font-medium flex items-center gap-1.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                    >
                      <Play className="w-3 h-3" aria-hidden="true" />
                      <span>Resume</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleRestart(currentWorkflow.id)}
                      disabled={restartMutation.isPending}
                      className="px-3 py-1.5 rounded-lg bg-surface-elevated hover:bg-surface-hover border border-border text-foreground text-xs font-medium flex items-center gap-1.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                    >
                      <RotateCcw className="w-3 h-3" aria-hidden="true" />
                      <span>Restart</span>
                    </button>
                  </div>
                </PermissionGate>
              )}
            </div>
          </div>

          {/* Connection State Banner (accurate for reconnecting vs disconnected) */}
          {connectionState !== "connected" && (
            <div
              role="status"
              className="p-3 bg-amber-500/10 border border-amber-500/30 rounded-lg text-xs text-amber-800 dark:text-amber-300 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
            >
              <div className="flex items-center gap-2">
                <WifiOff className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span>
                  {connectionState === "reconnecting"
                    ? "Telemetry stream reconnecting with exponential backoff..."
                    : connectionError ||
                      "Telemetry stream disconnected. Use Reconnect to resume real-time updates."}
                </span>
              </div>
              {connectionState === "disconnected" && (
                <button
                  type="button"
                  onClick={retryConnection}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded border border-amber-500/40 bg-background text-foreground hover:bg-muted font-medium self-start sm:self-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  <RefreshCw className="w-3 h-3" aria-hidden="true" />
                  <span>Reconnect</span>
                </button>
              )}
            </div>
          )}

          {actionError && (
            <div
              role="alert"
              className="p-3 bg-rose-500/10 border border-rose-500/30 rounded-lg text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2"
            >
              <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{actionError}</span>
            </div>
          )}

          {currentWorkflow.status === "failed" && (
            <div
              role="alert"
              className="p-3 bg-rose-500/10 border border-rose-500/30 rounded-lg text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2"
            >
              <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>
                Workflow execution failed. Review agent traces or error details below.
              </span>
            </div>
          )}

          {/* Associated Governance Risks for Workflow Type (Requirement 7.6) */}
          {associatedRisks.length > 0 && (
            <div className="p-3 bg-surface-elevated border border-border rounded-lg text-xs space-y-1.5">
              <div className="font-semibold text-foreground flex items-center gap-1.5">
                <ShieldAlert className="w-3.5 h-3.5 text-amber-500" aria-hidden="true" />
                <span>
                  Registered Governance Risks for {formatWorkflowName(currentWorkflow.workflow_type)} ({associatedRisks.length})
                </span>
              </div>
              <ul className="space-y-1 text-text-secondary">
                {associatedRisks.slice(0, 3).map((risk) => (
                  <li key={risk.id} className="flex items-center justify-between gap-2">
                    <span className="truncate">{risk.title}</span>
                    <span className="font-mono text-[11px] uppercase shrink-0">
                      Score {risk.score} ({risk.risk_level})
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Connected Horizontal Stage Pipeline */}
          <div className="pt-3 border-t border-border space-y-2">
            <span className="text-[11px] font-medium text-muted-foreground uppercase tracking-wider block">
              Execution Stage Progression
            </span>
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-2 text-xs">
              {[
                { step: 1, label: "Input Intake & Validation" },
                { step: 2, label: "Specialist Dispatch" },
                { step: 3, label: "Tool Execution & Evidence" },
                { step: 4, label: "Synthesis & Verdict" },
              ].map(({ step, label }) => {
                const status = getStageStatus(step);
                return (
                  <div
                    key={step}
                    className={`p-2.5 rounded-lg border flex items-center gap-2.5 transition-colors ${
                      status === "done"
                        ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
                        : status === "active"
                          ? "bg-cyan-500/10 border-cyan-500/30 text-cyan-700 dark:text-cyan-300 ring-1 ring-cyan-500"
                          : status === "failed"
                            ? "bg-rose-500/10 border-rose-500/30 text-rose-700 dark:text-rose-300"
                            : "bg-muted/40 border-border text-muted-foreground"
                    }`}
                  >
                    <div
                      className={`w-5 h-5 rounded-full flex items-center justify-center font-mono text-[10px] font-semibold ${
                        status === "done"
                          ? "bg-emerald-500 text-white"
                          : status === "active"
                            ? "bg-cyan-500 text-white animate-pulse"
                            : status === "failed"
                              ? "bg-rose-500 text-white"
                              : "bg-muted border border-border text-muted-foreground"
                      }`}
                      aria-hidden="true"
                    >
                      {status === "done" ? "✓" : step}
                    </div>
                    <span className="font-medium text-xs leading-tight line-clamp-1">{label}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </section>
      ) : (
        <section className="p-12 text-center bg-card border border-border rounded-xl space-y-3">
          <Activity className="w-8 h-8 text-muted-foreground mx-auto" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-foreground">No Workflow Selected</h2>
          <p className="text-xs text-muted-foreground max-w-sm mx-auto">
            Select a previous run from the switcher above, or launch a new autonomous workflow.
          </p>
          <PermissionGate requiredPermission="workflows:trigger">
            <button
              type="button"
              onClick={() => setIsLauncherOpen(true)}
              className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-medium inline-flex items-center gap-2 transition-colors shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              <Play className="w-3.5 h-3.5 fill-current" aria-hidden="true" />
              <span>Launch First Workflow</span>
            </button>
          </PermissionGate>
        </section>
      )}

      {/* 3. Main Work Area: Tabs for Topology, Trace, and Verified Output */}
      {currentWorkflow && (
        <div className="space-y-4">
          <div className="flex items-center justify-between border-b border-border overflow-x-auto">
            <div role="tablist" aria-label="Workflow views" className="flex items-center gap-4 sm:gap-6 text-xs font-medium">
              <button
                type="button"
                role="tab"
                id="tab-topology"
                aria-selected={activeTab === "topology"}
                aria-controls="panel-topology"
                onClick={() => setActiveTab("topology")}
                className={`pb-2.5 whitespace-nowrap transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                  activeTab === "topology"
                    ? "text-primary border-b-2 border-primary font-semibold"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Specialist Topology ({agentCards.length})
              </button>
              <button
                type="button"
                role="tab"
                id="tab-trace"
                aria-selected={activeTab === "trace"}
                aria-controls="panel-trace"
                onClick={() => setActiveTab("trace")}
                className={`pb-2.5 whitespace-nowrap transition-colors flex items-center gap-1.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                  activeTab === "trace"
                    ? "text-primary border-b-2 border-primary font-semibold"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                <span>Event Trace Stream</span>
                {activeEvents.length > 0 && (
                  <span className="px-1.5 py-0.5 rounded bg-muted text-muted-foreground font-mono text-[10px]">
                    {activeEvents.length}
                  </span>
                )}
              </button>
              <button
                type="button"
                role="tab"
                id="tab-output"
                aria-selected={activeTab === "output"}
                aria-controls="panel-output"
                onClick={() => setActiveTab("output")}
                className={`pb-2.5 whitespace-nowrap transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                  activeTab === "output"
                    ? "text-primary border-b-2 border-primary font-semibold"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Output Artifacts
              </button>
            </div>

            <span className="text-[11px] text-muted-foreground hidden sm:inline">
              {currentWorkflow.status === "running" ? "Streaming live updates" : "Execution archived"}
            </span>
          </div>

          {activeTab === "topology" && (
            <div id="panel-topology" role="tabpanel" aria-labelledby="tab-topology" className="space-y-6">
              {agentCards.length === 0 ? (
                <div className="p-8 text-center bg-card border border-border rounded-xl text-xs text-muted-foreground">
                  No active agent cards reported yet for this workflow. Cards appear automatically as events arrive.
                </div>
              ) : (
                <ComponentCardGrid
                  agents={agentCards}
                  workflowType={currentWorkflow.workflow_type}
                  selectedAgentId={selectedAgent?.agent_id}
                  onSelectAgent={(agent) => {
                    const isDeselecting = selectedAgent?.agent_id === agent.agent_id;
                    setSelectedAgent(isDeselecting ? null : agent);
                  }}
                />
              )}

              {selectedAgent && (
                <AgentInspectorDrawer
                  agent={selectedAgent}
                  onClose={() => setSelectedAgent(null)}
                />
              )}
            </div>
          )}

          {activeTab === "trace" && (
            <div
              id="panel-trace"
              role="tabpanel"
              aria-labelledby="tab-trace"
              className="bg-card border border-border rounded-xl p-5 space-y-3 font-mono text-xs"
            >
              <div className="flex items-center justify-between text-muted-foreground pb-2 border-b border-border">
                <span>Run {currentWorkflow.id} Chronological Events</span>
                <span>{activeEvents.length} Recorded</span>
              </div>

              {activeEvents.length === 0 ? (
                <div className="py-12 text-center text-muted-foreground font-sans text-xs">
                  No events received yet for this workflow ID.
                </div>
              ) : (
                <div className="space-y-2 max-h-[500px] overflow-y-auto pr-1">
                  {activeEvents.map((evt) => (
                    <div
                      key={evt.event_id}
                      className="p-3 bg-muted/30 rounded-lg border border-border space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                        <span className="text-primary font-semibold font-sans">
                          {evt.agent_role}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-muted border border-border text-muted-foreground text-[10px]">
                          {evt.event_type}
                        </span>
                        <span className="text-muted-foreground text-[10px]">
                          {new Date(evt.timestamp).toLocaleTimeString()}
                        </span>
                      </div>
                      <pre className="p-2 bg-background rounded border border-border text-foreground overflow-x-auto text-[11px]">
                        {JSON.stringify(evt.payload, null, 2)}
                      </pre>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {activeTab === "output" && (
            <div
              id="panel-output"
              role="tabpanel"
              aria-labelledby="tab-output"
              className="bg-card border border-border rounded-xl p-6 space-y-4"
            >
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-semibold text-foreground">
                    Execution Output & Synthesized Verdict
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Structured output generated by the workflow agents.
                  </p>
                </div>
                {currentWorkflow.output && (
                  <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30">
                    Recorded
                  </span>
                )}
              </div>

              {currentWorkflow.output ? (
                (() => {
                  const out = currentWorkflow.output as Record<string, any>;
                  const evidence: any[] = Array.isArray(out.supporting_evidence)
                    ? out.supporting_evidence
                    : Array.isArray(out.research?.tool_result?.results)
                      ? out.research.tool_result.results
                      : Array.isArray(out.compliance?.tool_result?.results)
                        ? out.compliance.tool_result.results
                        : Array.isArray(out.compliance_check?.supporting_evidence)
                          ? out.compliance_check.supporting_evidence
                          : Array.isArray(out.research?.supporting_evidence)
                            ? out.research.supporting_evidence
                            : [];
                  const recommendation =
                    out.recommendation ||
                    out.document_generation?.recommendation ||
                    out.final_output?.recommendation;
                  const complianceStatus =
                    out.compliance_status ||
                    out.compliance?.compliance_status ||
                    out.compliance_check?.compliance_status;
                  const verifiedDocs: string[] = Array.isArray(out.verified_documents)
                    ? out.verified_documents
                    : Array.isArray(out.document_verification?.verified_documents)
                      ? out.document_verification.verified_documents
                      : [];
                  const approvalChain: string[] = Array.isArray(out.approval_chain)
                    ? out.approval_chain
                    : Array.isArray(out.approval_routing?.approval_chain)
                      ? out.approval_routing.approval_chain
                      : [];
                  const vendorComparison: Array<{ vendor?: string; quoted_cost?: number }> =
                    Array.isArray(out.vendor_comparison)
                      ? out.vendor_comparison
                      : Array.isArray(out.research?.vendor_comparison)
                        ? out.research.vendor_comparison
                        : [];
                  const costAnalysis =
                    out.cost_analysis && typeof out.cost_analysis === "object"
                      ? (out.cost_analysis as Record<string, any>)
                      : out.analysis?.cost_analysis && typeof out.analysis.cost_analysis === "object"
                        ? (out.analysis.cost_analysis as Record<string, any>)
                        : null;

                  // Extract live vendor quotes from top high-relevance Team 1a RAG evidence when available
                  const topMatch = evidence[0];
                  const topMatchScore =
                    topMatch && typeof topMatch.relevance_score === "number"
                      ? topMatch.relevance_score
                      : 0;
                  const topMatchText = String(
                    topMatch?.excerpt ||
                      topMatch?.chunk_text ||
                      topMatch?.snippet ||
                      topMatch?.text ||
                      ""
                  );
                  const ragVendorQuotes: Array<{ vendor: string; quoted_cost: number }> = [];
                  if (topMatch && topMatchScore >= 0.5 && topMatchText) {
                    const quoteRegex =
                      /(?:Vendor\s+[A-Z]\s*\(([^)]+)\)|([A-Z][A-Za-z0-9&.\- ]{1,40}?))\s+quoted\s+(?:USD|\$)\s*([\d,]+(?:\.\d+)?)/gi;
                    let match: RegExpExecArray | null;
                    while ((match = quoteRegex.exec(topMatchText)) !== null) {
                      const rawVendor = (match[1] || match[2] || "").trim();
                      const cost = Number(match[3].replace(/,/g, ""));
                      if (rawVendor && !Number.isNaN(cost) && cost > 0) {
                        const cleanVendor = rawVendor.includes(":")
                          ? rawVendor.split(":").pop()!.trim()
                          : rawVendor;
                        if (
                          cleanVendor &&
                          !ragVendorQuotes.some((q) => q.vendor === cleanVendor)
                        ) {
                          ragVendorQuotes.push({ vendor: cleanVendor, quoted_cost: cost });
                        }
                      }
                    }
                  }

                  const isRagDerived = ragVendorQuotes.length >= 2;
                  const effectiveVendorComparison = isRagDerived
                    ? ragVendorQuotes
                    : vendorComparison;
                  const sortedRagQuotes = isRagDerived
                    ? [...ragVendorQuotes].sort((a, b) => a.quoted_cost - b.quoted_cost)
                    : [];
                  const effectiveCostAnalysis = isRagDerived
                    ? {
                        lowest_cost: sortedRagQuotes[0].quoted_cost,
                        spread:
                          sortedRagQuotes[sortedRagQuotes.length - 1].quoted_cost -
                          sortedRagQuotes[0].quoted_cost,
                      }
                    : costAnalysis;
                  const effectiveRecommendation = isRagDerived
                    ? `Lowest RAG quote: ${sortedRagQuotes[0].vendor} ($${sortedRagQuotes[0].quoted_cost.toLocaleString()}) — based on "${topMatch?.title || "Top Knowledge Base Match"}"`
                    : recommendation;

                  const highRelevanceEvidence = evidence.filter(
                    (item) =>
                      typeof item.relevance_score !== "number" ||
                      item.relevance_score >= 0.05
                  );
                  const lowRelevanceEvidence = evidence.filter(
                    (item) =>
                      typeof item.relevance_score === "number" &&
                      item.relevance_score < 0.05
                  );

                  return (
                    <div className="space-y-4">
                      {/* Executive Summary / Verdict */}
                      {(effectiveRecommendation || complianceStatus || topMatchScore >= 0.5) && (
                        <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 space-y-2">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="text-[11px] font-semibold uppercase tracking-wider text-emerald-700 dark:text-emerald-300">
                              Executive Takeaway
                            </div>
                            {isRagDerived && (
                              <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-500/20 text-emerald-800 dark:text-emerald-200 border border-emerald-500/30">
                                Dynamic Team 1a RAG Extraction
                              </span>
                            )}
                          </div>
                          {effectiveRecommendation && (
                            <p className="text-sm font-medium text-foreground">
                              {String(effectiveRecommendation)}
                            </p>
                          )}
                          {complianceStatus && (
                            <p className="text-xs text-foreground">
                              Compliance Check:{" "}
                              <span className="font-semibold uppercase text-emerald-700 dark:text-emerald-300">
                                {String(complianceStatus)}
                              </span>
                            </p>
                          )}
                          {topMatch && topMatchScore >= 0.5 && (
                            <div className="mt-2 pt-2 border-t border-emerald-500/20 text-xs space-y-1">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="font-semibold text-foreground">
                                  Top Knowledge Base Match:{" "}
                                  {topMatch.title || topMatch.source_metadata?.title || "Document 1"}
                                </span>
                                <span className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-800 dark:text-emerald-200 font-mono text-[11px]">
                                  score: {topMatchScore.toFixed(3)}
                                </span>
                              </div>
                              {topMatchText && (
                                <p className="text-muted-foreground leading-relaxed">
                                  {topMatchText}
                                </p>
                              )}
                            </div>
                          )}
                        </div>
                      )}

                      {/* Vendor Comparison & Cost Analysis */}
                      {(effectiveVendorComparison.length > 0 || effectiveCostAnalysis) && (
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                          {effectiveVendorComparison.length > 0 && (
                            <div className="p-4 rounded-xl bg-muted/20 border border-border space-y-2">
                              <h3 className="text-xs font-semibold text-foreground">
                                Vendor Price Comparison
                              </h3>
                              <div className="divide-y divide-border text-xs">
                                {effectiveVendorComparison.map((v, idx) => (
                                  <div key={idx} className="py-1.5 flex items-center justify-between">
                                    <span className="font-medium text-foreground">
                                      {v.vendor || `Vendor ${idx + 1}`}
                                    </span>
                                    <span className="font-mono text-primary font-semibold">
                                      {typeof v.quoted_cost === "number"
                                        ? `$${v.quoted_cost.toLocaleString()}`
                                        : "—"}
                                    </span>
                                  </div>
                                ))}
                              </div>
                            </div>
                          )}

                          {effectiveCostAnalysis && (
                            <div className="p-4 rounded-xl bg-muted/20 border border-border space-y-2">
                              <h3 className="text-xs font-semibold text-foreground">
                                Cost Analysis
                              </h3>
                              <div className="grid grid-cols-2 gap-2 text-xs">
                                {Object.entries(effectiveCostAnalysis).map(([k, val]) => (
                                  <div
                                    key={k}
                                    className="p-2.5 rounded-lg bg-background border border-border"
                                  >
                                    <div className="text-[11px] text-muted-foreground capitalize">
                                      {k.replace(/_/g, " ")}
                                    </div>
                                    <div className="font-mono font-semibold text-foreground mt-0.5">
                                      {typeof val === "number" ? `$${val.toLocaleString()}` : String(val)}
                                    </div>
                                  </div>
                                ))}
                              </div>
                            </div>
                          )}
                        </div>
                      )}

                      {/* Verified Documents & Approval Chain */}
                      {(verifiedDocs.length > 0 || approvalChain.length > 0) && (
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                          {verifiedDocs.length > 0 && (
                            <div className="p-4 rounded-xl bg-muted/20 border border-border space-y-2">
                              <h3 className="text-xs font-semibold text-foreground">
                                Verified Compliance Documents
                              </h3>
                              <div className="flex flex-wrap gap-1.5">
                                {verifiedDocs.map((doc) => (
                                  <span
                                    key={doc}
                                    className="px-2.5 py-1 rounded-full text-xs bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30 font-medium"
                                  >
                                    ✓ {doc.replace(/_/g, " ")}
                                  </span>
                                ))}
                              </div>
                            </div>
                          )}

                          {approvalChain.length > 0 && (
                            <div className="p-4 rounded-xl bg-muted/20 border border-border space-y-2">
                              <h3 className="text-xs font-semibold text-foreground">
                                Required Approval Chain
                              </h3>
                              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                                {approvalChain.map((approver, idx) => (
                                  <React.Fragment key={approver}>
                                    <span className="px-2.5 py-1 rounded-md bg-background border border-border font-medium text-foreground capitalize">
                                      {approver.replace(/_/g, " ")}
                                    </span>
                                    {idx < approvalChain.length - 1 && (
                                      <span className="text-muted-foreground">→</span>
                                    )}
                                  </React.Fragment>
                                ))}
                              </div>
                            </div>
                          )}
                        </div>
                      )}

                      {/* Supporting RAG Evidence from Team 1a */}
                      {evidence.length > 0 && (
                        <div className="p-4 rounded-xl bg-muted/20 border border-border space-y-2.5">
                          <h3 className="text-xs font-semibold text-foreground">
                            Supporting Knowledge Base Evidence ({highRelevanceEvidence.length} relevant
                            {lowRelevanceEvidence.length > 0
                              ? `, ${lowRelevanceEvidence.length} low-relevance`
                              : ""}
                            )
                          </h3>
                          <div className="space-y-2">
                            {highRelevanceEvidence.map((item, idx) => (
                              <div
                                key={idx}
                                className="p-3 rounded-lg bg-background border border-border space-y-1"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                  <span className="font-semibold text-foreground">
                                    {item.title || item.source_metadata?.title || `Document ${idx + 1}`}
                                  </span>
                                  <div className="flex items-center gap-1.5 text-[11px] font-mono">
                                    {(item.source_type || item.source_metadata?.source_type) && (
                                      <span className="px-2 py-0.5 rounded bg-muted border border-border text-muted-foreground">
                                        {item.source_type || item.source_metadata?.source_type}
                                      </span>
                                    )}
                                    {typeof item.relevance_score === "number" && (
                                      <span className="px-2 py-0.5 rounded bg-primary/10 text-primary border border-primary/20">
                                        score: {item.relevance_score.toFixed(3)}
                                      </span>
                                    )}
                                  </div>
                                </div>
                                {(item.excerpt || item.chunk_text || item.snippet || item.text) && (
                                  <p className="text-xs text-muted-foreground leading-relaxed">
                                    {item.excerpt || item.chunk_text || item.snippet || item.text}
                                  </p>
                                )}
                              </div>
                            ))}
                          </div>
                          {lowRelevanceEvidence.length > 0 && (
                            <details className="rounded-lg border border-border bg-background/60">
                              <summary className="px-3 py-2 text-xs font-medium text-muted-foreground cursor-pointer hover:text-foreground select-none">
                                Show {lowRelevanceEvidence.length} low-relevance document(s) (score &lt; 0.05)
                              </summary>
                              <div className="p-3 pt-1 space-y-2">
                                {lowRelevanceEvidence.map((item, idx) => (
                                  <div
                                    key={idx}
                                    className="p-2.5 rounded-lg bg-background border border-border space-y-1"
                                  >
                                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                      <span className="font-medium text-foreground">
                                        {item.title || item.source_metadata?.title || `Document ${idx + 1}`}
                                      </span>
                                      <div className="flex items-center gap-1.5 text-[11px] font-mono">
                                        {(item.source_type || item.source_metadata?.source_type) && (
                                          <span className="px-2 py-0.5 rounded bg-muted border border-border text-muted-foreground">
                                            {item.source_type || item.source_metadata?.source_type}
                                          </span>
                                        )}
                                        {typeof item.relevance_score === "number" && (
                                          <span className="px-2 py-0.5 rounded bg-muted text-muted-foreground border border-border">
                                            score: {item.relevance_score.toFixed(3)}
                                          </span>
                                        )}
                                      </div>
                                    </div>
                                    {(item.excerpt || item.chunk_text || item.snippet || item.text) && (
                                      <p className="text-xs text-muted-foreground leading-relaxed">
                                        {item.excerpt || item.chunk_text || item.snippet || item.text}
                                      </p>
                                    )}
                                  </div>
                                ))}
                              </div>
                            </details>
                          )}
                        </div>
                      )}

                      {/* Collapsible Raw JSON for Technical Inspection */}
                      <details className="rounded-xl border border-border bg-muted/20">
                        <summary className="px-4 py-2.5 text-xs font-medium text-muted-foreground cursor-pointer hover:text-foreground select-none">
                          Inspect Raw JSON Payload
                        </summary>
                        <div className="p-4 pt-0 font-mono text-xs text-foreground overflow-x-auto">
                          <pre>{JSON.stringify(currentWorkflow.output, null, 2)}</pre>
                        </div>
                      </details>
                    </div>
                  );
                })()
              ) : (
                <div className="py-12 text-center text-xs text-muted-foreground bg-muted/20 rounded-xl border border-dashed border-border">
                  {currentWorkflow.status === "running"
                    ? "Workflow is still running. Output will appear here upon completion."
                    : "No structured output recorded for this run."}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* 4. WorkflowListView: All Workflow Runs Table */}
      <section
        aria-label="Workflow List View"
        className="bg-card border border-border rounded-xl overflow-hidden shadow-sm"
      >
        <div className="px-5 py-3.5 border-b border-border flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-foreground">Workflow Executions</h2>
            <p className="text-[11px] text-muted-foreground">
              All recorded workflow runs ({workflows.length} total). Select any row to inspect live telemetry.
            </p>
          </div>
        </div>

        <div className="overflow-x-auto">
          {workflows.length === 0 ? (
            <div className="py-10 text-center text-xs text-muted-foreground">
              No workflow instances found.
            </div>
          ) : (
            <table className="w-full text-left text-xs text-foreground">
              <thead className="bg-muted/40 text-muted-foreground border-b border-border font-medium text-[11px]">
                <tr>
                  <th scope="col" className="px-4 py-2.5">Workflow ID</th>
                  <th scope="col" className="px-4 py-2.5">Type</th>
                  <th scope="col" className="px-4 py-2.5">Status</th>
                  <th scope="col" className="px-4 py-2.5">Created</th>
                  <th scope="col" className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {workflows.map((wf) => (
                  <tr
                    key={wf.id}
                    className={`hover:bg-muted/30 transition-colors ${
                      wf.id === activeWorkflowId ? "bg-primary/5" : ""
                    }`}
                  >
                    <td className="px-4 py-2.5 font-mono text-[11px]" title={wf.id}>
                      #{wf.id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-2.5 font-medium">{formatWorkflowName(wf.workflow_type)}</td>
                    <td className="px-4 py-2.5 capitalize font-mono text-[11px]">{wf.status}</td>
                    <td className="px-4 py-2.5 font-mono text-[11px] text-muted-foreground">
                      {new Date(wf.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-2.5 text-right whitespace-nowrap space-x-2">
                      <button
                        type="button"
                        onClick={() => {
                          setActiveWorkflowId(wf.id);
                          setSearchParams({ id: wf.id });
                          session.setNavigationState("activeWorkflowId", wf.id);
                          setSelectedAgent(null);
                        }}
                        className="px-2.5 py-1 rounded border border-border bg-surface hover:bg-surface-hover text-foreground font-medium text-[11px]"
                      >
                        Monitor
                      </button>
                      {wf.status === "running" && (
                        <PermissionGate requiredPermission="workflows:cancel">
                          <button
                            type="button"
                            onClick={() => handleCancel(wf.id)}
                            className="px-2.5 py-1 rounded border border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300 font-medium text-[11px]"
                          >
                            Cancel
                          </button>
                        </PermissionGate>
                      )}
                      {(wf.status === "failed" || wf.status === "cancelled") && (
                        <PermissionGate requiredPermission="workflows:trigger">
                          <button
                            type="button"
                            onClick={() => handleResume(wf.id)}
                            className="px-2.5 py-1 rounded border border-cyan-500/30 bg-cyan-500/10 text-cyan-700 dark:text-cyan-300 font-medium text-[11px]"
                          >
                            Resume
                          </button>
                        </PermissionGate>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </section>

      <WorkflowLauncherModal
        isOpen={isLauncherOpen}
        onClose={() => setIsLauncherOpen(false)}
        onSubmit={handleLaunchSubmit}
        isSubmitting={createMutation.isPending}
      />
    </div>
  );
};
