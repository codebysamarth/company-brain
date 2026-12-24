export type AgentEventType =
  | "agent_started"
  | "agent_completed"
  | "tool_invoked"
  | "tool_result_received"
  | "state_transitioned"
  | "workflow_completed"
  | "workflow_failed";

export interface AgentStartedPayload {
  agent_id?: string;
  iteration?: number;
  snapshot?: boolean;
  status?: string;
  agent_outputs?: Record<string, unknown>;
}

export interface AgentCompletedPayload {
  agent_id?: string;
  output_summary?: string;
  iterations_total?: number;
}

export interface ToolInvokedPayload {
  tool_name?: string;
  input_parameters?: Record<string, unknown>;
}

export interface ToolResultPayload {
  tool_name?: string;
  output?: unknown;
  duration_ms?: number;
}

export interface StateTransitionPayload {
  from_state: string;
  to_state: string;
  snapshot?: boolean;
}

export interface WorkflowCompletedPayload {
  final_output: Record<string, unknown>;
  snapshot?: boolean;
}

export interface WorkflowFailedPayload {
  error: string;
  failed_agent?: string;
  status?: string;
  snapshot?: boolean;
}

export type AgentEventPayload =
  | AgentStartedPayload
  | AgentCompletedPayload
  | ToolInvokedPayload
  | ToolResultPayload
  | StateTransitionPayload
  | WorkflowCompletedPayload
  | WorkflowFailedPayload
  | Record<string, unknown>;

export interface AgentEvent {
  event_id: string;
  event_type: AgentEventType;
  workflow_id: string;
  agent_role: string;
  timestamp: string;
  payload: AgentEventPayload;
}

export type ConnectionState = "connected" | "reconnecting" | "disconnected";
