import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Search,
  Trash2,
  Copy,
  Check,
  ChevronDown,
  ChevronRight,
  ArrowDownCircle,
  Info,
} from "lucide-react";
import { useActivityStore } from "../store/activity-store";
import { useSessionStore } from "../store/session-store";
import { useWorkflowList, fetchWorkflowEvents } from "../hooks/useWorkflows";
import { AgentEvent, AgentEventType } from "../types/websocket";
import { MAX_BUFFER_SIZE } from "../lib/activity-buffer";

const ALL_EVENT_TYPES: AgentEventType[] = [
  "agent_started",
  "agent_completed",
  "tool_invoked",
  "tool_result_received",
  "state_transitioned",
  "workflow_completed",
  "workflow_failed",
];

const DEFAULT_PAGE_STEP = 50;

export interface AgentActivityStreamProps {
  compact?: boolean;
  maxVisible?: number;
}

export const AgentActivityStream: React.FC<AgentActivityStreamProps> = ({
  compact = false,
  maxVisible,
}) => {
  const {
    events,
    filters,
    setFilters,
    resetFilters,
    getFilteredEvents,
    appendOlderEvents,
    clearEvents,
  } = useActivityStore();
  const activeSubscriptions = useSessionStore((s) => s.activeWorkflowSubscriptions);
  const { data: workflows = [] } = useWorkflowList();

  const initialStep = maxVisible ?? (compact ? 15 : DEFAULT_PAGE_STEP);
  const [autoScroll, setAutoScroll] = useState<boolean>(false);
  const [searchTerm, setSearchTerm] = useState<string>("");
  const [expandedEvents, setExpandedEvents] = useState<Set<string>>(new Set());
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [visibleCount, setVisibleCount] = useState<number>(initialStep);
  const [loadingOlder, setLoadingOlder] = useState<boolean>(false);
  const [historyBoundaryMessage, setHistoryBoundaryMessage] = useState<string | null>(null);

  const feedContainerRef = useRef<HTMLDivElement | null>(null);
  const loadMoreSentinelRef = useRef<HTMLDivElement | null>(null);

  const runningWorkflows = useMemo(
    () => workflows.filter((w) => w.status === "running"),
    [workflows]
  );

  const workflowOptions = useMemo(() => {
    const ids = new Set<string>();
    events.forEach((e) => e.workflow_id && ids.add(e.workflow_id));
    activeSubscriptions.forEach((id) => id && ids.add(id));
    workflows.forEach((w) => w.id && ids.add(w.id));
    return Array.from(ids);
  }, [events, activeSubscriptions, workflows]);

  const roleOptions = useMemo(() => {
    const roles = new Set<string>();
    events.forEach((e) => e.agent_role && roles.add(e.agent_role));
    return Array.from(roles).sort();
  }, [events]);

  const baseFilteredEvents = getFilteredEvents();
  const displayedAll = useMemo(() => {
    if (!searchTerm.trim()) return baseFilteredEvents;
    const q = searchTerm.toLowerCase();
    return baseFilteredEvents.filter(
      (e) =>
        e.agent_role.toLowerCase().includes(q) ||
        e.event_type.toLowerCase().includes(q) ||
        e.workflow_id.toLowerCase().includes(q) ||
        JSON.stringify(e.payload).toLowerCase().includes(q)
    );
  }, [baseFilteredEvents, searchTerm]);

  const visibleEvents = displayedAll.slice(0, visibleCount);
  const hasMoreInBuffer = visibleCount < displayedAll.length;

  useEffect(() => {
    setVisibleCount(initialStep);
    setHistoryBoundaryMessage(null);
  }, [filters.workflowId, filters.agentRole, filters.eventType, searchTerm, initialStep]);

  useEffect(() => {
    if (autoScroll && feedContainerRef.current) {
      feedContainerRef.current.scrollTop = 0;
    }
  }, [events.length, autoScroll]);

  const handleLoadOlder = useCallback(async () => {
    if (hasMoreInBuffer) {
      setVisibleCount((prev) => Math.min(prev + DEFAULT_PAGE_STEP, displayedAll.length));
      return;
    }

    const targetWorkflowId = filters.workflowId;
    if (!targetWorkflowId) {
      setHistoryBoundaryMessage(
        `End of client buffer (${events.length}/${MAX_BUFFER_SIZE} max events). Select a specific workflow ID to query buffered backend history.`
      );
      return;
    }

    const workflowEvents = events.filter((e) => e.workflow_id === targetWorkflowId);
    const oldest = workflowEvents[workflowEvents.length - 1];
    if (!oldest) {
      setHistoryBoundaryMessage(
        "No older buffered events available for this workflow."
      );
      return;
    }

    setLoadingOlder(true);
    try {
      const older = await fetchWorkflowEvents(targetWorkflowId, {
        beforeEventId: oldest.event_id,
        limit: 100,
      });
      if (older.length === 0) {
        setHistoryBoundaryMessage(
          `Reached history boundary (${MAX_BUFFER_SIZE}-event buffer cap).`
        );
      } else {
        appendOlderEvents(older);
        setVisibleCount((prev) => prev + older.length);
      }
    } catch {
      setHistoryBoundaryMessage(
        "Unable to fetch older events from proxy buffer. Client buffer retains up to 500 most recent events."
      );
    } finally {
      setLoadingOlder(false);
    }
  }, [hasMoreInBuffer, displayedAll.length, filters.workflowId, events, appendOlderEvents]);

  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const sentinel = loadMoreSentinelRef.current;
    if (!sentinel) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting && hasMoreInBuffer) {
          setVisibleCount((prev) => Math.min(prev + DEFAULT_PAGE_STEP, displayedAll.length));
        }
      },
      { threshold: 0.1 }
    );
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [hasMoreInBuffer, displayedAll.length]);

  const toggleExpand = (eventId: string) => {
    setExpandedEvents((prev) => {
      const next = new Set(prev);
      if (next.has(eventId)) next.delete(eventId);
      else next.add(eventId);
      return next;
    });
  };

  const copyPayload = (eventId: string, payload: unknown) => {
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      navigator.clipboard.writeText(JSON.stringify(payload, null, 2));
    }
    setCopiedId(eventId);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const getEventBadge = (type: AgentEventType) => {
    switch (type) {
      case "agent_started":
        return "bg-cyan-500/10 text-cyan-700 dark:text-cyan-300 border-cyan-500/30";
      case "tool_invoked":
        return "bg-amber-500/10 text-amber-800 dark:text-amber-300 border-amber-500/30";
      case "tool_result_received":
        return "bg-purple-500/10 text-purple-700 dark:text-purple-300 border-purple-500/30";
      case "agent_completed":
      case "workflow_completed":
        return "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30";
      case "workflow_failed":
        return "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/30";
      default:
        return "bg-muted text-muted-foreground border-border";
    }
  };

  const getEventDescription = (evt: AgentEvent): string => {
    const p = (evt.payload || {}) as Record<string, any>;
    switch (evt.event_type) {
      case "agent_started":
        if (p.snapshot) {
          return `Active workflow snapshot at node '${evt.agent_role}' (status: ${p.status || "running"})`;
        }
        return p.iteration !== undefined && p.iteration !== null
          ? `Specialist started iteration ${p.iteration}`
          : "Specialist started";
      case "tool_invoked":
        return `Invoked tool: ${p.tool_name || "unknown tool"}`;
      case "tool_result_received": {
        const toolLabel = p.tool_name ? `Tool '${p.tool_name}'` : "Tool";
        return p.duration_ms !== undefined && p.duration_ms !== null
          ? `${toolLabel} completed in ${p.duration_ms}ms`
          : `${toolLabel} completed (duration unavailable)`;
      }
      case "agent_completed":
        return p.output_summary || "Agent completed (no output summary provided)";
      case "state_transitioned":
        return `Transitioned ${p.from_state || "unknown"} → ${p.to_state || "unknown"}`;
      case "workflow_completed":
        return "Workflow completed";
      case "workflow_failed":
        return p.error ? `Workflow failed: ${p.error}` : "Workflow failed";
      default:
        return String(evt.event_type).replace(/_/g, " ");
    }
  };

  return (
    <div className="space-y-4">
      {/* No Active Workflows Placeholder Notice (Requirement 10.6) */}
      {runningWorkflows.length === 0 && (
        <div
          role="status"
          className="p-3.5 rounded-xl bg-surface border border-border text-xs text-text-secondary flex items-center gap-2.5"
        >
          <Info className="w-4 h-4 text-primary shrink-0" aria-hidden="true" />
          <span>
            No active agent operations are currently running. Subscribe to or launch a workflow in Workflow Monitor to stream live events.
          </span>
        </div>
      )}

      {/* Multi-Criteria Filter & Search Bar (Requirement 10.4) */}
      <section
        aria-label="Activity stream filters"
        className="bg-card border border-border rounded-xl p-4 shadow-sm space-y-3"
      >
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
          <div className="relative md:col-span-2">
            <label htmlFor={`activity-search-${compact ? "compact" : "full"}`} className="sr-only">
              Search events
            </label>
            <Search
              className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-2.5"
              aria-hidden="true"
            />
            <input
              id={`activity-search-${compact ? "compact" : "full"}`}
              type="text"
              placeholder="Search payload, agent role, event type, or workflow ID..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full pl-8 pr-3 py-1.5 bg-background border border-border rounded-lg text-xs text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary"
            />
          </div>

          <div>
            <label htmlFor={`filter-workflow-${compact ? "compact" : "full"}`} className="sr-only">
              Filter by workflow instance
            </label>
            <select
              id={`filter-workflow-${compact ? "compact" : "full"}`}
              value={filters.workflowId || ""}
              onChange={(e) => setFilters({ workflowId: e.target.value || undefined })}
              className="w-full px-3 py-1.5 bg-background border border-border rounded-lg text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary font-mono"
            >
              <option value="">All Workflows ({workflowOptions.length})</option>
              {workflowOptions.map((wfId) => (
                <option key={wfId} value={wfId} title={wfId}>
                  Workflow: #{wfId.slice(0, 8)}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor={`filter-role-${compact ? "compact" : "full"}`} className="sr-only">
              Filter by agent role
            </label>
            <select
              id={`filter-role-${compact ? "compact" : "full"}`}
              value={filters.agentRole || ""}
              onChange={(e) => setFilters({ agentRole: e.target.value || undefined })}
              className="w-full px-3 py-1.5 bg-background border border-border rounded-lg text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
            >
              <option value="">All Agent Roles ({roleOptions.length})</option>
              {roleOptions.map((role) => (
                <option key={role} value={role}>
                  Role: {role}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 border-t border-border text-xs">
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by event type">
            <span className="text-muted-foreground font-medium text-[11px] mr-1">
              Event Type:
            </span>
            <button
              type="button"
              onClick={() => setFilters({ eventType: undefined })}
              aria-pressed={!filters.eventType}
              className={`px-2.5 py-1 rounded-full text-[11px] font-medium transition-all border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                !filters.eventType
                  ? "bg-primary/15 text-primary border-primary/40"
                  : "bg-transparent text-muted-foreground border-border hover:text-foreground"
              }`}
            >
              All
            </button>
            {ALL_EVENT_TYPES.map((type) => (
              <button
                key={type}
                type="button"
                onClick={() => setFilters({ eventType: type })}
                aria-pressed={filters.eventType === type}
                className={`px-2.5 py-1 rounded-full text-[11px] font-medium transition-all border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                  filters.eventType === type
                    ? "bg-primary/15 text-primary border-primary/40"
                    : "bg-transparent text-muted-foreground border-border hover:text-foreground"
                }`}
              >
                {type.replace(/_/g, " ")}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-3 shrink-0">
            <label className="flex items-center gap-2 cursor-pointer text-muted-foreground select-none">
              <input
                type="checkbox"
                checked={autoScroll}
                onChange={(e) => setAutoScroll(e.target.checked)}
                className="rounded border-border text-primary focus:ring-primary"
              />
              <span>Pin to newest</span>
            </label>

            <span className="text-muted-foreground">
              Showing <strong>{visibleEvents.length}</strong> of {displayedAll.length}
            </span>

            {!compact && (
              <button
                type="button"
                onClick={() => clearEvents()}
                className="px-2.5 py-1 rounded-lg border border-border hover:bg-muted text-muted-foreground hover:text-foreground text-[11px] font-medium flex items-center gap-1 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                title="Clear buffered events"
              >
                <Trash2 className="w-3 h-3" aria-hidden="true" />
                <span>Clear</span>
              </button>
            )}
          </div>
        </div>
      </section>

      {/* Chronological Event Feed */}
      <section
        aria-label="Agent event stream"
        aria-live="polite"
        ref={feedContainerRef}
        className={`bg-card border border-border rounded-xl overflow-hidden shadow-sm overflow-y-auto ${
          compact ? "max-h-[380px]" : "max-h-[650px]"
        }`}
      >
        <div className="divide-y divide-border">
          {visibleEvents.length === 0 ? (
            <div className="py-12 text-center space-y-3 px-4">
              <div className="space-y-1">
                <p className="text-sm font-medium text-text-primary">
                  {events.length === 0
                    ? "No agent events recorded yet"
                    : "No events match your active filters"}
                </p>
                <p className="text-xs text-muted-foreground max-w-sm mx-auto">
                  {events.length === 0
                    ? "Start or subscribe to a workflow in Workflow Monitor to capture live agent telemetry."
                    : "Adjust workflow, agent role, event type, or search criteria."}
                </p>
              </div>
              {(filters.eventType || filters.workflowId || filters.agentRole || searchTerm) && (
                <button
                  type="button"
                  onClick={() => {
                    resetFilters();
                    setSearchTerm("");
                  }}
                  className="text-primary hover:underline font-medium text-xs px-3 py-1.5 rounded-lg border border-primary/30 hover:bg-primary/5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  Reset all filters
                </button>
              )}
            </div>
          ) : (
            visibleEvents.map((evt) => {
              const isExpanded = expandedEvents.has(evt.event_id);
              const description = getEventDescription(evt);

              return (
                <article
                  key={evt.event_id}
                  className="p-3.5 hover:bg-muted/30 transition-colors text-xs space-y-1.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => toggleExpand(evt.event_id)}
                        aria-expanded={isExpanded}
                        aria-label={isExpanded ? "Collapse event payload" : "Expand event payload"}
                        className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-muted transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                      >
                        {isExpanded ? (
                          <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
                        ) : (
                          <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                        )}
                      </button>

                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[11px] font-medium border ${getEventBadge(
                          evt.event_type
                        )}`}
                      >
                        {evt.event_type.replace(/_/g, " ")}
                      </span>

                      <span className="font-semibold text-foreground">{evt.agent_role}</span>

                      <span
                        className="font-mono text-muted-foreground text-[11px]"
                        title={evt.workflow_id || "unknown-workflow"}
                      >
                        [{evt.workflow_id ? `#${evt.workflow_id.slice(0, 8)}` : "unknown-workflow"}]
                      </span>
                    </div>

                    <div className="flex items-center gap-3 text-muted-foreground font-mono text-[11px]">
                      <time dateTime={evt.timestamp}>
                        {new Date(evt.timestamp).toLocaleTimeString()}
                      </time>
                      <button
                        type="button"
                        onClick={() => copyPayload(evt.event_id, evt.payload)}
                        aria-label={`Copy JSON payload for event ${evt.event_id}`}
                        className="p-1 rounded hover:bg-muted hover:text-foreground transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                        title="Copy JSON Payload"
                      >
                        {copiedId === evt.event_id ? (
                          <Check className="w-3.5 h-3.5 text-emerald-500" aria-hidden="true" />
                        ) : (
                          <Copy className="w-3.5 h-3.5" aria-hidden="true" />
                        )}
                      </button>
                    </div>
                  </div>

                  <div className="pl-7 text-foreground font-medium">{description}</div>

                  {isExpanded && (
                    <div className="pl-7 pt-1">
                      <div className="p-3 bg-muted/40 rounded-lg border border-border font-mono text-[11px] text-foreground overflow-x-auto">
                        <pre>{JSON.stringify(evt.payload, null, 2)}</pre>
                      </div>
                    </div>
                  )}
                </article>
              );
            })
          )}
        </div>

        {/* Scroll-to-load Sentinel & Explicit Older-Event Loader */}
        {displayedAll.length > 0 && (
          <div
            ref={loadMoreSentinelRef}
            className="p-3.5 border-t border-border bg-muted/20 flex flex-col sm:flex-row items-center justify-between gap-2 text-xs"
          >
            <span className="text-muted-foreground">
              {historyBoundaryMessage ||
                (hasMoreInBuffer
                  ? `${displayedAll.length - visibleEvents.length} older event(s) in client buffer`
                  : `Showing all ${displayedAll.length} matching buffered event(s) (cap: ${MAX_BUFFER_SIZE})`)}
            </span>
            <button
              type="button"
              onClick={handleLoadOlder}
              disabled={loadingOlder}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border bg-surface hover:bg-surface-hover text-foreground font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50"
            >
              <ArrowDownCircle className="w-3.5 h-3.5" aria-hidden="true" />
              <span>
                {loadingOlder
                  ? "Loading..."
                  : hasMoreInBuffer
                    ? "Load Older Buffered Events"
                    : "Check Older History"}
              </span>
            </button>
          </div>
        )}
      </section>
    </div>
  );
};
