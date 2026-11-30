"""JSON API used by the React front end (/api/...). Every route returns JSON; errors carry a `detail` message."""
from typing import Callable, Dict, List, Optional

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .. import __version__
from ..config import MAX_UPLOAD_BYTES, claude_model, has_anthropic_credentials
from ..deck import DeckError
from ..library import Library, NotFoundError, NotValidatedError
from ..reading.trace import EditError, reading_to_edit_text
from ..review import Draft, ReviewError
from ..service import EvaluationError, evaluate_documents, prepare_draft, save_pack


def _error(status: int, detail: str, **extra) -> JSONResponse:
    return JSONResponse({"detail": detail, **extra}, status_code=status)


def sources_of(deck) -> List[Dict[str, str]]:
    out = [{"key": d.key, "label": d.label, "page": str(d.page)} for d in deck.definitions]
    out += [{"key": p.key, "label": p.label, "page": str(p.pages[0])} for p in deck.principles]
    out += [{"key": n.key, "label": n.label, "page": str(n.pages[0]) if n.pages else ""} for n in deck.iter_nodes() if n.kind != "front-matter"]
    out += [{"key": f.key, "label": deck.source_label(f.key), "page": str(f.page)} for f in deck.figures]
    return out


def draft_payload(draft: Draft) -> Dict:
    accepted, total = draft.progress
    return {
        "kind": "draft", "id": draft.id, "name": draft.name, "created_at": draft.data.created_at,
        "updated_at": draft.data.updated_at, "source": draft.data.source.model_dump(mode="json"),
        "progress": {"accepted": accepted, "total": total}, "validated": draft.is_validated,
        "next_key": draft.next_key(), "saved_pack_ids": list(draft.data.saved_pack_ids),
        "deck": draft.deck.model_dump(mode="json"),
        "readings": {k: r.model_dump(mode="json") for k, r in draft.data.readings.items()},
        "reviews": {k: r.model_dump(mode="json") for k, r in draft.data.reviews.items()},
        "sources": sources_of(draft.deck),
        "asset_base": f"/drafts/{draft.id}",
    }


def pack_payload(pack) -> Dict:
    deck = pack.content.as_deck()
    total = len(pack.content.principles)
    return {
        "kind": "pack", "id": pack.id, "name": pack.name, "created_at": pack.created_at,
        "validated_at": pack.validated_at, "reviewers": pack.reviewers, "content_sha256": pack.content_sha256,
        "source": pack.source.model_dump(mode="json"), "progress": {"accepted": total, "total": total}, "validated": True,
        "next_key": None, "saved_pack_ids": [],
        "deck": deck.model_dump(mode="json"),
        "readings": {p.key: p.reading.model_dump(mode="json") for p in pack.content.principles},
        "reviews": {p.key: p.review.model_dump(mode="json") for p in pack.content.principles},
        "sources": sources_of(deck),
        "asset_base": f"/library/{pack.id}",
    }


class ReviewBody(BaseModel):
    reviewer: str = ""
    note: str = ""


class ReviseBody(BaseModel):
    editor: str = ""
    text: str = ""


class SaveBody(BaseModel):
    name: str = ""


