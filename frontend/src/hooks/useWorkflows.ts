import { useMutation, useQuery } from "@tanstack/react-query";
import { apiClient } from "../lib/api-client";
import { queryClient } from "../lib/query-client";
import { adaptIncomingAgentEvent } from "../lib/websocket-manager";
import {
  CreateWorkflowRequest,
  WorkflowInstance,
} from "../types/execution";
import { AgentEvent } from "../types/websocket";

const USE_MOCK_ENGINE = import.meta.env?.VITE_USE_MOCK_ENGINE === "true";

export const WORKFLOWS_ENDPOINT = USE_MOCK_ENGINE ? "/mock/workflows" : "/workflows";

export function adaptWorkflowInstance(raw: any): WorkflowInstance {
  const id = String(raw?.id || raw?.workflow_id || raw?.instance_id || "");
  const createdAt = raw?.created_at || new Date().toISOString();
  return {
    id,
    workflow_type: String(raw?.workflow_type || "unknown"),
    status: String(raw?.status || "pending").toLowerCase() as WorkflowInstance["status"],
    created_at: createdAt,
    updated_at: raw?.updated_at || createdAt,
    input_parameters: raw?.input_parameters || {},
    output: raw?.output ?? raw?.agent_outputs ?? null,
  };
}

export async function fetchWorkflowEvents(
  workflowId: string,
  params?: { lastEventId?: string; beforeEventId?: string; limit?: number }
): Promise<AgentEvent[]> {
  const searchParams = new URLSearchParams();
  if (params?.lastEventId) searchParams.set("last_event_id", params.lastEventId);
  if (params?.beforeEventId) searchParams.set("before_event_id", params.beforeEventId);
  if (params?.limit) searchParams.set("limit", String(params.limit));
  const query = searchParams.toString();
  const url = `${WORKFLOWS_ENDPOINT}/${workflowId}/events${query ? `?${query}` : ""}`;
  const resp = await apiClient.get<any[]>(url);
  const rawList = Array.isArray(resp.data) ? resp.data : [];
  return rawList
    .map((item) => adaptIncomingAgentEvent(item))
    .filter((ev): ev is AgentEvent => ev !== null);
}

export function useCreateWorkflow() {
  return useMutation({
    mutationFn: async (req: CreateWorkflowRequest) => {
      const resp = await apiClient.post<WorkflowInstance>(
        WORKFLOWS_ENDPOINT,
        req
      );
      return adaptWorkflowInstance(resp.data);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["workflows"] });
    },
  });
}

export function useWorkflowList() {
  return useQuery({
    queryKey: ["workflows"],
    queryFn: async () => {
      const resp = await apiClient.get<WorkflowInstance[]>(WORKFLOWS_ENDPOINT);
      const items = Array.isArray(resp.data) ? resp.data : [];
      return items.map(adaptWorkflowInstance);
    },
    staleTime: 10_000,
  });
}

export function useWorkflowState(workflowId?: string) {
  return useQuery({
    queryKey: ["workflow", workflowId],
    queryFn: async () => {
      if (!workflowId) return null;
      const resp = await apiClient.get<WorkflowInstance>(
        `${WORKFLOWS_ENDPOINT}/${workflowId}`
      );
      return adaptWorkflowInstance(resp.data);
    },
    enabled: !!workflowId,
    staleTime: 10_000,
    refetchInterval: (query) => {
      const data = query.state.data;
      return data?.status === "running" ? 5_000 : false;
    },
  });
}

export function useCancelWorkflow() {
  return useMutation({
    mutationFn: async (workflowId: string) => {
      const resp = await apiClient.post<WorkflowInstance>(
        `${WORKFLOWS_ENDPOINT}/${workflowId}/cancel`
      );
      return adaptWorkflowInstance(resp.data);
    },
    onSuccess: (_, workflowId) => {
      queryClient.invalidateQueries({ queryKey: ["workflow", workflowId] });
      queryClient.invalidateQueries({ queryKey: ["workflows"] });
    },
  });
}

export function useResumeWorkflow() {
  return useMutation({
    mutationFn: async (workflowId: string) => {
      const resp = await apiClient.post<WorkflowInstance>(
        `${WORKFLOWS_ENDPOINT}/${workflowId}/resume`
      );
      return adaptWorkflowInstance(resp.data);
    },
    onSuccess: (_, workflowId) => {
      queryClient.invalidateQueries({ queryKey: ["workflow", workflowId] });
      queryClient.invalidateQueries({ queryKey: ["workflows"] });
    },
  });
}

export function useRestartWorkflow() {
  return useMutation({
    mutationFn: async (workflowId: string) => {
      const resp = await apiClient.post<WorkflowInstance>(
        `${WORKFLOWS_ENDPOINT}/${workflowId}/restart`
      );
      return adaptWorkflowInstance(resp.data);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["workflows"] });
    },
  });
}
