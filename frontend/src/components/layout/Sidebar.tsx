import React, { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  LayoutDashboard,
  Cpu,
  ShieldCheck,
  Activity,
  Users,
  ChevronDown,
  ChevronRight,
  ShieldAlert,
  FileCheck2,
  Building2,
  Terminal,
} from "lucide-react";
import { apiClient } from "../../lib/api-client";
import { useOverallConnectionState } from "../../hooks/useWorkflowStream";
import { PermissionGate } from "../PermissionGate";

interface SidebarProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({ collapsed, onToggleCollapse }) => {
  const location = useLocation();
  const [govSubmenuOpen, setGovSubmenuOpen] = useState(true);
  const wsState = useOverallConnectionState();

  const { data: healthData, isError: healthError } = useQuery({
    queryKey: ["integrations", "health"],
    queryFn: async () => {
      const res = await apiClient.get<{
        team_1c?: { status?: string };
        team_1a?: { status?: string };
        team_1b?: { status?: string; live_enabled?: boolean };
      }>("/integrations/health");
      return res.data;
    },
    staleTime: 30_000,
    refetchInterval: 60_000,
  });

  const isActive = (path: string) => {
    if (path === "/" && location.pathname === "/") return true;
    if (path !== "/" && location.pathname.startsWith(path)) return true;
    return false;
  };

  const navLinks = [
    {
      label: "Dashboard",
      path: "/",
      icon: LayoutDashboard,
      badge: null,
      permission: undefined,
    },
    {
      label: "Workflow Monitor",
      path: "/workflows",
      icon: Cpu,
      badge: wsState === "connected" ? "Live" : null,
      permission: "workflows:view" as const,
    },
    {
      label: "Activity Stream",
      path: "/activity",
      icon: Activity,
      badge: null,
      permission: "workflows:view" as const,
    },
  ];

  const govLinks = [
    { label: "Risk Register", tab: "risk", icon: ShieldAlert },
    { label: "Vendor Evaluations", tab: "vendor", icon: Building2 },
    { label: "Audit Checklists", tab: "audit", icon: FileCheck2 },
  ];

  const apiHealthy = !healthError && healthData?.team_1c?.status === "healthy";
  const statusText = healthError
    ? "API Unreachable"
    : apiHealthy
      ? "API Connected"
      : "Checking Status";
  const statusDotClass = healthError
    ? "bg-rose-500"
    : apiHealthy
      ? "bg-emerald-500"
      : "bg-amber-500";

