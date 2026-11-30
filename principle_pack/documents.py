"""Documents to evaluate (DOCX, PDF, TXT, Markdown) turned into located passages."""
import io
import re
import zipfile
from pathlib import PurePath
from typing import List, Optional, Tuple

import fitz
from defusedxml import ElementTree as SafeET

from .model import Document, Passage
from .textutil import sha256

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DC = "{http://purl.org/dc/elements/1.1/}"
MAX_PART_BYTES = 40 * 1024 * 1024
REFERENCE_KEYS = ("reference", "ref", "document reference", "document number", "reference number")


class DocumentError(ValueError):
    """The document cannot be read."""


def read_document(data: bytes, filename: str) -> Document:
    ext = PurePath(filename).suffix.lower()
    if ext == ".docx":
        return _docx(data, filename)
    if ext == ".pdf":
        return _pdf(data, filename)
    if ext in (".txt", ".md", ".markdown", ".text"):
        return _text(data, filename)
    raise DocumentError(f"Unsupported document type '{ext or filename}'. Use DOCX, PDF, TXT or Markdown.")


class _Builder:
    def __init__(self):
        self.passages: List[Passage] = []
        self.heading: Optional[str] = None
        self.paragraphs = 0
        self.items = 0
        self.title_lines = 0

    def add(self, kind: str, text: str, location: str) -> None:
        text = re.sub(r"[ \t ]+", " ", text).strip()
        if text:
            self.passages.append(Passage(id=f"p{len(self.passages) + 1}", kind=kind, location=location, text=text, heading=self.heading))

    def set_heading(self, text: str) -> None:
        self.heading = re.sub(r"\s+", " ", text).strip()
        self.paragraphs = self.items = 0
        self.add("heading", self.heading, self.heading)

    def paragraph(self, text: str) -> None:
        if not text.strip():
            return
        if self.heading is None:
            self.title_lines += 1
            self.add("title", text, f"Title block, line {self.title_lines}")
        else:
            self.paragraphs += 1
            self.add("paragraph", text, f"{self.heading}, paragraph {self.paragraphs}")

    def item(self, text: str) -> None:
        if not text.strip():
            return
        if self.heading is None:
            self.paragraph(text)
            return
        self.items += 1
        self.add("list-item", text, f"{self.heading}, item {self.items}")

    def table(self, rows: List[List[str]], header: Optional[List[str]]) -> None:
        for cells in rows:
            cells = [c for c in cells]
            if not any(c.strip() for c in cells):
                continue
            if len(cells) == 2:
                text = f"{cells[0]}: {cells[1]}"
            elif header and len(header) == len(cells):
                text = "; ".join(f"{h}: {v}" for h, v in zip(header, cells) if v.strip())
            else:
                text = " | ".join(c for c in cells if c.strip())
            key = cells[0].strip() or "row"
            if self.heading is None:
                self.add("metadata", text, f"Document details, table row “{key}”")
            else:
                self.add("table-row", text, f"{self.heading}, table row “{key}”")

    def document(self, filename: str, data: bytes, media_type: str, title: str = "", reference: str = "") -> Document:
        if not title:
            first = next((p for p in self.passages if p.kind in ("title", "heading", "paragraph")), None)
            title = first.text if first else ""
        if not reference:
            for p in self.passages:
                if p.kind in ("metadata", "table-row") and ":" in p.text:
                    k, v = p.text.split(":", 1)
                    if k.strip().lower() in REFERENCE_KEYS:
                        reference = v.strip()
                        break
        return Document(filename=filename, sha256=sha256(data), media_type=media_type, title=title, reference=reference,
                        passages=self.passages, text="\n".join(p.text for p in self.passages))


# ----------------------------------------------------------------------------- DOCX

