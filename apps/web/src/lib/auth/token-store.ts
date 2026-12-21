// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

/**
 * In-memory auth token bridge, single-flight refresh mutex, and cross-tab sync
 * shared between AuthProvider and the API client.
 * Never persists tokens to localStorage or sessionStorage.
 */

export type RefreshTokenHandler = () => Promise<string | null>;

export const SESSION_HINT_COOKIE = "loamgrid_session_hint";
export const AUTH_BROADCAST_CHANNEL = "loamgrid_auth";

export type AuthClearReason = "logout" | "password_reset" | "session_expired";

export interface AuthBroadcastMessage {
  type: "AUTH_CLEARED";
  reason: AuthClearReason;
}

let inMemoryAccessToken: string | null = null;
let refreshHandler: RefreshTokenHandler | null = null;
let refreshInFlight: Promise<string | null> | null = null;

export function getInMemoryAccessToken(): string | null {
  return inMemoryAccessToken;
}

export function setInMemoryAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function registerTokenRefreshHandler(handler: RefreshTokenHandler | null): void {
  refreshHandler = handler;
}

export function getRefreshInFlight(): Promise<string | null> | null {
  return refreshInFlight;
}

async function performStandaloneRefresh(baseUrl: string): Promise<string | null> {
  try {
    const cleanBase = baseUrl.replace(/\/+$/, "");
    const response = await globalThis.fetch(`${cleanBase}/api/v1/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: {
        "X-LoamGrid-CSRF": "1",
      },
    });
    if (!response.ok) {
      setInMemoryAccessToken(null);
      setSessionHintCookie(false);
      return null;
    }
    const payload = (await response.json()) as { access_token?: unknown };
    if (typeof payload.access_token === "string" && payload.access_token.length > 0) {
      setInMemoryAccessToken(payload.access_token);
      setSessionHintCookie(true);
      return payload.access_token;
    }
    setInMemoryAccessToken(null);
    setSessionHintCookie(false);
    return null;
  } catch {
    setInMemoryAccessToken(null);
    setSessionHintCookie(false);
    return null;
  }
}

export async function runDeduplicatedRefresh(fallbackBaseUrl = ""): Promise<string | null> {
  if (!refreshInFlight) {
    const executeRefresh = refreshHandler
      ? () => refreshHandler!()
      : fallbackBaseUrl
        ? () => performStandaloneRefresh(fallbackBaseUrl)
        : null;

    if (!executeRefresh) {
      return null;
    }

    refreshInFlight = executeRefresh().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

export function setSessionHintCookie(active: boolean): void {
  if (typeof document === "undefined") return;
  if (active) {
    document.cookie = `${SESSION_HINT_COOKIE}=1; Path=/; SameSite=Lax`;
  } else {
    document.cookie = `${SESSION_HINT_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax`;
  }
}

export function hasSessionHintCookie(): boolean {
  if (typeof document === "undefined") return false;
  return document.cookie
    .split(";")
    .some((part) => part.trim().startsWith(`${SESSION_HINT_COOKIE}=1`));
}

export function broadcastAuthCleared(reason: AuthClearReason): void {
  if (typeof BroadcastChannel === "undefined") return;
  try {
    const channel = new BroadcastChannel(AUTH_BROADCAST_CHANNEL);
    const message: AuthBroadcastMessage = { type: "AUTH_CLEARED", reason };
    channel.postMessage(message);
    channel.close();
  } catch {
    // Ignore BroadcastChannel errors in restricted contexts.
  }
}

export function subscribeAuthBroadcast(
  onCleared: (message: AuthBroadcastMessage) => void,
): () => void {
  if (typeof BroadcastChannel === "undefined") {
    return () => {};
  }
  try {
    const channel = new BroadcastChannel(AUTH_BROADCAST_CHANNEL);
    const handler = (event: MessageEvent<unknown>) => {
      const data = event.data as Partial<AuthBroadcastMessage> | null;
      if (data && data.type === "AUTH_CLEARED") {
        onCleared({
          type: "AUTH_CLEARED",
          reason: data.reason ?? "logout",
        });
      }
    };
    channel.addEventListener("message", handler);
    return () => {
      channel.removeEventListener("message", handler);
      channel.close();
    };
  } catch {
    return () => {};
  }
}
