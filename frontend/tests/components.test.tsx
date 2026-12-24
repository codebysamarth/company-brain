import React from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ComponentCard, AgentCardData } from "../src/components/ComponentCard";
import { ComponentCardGrid } from "../src/components/ComponentCardGrid";
import { ErrorToast, pushErrorToast, useToastStore } from "../src/components/ErrorToast";
import { AgentActivityStream } from "../src/components/AgentActivityStream";
import { Badge } from "../src/components/ui/Badge";
import { Button } from "../src/components/ui/Button";
import { getAvailableWorkflowTypes } from "../src/components/workflow/WorkflowLauncherModal";
import { RiskRegisterView } from "../src/components/governance/RiskRegisterView";
import { KnowledgeSearchPanel } from "../src/components/KnowledgeSearchPanel";
import {
  getInitialAgentsForWorkflow,
  hydrateCompletedWorkflowAgents,
} from "../src/pages/WorkflowPage";
import { useActivityStore } from "../src/store/activity-store";
import { useAuthStore } from "../src/store/auth-store";

function withQueryClient(node: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return React.createElement(QueryClientProvider, { client }, node);
}

describe("UI components and accessibility", () => {
  beforeEach(() => {
    useToastStore.getState().clearToasts();
    useActivityStore.getState().clearEvents();
    useAuthStore.getState().clearAuth();
  });

  it("renders ComponentCard and ComponentCardGrid with loop-back topology edges", () => {
    const agents: AgentCardData[] = [
      {
        agent_id: "agent-research-01",
        agent_role: "research",
        state: "completed",
        current_iteration: 2,
        output_summary: "Found 3 approved vendors",
        reasoning_log: ["Queried Team 1a search", "Ranked quotes"],
        last_updated: "10:00:00",
      },
      {
        agent_id: "agent-analysis-01",
        agent_role: "analysis",
        state: "active",
        current_iteration: 1,
        active_tool: { name: "cost_compare", duration_ms: 42 },
        reasoning_log: ["Analyzing unit pricing"],
        last_updated: "10:00:05",
      },
    ];

    const cardHtml = renderToStaticMarkup(React.createElement(ComponentCard, { data: agents[0] }));
    expect(cardHtml).toContain("Found 3 approved vendors");
    expect(cardHtml).toContain("Reasoning Trace (2)");

    const gridHtml = renderToStaticMarkup(
      React.createElement(ComponentCardGrid, {
        agents,
        workflowType: "procurement_justification",
      })
    );
    expect(gridHtml).toContain("Conditional loop-back edges");
    expect(gridHtml).toContain("analysis → research");
  });

  it("renders ErrorToast alert with HTTP status and description", () => {
    pushErrorToast(new Error("Upstream timeout"), "Workflow action");
    const html = renderToStaticMarkup(
      React.createElement(ErrorToast, { toasts: useToastStore.getState().toasts })
    );
    expect(html).toContain('role="alert"');
    expect(html).toContain("HTTP 500");
    expect(html).toContain("Upstream timeout");
  });

  it("renders AgentActivityStream with aria-live and buffered events", () => {
    useActivityStore.getState().addEvent({
      event_id: "evt-ui-1",
      event_type: "agent_completed",
      workflow_id: "wf-ui",
      agent_role: "compliance",
      timestamp: "2026-12-03T08:00:00Z",
      payload: { output_summary: "Compliance verified" },
    });

    const html = renderToStaticMarkup(
      withQueryClient(React.createElement(AgentActivityStream, { compact: true }))
    );
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain("Compliance verified");
    expect(html).toContain("No active agent operations are currently running");
  });

  it("exposes only Team 1b canonical workflow types when not in mock mode", () => {
    const liveTypes = getAvailableWorkflowTypes(false).map((t) => t.id);
    expect(liveTypes).toEqual([
      "procurement_justification",
      "vendor_onboarding",
      "invoice_verification",
      "prompt_regression_test",
    ]);

    const mockTypes = getAvailableWorkflowTypes(true).map((t) => t.id);
    expect(mockTypes).toContain("risk_assessment");
    expect(mockTypes).toContain("audit_compliance");
  });

  it("renders RiskRegisterView with status filter and 5x5 grid", () => {
    const html = renderToStaticMarkup(withQueryClient(React.createElement(RiskRegisterView)));
    expect(html).toContain('role="grid"');
    expect(html).toContain('id="risk-status-filter"');
    expect(html).toContain("All Workflow Types");
  });

  it("uses WCAG AA light-mode contrast classes in Badge and Button", () => {
    const badgeHtml = renderToStaticMarkup(
      React.createElement(Badge, { variant: "amber" }, "Pending")
    );
    expect(badgeHtml).toContain("text-amber-800");

    const btnHtml = renderToStaticMarkup(
      React.createElement(Button, { variant: "danger" }, "Delete")
    );
    expect(btnHtml).toContain("text-rose-700");
  });

  it("aligns KnowledgeSearchPanel filters and rendering with Team 1a SearchResponse schema", () => {
    const html = renderToStaticMarkup(
      React.createElement(KnowledgeSearchPanel, {
        initialResponse: {
          total_count: 1,
          results: [
            {
              chunk_text: "Approved vendor policy requires ISO 27001 certification.",
              relevance_score: 0.912,
              document_id: "doc-iso-01",
              chunk_index: 0,
              total_chunks: 4,
              modality: "image_derived",
              source_metadata: {
                title: "Vendor Compliance Handbook",
                source_type: "wiki",
                source_document_id: "wiki-101",
                author: "compliance-team",
                timestamp: "2026-12-01T10:00:00Z",
              },
            },
          ],
        },
      })
    );

    // Team 1a SourceType and ContentModality filter options
    expect(html).toContain('value="email"');
    expect(html).toContain('value="messaging"');
    expect(html).toContain('value="ticketing"');
    expect(html).toContain('value="wiki"');
    expect(html).toContain('value="text"');
    expect(html).toContain('value="image_derived"');
    expect(html).not.toContain('value="pdf"');
    expect(html).not.toContain('value="table"');

    // Team 1a SearchResponse fields rendered
    expect(html).toContain("1 knowledge chunk returned");
    expect(html).toContain("Vendor Compliance Handbook");
    expect(html).toContain("Approved vendor policy requires ISO 27001 certification.");
    expect(html).toContain("score: 0.912");
    expect(html).toContain("wiki");
    expect(html).toContain("image_derived");
    expect(html).toContain("chunk 1/4");
  });

  it("orders vendor_onboarding agents, loop-back edge, and compliance_check hydration", () => {
    const agents = getInitialAgentsForWorkflow("vendor_onboarding");
    expect(agents.map((a) => a.agent_role)).toEqual([
      "compliance",
      "document_verification",
      "approval_routing",
    ]);

    const hydrated = hydrateCompletedWorkflowAgents(
      agents,
      {
        compliance_check: { compliance_status: "passed" },
        document_verification: { verified_documents: ["w9"] },
        approval_routing: { approval_chain: ["cfo"] },
      },
      "2026-12-03T08:00:00Z"
    );
    expect(hydrated[0].state).toBe("completed");
    expect(hydrated[0].reasoning_log[0]).toContain("passed");

    const gridHtml = renderToStaticMarkup(
      React.createElement(ComponentCardGrid, {
        agents,
        workflowType: "vendor_onboarding",
      })
    );
    expect(gridHtml).toContain("document_verification → compliance (non_compliant loop-back)");
  });
});