def _docx(data: bytes, filename: str) -> Document:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        info = z.getinfo("word/document.xml")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise DocumentError("The DOCX file is damaged or is not a Word document.") from exc
    if info.file_size > MAX_PART_BYTES:
        raise DocumentError("The DOCX document part is too large.")
    root = SafeET.fromstring(z.read("word/document.xml"))
    styles = _styles(z)
    title = ""
    if "docProps/core.xml" in z.namelist():
        core = SafeET.fromstring(z.read("docProps/core.xml"))
        node = core.find(f"{DC}title")
        title = (node.text or "").strip() if node is not None else ""
    body = root.find(f"{W}body")
    b = _Builder()
    if body is not None:
        _walk(body, b, styles)
    return b.document(filename, data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document", title=title)


def _styles(z: zipfile.ZipFile) -> dict:
    out = {}
    if "word/styles.xml" not in z.namelist():
        return out
    root = SafeET.fromstring(z.read("word/styles.xml"))
    for st in root.iter(f"{W}style"):
        sid = st.get(f"{W}styleId")
        name = st.find(f"{W}name")
        out[sid] = (name.get(f"{W}val") if name is not None else sid) or sid
    return out


def _hidden(run) -> bool:
    rpr = run.find(f"{W}rPr")
    if rpr is None:
        return False
    v = rpr.find(f"{W}vanish")
    return v is not None and v.get(f"{W}val", "true") not in ("0", "false")


def _run_text(run) -> str:
    if _hidden(run):
        return ""
    out = []
    for el in run:
        tag = el.tag
        if tag == f"{W}t":
            out.append(el.text or "")
        elif tag == f"{W}tab":
            out.append(" ")
        elif tag in (f"{W}br", f"{W}cr"):
            out.append(" ")
    return "".join(out)


def _para_text(p) -> str:
    out = []

    def walk(el):
        for child in el:
            tag = child.tag
            if tag == f"{W}r":
                out.append(_run_text(child))
            elif tag in (f"{W}del", f"{W}moveFrom"):
                continue
            elif tag in (f"{W}pPr", f"{W}rPr"):
                continue
            else:  # ins, hyperlink, smartTag, sdt, fldSimple, moveTo ...
                walk(child)
    walk(p)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _para_kind(p, styles) -> str:
    ppr = p.find(f"{W}pPr")
    style = ""
    if ppr is not None:
        ps = ppr.find(f"{W}pStyle")
        if ps is not None:
            sid = ps.get(f"{W}val", "")
            style = (styles.get(sid, sid) or "").lower()
        if ppr.find(f"{W}numPr") is not None and "heading" not in style:
            return "list"
    if re.match(r"^(heading\s*\d|title|subtitle)$", style.replace("heading", "heading ").strip()) or re.match(r"^heading\s*\d", style):
        return "heading" if not style.startswith(("title", "subtitle")) else "title"
    if "list" in style:
        return "list"
    return "para"


def _bold_cell(tc) -> bool:
    runs = [r for r in tc.iter(f"{W}r") if _run_text(r).strip()]
    if not runs:
        return False
    for r in runs:
        rpr = r.find(f"{W}rPr")
        b = rpr.find(f"{W}b") if rpr is not None else None
        if b is None or b.get(f"{W}val", "true") in ("0", "false"):
            return False
    return True


def _table(tbl, b: _Builder) -> None:
    rows = []
    header = None
    for i, tr in enumerate(tbl.findall(f"{W}tr")):
        cells = [" ".join(t for t in (_para_text(p) for p in tc.iter(f"{W}p")) if t) for tc in tr.findall(f"{W}tc")]
        trpr = tr.find(f"{W}trPr")
        is_header = trpr is not None and trpr.find(f"{W}tblHeader") is not None
        if i == 0 and not is_header:
            tcs = tr.findall(f"{W}tc")
            is_header = len(tcs) > 2 and all(_bold_cell(tc) for tc in tcs)
        if i == 0 and is_header:
            header = cells
            continue
        rows.append(cells)
    b.table(rows, header)


def _walk(container, b: _Builder, styles) -> None:
    for el in container:
        tag = el.tag
        if tag == f"{W}p":
            text = _para_text(el)
            if not text:
                continue
            kind = _para_kind(el, styles)
            if kind == "heading":
                b.set_heading(text)
            elif kind == "list":
                b.item(text)
            else:
                b.paragraph(text)
        elif tag == f"{W}tbl":
            _table(el, b)
        elif tag == f"{W}sdt":
            content = el.find(f"{W}sdtContent")
            if content is not None:
                _walk(content, b, styles)


# ----------------------------------------------------------------------------- PDF, text

def _pdf(data: bytes, filename: str) -> Document:
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise DocumentError("The PDF cannot be read.") from exc
    b = _Builder()
    try:
        for page in doc:
            k = 0
            for block in page.get_text("blocks"):
                text = re.sub(r"\s+", " ", block[4]).strip()
                if block[6] != 0 or not text:
                    continue
                k += 1
                b.add("page-text", text, f"page {page.number + 1}, block {k}")
    finally:
        doc.close()
    return b.document(filename, data, "application/pdf")


def _text(data: bytes, filename: str) -> Document:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    b = _Builder()
    b.heading = None
    para: List[str] = []

    def flush():
        if para:
            joined = " ".join(para)
            if b.heading is None and not b.passages:
                b.heading = ""
            if b.heading == "":
                b.paragraphs += 1
                b.add("paragraph", joined, f"paragraph {b.paragraphs}")
            else:
                b.paragraph(joined)
            para.clear()

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        m = re.match(r"^#{1,6}\s+(.+)$", line)
        if m:
            flush()
            b.set_heading(m.group(1))
            continue
        m = re.match(r"^(?:[-*•]|\d+[.)])\s+(.+)$", line)
        if m:
            flush()
            if b.heading in (None, ""):
                b.paragraphs += 1
                b.add("list-item", m.group(1), f"item {b.paragraphs}")
            else:
                b.item(m.group(1))
            continue
        para.append(line)
    flush()
    return b.document(filename, data, "text/plain")
