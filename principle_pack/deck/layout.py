"""Page layout primitives: styled text spans, visual lines, classified vector drawings."""
import re
from dataclasses import dataclass, field
from statistics import median
from typing import List, Optional, Sequence, Tuple

import fitz


def _rgb(c: int) -> Tuple[int, int, int]:
    return (c >> 16) & 255, (c >> 8) & 255, c & 255


def is_accent(c: int) -> bool:
    r, g, b = _rgb(c)
    return max(r, g, b) - min(r, g, b) >= 50


def is_gray(c: int) -> bool:
    r, g, b = _rgb(c)
    return max(r, g, b) - min(r, g, b) < 30 and 70 <= max(r, g, b) <= 200


def is_dark(c: int) -> bool:
    return max(_rgb(c)) < 70


def is_white(c: int) -> bool:
    return min(_rgb(c)) >= 235


def hex_color(rgb_floats) -> Optional[str]:
    if not rgb_floats:
        return None
    return "#" + "".join(f"{int(round(v * 255)):02x}" for v in rgb_floats[:3])


@dataclass
class Span:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    bold: bool
    color: int
    font: str

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def accent(self) -> bool:
        return is_accent(self.color)

    @property
    def gray(self) -> bool:
        return is_gray(self.color)

    @property
    def dark(self) -> bool:
        return is_dark(self.color)

    @property
    def white(self) -> bool:
        return is_white(self.color)


@dataclass
class Line:
    spans: List[Span]
    bullet: bool = False

    @property
    def x0(self) -> float:
        return min(s.x0 for s in self.spans)

    @property
    def x1(self) -> float:
        return max(s.x1 for s in self.spans)

    @property
    def y0(self) -> float:
        return min(s.y0 for s in self.spans)

    @property
    def y1(self) -> float:
        return max(s.y1 for s in self.spans)

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def text(self) -> str:
        out = ""
        prev = None
        for s in self.spans:
            if prev is not None and s.x0 - prev.x1 > 0.8 and not out.endswith(" ") and not s.text.startswith(" "):
                out += " "
            out += s.text
            prev = s
        return re.sub(r"\s+", " ", out).strip()

    @property
    def size(self) -> float:
        return max(s.size for s in self.spans)

    @property
    def bold(self) -> bool:
        return all(s.bold for s in self.spans)

    @property
    def accent(self) -> bool:
        return self.spans[0].accent

    @property
    def gray(self) -> bool:
        return all(s.gray for s in self.spans)

    @property
    def dark(self) -> bool:
        return self.spans[0].dark


@dataclass
class Drawing:
    kind: str  # dot | hline | vline | band | box | other
    x0: float
    y0: float
    x1: float
    y1: float
    stroke: Optional[str] = None
    fill: Optional[str] = None
    dashed: bool = False
    curved: bool = False

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def bbox(self) -> Tuple[float, float, float, float]:
        return (self.x0, self.y0, self.x1, self.y1)


@dataclass
class PageLayout:
    number: int
    width: float
    height: float
    spans: List[Span]
    lines: List[Line]
    drawings: List[Drawing]
    title: str = ""
    label: str = ""
    content_top: float = 0.0
    content_bottom: float = 0.0
    has_title_rule: bool = False
    body_size: float = 10.5
    all_spans: List[Span] = field(default_factory=list)

    @property
    def content_left(self) -> float:
        xs = [d.x0 for d in self.drawings if d.kind == "hline" and d.w > 0.5 * self.width]
        return min(xs) if xs else 40.0

    @property
    def content_right(self) -> float:
        xs = [d.x1 for d in self.drawings if d.kind == "hline" and d.w > 0.5 * self.width]
        return max(xs) if xs else self.width - 40.0


def _is_bold(span: dict) -> bool:
    font = span.get("font", "")
    return bool(span.get("flags", 0) & 16) or any(k in font for k in ("Bold", "Black", "Heavy", "Semibold"))


def extract_spans(page: fitz.Page) -> List[Span]:
    out = []
    data = page.get_text("dict")
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for s in line.get("spans", []):
                text = s.get("text", "")
                if not text.strip():
                    continue
                x0, y0, x1, y1 = s["bbox"]
                out.append(Span(text.strip(), x0, y0, x1, y1, round(s.get("size", 0), 1), _is_bold(s), s.get("color", 0), s.get("font", "")))
    return out


