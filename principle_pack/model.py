"""Data model shared by preparation, library and evaluation (pydantic, JSON-serialisable)."""
import json
from typing import Dict, Iterator, List, Optional, Tuple

from pydantic import BaseModel, Field

from .textutil import sha256

BBox = Tuple[float, float, float, float]


# --------------------------------------------------------------------------- deck

class Flag(BaseModel):
    code: str
    message: str


class Statement(BaseModel):
    """One unit of prose on a slide: a bullet, a paragraph, a table row or a caption."""
    text: str
    page: int
    kind: str = "bullet"  # bullet | paragraph | lead | table-row | kv | caption | note
    heading: Optional[str] = None


class Node(BaseModel):
    key: str
    kind: str  # front-matter | section | subsection | appendix
    number: Optional[str] = None
    title: str
    pages: List[int] = Field(default_factory=list)
    children: List["Node"] = Field(default_factory=list)
    statements: List[Statement] = Field(default_factory=list)
    item_keys: List[str] = Field(default_factory=list)
    figure_keys: List[str] = Field(default_factory=list)

    @property
    def label(self) -> str:
        if self.kind == "front-matter":
            return f"Front matter — {self.title}"
        if self.number is None:
            return self.title
        if self.kind == "appendix" and "." in self.number:
            return f"Appendix {self.number} — {self.title}"
        return f"Section {self.number} — {self.title}"

    def iter(self) -> Iterator["Node"]:
        yield self
        for c in self.children:
            yield from c.iter()


class Label(BaseModel):
    text: str
    bbox: BBox


class Shape(BaseModel):
    kind: str  # box | line | dashed-line
    bbox: BBox
    stroke: Optional[str] = None
    fill: Optional[str] = None


class Figure(BaseModel):
    key: str
    owner_key: str
    page: int
    bbox: BBox
    labels: List[Label] = Field(default_factory=list)
    shapes: List[Shape] = Field(default_factory=list)
    caption: Optional[str] = None
    title: Optional[str] = None
    description: List[str] = Field(default_factory=list)  # interpretation supplied by the AI reader


class ExtractionInfo(BaseModel):
    """How the rules were extracted, and what the second reader found."""
    method: str = "layout"  # layout | claude | layout+claude
    model: Optional[str] = None
    notes: List[str] = Field(default_factory=list)
    differences: List[str] = Field(default_factory=list)
    unverified: List[str] = Field(default_factory=list)


class Definition(BaseModel):
    key: str
    kind: str = "definition"
    printed_id: Optional[str] = None
    concept: str
    headline: str
    bullets: List[str] = Field(default_factory=list)
    reference: str = ""
    page: int
    node_key: str

    @property
    def text(self) -> str:
        return " ".join([self.headline] + self.bullets)

    @property
    def label(self) -> str:
        if self.printed_id:
            return f"Definition {self.printed_id} — {self.concept}"
        return f"Definition — {self.concept} (no printed identifier)"


def _sentence(text: str) -> str:
    text = text.strip()
    return text if not text or text[-1] in ".!?:" else text + "."


class Principle(BaseModel):
    key: str
    kind: str = "principle"
    printed_id: str
    occurrence: int = 1
    headline: str
    bullets: List[str] = Field(default_factory=list)
    caption: Optional[str] = None
    body_kind: str = "text"  # text | figure
    figure_key: Optional[str] = None
    reference: str = ""
    pages: List[int] = Field(default_factory=list)
    node_key: str = ""
    flags: List[Flag] = Field(default_factory=list)

    @property
    def wording(self) -> str:
        parts = [_sentence(self.headline)]
        if self.caption:
            parts.append(self.caption.strip())
        parts.extend(b.strip() for b in self.bullets)
        return " ".join(p for p in parts if p)

    @property
    def label(self) -> str:
        if self.occurrence > 1:
            return f"Principle {self.printed_id} (occurrence {self.occurrence}, p.{self.pages[0]})"
        return f"Principle {self.printed_id}"


class Table(BaseModel):
    title: str
    page: int
    headers: List[str]
    rows: List[List[str]]


class LegendEntry(BaseModel):
    cited_as: str
    document: str
    description: str
    page: int


class ContentsEntry(BaseModel):
    number: Optional[str]
    title: str
    level: int


class DeckMetadata(BaseModel):
    code: str = ""
    title: str = ""
    subtitle: str = ""
    issue_date: str = ""
    publisher: str = ""


