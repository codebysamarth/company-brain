// Contract: Execution API Client Interfaces (Team 1b Handshake)

export type WorkflowStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "cancelled";

export interface CreateWorkflowRequest {
  workflow_type: string;
  input_parameters: Record<string, unknown>;
}

export interface WorkflowInstance {
  id: string;
  workflow_type: string;
  status: WorkflowStatus;
  created_at: string;
  updated_at: string;
  input_parameters: Record<string, unknown>;
  output?: Record<string, unknown> | null;
}

export interface WorkflowError {
  status_code: number;
  error: string;
  description: string;
}
