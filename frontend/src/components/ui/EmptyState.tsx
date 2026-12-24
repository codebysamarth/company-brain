import React from "react";
import { LucideIcon } from "lucide-react";

export interface EmptyStateProps {
  icon?: LucideIcon | React.ReactNode;
  title: string;
  description: string;
  action?:
    | React.ReactNode
    | {
        label: string;
        onClick: () => void;
      };
  className?: string;
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  icon: Icon,
  title,
  description,
  action,
  className = "",
}) => {
  const renderIcon = () => {
    if (!Icon) return null;
    if (React.isValidElement(Icon)) {
      return Icon;
    }
    const Comp = Icon as LucideIcon;
    return (
      <div className="w-10 h-10 rounded-full bg-surface-elevated flex items-center justify-center text-text-secondary">
        <Comp className="w-5 h-5" />
      </div>
    );
  };

  const renderAction = () => {
    if (!action) return null;
    if (React.isValidElement(action)) {
      return action;
    }
    const act = action as { label: string; onClick: () => void };
    return (
      <button
        onClick={act.onClick}
        className="px-3.5 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-medium shadow-xs hover:bg-primary/90 transition-colors"
      >
        {act.label}
      </button>
    );
  };

  return (
    <div
      className={`p-10 text-center flex flex-col items-center justify-center space-y-3 bg-surface-elevated/30 border border-dashed border-border rounded-xl ${className}`}
    >
      {renderIcon()}
      <div className="space-y-1">
        <h4 className="text-sm font-semibold text-text-primary">{title}</h4>
        <p className="text-xs text-text-secondary max-w-sm mx-auto">{description}</p>
      </div>
      {renderAction()}
    </div>
  );
};
