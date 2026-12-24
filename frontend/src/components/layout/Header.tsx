import React, { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Menu, LogOut, ChevronRight } from "lucide-react";
import { useAuthStore } from "../../store/auth-store";
import { useSessionStore } from "../../store/session-store";
import { useOverallConnectionState } from "../../hooks/useWorkflowStream";
import { ConnectionStatusIndicator } from "../ConnectionStatusIndicator";
import { ThemeToggle } from "../ui/ThemeToggle";

interface HeaderProps {
  onToggleSidebar: () => void;
  sidebarCollapsed: boolean;
}

export const Header: React.FC<HeaderProps> = ({
  onToggleSidebar,
  sidebarCollapsed,
}) => {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, isAuthenticated, logout } = useAuthStore();
  const { navigationState } = useSessionStore();
  const overallConnectionState = useOverallConnectionState();
  const [signingOut, setSigningOut] = useState(false);

  const getBreadcrumbs = () => {
    const path = location.pathname;
    if (path === "/") return [{ label: "Operations", path: "/" }, { label: "Dashboard" }];
    if (path.startsWith("/workflows"))
      return [{ label: "Operations", path: "/" }, { label: "Workflow Monitor" }];
    if (path.startsWith("/governance")) {
      const search = new URLSearchParams(location.search);
      const savedTab =
        typeof navigationState?.governanceTab === "string"
          ? navigationState.governanceTab
          : "risk";
      const tab = search.get("tab") || savedTab;
      const tabNames: Record<string, string> = {
        risk: "Risk Register & Matrix",
        vendor: "Vendor Evaluations",
        audit: "Sequential Audit Checklists",
      };
      return [
        { label: "Governance Hub", path: "/governance" },
        { label: tabNames[tab] || "Risk Register" },
      ];
    }
    if (path.startsWith("/activity"))
      return [{ label: "Observability", path: "/activity" }, { label: "Activity Stream" }];
    if (path.startsWith("/admin"))
      return [{ label: "Governance Admin", path: "/admin" }, { label: "User Management" }];
    if (path.startsWith("/login"))
      return [{ label: "Authentication" }, { label: "Sign In" }];
    return [{ label: "Company Brain" }];
  };

  const breadcrumbs = getBreadcrumbs();

  const getRoleStyle = (role?: string) => {
    switch (role) {
      case "administrator":
        return "bg-purple-500/10 text-purple-700 dark:text-purple-300 border-purple-500/30";
      case "operator":
        return "bg-cyan-500/10 text-cyan-700 dark:text-cyan-300 border-cyan-500/30";
      case "viewer":
      default:
        return "bg-muted text-text-secondary border-border";
    }
  };

  const handleLogout = async () => {
    setSigningOut(true);
    try {
      await logout();
    } finally {
      setSigningOut(false);
      navigate("/login", { replace: true });
    }
  };

  return (
    <header
      className={`h-14 fixed top-0 right-0 z-30 bg-surface/95 backdrop-blur-md border-b border-border flex items-center justify-between px-3 sm:px-6 transition-all duration-200 ${
        sidebarCollapsed ? "left-16" : "left-16 lg:left-64"
      }`}
    >
      {/* Left: Sidebar Toggle & Breadcrumbs */}
      <div className="flex items-center gap-2 sm:gap-3 min-w-0">
        <button
          type="button"
          onClick={onToggleSidebar}
          className="p-1.5 rounded-md text-text-secondary hover:text-text-primary hover:bg-surface-elevated focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary transition-colors"
          aria-label={sidebarCollapsed ? "Expand navigation sidebar" : "Collapse navigation sidebar"}
          aria-expanded={!sidebarCollapsed}
        >
          <Menu className="w-4 h-4" aria-hidden="true" />
        </button>

        <nav className="flex items-center gap-1.5 text-xs text-text-secondary min-w-0" aria-label="Breadcrumb">
          {breadcrumbs.map((crumb, idx) => (
            <React.Fragment key={idx}>
              {idx > 0 && (
                <ChevronRight className="w-3.5 h-3.5 text-text-secondary shrink-0" aria-hidden="true" />
              )}
              {crumb.path ? (
                <button
                  type="button"
                  onClick={() => navigate(crumb.path!)}
                  className="hover:text-text-primary transition-colors font-medium truncate max-w-[110px] sm:max-w-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
                >
                  {crumb.label}
                </button>
              ) : (
                <span className="text-text-primary font-semibold truncate max-w-[130px] sm:max-w-none">
                  {crumb.label}
                </span>
              )}
            </React.Fragment>
          ))}
        </nav>
      </div>

      {/* Right: Live Connection State, Theme Toggle, User Identity, Sign Out */}
      <div className="flex items-center gap-2 sm:gap-3 shrink-0">
        <div className="hidden sm:block">
          <ConnectionStatusIndicator
            state={overallConnectionState}
            idleLabel={
              location.pathname.startsWith("/workflows") && location.search.includes("id=")
                ? "Disconnected"
                : "Standby"
            }
          />
        </div>

        <ThemeToggle />

        {isAuthenticated && user ? (
          <div className="flex items-center gap-2">
            <div className="flex items-center gap-2 px-2.5 py-1 rounded-lg bg-surface-elevated border border-border">
              <div
                className="w-5 h-5 rounded-full bg-primary/10 border border-primary/20 flex items-center justify-center text-[10px] font-semibold text-primary font-mono"
                aria-hidden="true"
              >
                {(user.username || user.sub).slice(0, 2).toUpperCase()}
              </div>
              <span className="text-xs font-medium text-text-primary hidden md:inline">
                {user.username || user.sub}
              </span>
              <span
                className={`text-[10px] font-mono font-medium px-1.5 py-0.5 rounded border ${getRoleStyle(
                  user.role
                )}`}
              >
                {user.role}
              </span>
            </div>

            <button
              type="button"
              onClick={handleLogout}
              disabled={signingOut}
              className="p-1.5 rounded-lg text-text-secondary hover:text-rose-600 dark:hover:text-rose-400 hover:bg-rose-500/10 border border-transparent hover:border-rose-500/20 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50"
              aria-label="Sign out"
              title="Sign Out"
            >
              <LogOut className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        ) : (
          <button
            type="button"
            onClick={() => navigate("/login")}
            className="px-3 py-1.5 rounded-md bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-medium transition-colors shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            Sign In
          </button>
        )}
      </div>
    </header>
  );
};
