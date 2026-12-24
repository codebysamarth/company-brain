import { AgentEvent, AgentEventType } from "../types/websocket";

export const MAX_BUFFER_SIZE = 500;

export interface ActivityFilters {
  workflowId?: string;
  agentRole?: string;
  eventType?: AgentEventType;
}

export function addEventToBuffer(
  buffer: AgentEvent[],
  event: AgentEvent,
  maxSize: number = MAX_BUFFER_SIZE
): AgentEvent[] {
  if (buffer.some((existing) => existing.event_id === event.event_id)) {
    return buffer;
  }
  // Prepend new event to the front of the list (newest first)
  const updated = [event, ...buffer];
  if (updated.length > maxSize) {
    return updated.slice(0, maxSize);
  }
  return updated;
}

export function appendOlderEventsToBuffer(
  buffer: AgentEvent[],
  olderEvents: AgentEvent[],
  maxSize: number = MAX_BUFFER_SIZE
): AgentEvent[] {
  const existingIds = new Set(buffer.map((e) => e.event_id));
  const uniqueOlder = olderEvents.filter((e) => !existingIds.has(e.event_id));
  if (uniqueOlder.length === 0) return buffer;
  const combined = [...buffer, ...uniqueOlder];
  if (combined.length > maxSize) {
    return combined.slice(0, maxSize);
  }
  return combined;
}

export function filterEvents(
  events: AgentEvent[],
  filters: ActivityFilters
): AgentEvent[] {
  return events.filter((event) => {
    if (filters.workflowId && event.workflow_id !== filters.workflowId) {
      return false;
    }
    if (filters.agentRole && event.agent_role !== filters.agentRole) {
      return false;
    }
    if (filters.eventType && event.event_type !== filters.eventType) {
      return false;
    }
    return true;
  });
}
