"""Use cases shared by the web app and the command line: prepare, save to the library, evaluate."""
import uuid
from datetime import datetime, timezone
from typing import List, Optional, Sequence, Tuple

from .config import MAX_UPLOAD_BYTES, has_anthropic_credentials
from .deck import DeckError, read_deck, render_figure_images
from .deck.ai_extract import ClaudeExtractor, ExtractionUnavailable, build_deck, compare
from .model import Deck, ExtractionInfo
from .documents import DocumentError, read_document
from .evaluate import EngineUnavailable, evaluate_document
from .library import Library, NotFoundError, NotValidatedError
from .model import Evaluation, Pack, PackContent, PackPrinciple, SourceInfo, canonical_sha256
from .reading import build_all_readings
from .review import Draft, now_iso
from .textutil import normalize, sha256


class EvaluationError(ValueError):
    """An evaluation request cannot be carried out."""


def default_name(code: str, title: str) -> str:
    t = title.strip()
    if t and t == t.upper():
        t = t[:1] + t[1:].lower()
    return " — ".join(x for x in (code, t) if x) or "Principle pack"


EXTRACTION_MODES = ("auto", "layout", "claude")


def extract_deck(data: bytes, filename: str, mode: str = "auto", client=None) -> Deck:
    """Read the rules with the layout reader, Claude, or both (auto: both when a credential is available).

    In auto mode the layout reading is kept when it finds principles, and Claude's independent reading
    is compared with it; when the layout reader finds nothing, Claude's verified reading is used.
    """
    mode = (mode or "auto").lower()
    if mode not in EXTRACTION_MODES:
        raise DeckError(f"Unknown extraction mode '{mode}'.")
    can_use_claude = client is not None or has_anthropic_credentials()
    if mode == "claude" and not can_use_claude:
        raise DeckError("Extraction with Claude needs ANTHROPIC_API_KEY (environment or .env).")
    use_claude = mode == "claude" or (mode == "auto" and can_use_claude)
    layout = None
    if mode != "claude":
        try:
            layout = read_deck(data, filename)
        except DeckError:
            if not use_claude:
                raise
    if not use_claude:
        return layout
    try:
        result, model = ClaudeExtractor(client=client).extract(data, filename)
        ai_deck = build_deck(data, filename, result, model)
    except (ExtractionUnavailable, DeckError) as exc:
        if mode == "claude" or layout is None or not layout.principles:
            raise DeckError(f"Extraction with Claude failed: {exc}") from exc
        layout.extraction.notes.append(f"Claude's second reading was not available ({exc}); the layout reading is used alone.")
        return layout
    if mode == "claude" or layout is None or not layout.principles:
        if layout is not None and not layout.principles:
            ai_deck.extraction.notes.insert(0, "The layout reader found no principle table in this deck, so Claude's reading is used. Every text was checked against the PDF.")
        return ai_deck
    differences = compare(layout, ai_deck)
    notes = ["Two readers read this deck: the layout reader (kept) and Claude (independent check)."]
    if not differences:
        notes.append(f"Claude's independent reading agrees with the layout reader on all {len(layout.principles)} principles and {len(layout.definitions)} definitions.")
    layout.extraction = ExtractionInfo(method="layout+claude", model=model, differences=differences,
                                       unverified=ai_deck.extraction.unverified, notes=notes + ai_deck.extraction.notes)
    return layout


def prepare_draft(library: Library, data: bytes, filename: str, name: Optional[str] = None,
                  extraction: str = "auto", client=None) -> Draft:
    """Read the deck, render its figures, build the enriched readings and store a new draft."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise DeckError("The deck is larger than the 25 MB limit.")
    if not data.startswith(b"%PDF"):
        raise DeckError("The deck must be a PDF file.")
    deck = extract_deck(data, filename, extraction, client)
    if not deck.principles:
        deck.warnings.append("No principle table was found in this deck.")
    readings = build_all_readings(deck)
    images = render_figure_images(data, deck)
    source = SourceInfo(filename=filename, sha256=deck.sha256, size=len(data), page_count=deck.page_count)
    draft = Draft.create(deck, readings, source, (name or "").strip() or default_name(deck.metadata.code, deck.metadata.title))
    library.create_draft(draft, data, images)
    return draft


def build_pack(draft: Draft, name: str) -> Pack:
    deck = draft.deck
    principles = [PackPrinciple(**p.model_dump(), reading=draft.reading(p.key), review=draft.review(p.key)) for p in deck.principles]
    content = PackContent(
        metadata=deck.metadata, source=draft.data.source, structure=deck.structure, contents=deck.contents,
        definitions=deck.definitions, principles=principles, figures=deck.figures, front_tables=deck.front_tables,
        legend=deck.legend, warnings=deck.warnings, extraction=deck.extraction,
    )
    return Pack(
        id="pk-" + uuid.uuid4().hex[:12], name=(name or "").strip() or draft.name, created_at=now_iso(),
        validated_at=draft.validated_at or now_iso(), source=draft.data.source, reviewers=draft.reviewers,
        content=content, content_sha256=canonical_sha256(content),
    )


def save_pack(library: Library, draft_id: str, name: str) -> str:
    """Freeze a validated draft as a new pack in the library and return the pack id."""
    draft = library.load_draft(draft_id)
    if not draft.is_validated:
        accepted, total = draft.progress
        raise NotValidatedError(f"The pack is not validated: {accepted} of {total} principles are accepted.")
    pack = build_pack(draft, name)
    library.insert_pack(pack, library.draft_source_bytes(draft_id), library.figures_of("draft", draft_id))
    draft.data.saved_pack_ids.append(pack.id)
    library.save_draft(draft)
    return pack.id


def evaluate_documents(library: Library, pack_id: str, documents: Sequence[Tuple[str, bytes]], engine: str = "auto",
                       client=None) -> Evaluation:
    """Evaluate one or more documents against one saved pack; one report per document."""
    try:
        pack = library.load_pack(pack_id)
    except NotFoundError as exc:
        raise EvaluationError(f"There is no saved pack with id {pack_id}.") from exc
    if not documents:
        raise EvaluationError("Choose at least one document to evaluate.")
    standard_text = None
    parsed = []
    for filename, data in documents:
        if len(data) > MAX_UPLOAD_BYTES:
            raise EvaluationError(f"{filename} is larger than the 25 MB limit.")
        if sha256(data) == pack.source.sha256:
            raise EvaluationError(f"{filename} is the source standard of this pack; only documents other than the standard are evaluated.")
        try:
            doc = read_document(data, filename)
        except DocumentError as exc:
            raise EvaluationError(f"{filename}: {exc}") from exc
        if doc.media_type == "application/pdf":
            if standard_text is None:
                standard_text = normalize(read_document(library.pack_source_bytes(pack_id), "standard.pdf").text)
            if normalize(doc.text) == standard_text:
                raise EvaluationError(f"{filename} has the same text as the source standard of this pack; only documents other than the standard are evaluated.")
        parsed.append((doc, data))
    evaluation = Evaluation(id="ev-" + uuid.uuid4().hex[:12], pack_id=pack_id, created_at=now_iso(), engine_requested=engine)
    for doc, data in parsed:
        try:
            report = evaluate_document(pack, doc, engine=engine, client=client)
        except EngineUnavailable as exc:
            raise EvaluationError(str(exc)) from exc
        report.evaluation_id = evaluation.id
        library.save_report(report, data)
        evaluation.report_ids.append(report.id)
    library.save_evaluation(evaluation)
    return evaluation