class Deck(BaseModel):
    filename: str
    sha256: str
    page_count: int
    metadata: DeckMetadata
    structure: List[Node] = Field(default_factory=list)
    contents: List[ContentsEntry] = Field(default_factory=list)
    definitions: List[Definition] = Field(default_factory=list)
    principles: List[Principle] = Field(default_factory=list)
    figures: List[Figure] = Field(default_factory=list)
    front_tables: List[Table] = Field(default_factory=list)
    legend: List[LegendEntry] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    extraction: ExtractionInfo = Field(default_factory=ExtractionInfo)

    # -- lookups
    def iter_nodes(self) -> Iterator[Node]:
        for n in self.structure:
            yield from n.iter()

    def node(self, key: str) -> Optional[Node]:
        return next((n for n in self.iter_nodes() if n.key == key), None)

    def principle(self, key: str) -> Optional[Principle]:
        return next((p for p in self.principles if p.key == key), None)

    def definition(self, key: str) -> Optional[Definition]:
        return next((d for d in self.definitions if d.key == key), None)

    def figure(self, key: str) -> Optional[Figure]:
        return next((f for f in self.figures if f.key == key), None)

    def item(self, key: str):
        return self.principle(key) or self.definition(key)

    def parent_chain(self, key: str) -> List[Node]:
        def walk(nodes, trail):
            for n in nodes:
                if n.key == key:
                    return trail + [n]
                found = walk(n.children, trail + [n])
                if found:
                    return found
            return None
        return walk(self.structure, []) or []

    # -- sources (anything an added sentence can cite)
    def has_source(self, key: str) -> bool:
        return self._source(key) is not None

    def _source(self, key: str):
        if key.startswith("p-"):
            return self.principle(key)
        if key.startswith("d-"):
            return self.definition(key)
        if key.startswith("s-"):
            return self.node(key)
        if key.startswith("fig-"):
            return self.figure(key)
        return None

    def source_text(self, key: str) -> str:
        src = self._source(key)
        if src is None:
            return ""
        if isinstance(src, Principle):
            return src.wording
        if isinstance(src, Definition):
            return src.text
        if isinstance(src, Node):
            return "\n".join([src.title] + [s.text for n in src.iter() for s in n.statements])
        if isinstance(src, Figure):
            return "\n".join([l.text for l in src.labels] + ([src.caption] if src.caption else []) + list(src.description))
        return ""

    def source_pages(self, key: str) -> List[int]:
        src = self._source(key)
        if src is None:
            return []
        if isinstance(src, Principle):
            return list(src.pages)
        if isinstance(src, Definition):
            return [src.page]
        if isinstance(src, Node):
            pages = set()
            for n in src.iter():
                pages.update(n.pages)
                pages.update(s.page for s in n.statements)
            return sorted(pages)
        if isinstance(src, Figure):
            return [src.page]
        return []

    def source_label(self, key: str) -> str:
        src = self._source(key)
        if src is None:
            return key
        if isinstance(src, Figure):
            if src.owner_key.startswith("p-"):
                owner = self.principle(src.owner_key)
                return f"Figure in principle {owner.printed_id}" if owner else "Figure"
            return src.title or "Figure"
        return src.label

    def source_keys(self) -> List[str]:
        keys = [p.key for p in self.principles] + [d.key for d in self.definitions]
        keys += [n.key for n in self.iter_nodes()] + [f.key for f in self.figures]
        return keys


Node.model_rebuild()


# --------------------------------------------------------------------------- readings

class ContextLine(BaseModel):
    text: str
    source_key: str
    page: int


class Citation(BaseModel):
    text: str
    origin: str  # wording | reference
    kind: str  # principle | section | appendix | concept | external-document | series | this-issue | internal
    status: str  # resolved | unresolved | ambiguous
    target_keys: List[str] = Field(default_factory=list)
    note: str = ""
    context: List[ContextLine] = Field(default_factory=list)
    flags: List[str] = Field(default_factory=list)
    start: Optional[int] = None  # position in the wording (wording citations)
    end: Optional[int] = None


class AddedSentence(BaseModel):
    id: str
    kind: str  # material | figure
    text: str
    quote: Optional[str] = None
    source_key: str
    source_label: str
    page: int
    via: Optional[str] = None
    rationale: Optional[str] = None


class Reading(BaseModel):
    principle_key: str
    wording: str
    added: List[AddedSentence] = Field(default_factory=list)
    citations: List[Citation] = Field(default_factory=list)
    version: int = 1
    edited: bool = False
    edited_by: Optional[str] = None

    @property
    def unresolved(self) -> List[Citation]:
        return [c for c in self.citations if c.status != "resolved" and c.kind not in ("this-issue",)]


