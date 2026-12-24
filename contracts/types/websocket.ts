// Contract: WebSocket Real-Time Event Streaming Types (Team 1b Handshake)

export type AgentEventType =
  | "agent_started"
  | "agent_completed"
  | "tool_invoked"
  | "tool_result_received"
  | "state_transitioned"
  | "workflow_completed"
  | "workflow_failed";

export interface AgentStartedPayload {
  agent_id: string;
  iteration: number;
}

export interface AgentCompletedPayload {
  agent_id: string;
  output_summary: string;
  iterations_total: number;
}

export interface ToolInvokedPayload {
  tool_name: string;
  input_parameters: Record<string, unknown>;
}

export interface ToolResultPayload {
  tool_name: string;
  output: unknown;
  duration_ms: number;
}

export interface StateTransitionPayload {
  from_state: string;
  to_state: string;
}

export interface WorkflowCompletedPayload {
  final_output: Record<string, unknown>;
}

export interface WorkflowFailedPayload {
  error: string;
  failed_agent?: string;
}

export type AgentEventPayload =
  | AgentStartedPayload
  | AgentCompletedPayload
  | ToolInvokedPayload
  | ToolResultPayload
  | StateTransitionPayload
  | WorkflowCompletedPayload
  | WorkflowFailedPayload;

export interface AgentEvent {
  event_id: string;
  event_type: AgentEventType;
  workflow_id: string;
  agent_role: string;
  timestamp: string;
  payload: AgentEventPayload;
}

export type ConnectionState = "connected" | "reconnecting" | "disconnected";

export interface ReconnectionReplayMessage {
  last_event_id: string;
}
