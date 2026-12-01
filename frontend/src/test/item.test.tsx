import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import draft from "./fixtures/draft.json";
import { mockApi, renderAt } from "./helpers";

const base = `/drafts/${draft.id}`;

describe("principle page (A3, A4, N4, N5)", () => {
  it("shows a figure principle with its interpretation and traced sentences", async () => {
    mockApi({ [`GET /api/drafts/${draft.id}`]: draft });
    renderAt(`${base}/items/p-4.2`);
    const img = await screen.findByAltText("Figure of principle 4.2");
    expect(img).toHaveAttribute("src", `${base}/figures/fig-p-4.2.png`);
    expect(screen.getByText(/The figure shows a row of six boxes/)).toBeInTheDocument();
    expect(screen.getByText("“Every segment receives exactly one condition grade for an inspection window.”")).toBeInTheDocument();
    const source = screen.getByRole("link", { name: "Principle 4.1, page 17" });
    expect(source).toHaveAttribute("href", `${base}/items/p-4.1`);
  });

  it("keeps an absent target visibly unresolved", async () => {
    mockApi({ [`GET /api/drafts/${draft.id}`]: draft });
    renderAt(`${base}/items/p-6.4`);
    expect(await screen.findByText(/Unresolved: “section 9”/)).toBeInTheDocument();
    expect(screen.getByText(/Unresolved: “NCS-TRK-2019, §3”/)).toBeInTheDocument();
    expect(screen.getByText(/Section 9 was withdrawn with them/)).toBeInTheDocument();
    expect(screen.getAllByText("Related mentions in the standard:").length).toBeGreaterThan(0);
  });

  it("accepts a principle and moves to the next one", async () => {
    const accepted = { ...draft, next_key: "p-5.1" };
    const calls = mockApi({
      [`GET /api/drafts/${draft.id}`]: draft,
      [`POST /api/drafts/${draft.id}/principles/p-4.3/accept`]: accepted,
    });
    renderAt(`${base}/items/p-4.3`);
    await userEvent.type(await screen.findByLabelText("Reviewer"), "Ana");
    await userEvent.click(screen.getByRole("button", { name: "Accept principle 4.3" }));
    await waitFor(() => expect(screen.getByText(/The inspection window covers at least five consecutive years/, { selector: ".headline" })).toBeInTheDocument());
    const post = calls.find((c) => c.method === "POST")!;
    expect(JSON.parse(post.init!.body as string)).toEqual({ reviewer: "Ana", note: "" });
    expect(window.localStorage.getItem("principle-pack.reviewer")).toBe("Ana");
  });

  it("asks for a note before returning a principle", async () => {
    const calls = mockApi({ [`GET /api/drafts/${draft.id}`]: draft });
    renderAt(`${base}/items/p-4.3`);
    await userEvent.type(await screen.findByLabelText("Reviewer"), "Ana");
    await userEvent.click(screen.getByRole("button", { name: "Return for revision" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/note that explains what to revise/);
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });

  it("shows the editor for a returned principle and the problems of a rejected revision", async () => {
    mockApi({
      [`GET /api/drafts/${draft.id}`]: draft,
      [`GET /api/drafts/${draft.id}/principles/p-5.4/edit-text`]: { text: "“A quote.” [d-3.3]" },
      [`POST /api/drafts/${draft.id}/principles/p-5.4/revise`]: () => ({ status: 400, body: { detail: "The revision was not saved.", problems: ["Line 1: there is no source tag such as [d-3.1] at the end of the sentence."] } }),
    });
    renderAt(`${base}/items/p-5.4`);
    const editor = await screen.findByRole("form", { name: "Revise the enriched reading" });
    const box = await within(editor).findByLabelText(/Added sentences/);
    expect(box).toHaveValue("“A quote.” [d-3.3]");
    await userEvent.clear(box);
    await userEvent.type(box, "No tag");
    await userEvent.type(within(editor).getByLabelText("Editor"), "Ben");
    await userEvent.click(within(editor).getByRole("button", { name: "Save revision" }));
    expect(await within(editor).findByText(/no source tag/)).toBeInTheDocument();
    expect(screen.getAllByText(/Trim the appendix material/).length).toBeGreaterThan(0);
  });

  it("shows a definition with its slide", async () => {
    mockApi({ [`GET /api/drafts/${draft.id}`]: draft });
    renderAt(`${base}/items/d-missing-year`);
    expect(await screen.findByRole("heading", { name: "Missing year" })).toBeInTheDocument();
    expect(screen.getByText("No printed identifier", { exact: false })).toBeInTheDocument();
    expect(screen.getByAltText("Slide 21")).toHaveAttribute("src", `${base}/pages/21.png`);
  });

  it("shows a part of the deck with its text", async () => {
    mockApi({ [`GET /api/drafts/${draft.id}`]: draft });
    renderAt(`${base}/nodes/s-6.2`);
    expect(await screen.findByRole("heading", { name: "Section 6.2: The margin of caution" })).toBeInTheDocument();
    expect(screen.getAllByText(/margin of caution/).length).toBeGreaterThan(2);
  });
});
