import React from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Cpu,
  CheckCircle2,
  AlertTriangle,
  PlayCircle,
  ArrowRight,
  ShieldAlert,
  FileCheck,
  RefreshCw,
  Plus,
  ChevronRight,
} from "lucide-react";
import { useWorkflowList } from "../hooks/useWorkflows";
import { apiClient } from "../lib/api-client";
import { RiskRegisterEntry, AuditChecklist } from "../types/governance";
import { Card, CardHeader, CardTitle, CardContent } from "../components/ui/Card";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { PermissionGate } from "../components/PermissionGate";
import { AgentActivityStream } from "../components/AgentActivityStream";
import { KnowledgeSearchPanel } from "../components/KnowledgeSearchPanel";

export const DashboardPage: React.FC = () => {
  const navigate = useNavigate();
  const { data: workflows = [], isLoading: workflowsLoading, refetch } = useWorkflowList();

  const { data: risks = [] } = useQuery({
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

  const { data: checklists = [] } = useQuery({
    queryKey: ["governance", "checklists"],
    queryFn: async () => {
      try {
        const res = await apiClient.get<AuditChecklist[]>("/governance/audit-checklists");
        return res.data;
      } catch {
        return [];
      }
    },
    staleTime: 15_000,
  });

  const activeWorkflows = workflows.filter((w) => w.status === "running");
  const failedWorkflows = workflows.filter((w) => w.status === "failed");
  const criticalRisks = risks.filter(
    (r) => r.risk_level === "critical" || r.risk_level === "high"
  );

  const avgAuditCompletion = checklists.length
    ? Math.round(
        checklists.reduce((acc, c) => acc + (c.completion_percentage || 0), 0) /
          checklists.length
      )
    : 0;

  interface ActionItem {
    id: string;
    type: "failed_workflow" | "critical_risk" | "audit_pending";
    title: string;
    description: string;
    badge: { label: string; variant: "rose" | "amber" };
    actionText: string;
    onAction: () => void;
  }

  const attentionItems: ActionItem[] = [
    ...failedWorkflows.map((wf) => ({
      id: `wf-${wf.id}`,
      type: "failed_workflow" as const,
      title: `Workflow execution failed: ${wf.workflow_type.replace(/_/g, " ")}`,
      description: `Run #${wf.id} stopped unexpectedly. Review agent logs and tool failure traces.`,
      badge: { label: "Run Failed", variant: "rose" as const },
      actionText: "Review Error",
      onAction: () => navigate(`/workflows?id=${wf.id}`),
    })),
    ...criticalRisks.slice(0, 2).map((risk) => ({
      id: `risk-${risk.id}`,
      type: "critical_risk" as const,
      title: `${risk.title} (${risk.risk_level.toUpperCase()} Severity)`,
      description: `Likelihood ${risk.likelihood} × Impact ${risk.impact} (Score: ${risk.score}). Assigned to ${risk.risk_owner}.`,
      badge: { label: `${risk.risk_level} Risk`, variant: "rose" as const },
      actionText: "Review Mitigation",
      onAction: () => navigate("/governance?tab=risk"),
    })),
    ...checklists
      .filter((c) => c.status === "in_progress")
      .slice(0, 1)
      .map((chk) => ({
        id: `chk-${chk.id}`,
        type: "audit_pending" as const,
        title: `${chk.template_name} (${chk.completion_percentage}% Complete)`,
        description: "Sequential verification in progress. Prerequisite sign-offs pending evidence upload.",
        badge: { label: "In Progress", variant: "amber" as const },
        actionText: "Open Checklist",
        onAction: () => navigate("/governance?tab=audit"),
      })),
  ];

  const getWorkflowTypeLabel = (type: string) => {
    switch (type) {
      case "risk_assessment":
        return "Risk Assessment Matrix";
      case "vendor_due_diligence":
        return "Vendor Evaluation";
      case "audit_compliance":
        return "Audit Policy Verification";
      default:
        return type.replace(/_/g, " ");
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case "running":
        return { label: "In Progress", variant: "amber" as const, dot: true };
      case "completed":
        return { label: "Completed", variant: "emerald" as const, dot: false };
      case "failed":
        return { label: "Failed", variant: "rose" as const, dot: false };
      default:
        return { label: status, variant: "neutral" as const, dot: false };
    }
  };

  return (
    <div className="space-y-6 max-w-6xl mx-auto page-enter">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div className="space-y-1">
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-text-primary">
            Dashboard
          </h1>
          <p className="text-xs sm:text-sm text-text-secondary">
            Operational status across multi-agent workflows, registered risk exposures, and compliance audits.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => refetch()}
            icon={<RefreshCw className="w-3.5 h-3.5 text-text-muted" aria-hidden="true" />}
          >
            Refresh
          </Button>
          <PermissionGate requiredPermission="workflows:trigger">
            <Button
              variant="primary"
              size="sm"
              onClick={() => navigate("/workflows?launch=true")}
              icon={<PlayCircle className="w-3.5 h-3.5" aria-hidden="true" />}
            >
              New Workflow
            </Button>
          </PermissionGate>
        </div>
      </div>

      {/* SECTION A: Operational Summary */}
      <section aria-label="Operational Summary" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Link
          to="/workflows"
          className="group block rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <Card className="h-full kpi-card hover:border-accent-primary hover:-translate-y-px transition-all duration-200">
            <CardContent className="p-4 space-y-2.5">
              <div className="flex items-center justify-between text-text-secondary">
                <span className="text-xs font-medium tracking-wide">Active Workflows</span>
                <span
                  className="w-2 h-2 rounded-full bg-cyan-400 animate-pulse shadow-[0_0_6px_rgba(32,184,201,0.6)]"
                  aria-hidden="true"
                />
              </div>
              <div className="flex items-baseline gap-2">
                <span className="text-3xl font-bold font-mono text-text-primary stat-number">
                  {workflowsLoading ? <span className="skeleton w-6 h-7 block" /> : activeWorkflows.length}
                </span>
                <span className="text-xs text-text-secondary font-mono">running now</span>
              </div>
              <div className="text-[11px] text-text-secondary flex items-center justify-between pt-1.5 border-t border-border-subtle group-hover:text-accent-primary transition-colors">
                <span>View workflow canvas</span>
                <ArrowRight className="w-3 h-3 transition-transform group-hover:translate-x-1" aria-hidden="true" />
              </div>
            </CardContent>
          </Card>
        </Link>

        <Link
          to="/workflows"
          className="group block rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <Card
            className={`h-full kpi-card transition-all duration-200 hover:-translate-y-px ${
              failedWorkflows.length > 0
                ? "accent-rose hover:border-rose-400/60"
                : "hover:border-border-hover"
            }`}
          >
            <CardContent className="p-4 space-y-2.5">
              <div className="flex items-center justify-between text-text-secondary">
                <span className="text-xs font-medium tracking-wide">Failed Runs</span>
                <AlertTriangle
                  className={`w-3.5 h-3.5 ${failedWorkflows.length > 0 ? "text-rose-500" : "text-text-muted"}`}
                  aria-hidden="true"
                />
              </div>
              <div className="flex items-baseline gap-2">
                <span
                  className={`text-3xl font-bold font-mono stat-number ${
                    failedWorkflows.length > 0 ? "text-rose-600 dark:text-rose-400" : "text-text-primary"
                  }`}
                >
                  {failedWorkflows.length}
                </span>
                <span className="text-xs text-text-secondary font-mono">
                  {failedWorkflows.length === 1 ? "run needs review" : "runs need review"}
                </span>
              </div>
              <div className="text-[11px] text-text-secondary flex items-center justify-between pt-1.5 border-t border-border-subtle group-hover:text-rose-500 transition-colors">
                <span>Inspect failure logs</span>
                <ArrowRight className="w-3 h-3 transition-transform group-hover:translate-x-1" aria-hidden="true" />
              </div>
            </CardContent>
          </Card>
        </Link>

        <Link
          to="/governance?tab=risk"
          className="group block rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <Card
            className={`h-full kpi-card transition-all duration-200 hover:-translate-y-px ${
              criticalRisks.length > 0
                ? "accent-amber hover:border-amber-400/50"
                : "hover:border-accent-primary"
            }`}
          >
            <CardContent className="p-4 space-y-2.5">
              <div className="flex items-center justify-between text-text-secondary">
                <span className="text-xs font-medium tracking-wide">High / Critical Risks</span>
                <ShieldAlert
                  className={`w-3.5 h-3.5 ${criticalRisks.length > 0 ? "text-amber-500" : "text-text-muted"}`}
                  aria-hidden="true"
                />
              </div>
              <div className="flex items-baseline gap-2">
                <span
                  className={`text-3xl font-bold font-mono stat-number ${
                    criticalRisks.length > 0 ? "text-amber-600 dark:text-amber-400" : "text-text-primary"
                  }`}
                >
                  {criticalRisks.length}
                </span>
                <span className="text-xs text-text-secondary font-mono">
                  of {risks.length} total
                </span>
              </div>
              <div className="text-[11px] text-text-secondary flex items-center justify-between pt-1.5 border-t border-border-subtle group-hover:text-accent-primary transition-colors">
                <span>Open 5×5 Matrix</span>
                <ArrowRight className="w-3 h-3 transition-transform group-hover:translate-x-1" aria-hidden="true" />
              </div>
            </CardContent>
          </Card>
        </Link>

        <Link
          to="/governance?tab=audit"
          className="group block rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <Card
            className={`h-full kpi-card transition-all duration-200 hover:-translate-y-px ${
              avgAuditCompletion >= 80
                ? "accent-emerald hover:border-emerald-400/50"
                : "hover:border-accent-primary"
            }`}
          >
            <CardContent className="p-4 space-y-2.5">
              <div className="flex items-center justify-between text-text-secondary">
                <span className="text-xs font-medium tracking-wide">Audit Compliance</span>
                <FileCheck className="w-3.5 h-3.5 text-accent-primary" aria-hidden="true" />
              </div>
              <div className="flex items-baseline gap-2">
                <span className="text-3xl font-bold font-mono text-text-primary stat-number">
                  {avgAuditCompletion}%
                </span>
                <span className="text-xs text-text-secondary font-mono">avg completed</span>
              </div>
              <div className="text-[11px] text-text-secondary flex items-center justify-between pt-1.5 border-t border-border-subtle group-hover:text-accent-primary transition-colors">
                <span>Review checklists</span>
                <ArrowRight className="w-3 h-3 transition-transform group-hover:translate-x-1" aria-hidden="true" />
              </div>
            </CardContent>
          </Card>
        </Link>
      </section>

      {/* SECTION B: Needs Attention */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-500" aria-hidden="true" />
            <CardTitle>Needs Attention</CardTitle>
          </div>
          <span className="text-xs text-text-secondary">
            {attentionItems.length > 0
              ? `${attentionItems.length} operational item${attentionItems.length === 1 ? "" : "s"} requiring review`
              : "All systems healthy"}
          </span>
        </CardHeader>

        <CardContent className="p-0">
          {attentionItems.length === 0 ? (
            <div className="py-8 px-4 text-center space-y-1.5">
              <CheckCircle2 className="w-6 h-6 text-emerald-500 mx-auto" aria-hidden="true" />
              <div className="text-xs font-semibold text-text-primary">
                No open issues requiring attention
              </div>
              <p className="text-xs text-text-secondary max-w-sm mx-auto">
                All active agent workflows are progressing normally, and no unresolved critical risks or blocked audits are pending.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-border-subtle">
              {attentionItems.map((item) => (
                <div
                  key={item.id}
                  className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-surface-hover transition-colors"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <Badge variant={item.badge.variant} size="sm">
                        {item.badge.label}
                      </Badge>
                      <span className="text-xs font-semibold text-text-primary">
                        {item.title}
                      </span>
                    </div>
                    <p className="text-xs text-text-secondary max-w-2xl">
                      {item.description}
                    </p>
                  </div>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={item.onAction}
                    className="shrink-0 self-start sm:self-center"
                  >
                    <span>{item.actionText}</span>
                    <ChevronRight className="w-3.5 h-3.5 ml-1" aria-hidden="true" />
                  </Button>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* SECTION C: Recent Workflow Runs */}
      <Card>
        <CardHeader className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <CardTitle>Recent Workflow Runs</CardTitle>
            <p className="text-xs text-text-secondary mt-0.5">
              Summary of recent executions with status and start time.
            </p>
          </div>
          <Link
            to="/workflows"
            className="text-xs text-accent-primary hover:underline flex items-center gap-1 font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
          >
            <span>All runs in Workflow Monitor</span>
            <ArrowRight className="w-3 h-3" aria-hidden="true" />
          </Link>
        </CardHeader>

        <div className="overflow-x-auto">
          {workflows.length === 0 ? (
            <EmptyState
              icon={<Cpu className="w-5 h-5" aria-hidden="true" />}
              title="No workflow executions recorded"
              description="Launch a multi-agent workflow to observe autonomous execution."
              action={
                <PermissionGate requiredPermission="workflows:trigger">
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={() => navigate("/workflows")}
                    icon={<Plus className="w-3.5 h-3.5" aria-hidden="true" />}
                  >
                    Launch Workflow
                  </Button>
                </PermissionGate>
              }
            />
          ) : (
            <table className="w-full text-left text-xs text-text-secondary">
              <thead className="bg-surface-raised text-text-secondary border-b border-border-subtle font-mono uppercase text-[10px]">
                <tr>
                  <th scope="col" className="px-4 py-2.5">Workflow Name</th>
                  <th scope="col" className="px-4 py-2.5">Status</th>
                  <th scope="col" className="px-4 py-2.5">Start Time</th>
                  <th scope="col" className="px-4 py-2.5">Run Identifier</th>
                  <th scope="col" className="px-4 py-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {workflows.slice(0, 6).map((wf) => {
                  const status = getStatusBadge(wf.status);
                  return (
                    <tr key={wf.id} className="hover:bg-surface-hover transition-colors">
                      <td className="px-4 py-3 text-text-primary font-medium">
                        {getWorkflowTypeLabel(wf.workflow_type)}
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={status.variant} size="sm" dot={status.dot}>
                          {status.label}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-text-secondary font-mono text-[11px]">
                        {new Date(wf.created_at).toLocaleTimeString()}
                      </td>
                      <td className="px-4 py-3 font-mono text-text-secondary text-[11px] truncate max-w-[140px]">
                        {wf.id}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => navigate(`/workflows?id=${wf.id}`)}
                        >
                          Inspect Run
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </Card>

      {/* SECTION D: Real-Time Agent Activity Stream (Requirement 10.1) */}
      <Card>
        <CardHeader className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <CardTitle>Real-Time Agent Activity Stream</CardTitle>
            <p className="text-xs text-text-secondary mt-0.5">
              Aggregated telemetry events from active WebSocket workflow subscriptions.
            </p>
          </div>
          <Link
            to="/activity"
            className="text-xs text-accent-primary hover:underline flex items-center gap-1 font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
          >
            <span>Open Full Telemetry Stream</span>
            <ArrowRight className="w-3 h-3" aria-hidden="true" />
          </Link>
        </CardHeader>
        <CardContent>
          <AgentActivityStream compact maxVisible={10} />
        </CardContent>
      </Card>

      {/* SECTION E: Company Brain Knowledge Search (Team 1a RAG Proxy) */}
      <KnowledgeSearchPanel />
    </div>
  );
};
