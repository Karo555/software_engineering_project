import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createApiClient } from "./client";

beforeEach(() => vi.resetModules());

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.resetModules();
});

describe("typed API client", () => {
  it("uses the environment origin without duplicating trailing slashes", async () => {
    vi.stubEnv("VITE_API_URL", "https://api.example.test/");
    const fetch = vi.fn().mockResolvedValue(Response.json({ items: [], total: 0 }));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    await api.GET("/notes", { params: { query: { limit: 5 } } });
    const request = fetch.mock.calls[0]![0] as Request;
    expect(request.url).toBe("https://api.example.test/api/v1/notes?limit=5");
    expect(request.credentials).toBe("include");
  });

  it("sends typed JSON bodies and the current bearer token", async () => {
    const fetch = vi.fn().mockResolvedValue(Response.json({}));
    vi.stubGlobal("fetch", fetch);
    const client = createApiClient("https://api.example.test/", () => "test-token");
    await client.POST("/notes", { body: { content: "A thought", entry_date: "2026-12-09" } });
    const request = fetch.mock.calls[0]![0] as Request;
    expect(request.headers.get("Authorization")).toBe("Bearer test-token");
    expect(await request.json()).toEqual({ content: "A thought", entry_date: "2026-12-09" });
  });

  it("returns structured API errors instead of treating them as successful data", async () => {
    const error = { error: { code: "unauthorized", message: "Log in again." } };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(error, { status: 401 })));
    const result = await createApiClient().GET("/auth/me");
    expect(result.data).toBeUndefined();
    expect(result.error).toEqual(error);
  });

  it("uses the root URL for health checks", async () => {
    vi.stubEnv("VITE_API_URL", "https://api.example.test");
    const fetch = vi.fn().mockResolvedValue(Response.json({ status: "ok" }));
    vi.stubGlobal("fetch", fetch);
    const { healthApi } = await import("./client");
    await healthApi.GET("/health");
    expect((fetch.mock.calls[0]![0] as Request).url).toBe("https://api.example.test/health");
  });
});
