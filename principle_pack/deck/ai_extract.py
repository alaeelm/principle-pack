"""Claude as a second rule reader: extraction from any layout, checked word for word against the PDF.

Claude reads the PDF and returns the structure, definitions and principles in a fixed JSON
shape. The code then checks every returned text against the PDF's own words: text that cannot
be found is flagged (or dropped when nothing of the item can be found), so no rule can be
invented or reworded. When the layout reader also understands the deck, both readings are
compared and every difference is reported to the reviewer.
"""
import base64
import json
import re
from typing import Dict, List, Optional, Tuple

import anthropic
import fitz

from ..config import claude_model
from ..model import (Deck, DeckMetadata, Definition, ExtractionInfo, Figure, Flag, LegendEntry, Node, Principle,
                     Statement)
from ..textutil import normalize, sha256, slugify
from .reader import DeckError, flag_items

MAX_TOKENS = 64000
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_GAP = 3  # words of other table cells that may sit between two words of an extracted text

SYSTEM = """You extract the content of a standard (a rulebook) from a PDF, exactly as printed.

Return the document's structure, its definitions, its principles (the numbered rules it states) and the documents its reference column cites.

Copy rules:
- Copy every text character for character from the PDF. Never rephrase, shorten, correct, merge or complete a text.
- A principle has an identifier exactly as printed (for example "6.2 (quater)"; join an identifier wrapped over two lines), a headline (its first, usually bold, sentence), its bullet points as separate strings, and its reference cell ("" when blank).
- Include every principle, even when two principles print the same identifier, and a principle that continues on the next page (list both pages).
- When the body of a principle is a figure, set is_figure, copy the figure's caption text, give figure_box as [x0, y0, x1, y1] fractions of the page (0 to 1) around the drawing, and write figure_description: two to six plain sentences describing only what the drawing shows.
- A definition has its printed identifier ("" when none), the concept, its defining sentence as headline, its bullets and its reference cell.
- Only items printed in the document's principle and definition tables count. Do not turn amendment tables, version tables, legends or worked examples into principles.
- Sections: list front matter, sections, subsections and appendices in page order with their number ("" when none), title, kind, first page and the number of their parent section ("" for top level).
- Pages are 1-based PDF page numbers."""

_STR = {"type": "string"}
_INT = {"type": "integer"}
_STRS = {"type": "array", "items": _STR}


def _obj(props: Dict) -> Dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


SCHEMA = _obj({
    "metadata": _obj({"code": _STR, "title": _STR, "issue_date": _STR, "publisher": _STR}),
    "sections": {"type": "array", "items": _obj({
        "number": _STR, "title": _STR, "kind": {"type": "string", "enum": ["front-matter", "section", "subsection", "appendix"]},
        "start_page": _INT, "parent_number": _STR})},
    "definitions": {"type": "array", "items": _obj({
        "printed_id": _STR, "concept": _STR, "headline": _STR, "bullets": _STRS, "reference": _STR, "page": _INT,
        "section_number": _STR})},
    "principles": {"type": "array", "items": _obj({
        "printed_id": _STR, "headline": _STR, "bullets": _STRS, "caption": _STR, "is_figure": {"type": "boolean"},
        "figure_box": {"type": "array", "items": {"type": "number"}}, "figure_description": _STRS,
        "reference": _STR, "pages": {"type": "array", "items": _INT}, "section_number": _STR})},
    "cited_documents": {"type": "array", "items": _obj({"cited_as": _STR, "document": _STR, "description": _STR, "page": _INT})},
})


class ExtractionUnavailable(RuntimeError):
    """Claude could not return a usable extraction."""


