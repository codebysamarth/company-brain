import React from "react";
import { ConnectionState } from "../types/websocket";

interface ConnectionStatusIndicatorProps {
  state: ConnectionState;
  showText?: boolean;
  idleLabel?: string;
}

export const ConnectionStatusIndicator: React.FC<ConnectionStatusIndicatorProps> = ({
  state,
  showText = true,
  idleLabel = "Disconnected",
}) => {
  const getStatusConfig = () => {
    switch (state) {
      case "connected":
        return {
          label: "Connected",
          dotClass: "bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.5)]",
          containerClass:
            "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
        };
      case "reconnecting":
        return {
          label: "Reconnecting",
          dotClass: "bg-amber-500 animate-ping",
          containerClass:
            "bg-amber-500/10 text-amber-800 dark:text-amber-300 border-amber-500/30",
        };
      case "disconnected":
      default:
        return {
          label: idleLabel,
          dotClass: idleLabel === "Standby" ? "bg-slate-400" : "bg-rose-500/70",
          containerClass:
            "bg-surface-elevated text-text-secondary border-border",
        };
    }
  };

  const config = getStatusConfig();

  return (
    <div
      role="status"
      aria-live="polite"
      aria-label={`WebSocket connection state: ${config.label}`}
      className={`inline-flex items-center gap-2 px-2.5 py-1 rounded-full text-xs font-mono border transition-colors ${config.containerClass}`}
      title={`WebSocket Status: ${config.label}`}
    >
      <span className={`w-2 h-2 rounded-full ${config.dotClass}`} aria-hidden="true" />
      {showText && <span className="font-medium text-[11px]">{config.label}</span>}
    </div>
  );
};
