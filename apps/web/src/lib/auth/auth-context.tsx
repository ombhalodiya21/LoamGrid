// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { usePathname } from "next/navigation";
import {
  apiClient,
  extractErrorCode,
  extractErrorMessage,
  type AuthTokenResponse,
  type UserSummary,
} from "@/lib/api/client";
import { clientEnv } from "@/lib/env";
import { clearUserOfflineData } from "@/lib/pwa/offline-db";
import {
  broadcastAuthCleared,
  hasSessionHintCookie,
  registerTokenRefreshHandler,
  runDeduplicatedRefresh,
  setInMemoryAccessToken,
  setSessionHintCookie,
  subscribeAuthBroadcast,
} from "@/lib/auth/token-store";

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";

const OFFLINE_USER_HINT_KEY = "loamgrid_offline_user_hint";

function readOfflineUserHint(): UserSummary | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(OFFLINE_USER_HINT_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<UserSummary>;
    if (typeof parsed.id === "string" && typeof parsed.email === "string") {
      return parsed as UserSummary;
    }
    return null;
  } catch {
    return null;
  }
}

function writeOfflineUserHint(user: UserSummary | null): void {
  if (typeof window === "undefined") return;
  try {
    if (!user) {
      window.localStorage.removeItem(OFFLINE_USER_HINT_KEY);
    } else {
      // Store only non-secret UserSummary display metadata so offline PWA reloads preserve user scope.
      window.localStorage.setItem(OFFLINE_USER_HINT_KEY, JSON.stringify(user));
    }
  } catch {
    // Ignore storage quota errors in private browsing.
  }
}

export interface LoginResult {
  ok: boolean;
  user?: UserSummary;
  status?: number;
  code?: string | null;
  message?: string;
}

export interface AuthContextValue {
  status: AuthStatus;
  user: UserSummary | null;
  accessToken: string | null;
  login: (email: string, password: string) => Promise<LoginResult>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<UserSummary | null>;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = React.useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return ctx;
}

