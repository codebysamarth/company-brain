import { create } from "zustand";
import { createJSONStorage, persist, StateStorage } from "zustand/middleware";
import { jwtDecode } from "jwt-decode";
import { JWTClaims, TokenResponse } from "../types/auth";

const memoryStorageMap = new Map<string, string>();

const safeSessionStorage: StateStorage = {
  getItem: (name: string): string | null => {
    if (typeof window !== "undefined" && window.sessionStorage) {
      try {
        return window.sessionStorage.getItem(name);
      } catch {
        return memoryStorageMap.get(name) ?? null;
      }
    }
    return memoryStorageMap.get(name) ?? null;
  },
  setItem: (name: string, value: string): void => {
    if (typeof window !== "undefined" && window.sessionStorage) {
      try {
        window.sessionStorage.setItem(name, value);
        return;
      } catch {
        // fall through to memory fallback
      }
    }
    memoryStorageMap.set(name, value);
  },
  removeItem: (name: string): void => {
    if (typeof window !== "undefined" && window.sessionStorage) {
      try {
        window.sessionStorage.removeItem(name);
      } catch {
        // ignore
      }
    }
    memoryStorageMap.delete(name);
  },
};

// Purge any legacy persisted access tokens previously stored in localStorage
if (typeof window !== "undefined" && window.localStorage) {
  try {
    window.localStorage.removeItem("auth-storage");
  } catch {
    // ignore storage access errors
  }
}

export function isJwtExpired(claims: JWTClaims, skewSeconds = 10): boolean {
  if (!claims?.exp) return true;
  return claims.exp * 1000 <= Date.now() + skewSeconds * 1000;
}

export interface AuthState {
  user: JWTClaims | null;
  accessToken: string | null;
  refreshToken: string | null;
  isAuthenticated: boolean;
  isInitialized: boolean;

  login: (tokens: TokenResponse) => void;
  logout: () => Promise<void>;
  setTokens: (accessToken: string, refreshToken: string) => void;
  setInitialized: (initialized: boolean) => void;
  clearAuth: () => void;
}

type LogoutDependencies = {
  revokeToken: (accessToken: string | null, refreshToken: string | null) => Promise<void>;
  clearSession: () => void;
};

let logoutDeps: LogoutDependencies = {
  revokeToken: async () => {},
  clearSession: () => {},
};

export function configureAuthLogoutDependencies(deps: Partial<LogoutDependencies>): void {
  logoutDeps = { ...logoutDeps, ...deps };
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      user: null,
      accessToken: null,
      refreshToken: null,
      isAuthenticated: false,
      isInitialized: false,

      login: (tokens: TokenResponse) => {
        try {
          const claims = jwtDecode<JWTClaims>(tokens.access_token);
          set({
            user: claims,
            accessToken: tokens.access_token,
            refreshToken: tokens.refresh_token,
            isAuthenticated: true,
            isInitialized: true,
          });
        } catch (error) {
          console.error("Failed to decode JWT claims:", error);
          get().clearAuth();
        }
      },

      logout: async () => {
        const { accessToken, refreshToken } = get();
        try {
          if (accessToken || refreshToken) {
            await logoutDeps.revokeToken(accessToken, refreshToken);
          }
        } catch (err) {
          console.warn("Refresh token revocation failed during logout:", err);
        } finally {
          get().clearAuth();
          logoutDeps.clearSession();
        }
      },

      setTokens: (accessToken: string, refreshToken: string) => {
        try {
          const claims = jwtDecode<JWTClaims>(accessToken);
          set({
            user: claims,
            accessToken,
            refreshToken,
            isAuthenticated: true,
            isInitialized: true,
          });
        } catch (error) {
          console.error("Failed to decode new access token:", error);
          get().clearAuth();
        }
      },

      setInitialized: (initialized: boolean) => {
        set({ isInitialized: initialized });
      },

      clearAuth: () => {
        set({
          user: null,
          accessToken: null,
          refreshToken: null,
          isAuthenticated: false,
          isInitialized: true,
        });
        safeSessionStorage.removeItem("auth-storage");
      },
    }),
    {
      name: "auth-storage",
      storage: createJSONStorage(() => safeSessionStorage),
      // Keep accessToken and decoded claims strictly in memory.
      // Persist only refreshToken in tab-scoped sessionStorage for reload restoration.
      partialize: (state) => ({
        refreshToken: state.refreshToken,
      }),
    }
  )
);