def extract_drawings(page: fitz.Page) -> List[Drawing]:
    out = []
    for d in page.get_drawings():
        r = d["rect"]
        fill, stroke = d.get("fill"), d.get("color")
        dashes = d.get("dashes") or ""
        dashed = bool(re.search(r"\[\s*\d", dashes))
        items = "".join(it[0] for it in d.get("items", []))
        w, h = r.width, r.height
        if w <= 6.5 and h <= 6.5 and fill is not None:
            kind = "dot"
        elif h < 1.0 and w >= 1.0:
            kind = "hline"
        elif w < 1.0 and h >= 1.0:
            kind = "vline"
        elif fill is not None and stroke is None:
            kind = "band"
        elif stroke is not None:
            kind = "box"
        else:
            kind = "other"
        out.append(Drawing(kind, r.x0, r.y0, r.x1, r.y1, hex_color(stroke), hex_color(fill), dashed, "c" in items))
    return out


def group_lines(spans: Sequence[Span], max_gap: float = 12.0) -> List[Line]:
    """Group spans that share a baseline and are horizontally contiguous into visual lines."""
    lines: List[Line] = []
    for s in sorted(spans, key=lambda s: (round(s.y0, 0), s.x0)):
        target = None
        for line in reversed(lines[-30:]):
            same_row = abs(line.cy - s.cy) <= max(2.2, 0.22 * s.size) or abs(line.y0 - s.y0) <= 1.5
            if same_row and -1.0 <= s.x0 - line.x1 <= max_gap:
                target = line
                break
        if target is None:
            lines.append(Line([s]))
        else:
            target.spans.append(s)
            target.spans.sort(key=lambda sp: sp.x0)
    lines.sort(key=lambda l: (round(l.y0, 0), l.x0))
    return lines


def mark_bullets(lines: Sequence[Line], drawings: Sequence[Drawing]) -> None:
    for dot in (d for d in drawings if d.kind == "dot"):
        for line in lines:
            if 0 <= line.x0 - dot.x1 <= 16 and abs(line.cy - dot.cy) <= 4.5:
                line.bullet = True
                break


def build_layout(page: fitz.Page, number: int) -> PageLayout:
    width, height = page.rect.width, page.rect.height
    spans = extract_spans(page)
    drawings = [d for d in extract_drawings(page) if not (d.kind == "band" and d.y0 < 10 and d.h < 14 and d.w > 0.8 * width)]
    wide = [d for d in drawings if d.kind == "hline" and d.w > 0.8 * (width - 80)]
    title_rules = [d for d in wide if d.y0 < 90]
    footer_rules = [d for d in wide if d.y0 > height - 60]
    has_title_rule = bool(title_rules)
    top = title_rules[0].y0 if title_rules else 0.0
    bottom = footer_rules[-1].y0 if footer_rules else height
    if not footer_rules:
        footer_like = [s for s in spans if s.y0 > height - 40 and s.size <= 8]
        if footer_like:
            bottom = min(s.y0 for s in footer_like) - 1
    title_spans = [s for s in spans if has_title_rule and s.y1 <= top + 1 and s.size >= 13]
    label_spans = [s for s in spans if has_title_rule and s.y1 <= top + 1 and s.size < 13 and s.x0 > width * 0.6]
    content = [s for s in spans if s.y0 >= top - 0.5 and s.y1 <= bottom + 0.5 and s not in title_spans and s not in label_spans]
    if has_title_rule:
        content = [s for s in content if s.y0 > top]
    drawings_in = [d for d in drawings if d not in title_rules and d not in footer_rules]
    lines = group_lines(content)
    mark_bullets(lines, drawings_in)
    sizes = [round(s.size * 2) / 2 for s in content if 6 < s.size < 14]
    body = median(sizes) if sizes else 10.5
    if sizes:
        counts = {}
        for v in sizes:
            counts[v] = counts.get(v, 0) + 1
        body = max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0]
    return PageLayout(
        number=number, width=width, height=height, spans=content, lines=lines, drawings=drawings_in,
        title=" ".join(s.text for s in sorted(title_spans, key=lambda s: (s.y0, s.x0))),
        label=" ".join(s.text for s in label_spans), content_top=top, content_bottom=bottom,
        has_title_rule=has_title_rule, body_size=body, all_spans=spans,
    )


def join_lines(texts: Sequence[str]) -> str:
    out = ""
    for t in texts:
        t = t.strip()
        if not t:
            continue
        if not out:
            out = t
        elif out.endswith("-") and t[:1].isalpha() and not out.endswith(" -"):
            out += t
        else:
            out += " " + t
    return out
