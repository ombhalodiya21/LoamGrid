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

  React.useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const applyAuthenticatedState = React.useCallback((payload: AuthTokenResponse) => {
    explicitlyLoggedOutRef.current = false;
    setInMemoryAccessToken(payload.access_token);
    setSessionHintCookie(true);
    if (mountedRef.current) {
      setAccessToken(payload.access_token);
      setUser(payload.user);
      setStatus("authenticated");
    }
  }, []);

  const clearAuthenticatedState = React.useCallback(() => {
    setInMemoryAccessToken(null);
    setSessionHintCookie(false);
    if (mountedRef.current) {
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
      clearAuthenticatedState();
      return null;
    }
  }, [applyAuthenticatedState, clearAuthenticatedState]);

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
    if (accessToken && user) {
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
    try {
      await apiClient.POST("/api/v1/auth/logout");
    } catch {
      // Always clear local session state even if network call fails.
    } finally {
      clearAuthenticatedState();
      broadcastAuthCleared("logout");
    }
  }, [clearAuthenticatedState]);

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
