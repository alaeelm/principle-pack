"""Named targets in a principle's wording, and the classification of its Reference cell."""
import re
from typing import List, Optional, Tuple

from ..model import Citation, ContextLine, Deck, Principle
from ..textutil import normalize

_NUM = r"\d+(?:\.\d+)*(?:\s*\((?:bis|ter|quater|quinquies|sexies|[a-z])\))?"
REF_RE = re.compile(
    rf"\b(sections?|appendix|appendices|annex(?:es)?|principles?)\s+({_NUM}(?:\s*(?:,|and|or)\s*{_NUM})*)",
    re.IGNORECASE,
)
_NUM_RE = re.compile(_NUM, re.IGNORECASE)


def _kind(keyword: str) -> str:
    k = keyword.lower()
    if k.startswith("principle"):
        return "principle"
    if k.startswith(("appendix", "appendices", "annex")):
        return "appendix"
    return "section"


def _singular(keyword: str) -> str:
    k = keyword.lower()
    if k.startswith("principle"):
        return "principle"
    if k.startswith(("appendix", "appendices")):
        return "appendix"
    if k.startswith("annex"):
        return "annex"
    return "section"


def _norm_id(text: str) -> str:
    return re.sub(r"\s+", "", normalize(text)).lower()


def find_node_by_number(deck: Deck, number: str, prefer: str):
    nodes = [n for n in deck.iter_nodes() if n.number == number]
    if not nodes:
        return None
    for n in nodes:
        if (prefer == "appendix") == (n.kind == "appendix"):
            return n
    return nodes[0]


def mention_context(deck: Deck, phrase: str, exclude_key: str = "") -> List[ContextLine]:
    """Deck statements and items that mention `phrase` (used to explain an unresolved target)."""
    pattern = re.compile(r"(?<![\w.])" + re.escape(phrase) + r"(?![\w]|\.\d)", re.IGNORECASE)
    out: List[ContextLine] = []
    for n in deck.iter_nodes():
        for s in n.statements:
            if pattern.search(normalize(s.text)):
                out.append(ContextLine(text=s.text, source_key=n.key, page=s.page))
    for p in deck.principles:
        if p.key != exclude_key and pattern.search(normalize(p.wording)):
            out.append(ContextLine(text=p.wording, source_key=p.key, page=p.pages[0]))
    for d in deck.definitions:
        if pattern.search(normalize(d.text)):
            out.append(ContextLine(text=d.text, source_key=d.key, page=d.page))
    return out


def structural_citations(deck: Deck, principle: Principle) -> List[Citation]:
    """Sections, appendices and principles named in the wording, in order of mention."""
    wording = principle.wording
    out: List[Citation] = []
    for m in REF_RE.finditer(wording):
        keyword, numbers = m.group(1), m.group(2)
        kind = _kind(keyword)
        found = list(_NUM_RE.finditer(numbers))
        for i, nm in enumerate(found):
            number = re.sub(r"\s+", " ", nm.group(0)).strip()
            if len(found) == 1:
                text = m.group(0)
                start, end = m.start(), m.end()
            else:
                text = f"{_singular(keyword)} {number}"
                start, end = m.start(2) + nm.start(), m.start(2) + nm.end()
            out.append(_resolve_structural(deck, principle, kind, keyword, number, text, start, end))
    return out


def _resolve_structural(deck: Deck, principle: Principle, kind: str, keyword: str, number: str,
                        text: str, start: int, end: int) -> Citation:
    if kind == "principle":
        targets = [p for p in deck.principles if _norm_id(p.printed_id) == _norm_id(number) and p.key != principle.key]
        if not targets:
            return Citation(text=text, origin="wording", kind="principle", status="unresolved", start=start, end=end,
                            note=f"No principle {number} exists in this deck.",
                            context=mention_context(deck, f"principle {number}", principle.key))
        if len(targets) > 1:
            pages = ", ".join(str(p.pages[0]) for p in targets)
            return Citation(text=text, origin="wording", kind="principle", status="ambiguous", start=start, end=end,
                            target_keys=[p.key for p in targets],
                            note=f"Principle {number} is printed on more than one principle (pages {pages}); no material is brought in.")
        return Citation(text=text, origin="wording", kind="principle", status="resolved", start=start, end=end,
                        target_keys=[targets[0].key], note=f"{targets[0].label}, page {targets[0].pages[0]}.")
    node = find_node_by_number(deck, number, kind)
    if node is None:
        word = _singular(keyword)
        return Citation(text=text, origin="wording", kind=kind, status="unresolved", start=start, end=end,
                        note=f"No {word} {number} exists in this deck; the target is not available.",
                        context=mention_context(deck, f"{word} {number}", principle.key))
    return Citation(text=text, origin="wording", kind=kind, status="resolved", start=start, end=end,
                    target_keys=[node.key], note=f"{node.label}, page{'s' if len(node.pages) > 1 else ''} "
                                                 f"{node.pages[0] if len(node.pages) == 1 else str(node.pages[0]) + '–' + str(node.pages[-1])}.")


