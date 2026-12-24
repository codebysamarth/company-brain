import { useCallback, useEffect, useState } from "react";
import { useAuthStore } from "../store/auth-store";
import { useActivityStore } from "../store/activity-store";
import { getWebSocketManager } from "../lib/websocket-manager";
import { ConnectionState } from "../types/websocket";
import { fetchWorkflowEvents } from "./useWorkflows";

export function useWorkflowStream(workflowId?: string) {
  const token = useAuthStore((s) => s.accessToken);
  const hydrateEvents = useActivityStore((s) => s.hydrateEvents);
  const [connectionState, setConnectionState] =
    useState<ConnectionState>("disconnected");
  const [connectionError, setConnectionError] = useState<string | null>(null);

  useEffect(() => {
    if (!workflowId || !token) {
      setConnectionState("disconnected");
      setConnectionError(null);
      return;
    }

    const manager = getWebSocketManager();
    setConnectionState(manager.getState(workflowId));
    setConnectionError(manager.getError(workflowId));

    const unsubscribeState = manager.onStateChange(workflowId, (state) => {
      setConnectionState(state);
      setConnectionError(manager.getError(workflowId));
    });

    // Retain the workflow connection cleanly (deduplicated with WebSocketProvider subscriptions)
    manager.retain(workflowId, token);

    // Hydrate current snapshot/history immediately on stream attach
    void fetchWorkflowEvents(workflowId)
      .then((events) => {
        if (events.length > 0) {
          hydrateEvents(events);
        }
      })
      .catch(() => {
        // Non-fatal; WebSocket stream will continue delivering live events
      });

    return () => {
      unsubscribeState();
      manager.release(workflowId);
    };
  }, [workflowId, token, hydrateEvents]);

  const retryConnection = useCallback(() => {
    if (!workflowId || !token) return;
    getWebSocketManager().retry(workflowId, token);
  }, [workflowId, token]);

  return { connectionState, connectionError, retryConnection };
}

export function useOverallConnectionState(): ConnectionState {
  const [state, setState] = useState<ConnectionState>(() =>
    getWebSocketManager().getOverallState()
  );

  useEffect(() => {
    const manager = getWebSocketManager();
    setState(manager.getOverallState());
    return manager.onAnyStateChange((next) => {
      setState(next);
    });
  }, []);

  return state;
}
