import React, { useEffect, useRef, useState } from "react";
import {
  X,
  Brain,
  Wrench,
  Terminal,
  Copy,
  Check,
  ChevronDown,
} from "lucide-react";
import { AgentCardData } from "../ComponentCard";

interface AgentInspectorDrawerProps {
  agent: AgentCardData | null;
  onClose: () => void;
}

export const AgentInspectorDrawer: React.FC<AgentInspectorDrawerProps> = ({
  agent,
  onClose,
}) => {
  const [copiedLog, setCopiedLog] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && agent) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [agent, onClose]);

  useEffect(() => {
    if (agent) {
      // Small timeout ensures component is rendered and layout has settled
      const timer = setTimeout(() => {
        const el = containerRef.current || document.getElementById("agent-inspector-panel");
        if (el) {
          el.focus({ preventScroll: true });
          const headerOffset = 76; // 56px fixed header + 20px buffer
          const elementPosition = el.getBoundingClientRect().top;
          const offsetPosition = elementPosition + window.pageYOffset - headerOffset;

          window.scrollTo({
            top: Math.max(0, offsetPosition),
            behavior: "smooth",
          });
        }
      }, 75);

      return () => clearTimeout(timer);
    }
  }, [agent?.agent_id]);

  if (!agent) return null;

  const copyReasoning = () => {
    navigator.clipboard.writeText(agent.reasoning_log.join("\n"));
    setCopiedLog(true);
    setTimeout(() => setCopiedLog(false), 2000);
  };

  return (
    <section
      id="agent-inspector-panel"
      aria-labelledby="inspector-agent-title"
      tabIndex={-1}
      ref={containerRef}
      className="w-full bg-card border border-border rounded-xl p-5 sm:p-6 shadow-sm space-y-5 scroll-mt-20 focus:outline-none"
    >
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3.5 border-b border-border">
        <div className="flex flex-wrap items-center gap-2 sm:gap-3">
          <div className="flex items-center gap-2">
            <div className="p-1.5 rounded-lg bg-primary/10 text-primary border border-primary/20">
              <Brain className="w-4 h-4" aria-hidden="true" />
            </div>
            <h3 id="inspector-agent-title" className="font-semibold text-sm sm:text-base text-foreground">
              {agent.agent_role.replace(/([A-Z])/g, " $1").trim()}
            </h3>
          </div>

          <span className="font-mono text-xs text-muted-foreground bg-muted/60 px-2 py-0.5 rounded border border-border">
            ID: {agent.agent_id}
          </span>

          <span className="text-xs px-2.5 py-0.5 rounded-full capitalize font-medium bg-primary/10 text-primary border border-primary/20">
            {agent.state.replace("_", " ")}
          </span>
        </div>

        <button
          type="button"
          onClick={onClose}
          aria-label="Close agent inspector"
          className="self-end sm:self-auto p-1.5 rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted transition-colors flex items-center gap-1.5 text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          title="Close Inspector"
        >
          <span>Close Details</span>
          <X className="w-4 h-4" aria-hidden="true" />
        </button>
      </div>

      {/* Main Grid: Left (Metrics + Active Tool) & Right (Thought Trail) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left Column: 5 cols */}
        <div className="lg:col-span-5 space-y-4">
          {/* Quick Metrics */}
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="p-3 bg-muted/30 rounded-lg space-y-1 border border-border">
              <span className="text-[11px] text-muted-foreground">Execution State</span>
              <div className="font-medium text-foreground capitalize">
                {agent.state.replace("_", " ")}
              </div>
            </div>
            <div className="p-3 bg-muted/30 rounded-lg space-y-1 border border-border">
              <span className="text-[11px] text-muted-foreground">Loop Progress</span>
              <div className="font-mono font-medium text-foreground">
                {agent.current_iteration !== undefined && agent.current_iteration !== null
                  ? agent.max_iterations
                    ? `Step ${agent.current_iteration} / ${agent.max_iterations}`
                    : `Step ${agent.current_iteration}`
                  : "Unavailable"}
              </div>
            </div>
          </div>

          {/* Active Tool Execution */}
          {agent.active_tool ? (
            <div className="space-y-2 text-xs">
              <span className="font-semibold text-foreground flex items-center gap-1.5">
                <Wrench className="w-3.5 h-3.5 text-amber-500" aria-hidden="true" />
                <span>Active Tool Execution</span>
              </span>
              <div className="p-3.5 bg-muted/20 rounded-lg space-y-2.5 font-mono text-[11px] border border-border">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-primary">
                    {agent.active_tool.name || "Unknown tool"}
                  </span>
                  <span className="text-muted-foreground">
                    {agent.active_tool.duration_ms !== undefined && agent.active_tool.duration_ms !== null
                      ? `${agent.active_tool.duration_ms}ms`
                      : "Duration unknown"}
                  </span>
                </div>
                {agent.active_tool.input && (
                  <div className="space-y-1">
                    <span className="text-[10px] text-muted-foreground uppercase tracking-wider font-sans">
                      Input Parameters:
                    </span>
                    <pre className="p-2.5 bg-background rounded border border-border text-foreground overflow-x-auto text-[11px]">
                      {JSON.stringify(agent.active_tool.input, null, 2)}
                    </pre>
                  </div>
                )}
                {agent.active_tool.output !== undefined && (
                  <div className="space-y-1">
                    <span className="text-[10px] text-muted-foreground uppercase tracking-wider font-sans">
                      Tool Output:
                    </span>
                    <pre className="p-2.5 bg-background rounded border border-border text-emerald-700 dark:text-emerald-300 overflow-x-auto text-[11px]">
                      {JSON.stringify(agent.active_tool.output, null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="p-4 rounded-lg bg-muted/15 border border-dashed border-border text-center text-xs text-muted-foreground">
              No active tool execution currently recorded.
            </div>
          )}
        </div>

        {/* Right Column: 7 cols */}
        <div className="lg:col-span-7 space-y-2 text-xs">
          <div className="flex items-center justify-between pb-1">
            <span className="font-semibold text-foreground flex items-center gap-1.5">
              <Terminal className="w-3.5 h-3.5 text-primary" aria-hidden="true" />
              <span>Specialist Thought Trail ({agent.reasoning_log.length})</span>
            </span>
            <button
              type="button"
              onClick={copyReasoning}
              className="text-[11px] text-muted-foreground hover:text-foreground flex items-center gap-1 transition-colors px-2 py-0.5 rounded hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              {copiedLog ? (
                <Check className="w-3 h-3 text-emerald-500" aria-hidden="true" />
              ) : (
                <Copy className="w-3 h-3" aria-hidden="true" />
              )}
              <span>{copiedLog ? "Copied" : "Copy Trail"}</span>
            </button>
          </div>

          <div className="p-3 bg-muted/20 rounded-lg border border-border font-mono text-[11px] max-h-72 overflow-y-auto space-y-2">
            {agent.reasoning_log.length === 0 ? (
              <div className="text-center py-8 text-muted-foreground font-sans text-xs">
                No reasoning steps recorded yet for this agent loop.
              </div>
            ) : (
              agent.reasoning_log.map((log, idx) => (
                <div
                  key={idx}
                  className="p-2.5 rounded-md bg-background border border-border/60 text-foreground space-y-1"
                >
                  <div className="text-[10px] text-muted-foreground font-sans font-semibold">
                    Step #{idx + 1}
                  </div>
                  <div className="font-sans leading-relaxed text-xs">{log}</div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </section>
  );
};
