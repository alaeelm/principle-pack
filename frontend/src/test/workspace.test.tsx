import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import draft from "./fixtures/draft.json";
import pack from "./fixtures/pack.json";
import { mockApi, renderAt } from "./helpers";

describe("draft overview (A1, A2)", () => {
  it("shows the structure in deck order, the principles and the progress", async () => {
    mockApi({ [`GET /api/drafts/${draft.id}`]: draft });
    renderAt(`/drafts/${draft.id}`);
    const structure = await screen.findByRole("region", { name: /structure of the deck/i });
    const titles = within(structure).getAllByRole("link").map((a) => a.textContent ?? "");
    const order = ["Cover", "Context, objectives and scope", "Definitions", "Mapping a segment", "Cutting the inspection sample",
      "The margin of caution", "Appendix", "Overlapping inspection windows", "Rules carried by the appendix"];
    const positions = order.map((t) => titles.indexOf(t));
    expect(positions.every((p) => p >= 0)).toBe(true);
    expect([...positions].sort((a, b) => a - b)).toEqual(positions);
    expect(screen.getByText(/Review progress: 3 \/ 21 principles accepted/)).toBeInTheDocument();
    const principles = screen.getByRole("region", { name: /principles \(21\)/i });
    expect(within(principles).getAllByText("Principle")).toHaveLength(21);
    expect(within(principles).getAllByTitle(/also printed on another principle/)).toHaveLength(2);
    expect(within(principles).getByText("Returned for revision")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save validated pack" })).toBeDisabled();
    expect(screen.getByRole("link", { name: "Review next principle" })).toHaveAttribute("href", `/drafts/${draft.id}/items/${draft.next_key}`);
  });

  it("shows a saved pack read-only with its downloads and reports", async () => {
    mockApi({ [`GET /api/packs/${pack.id}`]: pack, [`GET /api/reports?pack_id=${pack.id}`]: [] });
    renderAt(`/library/${pack.id}`);
    expect(await screen.findByText(/Saved packs cannot be changed/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /download the source standard/i })).toHaveAttribute("href", `/library/${pack.id}/source`);
    expect(screen.queryByRole("button", { name: "Save validated pack" })).not.toBeInTheDocument();
    expect(await screen.findByText(/No document has been evaluated/)).toBeInTheDocument();
  });

  it("explains a missing draft", async () => {
    mockApi({});
    renderAt("/drafts/nope");
    expect(await screen.findByRole("alert")).toHaveTextContent(/nothing at this address/);
  });
});
