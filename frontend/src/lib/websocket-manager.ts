import { AgentEvent, AgentEventType, ConnectionState } from "../types/websocket";

const USE_MOCK_ENGINE = import.meta.env?.VITE_USE_MOCK_ENGINE === "true";

export const WS_BASE_URL =
  import.meta.env?.VITE_WS_BASE_URL ||
  (USE_MOCK_ENGINE
    ? "ws://127.0.0.1:8000/mock/workflows"
    : "ws://127.0.0.1:8000/api/v1/workflows");

const VALID_EVENT_TYPES = new Set<AgentEventType>([
  "agent_started",
  "agent_completed",
  "tool_invoked",
  "tool_result_received",
  "state_transitioned",
  "workflow_completed",
  "workflow_failed",
]);

function makeSnapshotEventId(raw: Record<string, any>, wfId: string, statusVal: string, node: string): string {
  const marker = raw.updated_at || raw.step_count || raw.created_at;
  if (marker !== undefined && marker !== null) {
    const safeMarker = String(marker).replace(/[^a-zA-Z0-9_-]/g, "").slice(0, 24);
    const safeNode = node.replace(/[^a-zA-Z0-9_-]/g, "").slice(0, 24) || "node";
    return `evt-snap-${wfId}-${statusVal}-${safeNode}-${safeMarker}`;
  }
  return `evt-snap-${wfId}-${statusVal}-${Date.now()}`;
}

export function adaptIncomingAgentEvent(raw: any): AgentEvent | null {
  if (!raw || typeof raw !== "object") return null;

  const workflowId = String(raw.workflow_id || raw.instance_id || raw.id || "");
  const timestamp = String(raw.timestamp || raw.updated_at || raw.created_at || new Date().toISOString());

  // Adapt Team 1b state snapshot payloads instead of discarding running/pending snapshots
  if (!raw.event_type && !raw.type && raw.status) {
    const statusVal = String(raw.status).toLowerCase();
    const rawNode = raw.current_node || raw.agent_role;
    const node = rawNode ? String(rawNode) : "unknown";
    const eventId = String(raw.event_id || makeSnapshotEventId(raw, workflowId, statusVal, node));

    if (statusVal === "completed") {
      return {
        event_id: eventId,
        event_type: "workflow_completed",
        workflow_id: workflowId,
        agent_role: node,
        timestamp,
        payload: {
          final_output: raw.agent_outputs ?? raw.output ?? {},
          snapshot: true,
        },
      };
    }

    if (statusVal === "failed" || statusVal === "cancelled") {
      const payload: Record<string, unknown> = {
        error: raw.error || (statusVal === "cancelled" ? "Workflow cancelled" : "Workflow execution failed"),
        status: statusVal,
        snapshot: true,
      };
      if (rawNode) {
        payload.failed_agent = String(rawNode);
      }
      return {
        event_id: eventId,
        event_type: "workflow_failed",
        workflow_id: workflowId,
        agent_role: node,
        timestamp,
        payload,
      };
    }

    if (statusVal === "running" || statusVal === "in_progress" || statusVal === "pending") {
      if (rawNode) {
        const payload: Record<string, unknown> = {
          agent_id: raw.agent_id || `agent-${node.toLowerCase()}`,
          status: statusVal,
          snapshot: true,
        };
        if (typeof raw.step_count === "number") {
          payload.iteration = raw.step_count;
        }
        if (raw.agent_outputs !== undefined) {
          payload.agent_outputs = raw.agent_outputs;
        }
        return {
          event_id: eventId,
          event_type: "agent_started",
          workflow_id: workflowId,
          agent_role: node,
          timestamp,
          payload,
        };
      }

      return {
        event_id: eventId,
        event_type: "state_transitioned",
        workflow_id: workflowId,
        agent_role: node,
        timestamp,
        payload: {
          from_state: "snapshot",
          to_state: statusVal,
          snapshot: true,
        },
      };
    }

    return null;
  }

  const rawType = raw.event_type || raw.type;
  if (!rawType) return null;

  const normalizedType = String(rawType).toLowerCase();
  const eventType: AgentEventType = VALID_EVENT_TYPES.has(normalizedType as AgentEventType)
    ? (normalizedType as AgentEventType)
    : "state_transitioned";

  const rawPayload = raw.payload ?? raw.data ?? {};
  const payload: Record<string, unknown> =
    rawPayload && typeof rawPayload === "object" && !Array.isArray(rawPayload)
      ? { ...rawPayload }
      : { value: rawPayload };

  const agentRole =
    raw.agent_role ||
    raw.role ||
    raw.agent_name ||
    payload.agent_role ||
    payload.node ||
    payload.step_id ||
    payload.to_node ||
    payload.from_node ||
    "unknown";

  if (eventType === "state_transitioned") {
    payload.from_state = payload.from_state || payload.from_node || "unknown";
    payload.to_state = payload.to_state || payload.to_node || "unknown";
  }

  return {
    event_id: String(raw.event_id || raw.id || `evt-${Date.now()}`),
    event_type: eventType,
    workflow_id: workflowId,
    agent_role: String(agentRole),
    timestamp,
    payload,
  };
}

