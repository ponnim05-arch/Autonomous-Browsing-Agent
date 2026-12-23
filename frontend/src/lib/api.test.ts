import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch, apiSocket, getApiToken, setApiToken } from "./api";

const calls: { url: string; init?: RequestInit }[] = [];
const sockets: { url: string; protocols?: string[] }[] = [];

beforeEach(() => {
  const stored = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => stored.set(key, value),
    removeItem: (key: string) => stored.delete(key),
  });
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    return new Response("{}");
  });
  vi.stubGlobal("WebSocket", class {
    constructor(url: string, protocols?: string[]) {
      sockets.push({ url, protocols });
    }
  });
  vi.stubGlobal("window", { location: { protocol: "http:", host: "localhost:5173" } });
  calls.length = 0;
  sockets.length = 0;
});

afterEach(() => vi.unstubAllGlobals());

const sentHeaders = () => new Headers(calls[0].init?.headers);

describe("without a token", () => {
  it("sends requests as they are", async () => {
    await apiFetch("/api/config");
    expect(calls[0].url).toBe("/api/config");
    expect(sentHeaders().get("authorization")).toBeNull();
    apiSocket("/ws/agent/1");
    expect(sockets[0]).toEqual({ url: "ws://localhost:5173/ws/agent/1", protocols: undefined });
  });
});

describe("with a token", () => {
  it("adds it to requests and keeps the other options", async () => {
    setApiToken("  secret  ");
    await apiFetch("/api/run", { method: "POST", headers: { "Content-Type": "application/json" } });
    expect(calls[0].init?.method).toBe("POST");
    expect(sentHeaders().get("authorization")).toBe("Bearer secret");
    expect(sentHeaders().get("content-type")).toBe("application/json");
  });

  it("offers it to the live stream in the form the server decodes", () => {
    setApiToken("test-token?>~+/=");
    apiSocket("/ws/agent/1");
    expect(sockets[0].protocols).toEqual(["access-token", "dGVzdC10b2tlbj8-fisvPQ"]);
  });

  it("forgets it when cleared", () => {
    setApiToken("secret");
    setApiToken("");
    expect(getApiToken()).toBe("");
  });
});