export function useOptionalAuth(): AuthContextValue | null {
  return React.useContext(AuthContext);
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [status, setStatus] = React.useState<AuthStatus>("loading");
  const [user, setUser] = React.useState<UserSummary | null>(null);
  const [accessToken, setAccessToken] = React.useState<string | null>(null);
  const mountedRef = React.useRef(true);
  const explicitlyLoggedOutRef = React.useRef(false);
  const activeUserIdRef = React.useRef<string | null>(null);
  const statusRef = React.useRef<AuthStatus>("loading");

  React.useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const applyAuthenticatedState = React.useCallback((payload: AuthTokenResponse) => {
    const previousUserId = activeUserIdRef.current ?? readOfflineUserHint()?.id ?? null;
    if (previousUserId && previousUserId !== payload.user.id) {
      void clearUserOfflineData(previousUserId);
    }
    activeUserIdRef.current = payload.user.id;
    explicitlyLoggedOutRef.current = false;
    setInMemoryAccessToken(payload.access_token);
    setSessionHintCookie(true);
    writeOfflineUserHint(payload.user);
    if (mountedRef.current) {
      statusRef.current = "authenticated";
      setAccessToken(payload.access_token);
      setUser(payload.user);
      setStatus("authenticated");
    }
  }, []);

  const clearAuthenticatedState = React.useCallback(() => {
    const previousUserId = activeUserIdRef.current ?? readOfflineUserHint()?.id ?? null;
    activeUserIdRef.current = null;
    if (previousUserId) {
      void clearUserOfflineData(previousUserId);
    }
    setInMemoryAccessToken(null);
    setSessionHintCookie(false);
    writeOfflineUserHint(null);
    if (mountedRef.current) {
      statusRef.current = "unauthenticated";
      setAccessToken(null);
      setUser(null);
      setStatus("unauthenticated");
    }
  }, []);

  const executeRefresh = React.useCallback(async (): Promise<string | null> => {
    try {
      const res = await apiClient.POST("/api/v1/auth/refresh");
      if (res.data) {
        applyAuthenticatedState(res.data);
        return res.data.access_token;
      }
      clearAuthenticatedState();
      return null;
    } catch {
      const isOffline = typeof navigator !== "undefined" && !navigator.onLine;
      const offlineUser = hasSessionHintCookie() ? readOfflineUserHint() : null;
      if (isOffline && offlineUser && !explicitlyLoggedOutRef.current) {
        activeUserIdRef.current = offlineUser.id;
        setInMemoryAccessToken(null);
        if (mountedRef.current) {
          statusRef.current = "authenticated";
          setAccessToken(null);
          setUser(offlineUser);
          setStatus("authenticated");
        }
        return null;
      }
      clearAuthenticatedState();
      return null;
    }
  }, [applyAuthenticatedState, clearAuthenticatedState]);

  React.useEffect(() => {
    if (typeof window === "undefined") return undefined;
    const handleOnline = () => {
      if (
        !explicitlyLoggedOutRef.current &&
        hasSessionHintCookie() &&
        !accessToken &&
        status === "authenticated"
      ) {
        void runDeduplicatedRefresh(clientEnv.NEXT_PUBLIC_API_BASE_URL);
      }
    };
    window.addEventListener("online", handleOnline);
    return () => {
      window.removeEventListener("online", handleOnline);
    };
  }, [accessToken, status]);

  React.useEffect(() => {
    registerTokenRefreshHandler(executeRefresh);
    return () => {
      registerTokenRefreshHandler(null);
    };
  }, [executeRefresh]);

  React.useEffect(() => {
    return subscribeAuthBroadcast(() => {
      explicitlyLoggedOutRef.current = true;
      clearAuthenticatedState();
    });
  }, [clearAuthenticatedState]);

  React.useEffect(() => {
    if (explicitlyLoggedOutRef.current) {
      return;
    }
    if (user && (accessToken || statusRef.current === "authenticated")) {
      return;
    }

    const onProtectedRoute = pathname?.startsWith("/app") ?? false;
    if (!onProtectedRoute && !hasSessionHintCookie()) {
      const timer = window.setTimeout(() => {
        if (mountedRef.current) {
          setStatus((prev) => (prev === "authenticated" ? prev : "unauthenticated"));
        }
      }, 0);
      return () => {
        window.clearTimeout(timer);
      };
    }

    void runDeduplicatedRefresh(clientEnv.NEXT_PUBLIC_API_BASE_URL);
    return undefined;
  }, [pathname, accessToken, user]);

  const login = React.useCallback(
    async (email: string, password: string): Promise<LoginResult> => {
      try {
        const res = await apiClient.POST("/api/v1/auth/login", {
          body: { email, password },
        });
        if (res.data) {
          applyAuthenticatedState(res.data);
          return { ok: true, user: res.data.user };
        }
        return {
          ok: false,
          status: res.response.status,
          code: extractErrorCode(res.error),
          message: extractErrorMessage(res.error, "Unable to sign in with those credentials."),
        };
      } catch (err) {
        return {
          ok: false,
          status: 503,
          code: "provider_unavailable",
          message: extractErrorMessage(err, "Control plane is currently unreachable."),
        };
      }
    },
    [applyAuthenticatedState],
  );

  const logout = React.useCallback(async () => {
    explicitlyLoggedOutRef.current = true;
    const prevUserId = activeUserIdRef.current ?? readOfflineUserHint()?.id ?? user?.id ?? null;
    try {
      await apiClient.POST("/api/v1/auth/logout");
    } catch {
      // Always clear local session state even if network call fails.
    } finally {
      await clearUserOfflineData(prevUserId);
      clearAuthenticatedState();
      broadcastAuthCleared("logout");
    }
  }, [clearAuthenticatedState, user]);

  const refreshUser = React.useCallback(async (): Promise<UserSummary | null> => {
    try {
      const res = await apiClient.GET("/api/v1/me");
      if (res.data && mountedRef.current) {
        setUser(res.data);
        return res.data;
      }
      return null;
    } catch {
      return null;
    }
  }, []);

  const value = React.useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      accessToken,
      login,
      logout,
      refreshUser,
    }),
    [status, user, accessToken, login, logout, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
