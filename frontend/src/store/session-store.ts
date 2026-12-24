import { create } from "zustand";
import { createJSONStorage, persist, StateStorage } from "zustand/middleware";

const memoryStorageMap = new Map<string, string>();

const safeLocalStorage: StateStorage = {
  getItem: (name: string): string | null => {
    if (typeof window !== "undefined" && window.localStorage) {
      try {
        return window.localStorage.getItem(name);
      } catch {
        return memoryStorageMap.get(name) ?? null;
      }
    }
    return memoryStorageMap.get(name) ?? null;
  },
  setItem: (name: string, value: string): void => {
    if (typeof window !== "undefined" && window.localStorage) {
      try {
        window.localStorage.setItem(name, value);
        return;
      } catch {
        // fall back
      }
    }
    memoryStorageMap.set(name, value);
  },
  removeItem: (name: string): void => {
    if (typeof window !== "undefined" && window.localStorage) {
      try {
        window.localStorage.removeItem(name);
      } catch {
        // ignore
      }
    }
    memoryStorageMap.delete(name);
  },
};

export interface SessionState {
  navigationState: Record<string, unknown>;
  unsavedFormData: Record<string, unknown>;
  activeWorkflowSubscriptions: string[];

  setNavigationState: (key: string, value: unknown) => void;
  setFormData: (formId: string, data: unknown) => void;
  getFormData: <T>(formId: string) => T | null;
  clearFormData: (formId: string) => void;
  addWorkflowSubscription: (workflowId: string) => void;
  removeWorkflowSubscription: (workflowId: string) => void;
  clearSession: () => void;
}

export const useSessionStore = create<SessionState>()(
  persist(
    (set, get) => ({
      navigationState: {},
      unsavedFormData: {},
      activeWorkflowSubscriptions: [],

      setNavigationState: (key: string, value: unknown) => {
        set((state) => {
          if (state.navigationState[key] === value) return state;
          return {
            navigationState: {
              ...state.navigationState,
              [key]: value,
            },
          };
        });
      },

      setFormData: (formId: string, data: unknown) => {
        set((state) => ({
          unsavedFormData: {
            ...state.unsavedFormData,
            [formId]: data,
          },
        }));
      },

      getFormData: <T>(formId: string): T | null => {
        const data = get().unsavedFormData[formId];
        return (data as T) ?? null;
      },

      clearFormData: (formId: string) => {
        set((state) => {
          const updated = { ...state.unsavedFormData };
          delete updated[formId];
          return { unsavedFormData: updated };
        });
      },

      addWorkflowSubscription: (workflowId: string) => {
        set((state) => {
          if (!workflowId || state.activeWorkflowSubscriptions.includes(workflowId)) {
            return state;
          }
          return {
            activeWorkflowSubscriptions: [...state.activeWorkflowSubscriptions, workflowId],
          };
        });
      },

      removeWorkflowSubscription: (workflowId: string) => {
        set((state) => ({
          activeWorkflowSubscriptions: state.activeWorkflowSubscriptions.filter(
            (id) => id !== workflowId
          ),
        }));
      },

      clearSession: () => {
        set({
          navigationState: {},
          unsavedFormData: {},
          activeWorkflowSubscriptions: [],
        });
        safeLocalStorage.removeItem("session-storage");
      },
    }),
    {
      name: "session-storage",
      storage: createJSONStorage(() => safeLocalStorage),
      partialize: (state) => ({
        navigationState: state.navigationState,
        unsavedFormData: state.unsavedFormData,
        activeWorkflowSubscriptions: state.activeWorkflowSubscriptions,
      }),
    }
  )
);
