"""Figures drawn with vector shapes: region and labels, PNG rendering, and a text interpretation."""
from typing import Dict, List, Optional, Sequence, Tuple

import fitz

from ..model import Deck, Figure, Label, Shape
from .layout import Drawing, PageLayout, Span

PAD = 6.0


def _inside(span: Span, d: Drawing, tol: float = 0.5) -> bool:
    return d.x0 - tol <= span.cx <= d.x1 + tol and d.y0 - tol <= span.cy <= d.y1 + tol


def is_figure_box(d: Drawing, spans: Sequence[Span]) -> bool:
    """A drawn box that holds at most one short label (a card frame holding paragraphs is not a figure box)."""
    if d.kind != "box" or d.w < 8 or d.h < 8:
        return False
    inside = [s for s in spans if _inside(s, d)]
    return len(inside) <= 1 and all(len(s.text.split()) <= 3 for s in inside)


def figure_shapes(layout: PageLayout, region: Tuple[float, float, float, float], table_width: float = 0.0) -> List[Drawing]:
    """Shapes inside `region` that can be part of a figure: label boxes, vertical lines, short horizontal lines."""
    x0, y0, x1, y1 = region
    limit = 0.6 * (table_width or (layout.content_right - layout.content_left))
    out = []
    for d in layout.drawings:
        if not (x0 - 2 <= d.x0 and d.x1 <= x1 + 2 and y0 - 2 <= d.cy <= y1 + 2):
            continue
        if d.kind == "box" and is_figure_box(d, layout.spans):
            out.append(d)
        elif d.kind == "vline":
            out.append(d)
        elif d.kind == "hline" and d.w < limit:
            out.append(d)
    return out


def build_figure(layout: PageLayout, shapes: Sequence[Drawing], key: str, owner_key: str,
                 exclude: Sequence[Span] = (), caption: Optional[str] = None, title: Optional[str] = None) -> Tuple[Figure, List[Span]]:
    """Collect the labels around `shapes` and return the Figure and the label spans it consumed."""
    sx0 = min(d.x0 for d in shapes)
    sy0 = min(d.y0 for d in shapes)
    sx1 = max(d.x1 for d in shapes)
    sy1 = max(d.y1 for d in shapes)
    boxes = [d for d in shapes if d.kind == "box"]
    labels: List[Span] = []
    for s in layout.spans:
        if s in exclude:
            continue
        if not (sx0 - 12 <= s.cx <= sx1 + 12 and sy0 - 18 <= s.cy <= sy1 + 4):
            continue
        in_box = any(_inside(s, b) for b in boxes)
        small = s.size <= layout.body_size - 1.0 and len(s.text.split()) <= 5
        if in_box or small:
            labels.append(s)
    bx0 = min([sx0] + [s.x0 for s in labels]) - PAD
    by0 = min([sy0] + [s.y0 for s in labels]) - PAD
    bx1 = max([sx1] + [s.x1 for s in labels]) + PAD
    by1 = max([sy1] + [s.y1 for s in labels]) + PAD
    # keep neighbouring text (a headline above, a caption below) out of the image
    label_ids = {id(s) for s in labels}
    middle = (sy0 + sy1) / 2
    for ln in layout.lines:
        if all(id(s) in label_ids for s in ln.spans) or ln.x1 < bx0 or ln.x0 > bx1 or ln.y1 <= by0 or ln.y0 >= by1:
            continue
        if ln.cy < middle:
            by0 = max(by0, ln.y1 - 0.5)
        else:
            by1 = min(by1, ln.y0 + 1.5)
    fig = Figure(
        key=key, owner_key=owner_key, page=layout.number,
        bbox=(round(bx0, 1), round(by0, 1), round(bx1, 1), round(by1, 1)),
        labels=[Label(text=s.text, bbox=(round(s.x0, 1), round(s.y0, 1), round(s.x1, 1), round(s.y1, 1))) for s in sorted(labels, key=lambda s: (round(s.y0), s.x0))],
        shapes=[Shape(kind=("dashed-line" if d.dashed else ("line" if d.kind in ("hline", "vline") else "box")),
                      bbox=(round(d.x0, 1), round(d.y0, 1), round(d.x1, 1), round(d.y1, 1)), stroke=d.stroke, fill=d.fill)
                for d in shapes],
        caption=caption, title=title,
    )
    return fig, labels


def render_figure_images(data: bytes, deck: Deck, zoom: float = 3.0) -> Dict[str, bytes]:
    """Render every figure region of the deck to PNG bytes, keyed by figure key."""
    doc = fitz.open(stream=data, filetype="pdf")
    out = {}
    for fig in deck.figures:
        page = doc[fig.page - 1]
        clip = fitz.Rect(*fig.bbox) & page.rect
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip, alpha=False)
        out[fig.key] = pix.tobytes("png")
    doc.close()
    return out


def render_page_png(data: bytes, page_number: int, zoom: float = 1.4) -> bytes:
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        page = doc[page_number - 1]
        return page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False).tobytes("png")
    finally:
        doc.close()


# --------------------------------------------------------------------------- interpretation

def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _q(text: str) -> str:
    return f"“{text}”"


def _list(names: Sequence[str]) -> str:
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _run(names: Sequence[str]) -> str:
    names = list(names)
    if len(names) == 1:
        return f"box {names[0]}"
    if len(names) == 2:
        return f"boxes {names[0]} and {names[1]}"
    return f"boxes {names[0]} to {names[-1]}"


NUMBER_NAMES = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}


