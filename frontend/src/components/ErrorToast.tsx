import React from "react";
import { create } from "zustand";
import { AlertCircle, X } from "lucide-react";
import { parseApiError } from "../lib/error-handler";

export interface ToastItem {
  id: string;
  title: string;
  description: string;
  statusCode?: number;
  variant?: "error" | "info";
}

interface ToastState {
  toasts: ToastItem[];
  pushToast: (toast: Omit<ToastItem, "id">) => string;
  dismissToast: (id: string) => void;
  clearToasts: () => void;
}

export const useToastStore = create<ToastState>((set) => ({
  toasts: [],
  pushToast: (toast) => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    set((state) => ({
      toasts: [...state.toasts.slice(-4), { ...toast, id }],
    }));
    if (typeof window !== "undefined") {
      setTimeout(() => {
        set((state) => ({
          toasts: state.toasts.filter((t) => t.id !== id),
        }));
      }, 8000);
    }
    return id;
  },
  dismissToast: (id) =>
    set((state) => ({
      toasts: state.toasts.filter((t) => t.id !== id),
    })),
  clearToasts: () => set({ toasts: [] }),
}));

export function pushErrorToast(error: unknown, contextLabel?: string): void {
  const parsed = parseApiError(error);
  const statusPrefix = parsed.statusCode > 0 ? `HTTP ${parsed.statusCode}` : "Network Error";
  const title = contextLabel ? `${contextLabel} (${statusPrefix})` : `${statusPrefix}: ${parsed.message}`;
  const description =
    contextLabel && parsed.message !== parsed.description
      ? `${parsed.message} — ${parsed.description}`
      : parsed.description || parsed.message;

  useToastStore.getState().pushToast({
    title,
    description,
    statusCode: parsed.statusCode,
    variant: "error",
  });
}

export interface ErrorToastProps {
  toasts?: ToastItem[];
  onDismiss?: (id: string) => void;
}

export const ErrorToast: React.FC<ErrorToastProps> = ({
  toasts: propToasts,
  onDismiss,
}) => {
  const storeToasts = useToastStore((s) => s.toasts);
  const storeDismiss = useToastStore((s) => s.dismissToast);
  const toasts = propToasts ?? storeToasts;
  const dismissToast = onDismiss ?? storeDismiss;

  if (toasts.length === 0) return null;

  return (
    <div
      aria-label="Error notifications"
      className="fixed bottom-4 right-4 z-[60] flex flex-col gap-2.5 max-w-md w-[calc(100%-2rem)] pointer-events-none"
    >
      {toasts.map((toast) => (
        <div
          key={toast.id}
          role="alert"
          aria-live="assertive"
          className="pointer-events-auto rounded-xl border border-rose-500/40 bg-surface shadow-lg p-3.5 text-xs flex items-start gap-2.5 text-rose-800 dark:text-rose-200"
        >
          <AlertCircle className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0 mt-0.5" aria-hidden="true" />
          <div className="flex-1 min-w-0 space-y-0.5">
            <div className="font-semibold text-foreground break-words">{toast.title}</div>
            {toast.description && (
              <p className="text-[11px] text-text-secondary break-words">{toast.description}</p>
            )}
          </div>
          <button
            type="button"
            onClick={() => dismissToast(toast.id)}
            aria-label="Dismiss notification"
            className="p-1 rounded text-text-secondary hover:text-foreground hover:bg-surface-elevated transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <X className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>
      ))}
    </div>
  );
};
