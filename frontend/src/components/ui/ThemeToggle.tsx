import React from "react";
import { Sun, Moon, Laptop } from "lucide-react";
import { useThemeStore } from "../../store/theme-store";

export const ThemeToggle: React.FC = () => {
  const { theme, setTheme, resolvedTheme } = useThemeStore();

  const cycleTheme = () => {
    if (theme === "dark") setTheme("light");
    else if (theme === "light") setTheme("system");
    else setTheme("dark");
  };

  const getIcon = () => {
    if (theme === "system") {
      return <Laptop className="w-3.5 h-3.5" />;
    }
    return resolvedTheme === "dark" ? (
      <Moon className="w-3.5 h-3.5" />
    ) : (
      <Sun className="w-3.5 h-3.5" />
    );
  };

  const getLabel = () => {
    if (theme === "system") return "System";
    return resolvedTheme === "dark" ? "Dark" : "Light";
  };

  return (
    <button
      onClick={cycleTheme}
      className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-surface border border-border hover:border-border-hover text-text-secondary hover:text-text-primary text-xs transition-colors"
      title={`Current: ${getLabel()} theme. Click to toggle.`}
      aria-label="Toggle theme"
    >
      {getIcon()}
      <span className="hidden sm:inline font-medium text-[11px]">{getLabel()}</span>
    </button>
  );
};
