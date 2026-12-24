import React, { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Terminal, Lock, User, AlertCircle, ArrowRight } from "lucide-react";
import { useAuthStore } from "../store/auth-store";
import { apiClient } from "../lib/api-client";
import { parseApiError } from "../lib/error-handler";
import { TokenResponse } from "../types/auth";

export const LoginPage: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { login, isAuthenticated, accessToken } = useAuthStore();

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const redirectTarget =
    (location.state as { from?: { pathname?: string; search?: string } } | null)?.from?.pathname
      ? `${(location.state as any).from.pathname}${(location.state as any).from.search || ""}`
      : "/";

  useEffect(() => {
    if (isAuthenticated && accessToken) {
      navigate(redirectTarget, { replace: true });
    }
  }, [isAuthenticated, accessToken, navigate, redirectTarget]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setLoading(true);

    try {
      const response = await apiClient.post<TokenResponse>("/auth/token", {
        username: username.trim(),
        password,
        grant_type: "password",
      });

      login(response.data);
      navigate(redirectTarget, { replace: true });
    } catch (err) {
      const parsed = parseApiError(err);
      setErrorMessage(
        parsed.message || "Invalid credentials. Please verify your username and password."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#090D16] flex items-center justify-center p-4">
      <div
        className="absolute inset-0 bg-[radial-gradient(circle_at_top,_var(--tw-gradient-stops))] from-cyan-950/20 via-[#090D16] to-[#090D16] pointer-events-none"
        aria-hidden="true"
      />

      <main className="relative w-full max-w-md bg-[#0D131F] border border-[#1E293B] rounded-xl p-6 sm:p-8 shadow-2xl space-y-6">
        <div className="text-center space-y-2">
          <div
            className="inline-flex items-center justify-center w-12 h-12 rounded-xl bg-cyan-950/80 border border-cyan-500/30 text-cyan-400 mb-2 shadow-[0_0_15px_rgba(6,182,212,0.2)]"
            aria-hidden="true"
          >
            <Terminal className="w-6 h-6" />
          </div>
          <h1 className="text-xl font-bold text-slate-100 tracking-tight">Company Brain OS</h1>
          <p className="text-xs text-slate-300">
            Multi-Agent Autonomous Orchestration & Governance Platform
          </p>
        </div>

        {errorMessage && (
          <div
            role="alert"
            className="flex items-start gap-2.5 p-3 rounded-lg bg-rose-950/50 border border-rose-700 text-rose-200 text-xs"
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-400" aria-hidden="true" />
            <div>{errorMessage}</div>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <label
              htmlFor="login-username"
              className="text-xs font-medium text-slate-200 flex items-center gap-1.5"
            >
              <User className="w-3.5 h-3.5 text-slate-400" aria-hidden="true" />
              Username
            </label>
            <input
              id="login-username"
              name="username"
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Enter your username"
              className="w-full px-3 py-2 bg-[#111827] border border-[#1E293B] rounded-lg text-sm text-slate-100 placeholder-slate-400 focus:outline-none focus:border-cyan-500 focus:ring-2 focus:ring-cyan-500 transition-colors"
            />
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="login-password"
              className="text-xs font-medium text-slate-200 flex items-center gap-1.5"
            >
              <Lock className="w-3.5 h-3.5 text-slate-400" aria-hidden="true" />
              Password
            </label>
            <input
              id="login-password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              className="w-full px-3 py-2 bg-[#111827] border border-[#1E293B] rounded-lg text-sm text-slate-100 placeholder-slate-400 focus:outline-none focus:border-cyan-500 focus:ring-2 focus:ring-cyan-500 transition-colors"
            />
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full mt-2 py-2.5 px-4 bg-cyan-600 hover:bg-cyan-500 active:bg-cyan-700 disabled:opacity-50 text-white font-medium text-xs rounded-lg transition-colors flex items-center justify-center gap-2 shadow-lg shadow-cyan-950/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400"
          >
            {loading ? (
              <span className="flex items-center gap-2">
                <span
                  className="w-3 h-3 rounded-full border-2 border-white/30 border-t-white animate-spin"
                  aria-hidden="true"
                />
                Authenticating...
              </span>
            ) : (
              <span className="flex items-center gap-2">
                Sign In <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
              </span>
            )}
          </button>
        </form>

        <div className="pt-2 text-center text-[11px] text-slate-400">
          OAuth2 JWT Authentication & RBAC Enforcement
        </div>
      </main>
    </div>
  );
};
