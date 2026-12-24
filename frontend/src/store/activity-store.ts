import { create } from "zustand";
import { AgentEvent } from "../types/websocket";
import {
  ActivityFilters,
  addEventToBuffer,
  appendOlderEventsToBuffer,
  filterEvents,
  MAX_BUFFER_SIZE,
} from "../lib/activity-buffer";

export interface ActivityState {
  events: AgentEvent[];
  filters: ActivityFilters;

  addEvent: (event: AgentEvent) => void;
  hydrateEvents: (events: AgentEvent[]) => void;
  appendOlderEvents: (olderEvents: AgentEvent[]) => void;
  setFilters: (filters: Partial<ActivityFilters>) => void;
  resetFilters: () => void;
  getFilteredEvents: () => AgentEvent[];
  clearEvents: () => void;
}

export const useActivityStore = create<ActivityState>((set, get) => ({
  events: [],
  filters: {},

  addEvent: (event: AgentEvent) => {
    set((state) => ({
      events: addEventToBuffer(state.events, event, MAX_BUFFER_SIZE),
    }));
  },

  hydrateEvents: (incoming: AgentEvent[]) => {
    set((state) => {
      let next = state.events;
      for (const evt of incoming) {
        next = addEventToBuffer(next, evt, MAX_BUFFER_SIZE);
      }
      return { events: next };
    });
  },

  appendOlderEvents: (olderEvents: AgentEvent[]) => {
    set((state) => ({
      events: appendOlderEventsToBuffer(state.events, olderEvents, MAX_BUFFER_SIZE),
    }));
  },

  setFilters: (newFilters: Partial<ActivityFilters>) => {
    set((state) => ({
      filters: {
        ...state.filters,
        ...newFilters,
      },
    }));
  },

  resetFilters: () => {
    set({ filters: {} });
  },

  getFilteredEvents: () => {
    const { events, filters } = get();
    return filterEvents(events, filters);
  },

  clearEvents: () => {
    set({ events: [] });
  },
}));