# --------------------------------------------------------------------------- review

class ReviewEvent(BaseModel):
    action: str  # accept | return | revise
    actor: str
    at: str
    note: str = ""
    reading_version: int = 1


class ReviewState(BaseModel):
    status: str = "pending"  # pending | accepted | returned | revised
    history: List[ReviewEvent] = Field(default_factory=list)


class SourceInfo(BaseModel):
    filename: str
    sha256: str
    size: int
    page_count: int = 0


class DraftData(BaseModel):
    id: str
    name: str
    created_at: str
    updated_at: str
    source: SourceInfo
    deck: Deck
    readings: Dict[str, Reading]
    reviews: Dict[str, ReviewState]
    saved_pack_ids: List[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- packs

class PackPrinciple(Principle):
    reading: Reading
    review: ReviewState


class PackContent(BaseModel):
    format: str = "principle-pack/1"
    metadata: DeckMetadata
    source: SourceInfo
    structure: List[Node]
    contents: List[ContentsEntry] = Field(default_factory=list)
    definitions: List[Definition]
    principles: List[PackPrinciple]
    figures: List[Figure]
    front_tables: List[Table] = Field(default_factory=list)
    legend: List[LegendEntry] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    extraction: ExtractionInfo = Field(default_factory=ExtractionInfo)

    def principle(self, key: str) -> Optional[PackPrinciple]:
        return next((p for p in self.principles if p.key == key), None)

    def as_deck(self) -> Deck:
        """A read-only Deck view of the pack (used to display sources of a saved pack)."""
        return Deck(
            filename=self.source.filename, sha256=self.source.sha256, page_count=self.source.page_count,
            metadata=self.metadata, structure=self.structure, contents=self.contents,
            definitions=self.definitions,
            principles=[Principle(**p.model_dump(exclude={"reading", "review"})) for p in self.principles],
            figures=self.figures, front_tables=self.front_tables, legend=self.legend, warnings=self.warnings,
            extraction=self.extraction,
        )


def canonical_sha256(model: BaseModel) -> str:
    payload = json.dumps(model.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(payload.encode("utf-8"))


class Pack(BaseModel):
    id: str
    name: str
    created_at: str
    validated_at: str
    source: SourceInfo
    reviewers: List[str]
    content: PackContent
    content_sha256: str

    def compute_content_sha256(self) -> str:
        return canonical_sha256(self.content)


class PackSummary(BaseModel):
    id: str
    name: str
    created_at: str
    validated_at: str
    source_filename: str
    code: str
    title: str
    principle_count: int
    definition_count: int
    content_sha256: str


# --------------------------------------------------------------------------- documents & reports

class Passage(BaseModel):
    id: str
    kind: str  # title | metadata | heading | paragraph | list-item | table-row | page-text
    location: str
    text: str
    heading: Optional[str] = None


class Document(BaseModel):
    filename: str
    sha256: str
    media_type: str
    title: str = ""
    reference: str = ""
    passages: List[Passage]
    text: str

    def passage(self, pid: str) -> Optional[Passage]:
        return next((p for p in self.passages if p.id == pid), None)


class Evidence(BaseModel):
    passage_id: str
    location: str
    quote: str


class Finding(BaseModel):
    principle_key: str
    printed_id: str
    headline: str
    bullets: List[str] = Field(default_factory=list)
    caption: Optional[str] = None
    body_kind: str = "text"
    figure_key: Optional[str] = None
    wording: str
    status: str
    status_label: str
    explanation: str
    evidence: List[Evidence] = Field(default_factory=list)
    engine: str
    notes: List[str] = Field(default_factory=list)


class DocumentInfo(BaseModel):
    filename: str
    sha256: str
    title: str = ""
    reference: str = ""
    passage_count: int = 0


class PackInfo(BaseModel):
    id: str
    name: str
    content_sha256: str
    source_filename: str
    source_sha256: str
    code: str = ""
    validated_at: str
    principle_count: int


class EngineInfo(BaseModel):
    kind: str  # claude | offline
    model: Optional[str] = None
    label: str


class Report(BaseModel):
    id: str
    evaluation_id: str = ""
    created_at: str
    document: DocumentInfo
    pack: PackInfo
    engine: EngineInfo
    findings: List[Finding]
    summary: Dict[str, int]
    notes: List[str] = Field(default_factory=list)


class Evaluation(BaseModel):
    id: str
    pack_id: str
    created_at: str
    engine_requested: str
    report_ids: List[str] = Field(default_factory=list)
