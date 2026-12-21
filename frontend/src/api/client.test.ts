import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, tokenStore, withQuery } from "./client";

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("drops empty query values", () => {
    expect(withQuery("/api/providers", { search: "", status: "active", offset: 0, x: undefined })).toBe(
      "/api/providers?status=active&offset=0",
    );
  });

  it("sends the bearer token and JSON body", async () => {
    tokenStore.set("abc");
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ ok: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await api("/api/payers", { method: "POST", body: { name: "Aetna" } });
    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer abc");
    expect(init.body).toBe('{"name":"Aetna"}');
  });

  it("turns validation errors into readable messages", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ detail: [{ loc: ["body", "npi"], msg: "Invalid NPI check digit" }] }), { status: 422 }),
      ),
    );
    const error = await api("/api/providers").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(422);
    expect((error as ApiError).message).toBe("npi: Invalid NPI check digit");
  });
});
