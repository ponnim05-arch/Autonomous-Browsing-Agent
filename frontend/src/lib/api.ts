/**
 * Central API client configuration.
 *
 * - Local dev: leave VITE_API_BASE_URL unset → requests hit the Vite dev proxy
 *   (see vite.config.ts) which forwards /api, /ws and /screenshots to the
 *   FastAPI backend on 127.0.0.1:8000.
 * - Production: set VITE_API_BASE_URL (e.g. https://browser-agent-api.onrender.com)
 *   so the Vercel-hosted frontend talks directly to the Python backend.
 */

const API_BASE: string = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ?? "";

/** Build an absolute URL for a REST/static path such as "/api/health". */
export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

/** Build a WebSocket URL for a path such as "/ws/agent/<run_id>". */
export function wsUrl(path: string): string {
  if (API_BASE) {
    return `${API_BASE.replace(/^http/, "ws")}${path}`;
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}${path}`;
}

// The access token the server asks for when it is not on this computer
// (API_TOKEN). It is kept in this browser only, never built into the app.
const TOKEN_KEY = "aba_api_token";

export function getApiToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? "";
  } catch {
    return "";
  }
}

export function setApiToken(token: string): void {
  try {
    if (token.trim()) localStorage.setItem(TOKEN_KEY, token.trim());
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable */
  }
}

/** fetch() for the backend: every API request goes through here. */
export function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getApiToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return fetch(apiUrl(path), { ...init, headers });
}

/** Open a backend WebSocket. Browsers cannot set headers on one, so the token
 * is offered as a subprotocol, base64url encoded. */
export function apiSocket(path: string): WebSocket {
  const token = getApiToken();
  if (!token) return new WebSocket(wsUrl(path));
  const bytes = String.fromCharCode(...new TextEncoder().encode(token));
  const encoded = btoa(bytes).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  return new WebSocket(wsUrl(path), ["access-token", encoded]);
}
