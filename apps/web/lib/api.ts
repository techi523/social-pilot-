"use client";

// Thin API client for SocialPilot AI backend.
// - Bearer tokens in localStorage
// - active organization id (X-Organization-Id) in localStorage
// - transparent access-token refresh on 401

const API_BASE = `${(process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "")}/api/v1`;

export type TokenPair = { access_token: string; refresh_token: string };

export type MeResponse = {
  user: {
    id: string;
    email: string;
    full_name: string;
    is_verified: boolean;
    is_super_admin: boolean;
  };
  memberships: {
    organization_id: string;
    organization_name: string;
    role: string;
    is_active: boolean;
  }[];
};

const TOKEN_KEY = "sp_tokens";
const ORG_KEY = "sp_org_id";

export function getTokens(): TokenPair | null {
  if (typeof window === "undefined") return null;
  try {
    return JSON.parse(window.localStorage.getItem(TOKEN_KEY) || "null");
  } catch {
    return null;
  }
}

export function setTokens(tokens: TokenPair | null) {
  if (typeof window === "undefined") return;
  if (tokens) window.localStorage.setItem(TOKEN_KEY, JSON.stringify(tokens));
  else window.localStorage.removeItem(TOKEN_KEY);
}

export function getOrgId(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(ORG_KEY);
}

export function setOrgId(orgId: string | null) {
  if (typeof window === "undefined") return;
  if (orgId) window.localStorage.setItem(ORG_KEY, orgId);
  else window.localStorage.removeItem(ORG_KEY);
}

export function isLoggedIn(): boolean {
  return getTokens() !== null;
}

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

async function refreshTokens(): Promise<TokenPair | null> {
  const tokens = getTokens();
  if (!tokens) return null;
  const res = await fetch(`${API_BASE}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: tokens.refresh_token }),
  });
  if (!res.ok) return null;
  const pair = (await res.json()) as TokenPair;
  setTokens(pair);
  return pair;
}

export async function api<T = unknown>(
  path: string,
  options: { method?: string; body?: unknown; auth?: boolean } = {}
): Promise<T> {
  const { method = "GET", body, auth = true } = options;
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const tokens = getTokens();
  if (auth && tokens) headers["Authorization"] = `Bearer ${tokens.access_token}`;
  const orgId = getOrgId();
  if (auth && orgId) headers["X-Organization-Id"] = orgId;

  const doFetch = () =>
    fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });

  let res: Response;
  try {
    res = await doFetch();
  } catch (err) {
    const msg = err instanceof Error ? err.message : "Network request failed";
    throw new ApiError(0, `Cannot reach API (${API_BASE}). ${msg}`);
  }
  if (res.status === 401 && auth && tokens) {
    // Only retry idempotent requests (GET, HEAD, OPTIONS) after a refresh.
    // Retrying POST/PATCH/DELETE could re-send side effects.
    const isIdempotent = method === "GET" || method === "HEAD" || method === "OPTIONS";
    if (isIdempotent) {
      const refreshed = await refreshTokens();
      if (refreshed) {
        headers["Authorization"] = `Bearer ${refreshed.access_token}`;
        res = await doFetch();
      } else {
        setTokens(null);
        throw new ApiError(401, "Session expired — please log in again");
      }
    } else {
      setTokens(null);
      throw new ApiError(401, "Session expired — please log in again");
    }
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const payload = data as { detail?: string; error?: { detail?: string } } | null;
    const detail =
      payload?.error?.detail ||
      (typeof payload?.detail === "string" ? payload.detail : null) ||
      `Request failed (${res.status})`;
    throw new ApiError(res.status, detail);
  }
  return data as T;
}

export async function login(email: string, password: string): Promise<MeResponse> {
  const pair = await api<TokenPair>("/auth/login", {
    method: "POST",
    body: { email, password },
    auth: false,
  });
  setTokens(pair);
  return me();
}

export async function register(email: string, password: string, fullName: string) {
  return api<{ id: string; email: string }>("/auth/register", {
    method: "POST",
    body: { email, password, full_name: fullName },
    auth: false,
  });
}

export function apiBase(): string {
  return API_BASE;
}

export async function apiUpload<T = unknown>(path: string, file: File): Promise<T> {
  const headers: Record<string, string> = {};
  const tokens = getTokens();
  if (tokens) headers["Authorization"] = `Bearer ${tokens.access_token}`;
  const orgId = getOrgId();
  if (orgId) headers["X-Organization-Id"] = orgId;
  const fd = new FormData();
  fd.append("file", file);

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { method: "POST", headers, body: fd });
  } catch (err) {
    const msg = err instanceof Error ? err.message : "Network request failed";
    throw new ApiError(0, `Cannot reach API (${API_BASE}). ${msg}`);
  }
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const payload = data as { detail?: string; error?: { detail?: string } } | null;
    const detail =
      payload?.error?.detail ||
      (typeof payload?.detail === "string" ? payload.detail : null) ||
      `Request failed (${res.status})`;
    if (res.status === 401) {
      setTokens(null);
      throw new ApiError(401, "Session expired — please log in again");
    }
    throw new ApiError(res.status, detail);
  }
  return data as T;
}

export function formatRelative(iso: string | null | undefined): string {
  if (!iso) return "—";
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  const weeks = Math.floor(days / 7);
  if (weeks < 5) return `${weeks}w ago`;
  return formatDateTime(iso);
}

export async function me(): Promise<MeResponse> {
  return api<MeResponse>("/auth/me");
}

export async function logout(): Promise<void> {
  try {
    await api("/auth/logout", { method: "POST" });
  } catch {
    // best-effort; clear locally regardless
  }
  setTokens(null);
  setOrgId(null);
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
