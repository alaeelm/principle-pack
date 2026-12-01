import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import draft from "./fixtures/draft.json";
import packs from "./fixtures/packs.json";
import report from "./fixtures/report.json";
import { claudeStatus, mockApi, offlineStatus, renderAt } from "./helpers";

describe("prepare", () => {
  it("reads the supplied deck and opens the draft", async () => {
    const calls = mockApi({
      "GET /api/status": offlineStatus,
      "POST /api/drafts/sample": () => ({ status: 201, body: draft }),
      [`GET /api/drafts/${draft.id}`]: draft,
    });
    renderAt("/prepare");
    await userEvent.click(await screen.findByRole("button", { name: "Read the sample standard" }));
    expect(await screen.findByText(/Review progress/)).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST")!;
    expect((post.init!.body as FormData).get("extraction")).toBe("auto");
  });

  it("offers no technical choices: extraction and engine are chosen automatically", async () => {
    mockApi({ "GET /api/status": claudeStatus, "GET /api/packs": packs });
    const { unmount } = renderAt("/prepare");
    await screen.findByRole("button", { name: "Read the standard" });
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(screen.queryByText(/Claude|layout reader/i)).not.toBeInTheDocument();
    unmount();
    renderAt("/evaluate");
    await screen.findByRole("button", { name: "Evaluate" });
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(screen.queryByText(/engine|Claude|credential/i)).not.toBeInTheDocument();
  });

  it("refuses a non-PDF upload before sending it", async () => {
    const calls = mockApi({ "GET /api/status": offlineStatus });
    renderAt("/prepare");
    await userEvent.upload(await screen.findByLabelText(/Standard \(PDF/), new File(["x"], "notes.txt", { type: "text/plain" }), { applyAccept: false });
    await userEvent.click(screen.getByRole("button", { name: "Read the standard" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/PDF/);
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });
});

describe("library and evaluation (N6, N7)", () => {
  it("lists saved packs", async () => {
    mockApi({ "GET /api/packs": packs, "GET /api/drafts": [] });
    renderAt("/library");
    expect(await screen.findByRole("link", { name: packs[0].name })).toHaveAttribute("href", `/library/${packs[0].id}`);
  });

  it("evaluates a document against the chosen pack and opens the report", async () => {
    const calls = mockApi({
      "GET /api/packs": packs,
      "POST /api/evaluations": () => ({ status: 201, body: { id: "ev-1", pack_id: packs[0].id, created_at: "", engine_requested: "auto", report_ids: [report.id] } }),
      [`GET /api/reports/${report.id}`]: report,
    });
    renderAt(`/evaluate?pack=${packs[0].id}`);
    await userEvent.click(await screen.findByRole("button", { name: "Evaluate" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/at least one document/);
    await userEvent.upload(screen.getByLabelText(/Documents \(DOCX/), new File(["x"], "method-note-zone-north.docx"));
    await userEvent.click(screen.getByRole("button", { name: "Evaluate" }));
    expect(await screen.findByRole("heading", { level: 1, name: /Report on method-note-zone-north.docx/ })).toBeInTheDocument();
    const form = calls.find((c) => c.method === "POST")!.init!.body as FormData;
    expect(form.get("pack_id")).toBe(packs[0].id);
    expect(form.get("engine")).toBe("auto");
  });
});

describe("report (R1–R4, A5)", () => {
  it("names the document and the pack and lists every principle with its result and passage", async () => {
    mockApi({ [`GET /api/reports/${report.id}`]: report });
    renderAt(`/reports/${report.id}`);
    expect(await screen.findByText(report.document.filename, { selector: "b" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: report.pack.name })).toHaveAttribute("href", `/library/${report.pack.id}`);
    expect(screen.getAllByRole("article")).toHaveLength(21);
    for (const id of ["3.7", "6.2 (quater)", "7.7"]) expect(screen.getByRole("article", { name: `Principle ${id}` })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "PDF" })).toHaveAttribute("href", `/reports/${report.id}.pdf`);
    const ledger = screen.getByRole("navigation", { name: /result of each principle/i });
    expect(within(ledger).getAllByRole("link")).toHaveLength(21);
    expect(within(ledger).getByRole("link", { name: /^Principle 5\.1: / })).toHaveAttribute("href", "#f-p-5.1");
    const notAddressed = report.findings.filter((f) => f.status === "not_addressed").length;
    await userEvent.click(screen.getByRole("button", { name: /Not addressed/ }));
    const shown = screen.getAllByRole("article");
    expect(shown).toHaveLength(notAddressed);
    shown.forEach((a) => expect(within(a).getByText("No passage: the document does not address this principle.")).toBeInTheDocument());
  });
});

describe("routing", () => {
  it("shows a not-found page for unknown addresses", async () => {
    mockApi({});
    renderAt("/does/not/exist");
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  });

  it("shows the start page with both workflows", async () => {
    mockApi({ "GET /api/drafts": [], "GET /api/packs": packs, "GET /api/reports": [] });
    renderAt("/");
    expect(await screen.findByRole("link", { name: "Prepare a pack" })).toBeInTheDocument();
    expect(await screen.findByText(packs[0].name)).toBeInTheDocument();
  });
});
