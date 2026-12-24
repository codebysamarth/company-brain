import React, { useEffect } from "react";
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { Lock } from "lucide-react";
import { useAuthStore } from "./store/auth-store";
import { useSessionStore } from "./store/session-store";
import { bootstrapAuthSession, setOnAuthFailure } from "./lib/api-client";
import { AppShell } from "./components/layout/AppShell";
import { WebSocketProvider } from "./components/WebSocketProvider";
import { ErrorToast } from "./components/ErrorToast";
import { hasRequiredAccess } from "./components/PermissionGate";
import { Permission, UserRole } from "./types/auth";
import { DashboardPage } from "./pages/DashboardPage";
import { WorkflowPage } from "./pages/WorkflowPage";
import { GovernancePage } from "./pages/GovernancePage";
import { ActivityPage } from "./pages/ActivityPage";
import { AdminPage } from "./pages/AdminPage";
import { LoginPage } from "./pages/LoginPage";

interface ProtectedRouteProps {
  children: React.ReactNode;
  requiredPermission?: Permission | Permission[];
  requiredRole?: UserRole | UserRole[];
}

export const ProtectedRoute: React.FC<ProtectedRouteProps> = ({
  children,
  requiredPermission,
  requiredRole,
}) => {
  const location = useLocation();
  const { user, isAuthenticated, accessToken, isInitialized } = useAuthStore();

  if (!isInitialized) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="min-h-screen bg-background text-foreground flex items-center justify-center p-6"
      >
        <div className="flex items-center gap-3 text-sm text-text-secondary">
          <span
            className="w-4 h-4 rounded-full border-2 border-primary/30 border-t-primary animate-spin"
            aria-hidden="true"
          />
          <span>Verifying session...</span>
        </div>
      </div>
    );
  }

  if (!isAuthenticated || !accessToken || !user) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (
    (requiredPermission || requiredRole) &&
    !hasRequiredAccess(user, isAuthenticated, requiredPermission, requiredRole)
  ) {
    return (
      <AppShell>
        <section
          aria-labelledby="access-restricted-heading"
          className="py-24 text-center space-y-3"
        >
          <div className="inline-flex p-3 rounded-full bg-rose-500/10 text-rose-700 dark:text-rose-400 border border-rose-500/30">
            <Lock className="w-8 h-8" aria-hidden="true" />
          </div>
          <h1 id="access-restricted-heading" className="text-lg font-bold text-foreground">
            Access Restricted (403)
          </h1>
          <p className="text-xs text-muted-foreground max-w-sm mx-auto">
            Your current role ({user.role}) does not include the permissions required to view this page.
          </p>
        </section>
      </AppShell>
    );
  }

  return (
    <WebSocketProvider>
      <AppShell>{children}</AppShell>
    </WebSocketProvider>
  );
};

const AppRoutes: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const setNavigationState = useSessionStore((s) => s.setNavigationState);

  useEffect(() => {
    void bootstrapAuthSession();
  }, []);

  useEffect(() => {
    if (location.pathname !== "/login") {
      setNavigationState("lastPath", `${location.pathname}${location.search}`);
    }
  }, [location.pathname, location.search, setNavigationState]);

  useEffect(() => {
    setOnAuthFailure(() => {
      navigate("/login", { replace: true });
    });
    return () => setOnAuthFailure(null);
  }, [navigate]);

  return (
    <Routes>
      {/* Public Login Route */}
      <Route path="/login" element={<LoginPage />} />

      {/* Protected Application Routes */}
      <Route
        path="/"
        element={
          <ProtectedRoute>
            <DashboardPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/workflows"
        element={
          <ProtectedRoute requiredPermission="workflows:view">
            <WorkflowPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/governance"
        element={
          <ProtectedRoute requiredPermission="governance:view">
            <GovernancePage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/activity"
        element={
          <ProtectedRoute requiredPermission="workflows:view">
            <ActivityPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/admin"
        element={
          <ProtectedRoute requiredPermission={["admin:access", "users:manage"]}>
            <AdminPage />
          </ProtectedRoute>
        }
      />

      {/* Catch-all redirect to Dashboard (ProtectedRoute handles login redirect if signed out) */}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
};

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
      <ErrorToast />
    </BrowserRouter>
  );
}