export interface WebSocketManager {
  connect(workflowId: string, token?: string | null): void;
  disconnect(workflowId: string): void;
  disconnectAll(): void;
  retry(workflowId: string, token?: string | null): void;
  retain(workflowId: string, token?: string | null): void;
  release(workflowId: string): void;
  getState(workflowId: string): ConnectionState;
  getOverallState(): ConnectionState;
  getError(workflowId: string): string | null;
  onEvent(handler: (event: AgentEvent) => void): () => void;
  onStateChange(
    workflowId: string,
    handler: (state: ConnectionState) => void
  ): () => void;
  onAnyStateChange(handler: (state: ConnectionState) => void): () => void;
}

export class WorkflowWebSocketManager implements WebSocketManager {
  private connections: Map<string, WebSocket> = new Map();
  private states: Map<string, ConnectionState> = new Map();
  private errors: Map<string, string | null> = new Map();
  private lastEventIds: Map<string, string> = new Map();
  private reconnectAttempts: Map<string, number> = new Map();
  private reconnectTimers: Map<string, ReturnType<typeof setTimeout>> = new Map();
  private isManuallyClosed: Map<string, boolean> = new Map();
  private retainCounts: Map<string, number> = new Map();
  private eventHandlers: Set<(event: AgentEvent) => void> = new Set();
  private stateChangeHandlers: Map<string, Set<(state: ConnectionState) => void>> =
    new Map();
  private globalStateHandlers: Set<(state: ConnectionState) => void> = new Set();

  private tokenProvider: (() => string | null) | null = null;
  private tokenRefresher: (() => Promise<string | null>) | null = null;
  private authFailureHandler: (() => void) | null = null;

  public readonly MAX_RECONNECT_ATTEMPTS = 5;
  public readonly BACKOFF_BASE_MS = 1000;

  public configureAuthHandlers(opts: {
    tokenProvider?: () => string | null;
    tokenRefresher?: () => Promise<string | null>;
    onAuthFailure?: () => void;
  }): void {
    if (opts.tokenProvider) this.tokenProvider = opts.tokenProvider;
    if (opts.tokenRefresher) this.tokenRefresher = opts.tokenRefresher;
    if (opts.onAuthFailure) this.authFailureHandler = opts.onAuthFailure;
  }

  private setState(workflowId: string, state: ConnectionState) {
    this.states.set(workflowId, state);
    const handlers = this.stateChangeHandlers.get(workflowId);
    if (handlers) {
      handlers.forEach((h) => h(state));
    }
    const overall = this.getOverallState();
    this.globalStateHandlers.forEach((h) => h(overall));
  }

  private clearTimer(workflowId: string) {
    const existingTimer = this.reconnectTimers.get(workflowId);
    if (existingTimer) {
      clearTimeout(existingTimer);
      this.reconnectTimers.delete(workflowId);
    }
  }

