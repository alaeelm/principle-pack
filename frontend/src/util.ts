import type { Citation, Deck, DeckNode, Definition, Principle, Reading, ReviewStatus, Verdict } from "./types";

export const REVIEW_LABELS: Record<ReviewStatus, string> = {
  pending: "Pending review", accepted: "Accepted", returned: "Returned for revision", revised: "Revised, awaiting review",
};
export const VERDICT_LABELS: Record<Verdict, string> = {
  consistent: "Consistent", partial: "Partly addressed", conflicts: "Conflict", not_addressed: "Not addressed",
};
export const VERDICTS: Verdict[] = ["consistent", "partial", "conflicts", "not_addressed"];
export const KIND_LABELS: Record<string, string> = {
  principle: "principle", section: "section", appendix: "appendix", concept: "defined concept",
  "external-document": "external document", series: "series", "this-issue": "this issue", internal: "part of this deck",
};

/** Present labels and table rows from the standard in plain punctuation ("A — B" becomes "A: B", "x · y" becomes "x; y"). */
export function tidy(text: string): string {
  return text.replace(/ — /g, ": ").replace(/ · /g, "; ");
}

export function formatTime(value?: string | null): string {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString("en-GB", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC";
}

export function pageRange(pages: number[]): string {
  if (!pages.length) return "";
  return pages.length > 1 ? `p.${pages[0]}–${pages[pages.length - 1]}` : `p.${pages[0]}`;
}

export function* walk(nodes: DeckNode[]): Generator<DeckNode> {
  for (const n of nodes) {
    yield n;
    yield* walk(n.children);
  }
}

export function findNode(deck: Deck, key: string): DeckNode | undefined {
  for (const n of walk(deck.structure)) if (n.key === key) return n;
  return undefined;
}

export function nodeChain(deck: Deck, key: string): DeckNode[] {
  const search = (nodes: DeckNode[], trail: DeckNode[]): DeckNode[] | null => {
    for (const n of nodes) {
      if (n.key === key) return [...trail, n];
      const found = search(n.children, [...trail, n]);
      if (found) return found;
    }
    return null;
  };
  return search(deck.structure, []) ?? [];
}

export function nodeLabel(n: DeckNode): string {
  if (n.kind === "front-matter") return `Front matter: ${n.title}`;
  if (!n.number) return n.title;
  if (n.kind === "appendix" && n.number.includes(".")) return `Appendix ${n.number}: ${n.title}`;
  return `Section ${n.number}: ${n.title}`;
}

export function findItem(deck: Deck, key: string): Principle | Definition | undefined {
  return deck.principles.find((p) => p.key === key) ?? deck.definitions.find((d) => d.key === key);
}

export function sourceHref(base: string, key: string): string {
  if (key.startsWith("s-")) return `${base}/nodes/${encodeURIComponent(key)}`;
  if (key.startsWith("fig-")) return "";
  return `${base}/items/${encodeURIComponent(key)}`;
}

export interface WordingPart { text: string; citation?: Citation; target?: string }

/** Split the wording into plain text and the targets it names, in order, without overlaps. */
export function wordingParts(reading: Reading): WordingPart[] {
  const marks = reading.citations
    .filter((c) => c.origin === "wording" && c.start != null && c.end != null)
    .sort((a, b) => (a.start as number) - (b.start as number));
  const parts: WordingPart[] = [];
  let pos = 0;
  for (const c of marks) {
    const start = c.start as number;
    const end = c.end as number;
    if (start < pos) continue;
    if (start > pos) parts.push({ text: reading.wording.slice(pos, start) });
    const target = reading.added.find((s) => s.via && s.via.toLowerCase() === c.text.toLowerCase())?.id;
    parts.push({ text: reading.wording.slice(start, end), citation: c, target });
    pos = end;
  }
  if (pos < reading.wording.length) parts.push({ text: reading.wording.slice(pos) });
  return parts;
}

export function unresolved(reading: Reading): Citation[] {
  return reading.citations.filter((c) => c.status !== "resolved");
}

const KEY = "principle-pack.reviewer";
export function rememberedName(): string {
  try {
    return window.localStorage.getItem(KEY) ?? "";
  } catch {
    return "";
  }
}
export function rememberName(name: string): void {
  try {
    window.localStorage.setItem(KEY, name);
  } catch {
    /* storage unavailable: the name is simply not remembered */
  }
}
