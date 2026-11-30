import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import App from "../App";

export type Handler = (init: RequestInit | undefined, url: string) => { status?: number; body: unknown };
export type Routes = Record<string, Handler | unknown>;

/** Mock fetch: keys are "METHOD /path?query"; values are a body (200) or a handler returning {status, body}. */
export function mockApi(routes: Routes) {
  const calls: { method: string; url: string; init?: RequestInit }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = (init?.method ?? "GET").toUpperCase();
    calls.push({ method, url, init });
    const route = routes[`${method} ${url}`];
    if (route === undefined) return new Response(JSON.stringify({ detail: `No mock for ${method} ${url}` }), { status: 404 });
    const result = typeof route === "function" ? (route as Handler)(init, url) : { body: route };
    return new Response(JSON.stringify(result.body), { status: result.status ?? 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

export function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

export const offlineStatus = { version: "1.0.0", claude_available: false, model: "claude-opus-5-5", max_upload_mb: 25 };
export const claudeStatus = { ...offlineStatus, claude_available: true };
