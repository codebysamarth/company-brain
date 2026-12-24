import React from "react";
import { ArrowDown, ArrowRight, RotateCcw } from "lucide-react";
import { ComponentCard, AgentCardData } from "./ComponentCard";

interface LoopBackEdge {
  from: string;
  to: string;
  condition: string;
}

const WORKFLOW_LOOP_EDGES: Record<string, LoopBackEdge[]> = {
  procurement_justification: [
    { from: "analysis", to: "research", condition: "missing_data loop-back" },
  ],
  vendor_onboarding: [
    { from: "document_verification", to: "compliance", condition: "non_compliant loop-back" },
  ],
  invoice_verification: [
    { from: "cross_referencing", to: "data_extraction", condition: "missing_fields loop-back" },
    { from: "anomaly_detection", to: "cross_referencing", condition: "recheck loop-back" },
  ],
  prompt_regression_test: [
    { from: "comparison", to: "test_generation", condition: "insufficient_cases loop-back" },
  ],
};

interface ComponentCardGridProps {
  agents: AgentCardData[];
  workflowType?: string;
  selectedAgentId?: string | null;
  onSelectAgent?: (agent: AgentCardData) => void;
}

export const ComponentCardGrid: React.FC<ComponentCardGridProps> = ({
  agents,
  workflowType,
  selectedAgentId,
  onSelectAgent,
}) => {
  const loopEdges = workflowType ? WORKFLOW_LOOP_EDGES[workflowType] || [] : [];

  return (
    <section aria-label="Specialist Agent Topology" className="space-y-3">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 text-xs text-muted-foreground">
        <span className="font-medium text-foreground">
          Specialist Agents &amp; Graph Topology ({agents.length})
        </span>
        <span className="text-[11px]">
          Forward execution flow with conditional loop-back edges
        </span>
      </div>

      {/* Execution flow strip showing graph topology direction & loop-back edges (Requirement 6.7) */}
      {agents.length > 1 && (
        <div className="p-2.5 rounded-lg bg-muted/30 border border-border space-y-2">
          <ol
            aria-label="Workflow agent graph flow"
            className="flex flex-wrap items-center gap-2 text-[11px] font-mono"
          >
            {agents.map((agent, idx) => (
              <React.Fragment key={agent.agent_id}>
                <li className="px-2 py-0.5 rounded bg-surface border border-border text-foreground">
                  {idx + 1}. {agent.agent_role} ({agent.state.replace("_", " ")})
                </li>
                {idx < agents.length - 1 && (
                  <li aria-hidden="true" className="text-primary flex items-center">
                    <ArrowRight className="w-3.5 h-3.5 hidden sm:inline" />
                    <ArrowDown className="w-3.5 h-3.5 sm:hidden" />
                  </li>
                )}
              </React.Fragment>
            ))}
          </ol>

          {loopEdges.length > 0 && (
            <div
              aria-label="Conditional loop-back edges"
              className="flex flex-wrap items-center gap-2 pt-1.5 border-t border-border/60 text-[11px] font-mono text-amber-800 dark:text-amber-300"
            >
              {loopEdges.map((edge) => (
                <span
                  key={`${edge.from}-${edge.to}`}
                  className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-amber-500/10 border border-amber-500/30"
                >
                  <RotateCcw className="w-3 h-3" aria-hidden="true" />
                  <span>
                    {edge.from} → {edge.to} ({edge.condition})
                  </span>
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Responsive Grid: 1 col tablet (768px), 2 cols laptop (1024px+), 3 cols desktop (1536px+/1920px+) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 2xl:grid-cols-3 gap-4">
        {agents.map((agent) => (
          <ComponentCard
            key={agent.agent_id}
            data={agent}
            isSelected={selectedAgentId === agent.agent_id}
            onSelect={() => onSelectAgent?.(agent)}
          />
        ))}
      </div>
    </section>
  );
};