  private cleanupSocket(workflowId: string) {
    const existing = this.connections.get(workflowId);
    if (existing) {
      existing.onopen = null;
      existing.onmessage = null;
      existing.onerror = null;
      existing.onclose = null;
      try {
        if (
          existing.readyState === WebSocket.OPEN ||
          existing.readyState === WebSocket.CONNECTING
        ) {
          existing.close(1000, "Client closing connection");
        }
      } catch {
        // ignore close errors
      }
      this.connections.delete(workflowId);
    }
  }

  public retain(workflowId: string, token?: string | null): void {
    if (!workflowId) return;
    const count = this.retainCounts.get(workflowId) ?? 0;
    this.retainCounts.set(workflowId, count + 1);
    const existing = this.connections.get(workflowId);
    const state = this.getState(workflowId);
    if (
      !existing ||
      existing.readyState === WebSocket.CLOSED ||
      existing.readyState === WebSocket.CLOSING
    ) {
      if (state !== "reconnecting") {
        this.connect(workflowId, token);
      }
    }
  }

  public release(workflowId: string): void {
    if (!workflowId) return;
    const count = this.retainCounts.get(workflowId) ?? 0;
    if (count <= 1) {
      this.retainCounts.delete(workflowId);
      this.disconnect(workflowId);
    } else {
      this.retainCounts.set(workflowId, count - 1);
    }
  }

  public retry(workflowId: string, token?: string | null): void {
    if (!workflowId) return;
    this.reconnectAttempts.set(workflowId, 0);
    this.errors.set(workflowId, null);
    this.connect(workflowId, token);
  }

