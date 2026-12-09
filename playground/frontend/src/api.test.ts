import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, createWorkspace, parseDetail } from "./api";

afterEach(() => vi.unstubAllGlobals());

const json = (body: unknown, status: number) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("parseDetail", () => {
  it("reads a string detail", async () => {
    expect(await parseDetail(json({ detail: "x" }, 409))).toBe("x");
  });
  it("joins validation messages", async () => {
    const r = json({ detail: [{ msg: "a" }, { msg: "b" }] }, 422);
    expect(await parseDetail(r)).toBe("a; b");
  });
  it("falls back to the HTTP text for non-JSON bodies", async () => {
    const r = new Response("", { status: 502, statusText: "Bad Gateway" });
    expect(await parseDetail(r)).toBe("Bad Gateway");
  });
  it("uses a non-JSON body as text", async () => {
    expect(await parseDetail(new Response("boom", { status: 500 }))).toBe("boom");
  });
});

describe("createWorkspace", () => {
  it("throws ApiError with status and detail on 409", async () => {
    const detail = "Maximum number of workspaces reached (5)";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ detail }, 409)));
    const err = await createWorkspace().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(409);
    expect(err.detail).toBe(detail);
  });
});