def concept_citations(deck: Deck, principle: Principle) -> List[Citation]:
    """Defined concepts named in the wording: longest match first, no overlaps, first mention only."""
    wording = principle.wording
    structural_spans = [(m.start(), m.end()) for m in REF_RE.finditer(wording)]
    candidates: List[Tuple[int, int, str]] = []
    for d in deck.definitions:
        name = d.concept.strip()
        if not name:
            continue
        variants = {name.lower(), (name + "s").lower()}
        if name.lower().endswith("y") and not name.lower().endswith(("ay", "ey", "oy", "uy")):
            variants.add((name[:-1] + "ies").lower())
        for v in variants:
            for m in re.finditer(r"(?<![\w-])" + re.escape(v) + r"(?![\w-])", wording, flags=re.IGNORECASE):
                candidates.append((m.start(), m.end(), d.key))
    candidates.sort(key=lambda c: (-(c[1] - c[0]), c[0]))
    taken: List[Tuple[int, int]] = list(structural_spans)
    chosen: List[Tuple[int, int, str]] = []
    for start, end, key in candidates:
        if any(start < e and s < end for s, e in taken):
            continue
        taken.append((start, end))
        chosen.append((start, end, key))
    chosen.sort()
    seen = set()
    out = []
    for start, end, key in chosen:
        if key in seen:
            continue
        seen.add(key)
        d = deck.definition(key)
        out.append(Citation(text=wording[start:end], origin="wording", kind="concept", status="resolved",
                            target_keys=[key], start=start, end=end, note=f"{d.label}, page {d.page}."))
    return out


def _legend_line(deck: Deck, entry) -> List[ContextLine]:
    node = next((n for n in deck.iter_nodes() if n.kind == "front-matter" and entry.page in n.pages), None)
    key = node.key if node else ""
    return [ContextLine(text=f"{entry.cited_as} — {entry.document}: {entry.description}", source_key=key, page=entry.page)]


def reference_citation(deck: Deck, principle: Principle) -> Citation:
    """Classify the Reference cell: this issue, series, external document or internal (irregular)."""
    ref = principle.reference.strip()
    legend = list(deck.legend)
    if not ref:
        blank = next((e for e in legend if e.cited_as.strip().lower() == "blank cell"), None)
        return Citation(text="", origin="reference", kind="this-issue", status="resolved",
                        note=(blank.description if blank else "The Reference cell is blank: the row was written for this issue."),
                        context=_legend_line(deck, blank) if blank else [])
    m = re.match(r"^(section|appendix|annex|principle)\s+(.+)$", ref, flags=re.IGNORECASE)
    if m:
        kind = _kind(m.group(1))
        number = m.group(2).strip()
        target = None
        if kind == "principle":
            ps = [p for p in deck.principles if _norm_id(p.printed_id) == _norm_id(number)]
            target = ps[0].key if len(ps) == 1 else None
        else:
            node = find_node_by_number(deck, number, kind)
            target = node.key if node else None
        flags = ["irregular"] if legend else []
        note = ("The Reference cell names a part of this deck. " if target else "The Reference cell names a part of this deck that does not exist. ")
        if legend:
            note += f"The deck's list of documents a Reference cell may name (page {legend[0].page}) does not include parts of this deck, so the citation is irregular. It is kept as printed and is not used as material."
        return Citation(text=ref, origin="reference", kind="internal", status="resolved" if target else "unresolved",
                        target_keys=[target] if target else [], note=note, flags=flags)
    best, best_len = None, -1
    for e in legend:
        key = e.cited_as.replace("...", "").replace("…", "").strip().rstrip(",").strip()
        if not key or key.lower() == "blank cell":
            continue
        if ref.lower() == key.lower() or ref.lower().startswith(key.lower()):
            if len(key) > best_len:
                best, best_len = e, len(key)
    if best is None:
        return Citation(text=ref, origin="reference", kind="external-document", status="unresolved",
                        note="The cited document is not described in the deck and is not available.")
    key = best.cited_as.replace("...", "").strip().rstrip(",").strip()
    if ref.lower() == key.lower() and "series" in best.description.lower():
        return Citation(text=ref, origin="reference", kind="series", status="unresolved", context=_legend_line(deck, best),
                        note=f"Names the series ({best.document}); no specific document part is cited, so there is no target to open.")
    return Citation(text=ref, origin="reference", kind="external-document", status="unresolved", context=_legend_line(deck, best),
                    note=f"Cites {best.document}, which is not supplied with the deck; the citation stays unresolved.")
