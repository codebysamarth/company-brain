import { create } from "zustand";
import { persist } from "zustand/middleware";

export type Theme = "dark" | "light" | "system";

interface ThemeState {
  theme: Theme;
  setTheme: (theme: Theme) => void;
  resolvedTheme: "dark" | "light";
}

const getSystemTheme = (): "dark" | "light" => {
  if (typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    return "dark";
  }
  return "light";
};

const applyThemeToDOM = (theme: Theme) => {
  if (typeof document === "undefined") return "dark";

  const resolved = theme === "system" ? getSystemTheme() : theme;
  const root = document.documentElement;

  if (resolved === "dark") {
    root.classList.add("dark");
    root.classList.remove("light");
    root.style.colorScheme = "dark";
  } else {
    root.classList.add("light");
    root.classList.remove("dark");
    root.style.colorScheme = "light";
  }

  return resolved;
};

export const useThemeStore = create<ThemeState>()(
  persist(
    (set) => ({
      theme: "dark",
      resolvedTheme: "dark",
      setTheme: (theme: Theme) => {
        const resolved = applyThemeToDOM(theme);
        set({ theme, resolvedTheme: resolved });
      },
    }),
    {
      name: "company-brain-theme",
      onRehydrateStorage: () => (state) => {
        if (state) {
          state.resolvedTheme = applyThemeToDOM(state.theme);
        }
      },
    }
  )
);

// Initialize on script load
if (typeof window !== "undefined") {
  const saved = localStorage.getItem("company-brain-theme");
  try {
    const parsed = saved ? JSON.parse(saved) : null;
    applyThemeToDOM(parsed?.state?.theme || "dark");
  } catch {
    applyThemeToDOM("dark");
  }
}
