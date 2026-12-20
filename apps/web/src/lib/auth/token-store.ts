// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

/**
 * In-memory auth token bridge shared between AuthProvider and the API client.
 * Never persists tokens to localStorage or sessionStorage.
 */

export type RefreshTokenHandler = () => Promise<string | null>;

let inMemoryAccessToken: string | null = null;
let refreshHandler: RefreshTokenHandler | null = null;
let activeRefreshPromise: Promise<string | null> | null = null;

export function getInMemoryAccessToken(): string | null {
  return inMemoryAccessToken;
}

export function setInMemoryAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function registerTokenRefreshHandler(handler: RefreshTokenHandler | null): void {
  refreshHandler = handler;
}

export async function runDeduplicatedRefresh(): Promise<string | null> {
  if (!refreshHandler) return null;
  if (!activeRefreshPromise) {
    activeRefreshPromise = refreshHandler().finally(() => {
      activeRefreshPromise = null;
    });
  }
  return activeRefreshPromise;
}

export const SESSION_HINT_COOKIE = "loamgrid_session_hint";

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
  return document.cookie.split(";").some((part) => part.trim().startsWith(`${SESSION_HINT_COOKIE}=1`));
}