def interpret_figure(fig: Figure) -> List[str]:
    """Describe what the figure shows, using only its shapes and labels.

    Recognises a row of labelled boxes with end labels, brackets, dashed separators,
    distinctly styled boxes and labels under boxes. Other figures get a label list.
    """
    boxes = sorted([s for s in fig.shapes if s.kind == "box"], key=lambda s: s.bbox[0])
    labels = list(fig.labels)

    def inside(label: Label, shape: Shape) -> bool:
        cx = (label.bbox[0] + label.bbox[2]) / 2
        cy = (label.bbox[1] + label.bbox[3]) / 2
        x0, y0, x1, y1 = shape.bbox
        return x0 - 0.5 <= cx <= x1 + 0.5 and y0 - 0.5 <= cy <= y1 + 0.5

    # the main row: boxes sharing a top edge
    rows: List[List[Shape]] = []
    for b in boxes:
        for row in rows:
            if abs(row[0].bbox[1] - b.bbox[1]) < 4:
                row.append(b)
                break
        else:
            rows.append([b])
    row = max(rows, key=len) if rows else []
    names: List[Optional[str]] = []
    used = set()
    for b in row:
        inner = [l for l in labels if inside(l, b)]
        names.append(inner[0].text if inner else None)
        used.update(id(l) for l in inner)
    if len(row) < 2 or any(n is None for n in names):
        texts = [l.text for l in labels]
        out = []
        if texts:
            out.append("The figure contains the labels " + _list([_q(t) for t in texts]) + ", read left to right and top to bottom.")
        out.append("This figure layout is not recognised automatically; the reviewer completes its interpretation.")
        return out

    names = [str(n) for n in names]
    top = min(b.bbox[1] for b in row)
    bottom = max(b.bbox[3] for b in row)
    count = NUMBER_NAMES.get(len(row), str(len(row)))
    sentences = [f"The figure shows a row of {count} boxes, read from left to right: {_list(names)}."]

    # labels above the row: end labels
    above = sorted([l for l in labels if id(l) not in used and l.bbox[3] <= top + 1 and l.bbox[1] >= top - 24], key=lambda l: l.bbox[0])

    def nearest_box(label: Label) -> int:
        lx0, lx1 = label.bbox[0], label.bbox[2]
        for i, b in enumerate(row):
            if abs(lx0 - b.bbox[0]) <= 6:
                return i
        for i, b in enumerate(row):
            if abs(lx1 - b.bbox[2]) <= 6:
                return i
        cx = (lx0 + lx1) / 2
        return min(range(len(row)), key=lambda i: abs((row[i].bbox[0] + row[i].bbox[2]) / 2 - cx))

    if len(above) >= 2:
        first, last = above[0], above[-1]
        a, b = nearest_box(first), nearest_box(last)
        if a < b:
            sentences.append(
                f"{_q(first.text)} is written above box {names[a]} and {_q(last.text)} above box {names[b]}, "
                f"so {_run(names[a:b + 1])} run from {_q(first.text)} to {_q(last.text)}."
            )
            used.update({id(first), id(last)})
    for l in above:
        if id(l) not in used:
            sentences.append(f"{_q(l.text)} is written above box {names[nearest_box(l)]}.")
            used.add(id(l))

    # brackets: a horizontal line under the row with end ticks, and its label
    hlines = [s for s in fig.shapes if s.kind == "line" and s.bbox[3] - s.bbox[1] < 1 and s.bbox[1] >= bottom - 1]
    in_bracket = set()
    bracket_names = []
    for h in sorted(hlines, key=lambda s: s.bbox[0]):
        hx0, hy, hx1 = h.bbox[0], h.bbox[1], h.bbox[2]
        covered = [i for i, b in enumerate(row) if b.bbox[0] >= hx0 - 3 and b.bbox[2] <= hx1 + 3]
        if len(covered) < 2:
            continue
        lab = [l for l in labels if id(l) not in used and hy - 2 <= l.bbox[1] <= hy + 14 and hx0 - 4 <= (l.bbox[0] + l.bbox[2]) / 2 <= hx1 + 4]
        group = [names[i] for i in covered]
        in_bracket.update(covered)
        if lab:
            used.add(id(lab[0]))
            bracket_names.append(lab[0].text)
            sentences.append(f"{_cap(_run(group))} are grouped under a bracket labelled {_q(lab[0].text)}.")
        else:
            sentences.append(f"{_cap(_run(group))} are grouped under a bracket.")

    # dashed separators between two boxes
    for v in (s for s in fig.shapes if s.kind == "dashed-line" and s.bbox[2] - s.bbox[0] < 1):
        x = v.bbox[0]
        for i in range(len(row) - 1):
            if row[i].bbox[2] - 1 <= x <= row[i + 1].bbox[0] + 1:
                sentences.append(f"A dashed line separates {_run(names[: i + 1])} from {_run(names[i + 1:])}.")
                break

    # boxes drawn in a different style
    styles = [(b.stroke, b.fill) for b in row]
    common = max(set(styles), key=styles.count)
    odd = [names[i] for i, st in enumerate(styles) if st != common]
    if odd and len(odd) < len(row):
        sentences.append(f"{_cap(_run(odd))} {'is' if len(odd) == 1 else 'are'} drawn in a different colour from the other boxes.")

    # remaining labels under single boxes
    for l in sorted(labels, key=lambda l: l.bbox[0]):
        if id(l) in used or l.bbox[1] < bottom - 1:
            continue
        i = nearest_box(l)
        sentences.append(f"{_q(l.text)} is written under box {names[i]}.")
        used.add(id(l))

    outside = [names[i] for i in range(len(row)) if in_bracket and i not in in_bracket]
    if outside and bracket_names:
        sentences.append(f"{_cap(_run(outside))} {'lies' if len(outside) == 1 else 'lie'} outside the bracket {_q(bracket_names[0])}.")
    return sentences
