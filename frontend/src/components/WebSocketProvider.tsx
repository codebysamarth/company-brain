import React, { useEffect, useRef } from "react";
import { useAuthStore } from "../store/auth-store";
import { useSessionStore } from "../store/session-store";
import { useActivityStore } from "../store/activity-store";
import {
  clearAllClientState,
  redirectToLogin,
  refreshAccessToken,
  setOnSessionCleanup,
} from "../lib/api-client";
import { getWebSocketManager } from "../lib/websocket-manager";
import { fetchWorkflowEvents } from "../hooks/useWorkflows";

/**
 * Global WebSocket subscription coordinator.
 * Restores and maintains WebSocket connections for all persisted
 * activeWorkflowSubscriptions across page navigations and browser refreshes,
 * forwarding all events into the ActivityStore buffer.
 */
export const WebSocketProvider: React.FC<{ children: React.ReactNode }> = ({
  children,
}) => {
  const accessToken = useAuthStore((s) => s.accessToken);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const activeSubscriptions = useSessionStore((s) => s.activeWorkflowSubscriptions);
  const addEvent = useActivityStore((s) => s.addEvent);
  const hydrateEvents = useActivityStore((s) => s.hydrateEvents);

  const retainedRef = useRef<Set<string>>(new Set());

  // Configure manager auth callbacks and global event forwarder once
  useEffect(() => {
    const manager = getWebSocketManager();

    manager.configureAuthHandlers({
      tokenProvider: () => useAuthStore.getState().accessToken,
      tokenRefresher: async () => {
        const refreshed = await refreshAccessToken();
        return refreshed.access_token;
      },
      onAuthFailure: () => {
        clearAllClientState();
        redirectToLogin();
      },
    });

    setOnSessionCleanup(() => {
      retainedRef.current.clear();
      manager.disconnectAll();
    });

    const unsubscribeEvents = manager.onEvent((event) => {
      addEvent(event);
    });

    return () => {
      unsubscribeEvents();
      setOnSessionCleanup(null);
      retainedRef.current.forEach((id) => manager.release(id));
      retainedRef.current.clear();
    };
  }, [addEvent]);

  // Reconcile persisted activeWorkflowSubscriptions with retained WebSocket connections
  useEffect(() => {
    const manager = getWebSocketManager();

    if (!isAuthenticated || !accessToken) {
      retainedRef.current.forEach((id) => manager.release(id));
      retainedRef.current.clear();
      return;
    }

    const desired = new Set(activeSubscriptions.filter(Boolean));

    // Release removed subscriptions
    retainedRef.current.forEach((id) => {
      if (!desired.has(id)) {
        manager.release(id);
        retainedRef.current.delete(id);
      }
    });

    // Retain newly added or restored subscriptions and hydrate historical events
    desired.forEach((wfId) => {
      if (!retainedRef.current.has(wfId)) {
        retainedRef.current.add(wfId);
        manager.retain(wfId, accessToken);
        void fetchWorkflowEvents(wfId)
          .then((events) => {
            if (events.length > 0) {
              hydrateEvents(events);
            }
          })
          .catch(() => {
            // Non-fatal; WS connection handles live streaming
          });
      }
    });
  }, [activeSubscriptions, isAuthenticated, accessToken, hydrateEvents]);

  return <>{children}</>;
};