  public connect(workflowId: string, token?: string | null): void {
    if (!workflowId) return;

    this.clearTimer(workflowId);
    this.cleanupSocket(workflowId);
    this.isManuallyClosed.set(workflowId, false);
    this.errors.set(workflowId, null);

    const activeToken = token ?? this.tokenProvider?.() ?? null;
    const params = new URLSearchParams();
    if (activeToken) {
      params.set("token", activeToken);
    }
    const lastId = this.lastEventIds.get(workflowId);
    if (lastId) {
      params.set("last_event_id", lastId);
    }
    const queryString = params.toString();
    const url = queryString
      ? `${WS_BASE_URL}/${workflowId}/events?${queryString}`
      : `${WS_BASE_URL}/${workflowId}/events`;

    try {
      this.setState(workflowId, "reconnecting");
      const ws = new WebSocket(url);

      ws.onopen = () => {
        this.setState(workflowId, "connected");
        this.reconnectAttempts.set(workflowId, 0);
        this.errors.set(workflowId, null);

        // Send last acknowledged event ID for replay if reconnecting
        const replayId = this.lastEventIds.get(workflowId);
        if (replayId && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ last_event_id: replayId }));
        }
      };

      ws.onmessage = (msg: MessageEvent) => {
        try {
          const parsed = JSON.parse(msg.data);
          const event = adaptIncomingAgentEvent(parsed);
          if (!event) return;
          if (!event.workflow_id) {
            event.workflow_id = workflowId;
          }
          if (event.event_id) {
            this.lastEventIds.set(workflowId, event.event_id);
          }
          this.eventHandlers.forEach((handler) => handler(event));
        } catch (e) {
          console.error("Failed to parse WebSocket event message:", e);
        }
      };

      ws.onerror = () => {
        this.errors.set(workflowId, "WebSocket transport error encountered.");
      };

      ws.onclose = (closeEvent: CloseEvent) => {
        if (this.connections.get(workflowId) === ws) {
          this.connections.delete(workflowId);
        }

        if (this.isManuallyClosed.get(workflowId)) {
          this.setState(workflowId, "disconnected");
          return;
        }

        // 1008 Policy Violation -> JWT expired or unauthorized; refresh before retrying
        if (closeEvent?.code === 1008) {
          void this.handleAuthClose(workflowId);
          return;
        }

        this.attemptReconnect(workflowId, activeToken);
      };

      this.connections.set(workflowId, ws);
    } catch {
      this.errors.set(workflowId, "Failed to establish WebSocket connection.");
      this.attemptReconnect(workflowId, activeToken);
    }
  }

  private async handleAuthClose(workflowId: string): Promise<void> {
    if (!this.tokenRefresher) {
      this.errors.set(workflowId, "WebSocket authentication failed or expired.");
      this.setState(workflowId, "disconnected");
      return;
    }

    const attempts = this.reconnectAttempts.get(workflowId) ?? 0;
    if (attempts >= this.MAX_RECONNECT_ATTEMPTS) {
      this.errors.set(workflowId, "WebSocket authentication failed after retries.");
      this.setState(workflowId, "disconnected");
      this.authFailureHandler?.();
      return;
    }

    this.setState(workflowId, "reconnecting");
    try {
      const freshToken = await this.tokenRefresher();
      if (freshToken && !this.isManuallyClosed.get(workflowId)) {
        this.reconnectAttempts.set(workflowId, attempts + 1);
        this.connect(workflowId, freshToken);
        return;
      }
    } catch {
      // fall through to auth failure
    }

    this.errors.set(workflowId, "Session expired while streaming workflow.");
    this.setState(workflowId, "disconnected");
    this.authFailureHandler?.();
  }

  private attemptReconnect(workflowId: string, token?: string | null): void {
    const attempts = this.reconnectAttempts.get(workflowId) ?? 0;
    if (attempts >= this.MAX_RECONNECT_ATTEMPTS) {
      this.errors.set(
        workflowId,
        `Disconnected after ${this.MAX_RECONNECT_ATTEMPTS} reconnect attempts.`
      );
      this.setState(workflowId, "disconnected");
      return;
    }

    this.setState(workflowId, "reconnecting");
    const delay = this.BACKOFF_BASE_MS * Math.pow(2, attempts);
    this.reconnectAttempts.set(workflowId, attempts + 1);

    const timer = setTimeout(() => {
      this.reconnectTimers.delete(workflowId);
      if (this.isManuallyClosed.get(workflowId)) return;
      const latestToken = this.tokenProvider?.() ?? token ?? null;
      this.connect(workflowId, latestToken);
    }, delay);

    this.reconnectTimers.set(workflowId, timer);
  }

  public disconnect(workflowId: string): void {
    this.isManuallyClosed.set(workflowId, true);
    this.clearTimer(workflowId);
    this.cleanupSocket(workflowId);
    this.reconnectAttempts.delete(workflowId);
    this.setState(workflowId, "disconnected");
  }

  public disconnectAll(): void {
    const ids = new Set<string>([
      ...this.connections.keys(),
      ...this.reconnectTimers.keys(),
      ...this.states.keys(),
    ]);
    this.retainCounts.clear();
    ids.forEach((id) => this.disconnect(id));
  }

  public getState(workflowId: string): ConnectionState {
    return this.states.get(workflowId) || "disconnected";
  }

  public getOverallState(): ConnectionState {
    const states = Array.from(this.states.values());
    if (states.some((s) => s === "reconnecting")) return "reconnecting";
    if (states.some((s) => s === "connected")) return "connected";
    return "disconnected";
  }

  public getError(workflowId: string): string | null {
    return this.errors.get(workflowId) ?? null;
  }

  public getLastEventId(workflowId: string): string | undefined {
    return this.lastEventIds.get(workflowId);
  }

  public onEvent(handler: (event: AgentEvent) => void): () => void {
    this.eventHandlers.add(handler);
    return () => {
      this.eventHandlers.delete(handler);
    };
  }

  public onStateChange(
    workflowId: string,
    handler: (state: ConnectionState) => void
  ): () => void {
    if (!this.stateChangeHandlers.has(workflowId)) {
      this.stateChangeHandlers.set(workflowId, new Set());
    }
    const handlers = this.stateChangeHandlers.get(workflowId)!;
    handlers.add(handler);
    return () => {
      handlers.delete(handler);
    };
  }

  public onAnyStateChange(handler: (state: ConnectionState) => void): () => void {
    this.globalStateHandlers.add(handler);
    return () => {
      this.globalStateHandlers.delete(handler);
    };
  }
}

// Singleton manager instance
let wsManagerInstance: WorkflowWebSocketManager | null = null;

export function getWebSocketManager(): WorkflowWebSocketManager {
  if (!wsManagerInstance) {
    wsManagerInstance = new WorkflowWebSocketManager();
  }
  return wsManagerInstance;
}
