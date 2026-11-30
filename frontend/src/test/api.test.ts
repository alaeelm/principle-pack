import { describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../api";

describe("api client", () => {
  it("returns parsed JSON", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ version: "1" }), { status: 200 })));
    await expect(api.status()).resolves.toEqual({ version: "1" });
  });

  it("turns error responses into ApiError with detail and problems", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "The revision was not saved.", problems: ["Line 1: no tag"] }), { status: 400 })));
    const err = await api.revise("d", "p-1", "Ben", "x").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(400);
    expect(err.message).toBe("The revision was not saved.");
    expect(err.problems).toEqual(["Line 1: no tag"]);
  });

  it("explains a network failure", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    const err = await api.packs().catch((e) => e);
    expect(err.status).toBe(0);
    expect(err.message).toMatch(/cannot be reached/);
  });

  it("sends review actions as JSON and uploads as multipart", async () => {
    const fetchMock = vi.fn(async (_u: RequestInfo | URL, _i?: RequestInit) => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await api.review("d 1", "p-4.3~2", "accept", "Ana", "");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/drafts/d%201/principles/p-4.3~2/accept");
    expect(JSON.parse(init!.body as string)).toEqual({ reviewer: "Ana", note: "" });
    await api.evaluate("pk", "offline", [new File(["x"], "a.docx")]);
    const body = fetchMock.mock.calls[1][1]!.body as FormData;
    expect(body.get("pack_id")).toBe("pk");
    expect((body.get("files") as File).name).toBe("a.docx");
  });
});
