"""Read a slide-deck standard: metadata, ordered structure, definitions, principles, figures, front tables.

The reader relies on publishing conventions, never on the deck's wording:
section divider slides, slide titles "N | Title", accent-coloured headings, table header
bands with capitalised grey labels, row rules between table rows, and drawn bullet dots.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import fitz

from ..model import (ContentsEntry, Deck, DeckMetadata, Definition, Figure, Flag, LegendEntry, Node,
                     Principle, Statement, Table)
from ..textutil import normalize, sha256, slugify
from .figures import build_figure, figure_shapes
from .layout import Line, PageLayout, Span, build_layout, join_lines


class DeckError(ValueError):
    """The file cannot be read as a slide-deck standard."""


HEADING_RE = re.compile(r"^(Section|Appendix|Annex)\s+(\d+(?:\.\d+)+)\.?\s+(.+?)\.?$", re.IGNORECASE)
FIGURE_RE = re.compile(r"^Figure\s+\d+(?:\.\d+)*\.?", re.IGNORECASE)
SLIDE_TITLE_RE = re.compile(r"^(\d+)\s*\|\s*(.+?)(?:\s*\(\d+\s*/\s*\d+\))?\s*$")
DIVIDER_RE = re.compile(r"^Section\s+(\d+)\.?$", re.IGNORECASE)
CODE_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+$")
DATE_RE = re.compile(r"^\d{1,2}\s+[A-Za-z]+\s+\d{4}$")


def _caps(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and text == text.upper()


def _sentence_case(text: str) -> str:
    t = text.strip()
    return t[:1].upper() + t[1:].lower() if _caps(t) else t


@dataclass
class TableRegion:
    page: int
    x0: float
    x1: float
    top: float
    header_bottom: float
    bottom: float
    columns: List[Tuple[str, float]]
    rows: List[Tuple[float, float]]
    kind: str  # principles | definitions | generic

    def column_of(self, x: float) -> int:
        idx = 0
        for i, (_, cx) in enumerate(self.columns):
            if x >= cx - 8:
                idx = i
        return idx

    def holds(self, line: Line) -> bool:
        return self.x0 - 3 <= line.x0 <= self.x1 + 3 and self.top - 1 <= line.cy <= self.bottom + 1


@dataclass
class Element:
    kind: str  # table | figure | group | kv | line
    x0: float
    x1: float
    y0: float
    payload: object = None
    extra: object = None


def find_tables(L: PageLayout) -> List[TableRegion]:
    candidates = [ln for ln in L.lines if ln.bold and ln.gray and ln.size <= 10.0 and _caps(ln.text)]
    groups: List[List[Line]] = []
    for ln in sorted(candidates, key=lambda l: l.y0):
        for g in groups:
            if abs(g[0].y0 - ln.y0) < 2.0:
                g.append(ln)
                break
        else:
            groups.append([ln])
    headers = [sorted(g, key=lambda l: l.x0) for g in groups if len(g) >= 2]
    regions = []
    for i, hdr in enumerate(headers):
        hy0, hy1 = min(l.y0 for l in hdr), max(l.y1 for l in hdr)
        hx0 = min(l.x0 for l in hdr)
        band = next((d for d in L.drawings if d.kind == "band" and d.y0 - 1 <= (hy0 + hy1) / 2 <= d.y1 + 1 and d.x0 - 1 <= hx0 <= d.x1), None)
        if band is not None:
            x0, x1, top, hbottom = band.x0, band.x1, band.y0, band.y1
        else:
            x0, top, hbottom = hx0 - 6, hy0 - 3, hy1 + 3
            rights = [d.x1 for d in L.drawings if d.kind == "hline" and abs(d.x0 - x0) <= 12 and d.y0 > hy1]
            x1 = max(rights) if rights else L.content_right
        next_top = L.content_bottom
        for later in headers[i + 1:]:
            lx0 = min(l.x0 for l in later)
            if x0 - 3 <= lx0 <= x1:
                next_top = min(l.y0 for l in later) - 3
                lband = next((d for d in L.drawings if d.kind == "band" and d.y0 - 1 <= later[0].cy <= d.y1 + 1), None)
                if lband is not None:
                    next_top = lband.y0
                break
        width = x1 - x0
        rules = sorted(d.y0 for d in L.drawings if d.kind == "hline" and hbottom < d.y0 <= next_top + 0.5
                       and d.x0 >= x0 - 8 and d.x1 <= x1 + 8 and d.w >= 0.6 * width)
        deduped: List[float] = []
        for r in rules:
            if not deduped or r - deduped[-1] > 2:
                deduped.append(r)
        first_col_x = min(l.x0 for l in hdr)
        rows, prev = [], hbottom
        for r in deduped:
            inner = [ln for ln in L.lines if prev < ln.cy < r and x0 - 3 <= ln.x0 <= x1]
            if any(ln.x0 < first_col_x - 3 for ln in inner):
                break
            if inner:
                rows.append((prev, r))
            prev = r
        bottom = rows[-1][1] if rows else hbottom
        up = [l.text.upper() for l in hdr]
        if any("PRINCIPLE" in t for t in up):
            kind = "principles"
        elif any("DEFINITION" in t for t in up) and any("CONCEPT" in t for t in up):
            kind = "definitions"
        else:
            kind = "generic"
        regions.append(TableRegion(L.number, x0, x1, top, hbottom, bottom, [(l.text, l.x0) for l in hdr], rows, kind))
    return regions


class DeckBuilder:
    def __init__(self, layouts: Sequence[PageLayout]):
        self.layouts = list(layouts)
        self.structure: List[Node] = []
        self.contents: List[ContentsEntry] = []
        self._contents_parent: Dict[int, Optional[str]] = {}
        self.definitions: List[Definition] = []
        self.principles: List[Principle] = []
        self.figures: List[Figure] = []
        self.front_tables: List[Table] = []
        self.legend: List[LegendEntry] = []
        self.warnings: List[str] = []
        self._last_item_table: Optional[str] = None
        self._node_keys = set()

    # ------------------------------------------------------------------ build
    def build(self, filename: str, digest: str) -> Deck:
        meta = self._metadata(self.layouts[0]) if self.layouts and self._is_cover(self.layouts[0]) else DeckMetadata()
        section: Optional[Node] = None
        for L in self.layouts:
            divider = self._divider(L)
            if divider:
                number, title = divider
                kind = "appendix" if re.match(r"^(appendix|annex)\b", title, re.IGNORECASE) else "section"
                section = Node(key=self._node_key(f"s-{number}"), kind=kind, number=number, title=title, pages=[L.number])
                self.structure.append(section)
                continue
            if section is None:
                cover = L.number == 1 and self._is_cover(L)
                title = "Cover" if cover else (L.title or f"Page {L.number}")
                node = Node(key=self._node_key(f"s-front-{slugify(title)}"), kind="front-matter", title=title, pages=[L.number])
                self.structure.append(node)
                if self._is_contents(L):
                    self._parse_contents(L)
                if cover:
                    node.statements = [Statement(text=ln.text, page=L.number, kind="paragraph") for ln in L.lines]
                else:
                    self._parse_slide(L, node, front=True)
                continue
            if L.number not in section.pages:
                section.pages.append(L.number)
            self._parse_slide(L, section, front=False)
        self._flag_items()
        self._check_contents()
        return Deck(
            filename=filename, sha256=digest, page_count=len(self.layouts), metadata=meta,
            structure=self.structure, contents=self.contents, definitions=self.definitions,
            principles=self.principles, figures=self.figures, front_tables=self.front_tables,
            legend=self.legend, warnings=self.warnings,
        )

    # ------------------------------------------------------------------ page kinds
    @staticmethod
    def _is_cover(L: PageLayout) -> bool:
        return not L.has_title_rule and any(s.size >= 28 for s in L.all_spans)

    @staticmethod
    def _is_contents(L: PageLayout) -> bool:
        return "CONTENTS" in L.label.upper() or L.title.strip().lower() in ("contents", "document content", "table of contents")

    @staticmethod
    def _divider(L: PageLayout) -> Optional[Tuple[str, str]]:
        if L.has_title_rule:
            return None
        marker = next((s for s in L.all_spans if DIVIDER_RE.match(s.text.strip()) and s.size >= 18), None)
        if marker is None:
            return None
        number = DIVIDER_RE.match(marker.text.strip()).group(1)
        title_spans = [s for s in L.all_spans if s.y0 > marker.y0 + 1 and s.size >= 16 and s.size < 60]
        title = " ".join(s.text for s in sorted(title_spans, key=lambda s: (s.y0, s.x0))).strip()
        return number, title or f"Section {number}"

    def _metadata(self, L: PageLayout) -> DeckMetadata:
        spans = sorted(L.all_spans, key=lambda s: (s.y0, s.x0))
        code = next((s.text.strip() for s in spans if CODE_RE.match(s.text.strip())), "")
        date = next((s.text.strip() for s in spans if DATE_RE.match(s.text.strip())), "")
        title = " ".join(s.text for s in spans if s.size >= 28)
        subtitle = next((s.text for s in spans if 13 <= s.size < 28 and not s.bold and s.text.strip() not in (code, date)), "")
        publisher = " ".join(s.text for s in spans if s.bold and s.size < 28 and s.y0 > L.height / 2 and s.text.strip() not in (code, date))
        return DeckMetadata(code=code, title=title.strip(), subtitle=subtitle.strip(), issue_date=date, publisher=publisher.strip())

    def _parse_contents(self, L: PageLayout) -> None:
        mid = L.width / 2
        lines = [ln for ln in L.lines if ln.size >= 12 and not ln.accent]
        lines.sort(key=lambda ln: (0 if ln.x0 < mid else 1, ln.y0))
        parent = None
        for ln in lines:
            t = ln.text.strip()
            m1 = re.match(r"^(\d+)\.\s+(.+)$", t)
            m2 = re.match(r"^(\d+(?:\.\d+)+)\s+(.+)$", t)
            if m1 and ln.bold:
                parent = m1.group(1)
                self.contents.append(ContentsEntry(number=parent, title=m1.group(2).strip(), level=1))
                self._contents_parent[len(self.contents) - 1] = None
            elif m2:
                self.contents.append(ContentsEntry(number=m2.group(1), title=m2.group(2).strip(), level=2))
                self._contents_parent[len(self.contents) - 1] = parent
            elif parent is not None:
                self.contents.append(ContentsEntry(number=None, title=t, level=2))
                self._contents_parent[len(self.contents) - 1] = parent

    # ------------------------------------------------------------------ nodes
    def _node_key(self, key: str) -> str:
        base, n = key, 2
        while key in self._node_keys:
            key = f"{base}~{n}"
            n += 1
        self._node_keys.add(key)
        return key

    def _child(self, section: Node, number: Optional[str], title: str, keyword: Optional[str]) -> Node:
        key = f"s-{number}" if number else f"s-{section.number}-{slugify(title)}"
        for c in section.children:
            if c.key == key:
                return c
        kind = "appendix" if section.kind == "appendix" or (keyword or "").lower() in ("appendix", "annex") else "subsection"
        node = Node(key=self._node_key(key), kind=kind, number=number, title=title.strip().rstrip("."), pages=[])
        section.children.append(node)
        return node

    def _page_node(self, L: PageLayout, section: Node) -> Node:
        m = SLIDE_TITLE_RE.match(L.title.strip())
        if not m:
            return section
        rest = m.group(2).strip()
        h = HEADING_RE.match(rest)
        if h:
            return self._child(section, h.group(2), h.group(3), h.group(1))
        for idx, e in enumerate(self.contents):
            if e.level == 2 and self._contents_parent.get(idx) == section.number and normalize(e.title).lower() == normalize(rest).lower():
                return self._child(section, e.number, e.title, None)
        return section

    @staticmethod
    def _touch(node: Node, page: int) -> None:
        if page not in node.pages:
            node.pages.append(page)

    # ------------------------------------------------------------------ slides
    def _parse_slide(self, L: PageLayout, section: Node, front: bool) -> None:
        tables = find_tables(L)
        consumed = set()
        elements: List[Element] = []
        for t in tables:
            for ln in L.lines:
                if t.holds(ln):
                    consumed.add(id(ln))
            elements.append(Element("table", t.x0, t.x1, t.top, t))

        # figures announced by a "Figure N" heading
        for ln in L.lines:
            if id(ln) in consumed or not (ln.accent and ln.bold and FIGURE_RE.match(ln.text)):
                continue
            found = self._prose_figure(L, ln, tables, consumed)
            if found is not None:
                fig, label_spans, caption_lines = found
                label_ids = {id(s) for s in label_spans}
                for other in L.lines:
                    if all(id(s) in label_ids for s in other.spans):
                        consumed.add(id(other))
                for c in caption_lines:
                    consumed.add(id(c))
                consumed.add(id(ln))
                elements.append(Element("figure", L.content_left, L.content_right, ln.y0, fig))

        # small boxes holding a few lines without bullets (step cards) form one statement
        for d in L.drawings:
            if d.kind != "box" or d.h >= 90 or d.w >= 0.4 * L.width:
                continue
            inside = [ln for ln in L.lines if id(ln) not in consumed and d.x0 <= ln.x0 and ln.x1 <= d.x1 + 1 and d.y0 <= ln.cy <= d.y1]
            if len(inside) >= 2 and not any(ln.bullet for ln in inside):
                for ln in inside:
                    consumed.add(id(ln))
                elements.append(Element("group", d.x0, d.x1, d.y0, sorted(inside, key=lambda l: (l.y0, l.x0))))

        # key-value rows: an accent bold key with a plain value on the same baseline
        free = [ln for ln in L.lines if id(ln) not in consumed]
        for ln in free:
            if id(ln) in consumed or not (ln.accent and ln.bold) or HEADING_RE.match(ln.text) or FIGURE_RE.match(ln.text):
                continue
            same_half = (lambda x: x < L.width / 2) if ln.x0 < L.width / 2 - 20 else (lambda x: x >= L.width / 2 - 20)
            partner = next((o for o in free if o is not ln and id(o) not in consumed and not o.bold and abs(o.cy - ln.cy) < 2.5
                            and o.x0 > ln.x1 + 30 and same_half(o.x0)), None)
            if partner is not None:
                consumed.update({id(ln), id(partner)})
                elements.append(Element("kv", ln.x0, partner.x1, ln.y0, ln, partner))

        for ln in L.lines:
            if id(ln) not in consumed:
                elements.append(Element("line", ln.x0, ln.x1, ln.y0, ln))

        ordered = self._reading_order(L, elements)
        heading_lines = [e.payload for e in elements if e.kind == "line" and e.payload.accent and e.payload.bold
                         and not e.payload.bullet and 10 <= e.payload.size <= 13]
        node = section if front else self._page_node(L, section)
        self._touch(node, L.number)
        heading: Optional[str] = None
        last_stmt: Optional[Statement] = None
        last_line: Optional[Line] = None
        for el in ordered:
            if el.kind == "table":
                t: TableRegion = el.payload
                if t.kind == "principles" and not front:
                    self._principle_rows(L, t, node)
                elif t.kind == "definitions" and not front:
                    self._definition_rows(L, t, node)
                else:
                    fallback = node.title if (node is not section and not front) else (L.title or node.title)
                    table = self._generic_table(L, t, heading or fallback)
                    if front:
                        self.front_tables.append(table)
                        self._legend(table)
                    for row in table.rows:
                        text = " · ".join(f"{h}: {v}" for h, v in zip(table.headers, row) if v)
                        if text:
                            node.statements.append(Statement(text=text, page=L.number, kind="table-row", heading=table.title))
                last_stmt = None
            elif el.kind == "figure":
                fig: Figure = el.payload
                fig.key = self._figure_key(f"fig-{node.key}")
                fig.owner_key = node.key
                node.figure_keys.append(fig.key)
                self.figures.append(fig)
                heading = fig.title
                if fig.caption:
                    node.statements.append(Statement(text=fig.caption, page=L.number, kind="caption", heading=fig.title))
                last_stmt = None
            elif el.kind == "group":
                lines: List[Line] = el.payload
                bold = join_lines([l.text for l in lines if l.bold])
                rest = join_lines([l.text for l in lines if not l.bold])
                text = f"{bold}: {rest}" if bold and rest else (bold or rest)
                above = [h for h in heading_lines if h.y1 <= el.y0 + 2 and el.y0 - h.y1 <= 40]
                group_heading = max(above, key=lambda h: h.y1).text if above else heading
                node.statements.append(Statement(text=text, page=L.number, kind="paragraph", heading=group_heading))
                last_stmt = None
            elif el.kind == "kv":
                node.statements.append(Statement(text=f"{el.payload.text}: {el.extra.text}", page=L.number, kind="kv", heading=heading))
                last_stmt = None
            else:
                ln: Line = el.payload
                text = ln.text
                if ln.accent and ln.bold and not ln.bullet and 10 <= ln.size <= 13:
                    m = HEADING_RE.match(text)
                    if m and not front:
                        node = self._child(section, m.group(2), m.group(3), m.group(1))
                        self._touch(node, L.number)
                        heading = None
                    else:
                        heading = text
                    last_stmt, last_line = None, None
                    continue
                if ln.bullet:
                    kind = "bullet"
                elif ln.bold and ln.dark:
                    kind = "lead"
                elif ln.gray and ln.size < L.body_size - 0.4:
                    kind = "note"
                else:
                    kind = "paragraph"
                continues = (
                    not ln.bullet and last_stmt is not None and last_line is not None
                    and abs(ln.x0 - last_line.x0) <= 3 and ln.bold == last_line.bold
                    and 0 < ln.y0 - last_line.y0 <= 1.35 * ln.size
                )
                if continues:
                    last_stmt.text = join_lines([last_stmt.text, text])
                else:
                    last_stmt = Statement(text=text, page=L.number, kind=kind, heading=heading)
                    node.statements.append(last_stmt)
                last_line = ln

    def _figure_key(self, base: str) -> str:
        existing = {f.key for f in self.figures}
        key, n = base, 2
        while key in existing:
            key = f"{base}~{n}"
            n += 1
        return key

    @staticmethod
    def _reading_order(L: PageLayout, elements: List[Element]) -> List[Element]:
        heads = [e.payload.x0 for e in elements if e.kind == "line" and e.payload.accent and e.payload.bold
                 and not e.payload.bullet and 10 <= e.payload.size <= 13]
        starts: List[float] = []
        for x in sorted(heads):
            if not starts or x - starts[-1] > 15:
                starts.append(x)
        if not starts:
            starts = [L.content_left]

        def col(x: float) -> int:
            idx = 0
            for i, s in enumerate(starts):
                if x >= s - 15:
                    idx = i
            return idx

        width = L.content_right - L.content_left
        full = sorted([e for e in elements if (e.x1 - e.x0) > 0.6 * width], key=lambda e: e.y0)
        others = [e for e in elements if (e.x1 - e.x0) <= 0.6 * width]
        ordered: List[Element] = []
        prev = -1e9
        for f in full + [None]:
            limit = f.y0 if f is not None else 1e9
            region = [e for e in others if prev <= e.y0 < limit]
            region.sort(key=lambda e: (col(e.x0), e.y0, e.x0))
            ordered.extend(region)
            if f is not None:
                ordered.append(f)
                prev = f.y0
        return ordered

    def _prose_figure(self, L: PageLayout, heading: Line, tables: Sequence[TableRegion], consumed: set):
        region = (L.content_left, heading.y1, L.content_right, L.content_bottom)
        shapes = [d for d in figure_shapes(L, region)
                  if not any(t.top - 1 <= d.cy <= t.bottom + 1 and t.x0 - 2 <= d.x0 <= t.x1 for t in tables)]
        boxes = sorted([d for d in shapes if d.kind == "box"], key=lambda d: (d.y0, d.x0))
        if not boxes:
            return None
        cluster = [boxes[0]]
        bx = list(boxes[0].bbox)
        changed = True
        while changed:
            changed = False
            for d in shapes:
                if d in cluster:
                    continue
                if d.x0 <= bx[2] + 30 and d.x1 >= bx[0] - 30 and d.y0 <= bx[3] + 12 and d.y1 >= bx[1] - 12:
                    cluster.append(d)
                    bx = [min(bx[0], d.x0), min(bx[1], d.y0), max(bx[2], d.x1), max(bx[3], d.y1)]
                    changed = True
        caption_lines = [ln for ln in L.lines if id(ln) not in consumed and ln is not heading
                         and heading.y1 - 0.5 <= ln.y0 and ln.y1 <= bx[1] - 14 and ln.size >= L.body_size - 0.5]
        exclude = [s for ln in caption_lines + [heading] for s in ln.spans]
        caption = join_lines([ln.text for ln in sorted(caption_lines, key=lambda l: (l.y0, l.x0))]) or None
        fig, labels = build_figure(L, cluster, key="", owner_key="", exclude=exclude, caption=caption, title=heading.text)
        return fig, labels, caption_lines

    # ------------------------------------------------------------------ tables
    @staticmethod
    def _row_lines(L: PageLayout, t: TableRegion, ya: float, yb: float) -> List[Line]:
        return sorted([ln for ln in L.lines if ya < ln.cy < yb and t.x0 - 3 <= ln.x0 <= t.x1 + 3], key=lambda l: (l.y0, l.x0))

    @staticmethod
    def _col_index(t: TableRegion, *names: str) -> Optional[int]:
        for i, (label, _) in enumerate(t.columns):
            up = label.upper()
            if any(n == up or (len(n) > 2 and n in up) for n in names):
                return i
        return None

    @staticmethod
    def _parse_cell(lines: Sequence[Line], label_spans: Sequence[Span] = ()) -> Tuple[str, List[str], List[str]]:
        label_ids = {id(s) for s in label_spans}
        clean: List[Line] = []
        for ln in lines:
            spans = [s for s in ln.spans if id(s) not in label_ids]
            if spans:
                clean.append(Line(spans, bullet=ln.bullet))
        head, bullets, rest = [], [], []
        mode = "head"
        for ln in clean:
            if ln.bullet:
                bullets.append(ln.text)
                mode = "bullet"
            elif mode == "head" and ln.bold:
                head.append(ln.text)
            elif mode == "bullet" and not ln.bold:
                bullets[-1] = join_lines([bullets[-1], ln.text])
            else:
                rest.append(ln.text)
                mode = "rest"
        return join_lines(head), bullets, rest

    def _principle_rows(self, L: PageLayout, t: TableRegion, node: Node) -> None:
        id_col = self._col_index(t, "ID")
        text_col = self._col_index(t, "PRINCIPLES", "PRINCIPLE")
        ref_col = self._col_index(t, "REFERENCE")
        for ri, (ya, yb) in enumerate(t.rows):
            lines = self._row_lines(L, t, ya, yb)
            id_lines = [l for l in lines if id_col is not None and t.column_of(l.x0) == id_col]
            text_lines = [l for l in lines if t.column_of(l.x0) == text_col]
            ref_lines = [l for l in lines if ref_col is not None and t.column_of(l.x0) == ref_col]
            printed = " ".join(l.text for l in id_lines).strip()
            if id_col is None and text_lines and text_lines[0].spans[0].accent and text_lines[0].spans[0].bold:
                first = text_lines[0]
                printed = first.spans[0].text.strip()
                rest = first.spans[1:]
                text_lines = ([Line(rest, bullet=first.bullet)] if rest else []) + text_lines[1:]
            reference = join_lines([l.text for l in ref_lines])
            shapes = figure_shapes(L, (t.x0, ya, t.x1, yb), table_width=t.x1 - t.x0)
            fig, label_spans = None, []
            if len(shapes) >= 2 and any(d.kind == "box" for d in shapes):
                fig, label_spans = build_figure(L, shapes, key="", owner_key="")
            headline, bullets, rest = self._parse_cell(text_lines, label_spans)
            caption = join_lines(rest) if (fig is not None and rest) else None
            if fig is None and rest:
                bullets.extend(rest)
            if not printed:
                if self.principles and self._last_item_table == "principles" and ri == 0:
                    p = self.principles[-1]
                    if headline:
                        bullets.insert(0, headline)
                    p.bullets.extend(bullets)
                    self._touch_pages(p.pages, L.number)
                    if reference and not p.reference:
                        p.reference = reference
                    p.flags.append(Flag(code="continued", message=f"The row continues on page {L.number} without a printed identifier."))
                else:
                    self.warnings.append(f"Page {L.number}: a principle row without an identifier could not be attached.")
                continue
            occurrence = sum(1 for p in self.principles if p.printed_id == printed) + 1
            key = "p-" + slugify(printed) + ("" if occurrence == 1 else f"~{occurrence}")
            p = Principle(key=key, printed_id=printed, occurrence=occurrence, headline=headline, bullets=bullets,
                          caption=caption, body_kind="figure" if fig is not None else "text", reference=reference,
                          pages=[L.number], node_key=node.key)
            if fig is not None:
                fig.key, fig.owner_key, fig.caption = f"fig-{key}", key, caption
                p.figure_key = fig.key
                self.figures.append(fig)
            self.principles.append(p)
            node.item_keys.append(key)
        self._last_item_table = "principles"

    def _definition_rows(self, L: PageLayout, t: TableRegion, node: Node) -> None:
        id_col = self._col_index(t, "ID")
        concept_col = self._col_index(t, "CONCEPT")
        def_col = self._col_index(t, "DEFINITION")
        ref_col = self._col_index(t, "REFERENCE")
        for ri, (ya, yb) in enumerate(t.rows):
            lines = self._row_lines(L, t, ya, yb)
            pick = lambda col: [l for l in lines if col is not None and t.column_of(l.x0) == col]
            printed = " ".join(l.text for l in pick(id_col)).strip() or None
            concept = join_lines([l.text for l in pick(concept_col)])
            headline, bullets, rest = self._parse_cell(pick(def_col))
            bullets.extend(rest)
            reference = join_lines([l.text for l in pick(ref_col)])
            if not printed and not concept:
                if self.definitions and self._last_item_table == "definitions" and ri == 0:
                    d = self.definitions[-1]
                    d.bullets.extend(([headline] if headline else []) + bullets)
                continue
            base = "d-" + slugify(printed or concept)
            key, n = base, 2
            while any(d.key == key for d in self.definitions):
                key, n = f"{base}~{n}", n + 1
            self.definitions.append(Definition(key=key, printed_id=printed, concept=concept, headline=headline,
                                               bullets=bullets, reference=reference, page=L.number, node_key=node.key))
            node.item_keys.append(key)
        self._last_item_table = "definitions"

    def _generic_table(self, L: PageLayout, t: TableRegion, title: str) -> Table:
        headers = [_sentence_case(label) for label, _ in t.columns]
        rows = []
        for ya, yb in t.rows:
            cells: List[List[str]] = [[] for _ in t.columns]
            for ln in self._row_lines(L, t, ya, yb):
                cells[t.column_of(ln.x0)].append(ln.text)
            rows.append([join_lines(c) for c in cells])
        return Table(title=title, page=L.number, headers=headers, rows=rows)

    def _legend(self, table: Table) -> None:
        if not table.headers or table.headers[0].upper() != "CITED AS" or len(table.headers) < 3:
            return
        for row in table.rows:
            self.legend.append(LegendEntry(cited_as=row[0], document=row[1], description=row[2], page=table.page))

    @staticmethod
    def _touch_pages(pages: List[int], page: int) -> None:
        if page not in pages:
            pages.append(page)

    # ------------------------------------------------------------------ checks
    def _flag_items(self) -> None:
        flag_items(self.principles, self.definitions)

    def _check_contents(self) -> None:
        if not self.contents:
            return
        top = [n for n in self.structure if n.kind != "front-matter"]
        matched = set()
        for idx, e in enumerate(self.contents):
            node = None
            if e.level == 1:
                node = next((n for n in top if n.number == e.number), None)
            else:
                parent = next((n for n in top if n.number == self._contents_parent.get(idx)), None)
                pool = parent.children if parent else [c for n in top for c in n.children]
                if e.number:
                    node = next((c for c in pool if c.number == e.number), None)
                else:
                    node = next((c for c in pool if normalize(c.title).lower() == normalize(e.title).lower()), None)
            label = f"{e.number + ' ' if e.number else ''}{e.title}"
            if node is None:
                self.warnings.append(f"Contents entry '{label}' is not found in the slides.")
                continue
            matched.add(node.key)
            if normalize(node.title).lower() != normalize(e.title).lower():
                self.warnings.append(f"Contents entry '{label}' differs from the slide title '{node.title}'.")
        for n in top:
            for m in [n] + n.children:
                if m.key not in matched:
                    self.warnings.append(f"{m.label} is not listed in the contents.")


def flag_items(principles: List[Principle], definitions: List[Definition]) -> None:
    """Flag printed identifiers used by two principles, or shared by a definition and a principle."""
    groups = defaultdict(list)
    for p in principles:
        groups[p.printed_id].append(p)
    for pid, ps in groups.items():
        if len(ps) < 2:
            continue
        for p in ps:
            where = ", ".join(f"page {q.pages[0]}" for q in ps if q is not p)
            p.flags.append(Flag(code="duplicate-id", message=(
                f"The printed identifier {pid} is also printed on another principle ({where}). "
                f"Both keep the printed identifier {pid}; this one has the key {p.key}.")))
    by_id = {d.printed_id: d for d in definitions if d.printed_id}
    for p in principles:
        d = by_id.get(p.printed_id)
        if d is not None:
            p.flags.append(Flag(code="shared-id", message=(
                f"Definition {d.printed_id} ({d.concept}) carries the same printed identifier; they are separate items.")))


def read_deck(data: bytes, filename: str) -> Deck:
    """Read a PDF slide deck and return its structure, items and figures."""
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # PyMuPDF raises several error types for corrupt input
        raise DeckError("The file is not a readable PDF.") from exc
    try:
        if doc.page_count == 0:
            raise DeckError("The PDF has no pages.")
        layouts = [build_layout(doc[i], i + 1) for i in range(doc.page_count)]
    finally:
        doc.close()
    return DeckBuilder(layouts).build(filename, sha256(data))
