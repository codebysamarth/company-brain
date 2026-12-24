import React from "react";
import { useAuthStore } from "../store/auth-store";
import { JWTClaims, Permission, UserRole } from "../types/auth";

export function hasRequiredAccess(
  user: JWTClaims | null,
  isAuthenticated: boolean,
  requiredPermission?: Permission | Permission[],
  requiredRole?: UserRole | UserRole[]
): boolean {
  if (!isAuthenticated || !user) {
    return false;
  }

  if (requiredRole) {
    const roles = Array.isArray(requiredRole) ? requiredRole : [requiredRole];
    if (!roles.includes(user.role)) {
      return false;
    }
  }

  if (requiredPermission) {
    const perms = Array.isArray(requiredPermission)
      ? requiredPermission
      : [requiredPermission];
    const userPerms = user.permissions ?? [];
    if (!perms.every((p) => userPerms.includes(p))) {
      return false;
    }
  }

  return true;
}

interface PermissionGateProps {
  children: React.ReactNode;
  required?: Permission | Permission[];
  requiredPermission?: Permission | Permission[];
  requiredRole?: UserRole | UserRole[];
  fallback?: React.ReactNode;
}

export const PermissionGate: React.FC<PermissionGateProps> = ({
  children,
  required,
  requiredPermission,
  requiredRole,
  fallback = null,
}) => {
  const { user, isAuthenticated } = useAuthStore();
  const effectivePermission = required ?? requiredPermission;

  const allowed = hasRequiredAccess(
    user,
    isAuthenticated,
    effectivePermission,
    requiredRole
  );

  return allowed ? <>{children}</> : <>{fallback}</>;
};
