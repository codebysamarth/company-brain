import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";
import {
  configureAuthLogoutDependencies,
  isJwtExpired,
  useAuthStore,
} from "../store/auth-store";
import { useSessionStore } from "../store/session-store";
import { useActivityStore } from "../store/activity-store";
import { TokenResponse } from "../types/auth";

export const API_BASE_URL =
  import.meta.env?.VITE_API_BASE_URL || "http://127.0.0.1:8000/api/v1";

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  headers: {
    "Content-Type": "application/json",
  },
});

let onAuthFailureHandler: (() => void) | null = null;
let onLogoutCleanupHandler: (() => void) | null = null;
let inFlightRefresh: Promise<TokenResponse> | null = null;

export function setOnAuthFailure(handler: (() => void) | null): void {
  onAuthFailureHandler = handler;
}

export function setOnSessionCleanup(handler: (() => void) | null): void {
  onLogoutCleanupHandler = handler;
}

export function clearAllClientState(): void {
  useAuthStore.getState().clearAuth();
  useSessionStore.getState().clearSession();
  useActivityStore.getState().clearEvents();
  onLogoutCleanupHandler?.();
}

export function redirectToLogin(): void {
  if (onAuthFailureHandler) {
    onAuthFailureHandler();
    return;
  }
  if (typeof window !== "undefined" && window.location.pathname !== "/login") {
    window.location.assign("/login");
  }
}

export async function refreshAccessToken(): Promise<TokenResponse> {
  if (inFlightRefresh) {
    return inFlightRefresh;
  }

  const refreshToken = useAuthStore.getState().refreshToken;
  if (!refreshToken) {
    throw new Error("No refresh token available");
  }

  inFlightRefresh = (async () => {
    const refreshResponse = await axios.post<TokenResponse>(
      `${API_BASE_URL}/auth/refresh`,
      {
        refresh_token: refreshToken,
        grant_type: "refresh_token",
      },
      { withCredentials: true }
    );
    const newTokens = refreshResponse.data;
    useAuthStore
      .getState()
      .setTokens(newTokens.access_token, newTokens.refresh_token);
    return newTokens;
  })();

  try {
    return await inFlightRefresh;
  } finally {
    inFlightRefresh = null;
  }
}

export async function bootstrapAuthSession(): Promise<void> {
  const state = useAuthStore.getState();

  if (state.accessToken && state.user && !isJwtExpired(state.user)) {
    state.setInitialized(true);
    return;
  }

  if (!state.refreshToken) {
    state.clearAuth();
    return;
  }

  try {
    await refreshAccessToken();
  } catch {
    clearAllClientState();
  }
}

// Register logout dependencies cleanly without circular module import cycles
configureAuthLogoutDependencies({
  revokeToken: async (accessToken: string | null, refreshToken: string | null) => {
    let tokenToUse = accessToken;
    if (!tokenToUse && refreshToken) {
      try {
        const refreshed = await refreshAccessToken();
        tokenToUse = refreshed.access_token;
      } catch {
        return;
      }
    }
    if (!tokenToUse) return;
    await axios.post(
      `${API_BASE_URL}/auth/logout`,
      { refresh_token: refreshToken ?? undefined },
      {
        withCredentials: true,
        timeout: 5000,
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${tokenToUse}`,
        },
      }
    );
  },
  clearSession: () => {
    useSessionStore.getState().clearSession();
    useActivityStore.getState().clearEvents();
    onLogoutCleanupHandler?.();
  },
});

// Request Interceptor: Inject Bearer Access Token
apiClient.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = useAuthStore.getState().accessToken;
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response Interceptor: Catch 401, Auto-Refresh Token, and Retry Request
apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & {
      _retry?: boolean;
    };

    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !originalRequest.url?.includes("/auth/token") &&
      !originalRequest.url?.includes("/auth/refresh") &&
      !originalRequest.url?.includes("/auth/logout")
    ) {
      originalRequest._retry = true;

      try {
        const newTokens = await refreshAccessToken();
        if (originalRequest.headers) {
          originalRequest.headers.Authorization = `Bearer ${newTokens.access_token}`;
        }
        return apiClient(originalRequest);
      } catch (refreshError) {
        clearAllClientState();
        redirectToLogin();
        return Promise.reject(refreshError);
      }
    }

    return Promise.reject(error);
  }
);