class ClaudeExtractor:
    def __init__(self, client=None, model: Optional[str] = None):
        self.client = client if client is not None else anthropic.Anthropic()
        self.model = model or claude_model()

    def request(self, data: bytes, filename: str) -> dict:
        return dict(
            model=self.model, max_tokens=MAX_TOKENS, betas=[FALLBACK_BETA], fallbacks="default",
            thinking={"type": "adaptive"},
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
            system=SYSTEM,
            messages=[{"role": "user", "content": [
                {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                "data": base64.b64encode(data).decode("ascii")}, "title": filename},
                {"type": "text", "text": "Extract this standard as specified. Copy all texts verbatim."},
            ]}],
        )

    def extract(self, data: bytes, filename: str) -> Tuple[dict, str]:
        try:
            with self.client.beta.messages.stream(**self.request(data, filename)) as stream:
                message = stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise ExtractionUnavailable("Claude rejected the Anthropic credential.") from exc
        except anthropic.RateLimitError as exc:
            raise ExtractionUnavailable("Claude is rate limited.") from exc
        except anthropic.APIStatusError as exc:
            raise ExtractionUnavailable(f"Claude returned an API error ({exc.status_code}).") from exc
        except anthropic.APIConnectionError as exc:
            raise ExtractionUnavailable("Claude could not be reached.") from exc
        stop = getattr(message, "stop_reason", None)
        if stop in ("refusal", "max_tokens"):
            raise ExtractionUnavailable("Claude did not return a complete extraction (" + stop + ").")
        text = next((b.text for b in getattr(message, "content", []) if getattr(b, "type", None) == "text"), "")
        try:
            result = json.loads(text)
            if not isinstance(result.get("principles"), list):
                raise TypeError("no principles")
        except (ValueError, TypeError, AttributeError) as exc:
            raise ExtractionUnavailable("Claude's extraction was not valid JSON.") from exc
        return result, getattr(message, "model", None) or self.model


# ----------------------------------------------------------------------------- verification

def _words(text: str) -> List[str]:
    return [w for w in re.findall(r"[a-z0-9§]+", normalize(text).lower().replace("-\n", "")) if w]