  return (
    <aside
      aria-label="Application Sidebar"
      className={`fixed top-0 left-0 bottom-0 z-40 bg-sidebar border-r border-border flex flex-col transition-all duration-200 select-none ${
        collapsed ? "w-16" : "w-64 shadow-xl lg:shadow-none"
      }`}
    >
      {/* Brand Header */}
      <div className="h-14 px-4 flex items-center justify-between border-b border-border">
        <Link
          to="/"
          className="flex items-center gap-2.5 overflow-hidden rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          aria-label="Company Brain OS Home"
        >
          <div
            className="w-8 h-8 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center text-primary shrink-0"
            aria-hidden="true"
          >
            <Terminal className="w-4 h-4" />
          </div>
          {!collapsed && (
            <div className="flex flex-col truncate">
              <span className="font-semibold text-sm tracking-tight text-text-primary flex items-center gap-1.5">
                Company Brain
                <span className="text-[10px] font-mono px-1 py-0.5 bg-primary/10 text-primary border border-primary/20 rounded">
                  OS
                </span>
              </span>
              <span className="text-[11px] text-text-secondary truncate">
                Multi-Agent Governance
              </span>
            </div>
          )}
        </Link>
      </div>

      {/* Navigation Menu */}
      <nav aria-label="Primary Navigation" className="flex-1 py-4 px-2 space-y-1 overflow-y-auto">
        <div className="px-2 pb-1.5 text-[10px] font-semibold uppercase tracking-widest text-text-secondary">
          {!collapsed ? "Operations" : "Ops"}
        </div>

        {navLinks.map((item) => {
          const Icon = item.icon;
          const active = isActive(item.path);
          const linkNode = (
            <Link
              key={item.path}
              to={item.path}
              title={collapsed ? item.label : undefined}
              aria-label={collapsed ? item.label : undefined}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-3 px-3 py-2 rounded-lg text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                active
                  ? "bg-surface text-primary border-l-2 border-primary shadow-xs"
                  : "text-text-secondary hover:text-text-primary hover:bg-surface/50"
              }`}
            >
              <Icon
                className={`w-4 h-4 shrink-0 ${active ? "text-primary" : "text-text-secondary"}`}
                aria-hidden="true"
              />
              {!collapsed && (
                <div className="flex-1 flex items-center justify-between truncate">
                  <span>{item.label}</span>
                  {item.badge && (
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-primary/10 text-primary border border-primary/20 font-semibold">
                      {item.badge}
                    </span>
                  )}
                </div>
              )}
            </Link>
          );

          return item.permission ? (
            <PermissionGate key={item.path} requiredPermission={item.permission}>
              {linkNode}
            </PermissionGate>
          ) : (
            linkNode
          );
        })}

        {/* Governance Hub Accordion */}
        <PermissionGate requiredPermission="governance:view">
          <div className="pt-3">
            <div className="px-2 pb-1.5 text-[10px] font-semibold uppercase tracking-widest text-text-secondary">
              {!collapsed ? "Compliance & Policy" : "Gov"}
            </div>

            <div
              className={`flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-medium transition-colors ${
                location.pathname.startsWith("/governance")
                  ? "text-primary bg-surface"
                  : "text-text-secondary hover:text-text-primary hover:bg-surface/40"
              }`}
            >
              <Link
                to="/governance"
                title={collapsed ? "Governance Hub" : undefined}
                aria-label={collapsed ? "Governance Hub" : undefined}
                className="flex items-center gap-3 flex-1 min-w-0 truncate hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
              >
                <ShieldCheck className="w-4 h-4 shrink-0 text-primary" aria-hidden="true" />
                {!collapsed && <span className="truncate">Governance Hub</span>}
              </Link>
              {!collapsed && (
                <button
                  type="button"
                  onClick={() => setGovSubmenuOpen((prev) => !prev)}
                  className="p-0.5 rounded text-text-secondary hover:text-text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  aria-label="Toggle Governance Hub submenu"
                  aria-expanded={govSubmenuOpen}
                >
                  {govSubmenuOpen ? (
                    <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
                  ) : (
                    <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                  )}
                </button>
              )}
            </div>

            {!collapsed && govSubmenuOpen && (
              <div className="mt-1 ml-4 pl-3 border-l border-border space-y-1">
                {govLinks.map((sub) => {
                  const SubIcon = sub.icon;
                  const isCurrentTab =
                    location.pathname === "/governance" &&
                    (new URLSearchParams(location.search).get("tab") || "risk") === sub.tab;

                  return (
                    <Link
                      key={sub.tab}
                      to={`/governance?tab=${sub.tab}`}
                      aria-current={isCurrentTab ? "page" : undefined}
                      className={`flex items-center gap-2.5 px-2.5 py-1.5 rounded-md text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                        isCurrentTab
                          ? "text-primary bg-primary/10 font-medium"
                          : "text-text-secondary hover:text-text-primary hover:bg-surface/30"
                      }`}
                    >
                      <SubIcon className="w-3.5 h-3.5 shrink-0 text-text-secondary" aria-hidden="true" />
                      <span className="truncate">{sub.label}</span>
                    </Link>
                  );
                })}
              </div>
            )}
          </div>
        </PermissionGate>

        {/* Administration (Permission Gated) */}
        <PermissionGate requiredPermission={["admin:access", "users:manage"]}>
          <div className="pt-3">
            <div className="px-2 pb-1.5 text-[10px] font-semibold uppercase tracking-widest text-text-secondary">
              {!collapsed ? "Governance Admin" : "Adm"}
            </div>
            <Link
              to="/admin"
              title={collapsed ? "User Management" : undefined}
              aria-label={collapsed ? "User Management" : undefined}
              aria-current={isActive("/admin") ? "page" : undefined}
              className={`flex items-center gap-3 px-3 py-2 rounded-lg text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                isActive("/admin")
                  ? "bg-surface text-primary border-l-2 border-primary shadow-xs"
                  : "text-text-secondary hover:text-text-primary hover:bg-surface/50"
              }`}
            >
              <Users className="w-4 h-4 shrink-0 text-text-secondary" aria-hidden="true" />
              {!collapsed && (
                <div className="flex-1 flex items-center justify-between truncate">
                  <span>User Management</span>
                  <span className="text-[10px] font-mono px-1 py-0.5 bg-purple-500/10 text-purple-700 dark:text-purple-300 border border-purple-500/30 rounded">
                    Admin
                  </span>
                </div>
              )}
            </Link>
          </div>
        </PermissionGate>
      </nav>

      {/* Footer Details (Honest health & WS status) */}
      {!collapsed && (
        <div className="p-3 border-t border-border bg-sidebar/50 text-[11px] space-y-1.5">
          <div className="flex items-center justify-between text-text-secondary">
            <span className="flex items-center gap-1.5">
              <span className={`w-1.5 h-1.5 rounded-full ${statusDotClass}`} aria-hidden="true" />
              <span>{statusText}</span>
            </span>
            <span className="font-mono text-[10px] text-text-secondary">
              WS: {wsState}
            </span>
          </div>
          <div className="text-[10px] text-text-secondary truncate">
            {healthData?.team_1b?.live_enabled ? "Live Execution Mode" : "Local Simulation Mode"}
          </div>
        </div>
      )}

      {collapsed && (
        <button
          type="button"
          onClick={onToggleCollapse}
          className="m-2 p-2 rounded-lg border border-border text-text-secondary hover:text-text-primary hover:bg-surface flex items-center justify-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary lg:hidden"
          aria-label="Expand sidebar"
        >
          <ChevronRight className="w-4 h-4" aria-hidden="true" />
        </button>
      )}
    </aside>
  );
};
