import { describe, expect, it } from "vitest";
import draft from "./fixtures/draft.json";
import type { Workspace } from "../types";
import { findNode, nodeChain, nodeLabel, pageRange, wordingParts } from "../util";

const ws = draft as unknown as Workspace;

describe("util", () => {
  it("splits the wording into named targets and marks unresolved ones", () => {
    const parts = wordingParts(ws.readings["p-6.4"]);
    const section9 = parts.find((p) => p.text === "section 9");
    expect(section9?.citation?.status).toBe("unresolved");
    expect(parts.map((p) => p.text).join("")).toBe(ws.readings["p-6.4"].wording);
    const concept = parts.find((p) => p.text === "condition grade");
    expect(concept?.target).toMatch(/^s\d+$/);
  });

  it("finds nodes and their labels", () => {
    expect(nodeLabel(findNode(ws.deck, "s-7.1")!)).toBe("Appendix 7.1 — Overlapping inspection windows");
    expect(nodeChain(ws.deck, "s-6.2").map((n) => n.key)).toEqual(["s-6", "s-6.2"]);
    expect(pageRange([5, 6, 7, 8])).toBe("p.5–8");
    expect(pageRange([16])).toBe("p.16");
  });
});