class PdfText:
    """The PDF's own words, page by page, used to check every extracted text."""

    def __init__(self, data: bytes):
        doc = fitz.open(stream=data, filetype="pdf")
        try:
            self.pages = [_words(page.get_text("text").replace("-\n", "-")) for page in doc]
            self.sizes = [(page.rect.width, page.rect.height) for page in doc]
            self.blocks = [[re.sub(r"\s+", " ", b[4]).strip() for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
                           for page in doc]
        finally:
            doc.close()

    def find(self, text: str, pages: List[int]) -> Optional[int]:
        """Page (1-based) where all words of `text` appear in order, at most MAX_GAP other words apart; else None."""
        target = _words(text)
        if not target:
            return None
        order = [p for p in pages if 1 <= p <= len(self.pages)]
        order += [p for p in range(1, len(self.pages) + 1) if p not in order]
        for p in order:
            if self._match(self.pages[p - 1], target):
                return p
        return None

    @staticmethod
    def _match(stream: List[str], target: List[str]) -> bool:
        first = target[0]
        for start, w in enumerate(stream):
            if w != first:
                continue
            pos, ok = start, True
            for t in target[1:]:
                window = stream[pos + 1: pos + 2 + MAX_GAP]
                if t not in window:
                    ok = False
                    break
                pos = pos + 1 + window.index(t)
            if ok:
                return True
        return False


# ----------------------------------------------------------------------------- building a deck

def build_deck(data: bytes, filename: str, result: dict, model: str) -> Deck:
    pdf = PdfText(data)
    page_count = len(pdf.pages)
    info = ExtractionInfo(method="claude", model=model)
    md = result.get("metadata") or {}
    metadata = DeckMetadata(code=md.get("code", ""), title=md.get("title", ""), issue_date=md.get("issue_date", ""),
                            publisher=md.get("publisher", ""))

    # structure
    top: List[Node] = []
    by_number: Dict[str, Node] = {}
    used_keys = set()

    def key_for(base: str) -> str:
        key, n = base, 2
        while key in used_keys:
            key, n = f"{base}~{n}", n + 1
        used_keys.add(key)
        return key

    sections = sorted([s for s in result.get("sections") or [] if isinstance(s, dict)], key=lambda s: s.get("start_page", 0))
    for s in sections:
        number = (s.get("number") or "").strip() or None
        title = (s.get("title") or "").strip() or (f"Section {number}" if number else "Untitled")
        kind = s.get("kind") or "section"
        parent = by_number.get((s.get("parent_number") or "").strip()) if kind != "front-matter" else None
        if kind == "front-matter":
            base = f"s-front-{slugify(title)}"
        elif number:
            base = f"s-{number}"
        else:
            base = f"s-{parent.number if parent else 'x'}-{slugify(title)}"
        node = Node(key=key_for(base), kind=kind if parent or kind in ("front-matter", "section", "appendix") else "section",
                    number=number, title=title, pages=[max(1, int(s.get("start_page") or 1))])
        if parent is not None:
            node.kind = "appendix" if parent.kind == "appendix" else ("appendix" if kind == "appendix" else "subsection")
            parent.children.append(node)
        else:
            top.append(node)
        if number:
            by_number[number] = node
    _assign_pages(top, page_count)

    def node_for(section_number: str, page: int) -> Node:
        node = by_number.get((section_number or "").strip())
        if node is not None:
            return node
        best = None
        for n in top:
            if page in n.pages:
                best = n
                for c in n.children:
                    if page in c.pages:
                        best = c
        return best or (top[0] if top else Node(key="s-document", kind="section", title="Document", pages=[1]))

    def check(texts: List[Tuple[str, str]], pages: List[int], label: str) -> Tuple[List[str], int]:
        missing = [what for what, text in texts if text.strip() and pdf.find(text, pages) is None]
        found = sum(1 for _, text in texts if text.strip()) - len(missing)
        for what in missing:
            info.unverified.append(f"{label}: the {what} was not found word for word in the PDF.")
        return missing, found

    # definitions
    definitions: List[Definition] = []
    for d in result.get("definitions") or []:
        printed = (d.get("printed_id") or "").strip() or None
        concept = (d.get("concept") or "").strip()
        page = int(d.get("page") or 1)
        texts = [("defining sentence", d.get("headline", ""))] + [(f"bullet {i}", b) for i, b in enumerate(d.get("bullets") or [], 1)]
        missing, found = check(texts, [page], f"Definition {printed or concept}")
        if found == 0:
            info.notes.append(f"Definition {printed or concept} was dropped: none of its text appears in the PDF.")
            continue
        base = "d-" + slugify(printed or concept)
        key, n = base, 2
        while any(x.key == key for x in definitions):
            key, n = f"{base}~{n}", n + 1
        node = node_for(d.get("section_number", ""), page)
        definitions.append(Definition(key=key, printed_id=printed, concept=concept, headline=d.get("headline", "").strip(),
                                      bullets=[b.strip() for b in d.get("bullets") or []], reference=(d.get("reference") or "").strip(),
                                      page=page, node_key=node.key))
        node.item_keys.append(key)

    # principles and their figures
    principles: List[Principle] = []
    figures: List[Figure] = []
    for item in result.get("principles") or []:
        printed = re.sub(r"\s+", " ", (item.get("printed_id") or "").strip())
        if not printed:
            continue
        pages = sorted({int(p) for p in item.get("pages") or [] if 1 <= int(p) <= page_count}) or [1]
        caption = (item.get("caption") or "").strip() or None
        texts = [("headline", item.get("headline", "")), ("caption", caption or "")] + \
                [(f"bullet {i}", b) for i, b in enumerate(item.get("bullets") or [], 1)]
        missing, found = check(texts, pages, f"Principle {printed}")
        if found == 0:
            info.notes.append(f"Principle {printed} was dropped: none of its text appears in the PDF.")
            continue
        occurrence = sum(1 for p in principles if p.printed_id == printed) + 1
        key = "p-" + slugify(printed) + ("" if occurrence == 1 else f"~{occurrence}")
        node = node_for(item.get("section_number", ""), pages[0])
        is_figure = bool(item.get("is_figure"))
        p = Principle(key=key, printed_id=printed, occurrence=occurrence, headline=(item.get("headline") or "").strip(),
                      bullets=[b.strip() for b in item.get("bullets") or [] if b.strip()], caption=caption if is_figure else None,
                      body_kind="figure" if is_figure else "text", reference=(item.get("reference") or "").strip(),
                      pages=pages, node_key=node.key)
        if not is_figure and caption:
            p.bullets.append(caption)
        if missing:
            p.flags.append(Flag(code="unverified-text", message=(
                "Claude returned text that is not found word for word in the PDF (" + ", ".join(missing) + "). Check it against the slide.")))
        if len(pages) > 1:
            p.flags.append(Flag(code="continued", message=f"The principle runs over pages {pages[0]}–{pages[-1]}."))
        if is_figure:
            w, h = pdf.sizes[pages[0] - 1]
            box = [float(v) for v in item.get("figure_box") or []]
            if len(box) == 4 and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1:
                bbox = (max(0.0, box[0] - 0.02) * w, max(0.0, box[1] - 0.02) * h, min(1.0, box[2] + 0.02) * w, min(1.0, box[3] + 0.02) * h)
            else:
                bbox = (0.0, 0.0, w, h)
            fig = Figure(key=f"fig-{key}", owner_key=key, page=pages[0], bbox=tuple(round(v, 1) for v in bbox), caption=caption,
                         description=[s.strip() for s in item.get("figure_description") or [] if s.strip()])
            figures.append(fig)
            p.figure_key = fig.key
        principles.append(p)
        node.item_keys.append(key)
    flag_items(principles, definitions)

    # prose of each part: the PDF's own text blocks that are not item text
    item_text = " ".join(normalize(x.wording) for x in principles) + " " + " ".join(normalize(x.text) for x in definitions)
    for page in range(1, page_count + 1):
        node = node_for("", page)
        for block in pdf.blocks[page - 1]:
            text = normalize(block)
            if len(text.split()) >= 4 and text not in item_text:
                node.statements.append(Statement(text=text, page=page, kind="paragraph"))

    legend = [LegendEntry(cited_as=c.get("cited_as", ""), document=c.get("document", ""), description=c.get("description", ""),
                          page=int(c.get("page") or 1)) for c in result.get("cited_documents") or [] if c.get("cited_as")]
    if not principles:
        raise DeckError("Claude found no principle in this PDF that could be verified against its text.")
    return Deck(filename=filename, sha256=sha256(data), page_count=page_count, metadata=metadata, structure=top,
                definitions=definitions, principles=principles, figures=figures, legend=legend, extraction=info)


def _assign_pages(top: List[Node], page_count: int) -> None:
    starts = [n.pages[0] for n in top]
    for i, n in enumerate(top):
        end = (starts[i + 1] - 1) if i + 1 < len(top) else page_count
        n.pages = list(range(n.pages[0], max(n.pages[0], end) + 1))
        child_starts = [c.pages[0] for c in n.children]
        for j, c in enumerate(n.children):
            cend = (child_starts[j + 1] - 1) if j + 1 < len(n.children) else n.pages[-1]
            c.pages = list(range(c.pages[0], max(c.pages[0], cend) + 1)) if c.pages[0] <= n.pages[-1] else [c.pages[0]]
            if j + 1 < len(n.children) and child_starts[j + 1] == c.pages[0]:
                c.pages = [c.pages[0]]


# ----------------------------------------------------------------------------- comparison

def compare(layout: Deck, claude: Deck) -> List[str]:
    """Differences between two readings of the same deck, matched by printed identifier and occurrence."""
    def index(deck: Deck):
        return {(p.printed_id, p.occurrence): p for p in deck.principles}
    a, b = index(layout), index(claude)
    out = []
    for k in a:
        if k not in b:
            out.append(f"Principle {k[0]}{' (occurrence ' + str(k[1]) + ')' if k[1] > 1 else ''} was found by the layout reader only.")
    for k in b:
        if k not in a:
            out.append(f"Principle {k[0]}{' (occurrence ' + str(k[1]) + ')' if k[1] > 1 else ''} was found by Claude only.")
    for k in a:
        if k in b:
            pa, pb = a[k], b[k]
            if normalize(pa.headline).lower() != normalize(pb.headline).lower():
                out.append(f"Principle {k[0]}: the two readers give different headlines.")
            if len(pa.bullets) != len(pb.bullets):
                out.append(f"Principle {k[0]}: the layout reader found {len(pa.bullets)} bullets, Claude {len(pb.bullets)}.")
            if pa.body_kind != pb.body_kind:
                out.append(f"Principle {k[0]}: only one reader treats its body as a figure.")
    da = {d.printed_id or d.concept for d in layout.definitions}
    db = {d.printed_id or d.concept for d in claude.definitions}
    for x in sorted(da - db):
        out.append(f"Definition {x} was found by the layout reader only.")
    for x in sorted(db - da):
        out.append(f"Definition {x} was found by Claude only.")
    return out
