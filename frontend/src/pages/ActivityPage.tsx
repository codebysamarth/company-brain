import React from "react";
import { Trash2, Radio } from "lucide-react";
import { useActivityStore } from "../store/activity-store";
import { useSessionStore } from "../store/session-store";
import { useOverallConnectionState } from "../hooks/useWorkflowStream";
import { MAX_BUFFER_SIZE } from "../lib/activity-buffer";
import { ConnectionStatusIndicator } from "../components/ConnectionStatusIndicator";
import { AgentActivityStream } from "../components/AgentActivityStream";

export const ActivityPage: React.FC = () => {
  const { events, clearEvents } = useActivityStore();
  const activeSubscriptions = useSessionStore((s) => s.activeWorkflowSubscriptions);
  const overallConnectionState = useOverallConnectionState();

  return (
    <div className="space-y-6 page-enter">
      {/* Header with Real Connection State */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground flex items-center gap-2">
            <Radio className="w-5 h-5 text-primary" aria-hidden="true" />
            <span>Activity Stream &amp; Telemetry</span>
          </h1>
          <p className="text-xs sm:text-sm text-muted-foreground mt-1">
            Aggregated real-time event feed across all active workflow subscriptions ({activeSubscriptions.length} subscribed).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 bg-card px-3 py-1.5 rounded-lg border border-border text-xs">
            <span className="text-muted-foreground">Stream:</span>
            <ConnectionStatusIndicator state={overallConnectionState} />
          </div>

          <span className="text-xs font-mono px-2.5 py-1.5 rounded-lg bg-card border border-border text-muted-foreground">
            Buffered: {events.length} / {MAX_BUFFER_SIZE} max
          </span>

          <button
            type="button"
            onClick={() => clearEvents()}
            className="px-3 py-1.5 rounded-lg border border-border hover:bg-muted text-muted-foreground hover:text-foreground text-xs font-medium flex items-center gap-1.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            title="Clear buffered events"
          >
            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Clear Feed</span>
          </button>
        </div>
      </div>

      <AgentActivityStream />
    </div>
  );
};
