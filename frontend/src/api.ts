import type { DraftSummary, Evaluation, PackSummary, Report, ReportSummary, Status, Workspace } from "./types";

/** An API failure with the server's message and, for rejected revisions, one problem per line. */
export class ApiError extends Error {
  constructor(public status: number, message: string, public problems: string[] = []) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, { headers: { Accept: "application/json" }, ...init });
  } catch {
    throw new ApiError(0, "The server cannot be reached. Check that Principle Pack is running.");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body && typeof body.detail === "string" ? body.detail : `Request failed (${response.status}).`;
    throw new ApiError(response.status, detail, Array.isArray(body?.problems) ? body.problems : []);
  }
  return body as T;
}

const json = (data: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json", Accept: "application/json" },
  body: JSON.stringify(data),
});

export const api = {
  status: () => request<Status>("/api/status"),
  drafts: () => request<DraftSummary[]>("/api/drafts"),
  draft: (id: string) => request<Workspace>(`/api/drafts/${encodeURIComponent(id)}`),
  pack: (id: string) => request<Workspace>(`/api/packs/${encodeURIComponent(id)}`),
  packs: () => request<PackSummary[]>("/api/packs"),
  reports: (packId?: string) => request<ReportSummary[]>(`/api/reports${packId ? `?pack_id=${encodeURIComponent(packId)}` : ""}`),
  report: (id: string) => request<Report>(`/api/reports/${encodeURIComponent(id)}`),
  evaluation: (id: string) => request<Evaluation>(`/api/evaluations/${encodeURIComponent(id)}`),
  createDraft: (file: File, name: string, extraction: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("name", name);
    form.append("extraction", extraction);
    return request<Workspace>("/api/drafts", { method: "POST", body: form });
  },
  createSample: (extraction: string) => {
    const form = new FormData();
    form.append("extraction", extraction);
    return request<Workspace>("/api/drafts/sample", { method: "POST", body: form });
  },
  editText: (draftId: string, key: string) =>
    request<{ text: string }>(`/api/drafts/${encodeURIComponent(draftId)}/principles/${encodeURIComponent(key)}/edit-text`),
  review: (draftId: string, key: string, action: "accept" | "return", reviewer: string, note: string) =>
    request<Workspace>(`/api/drafts/${encodeURIComponent(draftId)}/principles/${encodeURIComponent(key)}/${action}`, json({ reviewer, note })),
  revise: (draftId: string, key: string, editor: string, text: string) =>
    request<Workspace>(`/api/drafts/${encodeURIComponent(draftId)}/principles/${encodeURIComponent(key)}/revise`, json({ editor, text })),
  save: (draftId: string, name: string) => request<{ pack_id: string }>(`/api/drafts/${encodeURIComponent(draftId)}/save`, json({ name })),
  evaluate: (packId: string, engine: string, files: File[]) => {
    const form = new FormData();
    form.append("pack_id", packId);
    form.append("engine", engine);
    files.forEach((f) => form.append("files", f));
    return request<Evaluation>("/api/evaluations", { method: "POST", body: form });
  },
};
