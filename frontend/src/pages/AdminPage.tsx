import React, { useEffect, useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import {
  Users,
  UserPlus,
  AlertCircle,
  X,
  Lock,
  ChevronDown,
  ChevronRight,
} from "lucide-react";
import { apiClient } from "../lib/api-client";
import { queryClient } from "../lib/query-client";
import { useAuthStore } from "../store/auth-store";
import { hasRequiredAccess, PermissionGate } from "../components/PermissionGate";
import { UserResponse, UserRole } from "../types/auth";
import { parseApiError } from "../lib/error-handler";
import { pushErrorToast } from "../components/ErrorToast";

export const AdminPage: React.FC = () => {
  const { user, isAuthenticated } = useAuthStore();
  const canManageUsers = hasRequiredAccess(user, isAuthenticated, [
    "admin:access",
    "users:manage",
  ]);
  const canAssignRoles = hasRequiredAccess(user, isAuthenticated, "roles:assign");

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [newUsername, setNewUsername] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<UserRole>("operator");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [expandedUserGrants, setExpandedUserGrants] = useState<Set<string>>(new Set());

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isModalOpen) {
        setIsModalOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isModalOpen]);

  const { data: users = [] } = useQuery({
    queryKey: ["admin", "users"],
    queryFn: async () => {
      const res = await apiClient.get<UserResponse[]>("/admin/users");
      return res.data;
    },
    enabled: canManageUsers,
    staleTime: 10_000,
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      const res = await apiClient.post<UserResponse>("/admin/users", {
        username: newUsername.trim(),
        password: newPassword,
        role: newRole,
      });
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      setIsModalOpen(false);
      setNewUsername("");
      setNewPassword("");
      setErrorMessage(null);
    },
    onError: (err: unknown) => {
      const parsed = parseApiError(err);
      setErrorMessage(parsed.message || "Failed to create user account");
    },
  });

  const updateRoleMutation = useMutation({
    mutationFn: async ({ userId, role }: { userId: string; role: UserRole }) => {
      const res = await apiClient.put<UserResponse>(`/admin/users/${userId}/role`, {
        role,
      });
      return res.data;
    },
    onSuccess: () => {
      setErrorMessage(null);
      queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
    },
    onError: (err: unknown) => {
      const parsed = parseApiError(err);
      setErrorMessage(`HTTP ${parsed.statusCode}: ${parsed.message}`);
      pushErrorToast(err, "Failed to update user role");
    },
  });

  const handleCreateUser = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newUsername.trim() || !newPassword.trim()) {
      setErrorMessage("Username and password are required");
      return;
    }
    setErrorMessage(null);
    createMutation.mutate();
  };

  const toggleUserGrants = (userId: string) => {
    setExpandedUserGrants((prev) => {
      const next = new Set(prev);
      if (next.has(userId)) next.delete(userId);
      else next.add(userId);
      return next;
    });
  };

  const getRoleBadge = (role: string) => {
    switch (role) {
      case "administrator":
        return "bg-purple-500/10 text-purple-700 dark:text-purple-300 border-purple-500/30";
      case "operator":
        return "bg-cyan-500/10 text-cyan-700 dark:text-cyan-300 border-cyan-500/30";
      case "viewer":
      default:
        return "bg-muted text-muted-foreground border-border";
    }
  };

  const getRoleSummary = (role: string) => {
    switch (role) {
      case "administrator":
        return "Full Administrative Privileges (Manage Users, Roles, Workflows & Governance)";
      case "operator":
        return "Operational Access (Trigger Workflows, Record Risks, Fill Templates)";
      case "viewer":
      default:
        return "Read-Only Observer (Inspect Telemetry, View Registers & Dashboards)";
    }
  };

  return (
    <PermissionGate
      requiredPermission={["admin:access", "users:manage"]}
      fallback={
        <section className="py-24 text-center space-y-3">
          <div className="inline-flex p-3 rounded-full bg-rose-500/10 text-rose-700 dark:text-rose-300 border border-rose-500/30">
            <Lock className="w-8 h-8" aria-hidden="true" />
          </div>
          <h1 className="text-lg font-bold text-foreground">Access Restricted</h1>
          <p className="text-xs text-muted-foreground max-w-sm mx-auto">
            You must have Administrator permissions (`admin:access`, `users:manage`) to access user management.
          </p>
        </section>
      }
    >
      <div className="space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
          <div>
            <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground flex items-center gap-2">
              <Users className="w-5 h-5 text-primary" aria-hidden="true" />
              <span>User Governance & Access Control</span>
            </h1>
            <p className="text-xs sm:text-sm text-muted-foreground mt-1">
              Manage user identities, assign roles, and audit explicit RBAC permission sets.
            </p>
          </div>

          <button
            type="button"
            onClick={() => setIsModalOpen(true)}
            className="px-3.5 py-2 rounded-lg bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-medium flex items-center gap-1.5 transition-colors shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <UserPlus className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Provision New User</span>
          </button>
        </div>

        {errorMessage && !isModalOpen && (
          <div
            role="alert"
            className="p-3 bg-rose-500/10 border border-rose-500/30 rounded-lg text-xs text-rose-700 dark:text-rose-300 flex items-center justify-between gap-2"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{errorMessage}</span>
            </div>
            <button
              type="button"
              onClick={() => setErrorMessage(null)}
              aria-label="Dismiss error"
              className="p-1 rounded hover:bg-rose-500/20"
            >
              <X className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>
        )}

        {/* Users Table */}
        <section className="bg-card border border-border rounded-xl overflow-hidden shadow-sm">
          <div className="p-4 border-b border-border flex items-center justify-between text-xs">
            <span className="font-semibold text-foreground">
              Active User Directory ({users.length} Users)
            </span>
            <span className="text-muted-foreground text-[11px]">
              Server-enforced JWT & RBAC policy
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-foreground">
              <thead className="bg-muted/40 text-muted-foreground border-b border-border font-medium text-[11px]">
                <tr>
                  <th scope="col" className="px-4 py-3">User Identity</th>
                  <th scope="col" className="px-4 py-3">Assigned Role</th>
                  <th scope="col" className="px-4 py-3">Permissions Summary</th>
                  <th scope="col" className="px-4 py-3">Provisioned Date</th>
                  <th scope="col" className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {users.map((u) => {
                  const isExpanded = expandedUserGrants.has(u.id);

                  return (
                    <React.Fragment key={u.id}>
                      <tr className="hover:bg-muted/30 transition-colors">
                        <td className="px-4 py-3.5 font-semibold text-foreground flex items-center gap-2.5">
                          <div
                            className="w-7 h-7 rounded-full bg-primary/10 border border-primary/20 flex items-center justify-center font-mono text-xs text-primary font-semibold"
                            aria-hidden="true"
                          >
                            {u.username.slice(0, 2).toUpperCase()}
                          </div>
                          <div>
                            <div className="text-foreground">{u.username}</div>
                            <div className="font-mono text-[10px] text-muted-foreground">
                              ID: {u.id.slice(0, 8)}...
                            </div>
                          </div>
                        </td>
                        <td className="px-4 py-3.5">
                          {canAssignRoles ? (
                            <div>
                              <label htmlFor={`role-select-${u.id}`} className="sr-only">
                                Assign role for {u.username}
                              </label>
                              <select
                                id={`role-select-${u.id}`}
                                value={u.role}
                                disabled={updateRoleMutation.isPending}
                                onChange={(e) =>
                                  updateRoleMutation.mutate({
                                    userId: u.id,
                                    role: e.target.value as UserRole,
                                  })
                                }
                                className={`px-2.5 py-1 rounded-full text-[11px] font-medium border uppercase bg-background focus:outline-none focus:ring-2 focus:ring-primary ${getRoleBadge(
                                  u.role
                                )}`}
                              >
                                <option value="administrator">administrator</option>
                                <option value="operator">operator</option>
                                <option value="viewer">viewer</option>
                              </select>
                            </div>
                          ) : (
                            <span
                              className={`px-2.5 py-0.5 rounded-full text-[11px] font-medium border uppercase ${getRoleBadge(
                                u.role
                              )}`}
                            >
                              {u.role}
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-3.5">
                          <div className="text-xs text-foreground font-medium">
                            {getRoleSummary(u.role)}
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            {u.permissions?.length || 0} active grants
                          </div>
                        </td>
                        <td className="px-4 py-3.5 font-mono text-muted-foreground text-[11px]">
                          {new Date(u.created_at).toLocaleDateString()}
                        </td>
                        <td className="px-4 py-3.5 text-right">
                          <button
                            type="button"
                            onClick={() => toggleUserGrants(u.id)}
                            aria-expanded={isExpanded}
                            className="inline-flex items-center gap-1 text-primary hover:underline font-medium text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
                          >
                            <span>{isExpanded ? "Hide Grants" : "Inspect Grants"}</span>
                            {isExpanded ? (
                              <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
                            ) : (
                              <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                            )}
                          </button>
                        </td>
                      </tr>

                      {isExpanded && (
                        <tr className="bg-muted/20">
                          <td colSpan={5} className="px-6 py-3 border-b border-border">
                            <div className="space-y-1.5">
                              <span className="text-[11px] font-medium text-muted-foreground uppercase tracking-wider block">
                                Explicit Permission Grants for {u.username}:
                              </span>
                              <div className="flex flex-wrap gap-1.5">
                                {u.permissions?.map((p) => (
                                  <span
                                    key={p}
                                    className="px-2 py-0.5 rounded text-[11px] font-mono bg-background border border-border text-foreground"
                                  >
                                    {p}
                                  </span>
                                ))}
                              </div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        {/* Provision User Modal */}
        {isModalOpen && (
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="provision-user-title"
            className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-background/80 backdrop-blur-sm"
          >
            <div className="bg-card border border-border rounded-xl max-w-md w-full p-6 shadow-2xl space-y-4">
              <div className="flex items-center justify-between border-b border-border pb-3">
                <h2
                  id="provision-user-title"
                  className="text-sm font-semibold text-foreground flex items-center gap-2"
                >
                  <UserPlus className="w-4 h-4 text-primary" aria-hidden="true" />
                  <span>Provision New User Account</span>
                </h2>
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  aria-label="Close modal"
                  className="p-1 rounded text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  <X className="w-4 h-4" aria-hidden="true" />
                </button>
              </div>

              {errorMessage && (
                <div
                  role="alert"
                  className="p-3 bg-rose-500/10 border border-rose-500/30 rounded-lg text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2"
                >
                  <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
                  <span>{errorMessage}</span>
                </div>
              )}

              <form onSubmit={handleCreateUser} className="space-y-3.5 text-xs">
                <div>
                  <label htmlFor="admin-new-username" className="font-medium text-foreground">
                    Username
                  </label>
                  <input
                    id="admin-new-username"
                    type="text"
                    required
                    value={newUsername}
                    onChange={(e) => setNewUsername(e.target.value)}
                    placeholder="e.g. jdoe_compliance"
                    className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                  />
                </div>

                <div>
                  <label htmlFor="admin-new-password" className="font-medium text-foreground">
                    Initial Password
                  </label>
                  <input
                    id="admin-new-password"
                    type="password"
                    required
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Minimum 6 characters"
                    className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                  />
                </div>

                <div>
                  <label htmlFor="admin-new-role" className="font-medium text-foreground">
                    Access Role Assignment
                  </label>
                  <select
                    id="admin-new-role"
                    value={newRole}
                    onChange={(e) => setNewRole(e.target.value as UserRole)}
                    className="w-full mt-1 px-3 py-2 bg-background border border-border rounded-lg text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                  >
                    <option value="operator">Operator (Trigger Workflows, Update Governance)</option>
                    <option value="viewer">Viewer (Read-Only Telemetry & Reporting)</option>
                    <option value="administrator">Administrator (Full System & User Control)</option>
                  </select>
                </div>

                <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
                  <button
                    type="button"
                    onClick={() => setIsModalOpen(false)}
                    className="px-3 py-1.5 rounded-lg border border-border text-foreground hover:bg-muted font-medium"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={createMutation.isPending}
                    className="px-4 py-1.5 rounded-lg bg-primary text-primary-foreground font-medium hover:bg-primary/90 shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  >
                    {createMutation.isPending ? "Creating..." : "Provision User"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}
      </div>
    </PermissionGate>
  );
};