def build_api(library: Library, claude_client_factory: Optional[Callable] = None) -> APIRouter:
    api = APIRouter(prefix="/api")

    def client_for(mode: str):
        return claude_client_factory() if claude_client_factory and mode in ("auto", "claude") else None

    def claude_ready() -> bool:
        return has_anthropic_credentials() or claude_client_factory is not None

    @api.get("/status")
    def status():
        return {"version": __version__, "claude_available": claude_ready(), "model": claude_model(),
                "max_upload_mb": MAX_UPLOAD_BYTES // (1024 * 1024)}

    # ------------------------------------------------------------ drafts
    @api.get("/drafts")
    def list_drafts():
        out = []
        for d in library.list_drafts():
            accepted, total = d.progress
            out.append({"id": d.id, "name": d.name, "created_at": d.data.created_at, "source_filename": d.data.source.filename,
                        "progress": {"accepted": accepted, "total": total}, "validated": d.is_validated,
                        "saved_pack_ids": list(d.data.saved_pack_ids)})
        return out

    def _create(data: bytes, filename: str, name: str, extraction: str):
        if len(data) > MAX_UPLOAD_BYTES:
            return _error(413, "The file is larger than the 25 MB limit.")
        if not filename.lower().endswith(".pdf") or not data.startswith(b"%PDF"):
            return _error(400, "Upload the standard as a PDF slide deck.")
        try:
            draft = prepare_draft(library, data, filename, name, extraction=extraction, client=client_for(extraction))
        except DeckError as exc:
            return _error(400, str(exc))
        return JSONResponse(draft_payload(draft), status_code=201)

    @api.post("/drafts")
    def create_draft(file: UploadFile = File(...), name: str = Form(""), extraction: str = Form("auto")):
        return _create(file.file.read(), file.filename or "deck.pdf", name, extraction)

    @api.post("/drafts/sample")
    def create_sample(extraction: str = Form("auto")):
        from .app import SAMPLE_DECK
        if not SAMPLE_DECK.exists():
            return _error(404, "The supplied deck is not available.")
        return _create(SAMPLE_DECK.read_bytes(), SAMPLE_DECK.name, "", extraction)

    @api.get("/drafts/{draft_id}")
    def get_draft(draft_id: str):
        return draft_payload(library.load_draft(draft_id))

    @api.get("/drafts/{draft_id}/principles/{key}/edit-text")
    def edit_text(draft_id: str, key: str):
        draft = library.load_draft(draft_id)
        try:
            return {"text": reading_to_edit_text(draft.reading(key))}
        except ReviewError as exc:
            return _error(404, str(exc))

    def _act(draft_id: str, action):
        draft = library.load_draft(draft_id)
        try:
            action(draft)
        except EditError as exc:
            return _error(400, "The revision was not saved.", problems=exc.problems)
        except ReviewError as exc:
            return _error(400, str(exc))
        library.save_draft(draft)
        return draft_payload(draft)

    @api.post("/drafts/{draft_id}/principles/{key}/accept")
    def accept(draft_id: str, key: str, body: ReviewBody):
        return _act(draft_id, lambda d: d.accept(key, body.reviewer, body.note))

    @api.post("/drafts/{draft_id}/principles/{key}/return")
    def return_(draft_id: str, key: str, body: ReviewBody):
        return _act(draft_id, lambda d: d.return_for_revision(key, body.reviewer, body.note))

    @api.post("/drafts/{draft_id}/principles/{key}/revise")
    def revise(draft_id: str, key: str, body: ReviseBody):
        return _act(draft_id, lambda d: d.revise(key, body.editor, body.text))

    @api.post("/drafts/{draft_id}/save")
    def save(draft_id: str, body: SaveBody):
        library.load_draft(draft_id)
        try:
            pack_id = save_pack(library, draft_id, body.name)
        except NotValidatedError as exc:
            return _error(409, str(exc))
        return JSONResponse({"pack_id": pack_id}, status_code=201)

    # ------------------------------------------------------------ packs
    @api.get("/packs")
    def list_packs():
        return [p.model_dump(mode="json") for p in library.list_packs()]

    @api.get("/packs/{pack_id}")
    def get_pack(pack_id: str):
        return pack_payload(library.load_pack(pack_id))

    # ------------------------------------------------------------ evaluations & reports
    @api.post("/evaluations")
    def evaluate(pack_id: str = Form(""), engine: str = Form("auto"), files: List[UploadFile] = File(default=[])):
        docs = [(f.filename, f.file.read()) for f in files if f.filename]
        docs = [(n, d) for n, d in docs if d]
        try:
            evaluation = evaluate_documents(library, pack_id, docs, engine=engine, client=client_for(engine))
        except EvaluationError as exc:
            return _error(400, str(exc))
        return JSONResponse(evaluation.model_dump(mode="json"), status_code=201)

    @api.get("/evaluations/{evaluation_id}")
    def get_evaluation(evaluation_id: str):
        ev = library.load_evaluation(evaluation_id)
        return {**ev.model_dump(mode="json"), "reports": [library.load_report(r).model_dump(mode="json") for r in ev.report_ids]}

    @api.get("/reports")
    def list_reports(pack_id: Optional[str] = None):
        return [{"id": r.id, "created_at": r.created_at, "document": r.document.model_dump(mode="json"),
                 "pack": {"id": r.pack.id, "name": r.pack.name}, "engine": r.engine.model_dump(mode="json"),
                 "summary": r.summary} for r in library.list_reports(pack_id)]

    @api.get("/reports/{report_id}")
    def get_report(report_id: str):
        return library.load_report(report_id).model_dump(mode="json")

    return api
