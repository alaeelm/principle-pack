"""FastAPI application: prepare and validate packs, browse the library, evaluate documents, read reports."""
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

from .. import __version__
from .. import config
from ..config import MAX_UPLOAD_BYTES, claude_model, has_anthropic_credentials
from ..deck import DeckError, render_page_png
from ..evaluate import STATUS_LABELS
from ..evaluate.report import to_json, to_markdown, to_pdf
from ..library import Library, NotFoundError, NotValidatedError
from ..reading.trace import EditError, reading_to_edit_text
from ..review import ReviewError
from ..service import EvaluationError, evaluate_documents, prepare_draft, save_pack

HERE = Path(__file__).resolve().parent
SAMPLE_DECK = HERE.parent.parent / "samples" / "condition-grading.pdf"
FRONTEND_DIST = HERE.parent.parent / "frontend" / "dist"
REVIEW_LABELS = {"pending": "Pending review", "accepted": "Accepted", "returned": "Returned for revision", "revised": "Revised, awaiting review"}
KIND_LABELS = {"principle": "principle", "section": "section", "appendix": "appendix", "concept": "defined concept",
               "external-document": "external document", "series": "series", "this-issue": "this issue", "internal": "part of this deck"}


def fmt_time(value: Optional[str]) -> str:
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value).strftime("%d %b %Y, %H:%M UTC")
    except ValueError:
        return value


def highlight_wording(reading) -> Markup:
    """The wording with every named target marked; resolved targets link to their added sentences."""
    text = reading.wording
    marks = sorted([c for c in reading.citations if c.origin == "wording" and c.start is not None], key=lambda c: c.start)
    out, pos = [], 0
    for c in marks:
        if c.start < pos:
            continue
        out.append(escape(text[pos:c.start]))
        target = next((s.id for s in reading.added if s.via and s.via.lower() == c.text.lower()), None)
        css = "cite-ok" if c.status == "resolved" else ("cite-ambiguous" if c.status == "ambiguous" else "cite-missing")
        inner = escape(text[c.start:c.end])
        if c.status != "resolved":
            out.append(Markup(f'<mark class="cite {css}" title="{escape(c.note)}">{inner} <span class="tag">unresolved</span></mark>'))
        elif target:
            out.append(Markup(f'<a class="cite {css}" href="#{target}" title="{escape(c.note)}">{inner}</a>'))
        else:
            out.append(Markup(f'<mark class="cite {css}" title="{escape(c.note)}">{inner}</mark>'))
        pos = c.end
    out.append(escape(text[pos:]))
    return Markup("").join(out)


def create_app(data_dir=None, claude_client_factory=None, frontend_dist=None) -> FastAPI:
    """Build the app. `claude_client_factory` lets tests inject a fake Anthropic client.

    The React front end (built into frontend/dist) is served at /app; the server-rendered pages stay
    available, with their start page at /classic.
    """
    from .api import build_api

    library = Library(data_dir or config.data_dir())
    dist = Path(frontend_dist) if frontend_dist else FRONTEND_DIST
    spa = (dist / "index.html").is_file()
    app = FastAPI(title="Principle Pack", version=__version__)
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
    app.include_router(build_api(library, claude_client_factory))
    if spa and (dist / "assets").is_dir():
        app.mount("/app/assets", StaticFiles(directory=str(dist / "assets")), name="app-assets")

    @app.middleware("http")
    async def cache_headers(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/app/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif path.startswith("/app") or path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response
    templates = Jinja2Templates(directory=str(HERE / "templates"))
    templates.env.filters["dt"] = fmt_time
    templates.env.filters["short"] = lambda v: (v or "")[:12]
    templates.env.globals.update(STATUS_LABELS=STATUS_LABELS, REVIEW_LABELS=REVIEW_LABELS, KIND_LABELS=KIND_LABELS,
                                 version=__version__, highlight_wording=highlight_wording)

    def render(request: Request, name: str, status_code: int = 200, **ctx) -> HTMLResponse:
        ctx.setdefault("reviewer", request.cookies.get("pp_reviewer", ""))
        return templates.TemplateResponse(request, name, ctx, status_code=status_code)

    def error(request: Request, status_code: int, title: str, message: str) -> HTMLResponse:
        return render(request, "error.html", status_code=status_code, title=title, message=message)

    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, exc: NotFoundError):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "Not found."}, status_code=404)
        return error(request, 404, "Not found", "There is nothing at this address. It may have been deleted, or the link is wrong.")

    if spa:
        @app.get("/app", include_in_schema=False)
        @app.get("/app/{path:path}", include_in_schema=False)
        def spa_index(path: str = ""):
            target = dist / path
            if path and target.is_file() and dist in target.resolve().parents:
                return FileResponse(target)
            return FileResponse(dist / "index.html", media_type="text/html")

    @lru_cache(maxsize=256)
    def page_png(owner: str, owner_id: str, number: int) -> bytes:
        data = library.draft_source_bytes(owner_id) if owner == "draft" else library.pack_source_bytes(owner_id)
        return render_page_png(data, number)

    # ------------------------------------------------------------------ views shared by drafts and packs
    def draft_view(draft_id: str) -> Dict:
        draft = library.load_draft(draft_id)
        return dict(mode="draft", base=f"/drafts/{draft.id}", owner=draft, deck=draft.deck, readings=draft.data.readings,
                    reviews=draft.data.reviews, title=draft.name, draft=draft, source=draft.data.source)

    def pack_view(pack_id: str) -> Dict:
        pack = library.load_pack(pack_id)
        deck = pack.content.as_deck()
        return dict(mode="pack", base=f"/library/{pack.id}", owner=pack, deck=deck,
                    readings={p.key: p.reading for p in pack.content.principles},
                    reviews={p.key: p.review for p in pack.content.principles}, title=pack.name, pack=pack, source=pack.source)

    def item_page(request: Request, view: Dict, key: str, status_code: int = 200, **extra) -> HTMLResponse:
        deck = view["deck"]
        item = deck.item(key)
        if item is None:
            raise NotFoundError(key)
        ctx = dict(view, item=item, chain=deck.parent_chain(item.node_key), **extra)
        if item.kind == "principle":
            reading = view["readings"][key]
            ctx.update(reading=reading, review=view["reviews"][key], edit_text=extra.get("edit_text") or reading_to_edit_text(reading),
                       sources=_sources(deck), figure=deck.figure(item.figure_key) if item.figure_key else None)
            keys = [p.key for p in deck.principles]
            i = keys.index(key)
            ctx.update(prev_key=keys[i - 1] if i > 0 else None, next_key=keys[i + 1] if i + 1 < len(keys) else None)
        return render(request, "item.html", status_code=status_code, **ctx)

    def node_page(request: Request, view: Dict, key: str) -> HTMLResponse:
        node = view["deck"].node(key)
        if node is None:
            raise NotFoundError(key)
        return render(request, "node.html", node=node, chain=view["deck"].parent_chain(key), **view)

    # ------------------------------------------------------------------ home & prepare
    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        if spa:
            return RedirectResponse("/app/", status_code=307)
        return classic_home(request)

    @app.get("/classic", response_class=HTMLResponse)
    def classic_home(request: Request):
        return render(request, "home.html", drafts=library.list_drafts()[:6], packs=library.list_packs()[:6],
                      reports=library.list_reports()[:6])

    def prepare_page(request: Request, status_code: int = 200, message: str = ""):
        return render(request, "prepare.html", status_code=status_code, sample=SAMPLE_DECK.exists(), message=message,
                      credential=has_anthropic_credentials() or claude_client_factory is not None, model=claude_model())

    @app.get("/prepare", response_class=HTMLResponse)
    def prepare_form(request: Request):
        return prepare_page(request)

    def _prepare(request: Request, data: bytes, filename: str, name: str, extraction: str):
        if len(data) > MAX_UPLOAD_BYTES:
            return prepare_page(request, 400, "The file is larger than 25 MB.")
        if not filename.lower().endswith(".pdf") or not data.startswith(b"%PDF"):
            return prepare_page(request, 400, "Upload the standard as a PDF slide deck.")
        client = claude_client_factory() if claude_client_factory and extraction in ("auto", "claude") else None
        try:
            draft = prepare_draft(library, data, filename, name, extraction=extraction, client=client)
        except DeckError as exc:
            return prepare_page(request, 400, str(exc))
        return RedirectResponse(f"/drafts/{draft.id}", status_code=303)

    @app.post("/prepare")
    def prepare(request: Request, file: UploadFile = File(...), name: str = Form(""), extraction: str = Form("auto")):
        return _prepare(request, file.file.read(), file.filename or "deck.pdf", name, extraction)

    @app.post("/prepare/sample")
    def prepare_sample(request: Request, extraction: str = Form("auto")):
        if not SAMPLE_DECK.exists():
            raise NotFoundError("sample")
        return _prepare(request, SAMPLE_DECK.read_bytes(), SAMPLE_DECK.name, "", extraction)

    # ------------------------------------------------------------------ drafts
    @app.get("/drafts/{draft_id}", response_class=HTMLResponse)
    def draft_page(request: Request, draft_id: str):
        view = draft_view(draft_id)
        return render(request, "deck.html", **view)

    @app.get("/drafts/{draft_id}/items/{key}", response_class=HTMLResponse)
    def draft_item(request: Request, draft_id: str, key: str):
        return item_page(request, draft_view(draft_id), key)

    @app.get("/drafts/{draft_id}/nodes/{key}", response_class=HTMLResponse)
    def draft_node(request: Request, draft_id: str, key: str):
        return node_page(request, draft_view(draft_id), key)

    @app.get("/drafts/{draft_id}/figures/{key}.png")
    def draft_figure(draft_id: str, key: str):
        return Response(library.figure_png("draft", draft_id, key), media_type="image/png")

    @app.get("/drafts/{draft_id}/pages/{number}.png")
    def draft_page_png(draft_id: str, number: int):
        draft = library.load_draft(draft_id)
        if not 1 <= number <= draft.deck.page_count:
            raise NotFoundError(str(number))
        return Response(page_png("draft", draft_id, number), media_type="image/png")

    def _review_action(request: Request, draft_id: str, key: str, action, redirect_next: bool = False, cookie: str = ""):
        draft = library.load_draft(draft_id)
        try:
            action(draft)
        except ReviewError as exc:
            return item_page(request, draft_view(draft_id), key, status_code=400, message=str(exc))
        except EditError as exc:
            return item_page(request, draft_view(draft_id), key, status_code=400, problems=exc.problems,
                             edit_text=request.state.edit_text if hasattr(request.state, "edit_text") else None)
        library.save_draft(draft)
        target = f"/drafts/{draft_id}/items/{key}"
        if redirect_next:
            nxt = draft.next_key(key)
            target = f"/drafts/{draft_id}/items/{nxt}" if nxt else f"/drafts/{draft_id}#save"
        response = RedirectResponse(target, status_code=303)
        if cookie:
            response.set_cookie("pp_reviewer", cookie, max_age=60 * 60 * 24 * 30, samesite="lax")
        return response

    @app.post("/drafts/{draft_id}/items/{key}/accept")
    def accept(request: Request, draft_id: str, key: str, reviewer: str = Form(""), note: str = Form("")):
        return _review_action(request, draft_id, key, lambda d: d.accept(key, reviewer, note), redirect_next=True, cookie=reviewer.strip())

    @app.post("/drafts/{draft_id}/items/{key}/return")
    def return_(request: Request, draft_id: str, key: str, reviewer: str = Form(""), note: str = Form("")):
        return _review_action(request, draft_id, key, lambda d: d.return_for_revision(key, reviewer, note), cookie=reviewer.strip())

    @app.post("/drafts/{draft_id}/items/{key}/revise")
    def revise(request: Request, draft_id: str, key: str, editor: str = Form(""), text: str = Form("")):
        request.state.edit_text = text
        return _review_action(request, draft_id, key, lambda d: d.revise(key, editor, text), cookie=editor.strip())

    @app.post("/drafts/{draft_id}/save")
    def save(request: Request, draft_id: str, name: str = Form("")):
        try:
            pack_id = save_pack(library, draft_id, name)
        except NotValidatedError as exc:
            view = draft_view(draft_id)
            return render(request, "deck.html", status_code=409, message=str(exc), **view)
        return RedirectResponse(f"/library/{pack_id}", status_code=303)

    # ------------------------------------------------------------------ library
    @app.get("/library", response_class=HTMLResponse)
    def library_page(request: Request):
        return render(request, "library.html", packs=library.list_packs(), drafts=library.list_drafts())

    @app.get("/library/{pack_id}", response_class=HTMLResponse)
    def pack_page(request: Request, pack_id: str):
        view = pack_view(pack_id)
        return render(request, "deck.html", reports=library.list_reports(pack_id), credential=has_anthropic_credentials(),
                      model=claude_model(), **view)

    @app.get("/library/{pack_id}/items/{key}", response_class=HTMLResponse)
    def pack_item(request: Request, pack_id: str, key: str):
        return item_page(request, pack_view(pack_id), key)

    @app.get("/library/{pack_id}/nodes/{key}", response_class=HTMLResponse)
    def pack_node(request: Request, pack_id: str, key: str):
        return node_page(request, pack_view(pack_id), key)

    @app.get("/library/{pack_id}/figures/{key}.png")
    def pack_figure(pack_id: str, key: str):
        return Response(library.figure_png("pack", pack_id, key), media_type="image/png")

    @app.get("/library/{pack_id}/pages/{number}.png")
    def pack_page_png(pack_id: str, number: int):
        pack = library.load_pack(pack_id)
        if not 1 <= number <= pack.source.page_count:
            raise NotFoundError(str(number))
        return Response(page_png("pack", pack_id, number), media_type="image/png")

    @app.get("/library/{pack_id}/source")
    def pack_source(pack_id: str):
        pack = library.load_pack(pack_id)
        return Response(library.pack_source_bytes(pack_id), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{pack.source.filename}"'})

    @app.get("/library/{pack_id}/pack.json")
    def pack_json(pack_id: str):
        pack = library.load_pack(pack_id)
        return Response(pack.model_dump_json(indent=2), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{pack.id}.json"'})

    # ------------------------------------------------------------------ evaluation & reports
    @app.get("/evaluate", response_class=HTMLResponse)
    def evaluate_form(request: Request, pack: str = ""):
        return render(request, "evaluate.html", packs=library.list_packs(), selected=pack,
                      credential=has_anthropic_credentials(), model=claude_model())

    @app.post("/evaluate")
    async def evaluate(request: Request, pack_id: str = Form(""), engine: str = Form("auto"),
                       files: List[UploadFile] = File(default=[])):
        docs = []
        for f in files:
            data = await f.read()
            if f.filename and data:
                docs.append((f.filename, data))
        client = claude_client_factory() if claude_client_factory and engine in ("auto", "claude") else None
        try:
            evaluation = evaluate_documents(library, pack_id, docs, engine=engine, client=client)
        except EvaluationError as exc:
            return render(request, "evaluate.html", status_code=400, packs=library.list_packs(), selected=pack_id,
                          credential=has_anthropic_credentials(), model=claude_model(), message=str(exc))
        if len(evaluation.report_ids) == 1:
            return RedirectResponse(f"/reports/{evaluation.report_ids[0]}", status_code=303)
        return RedirectResponse(f"/evaluations/{evaluation.id}", status_code=303)

    @app.get("/evaluations/{evaluation_id}", response_class=HTMLResponse)
    def evaluation_page(request: Request, evaluation_id: str):
        evaluation = library.load_evaluation(evaluation_id)
        reports = [library.load_report(r) for r in evaluation.report_ids]
        return render(request, "evaluation.html", evaluation=evaluation, reports=reports, pack=library.load_pack(evaluation.pack_id))

    @app.get("/reports/{report_id}.md")
    def report_md(report_id: str):
        report = library.load_report(report_id)
        return Response(to_markdown(report), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{report.id}.md"'})

    @app.get("/reports/{report_id}.json")
    def report_json(report_id: str):
        report = library.load_report(report_id)
        return Response(to_json(report), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{report.id}.json"'})

    @app.get("/reports/{report_id}.pdf")
    def report_pdf(report_id: str):
        report = library.load_report(report_id)
        pdf = to_pdf(report, figure_png=lambda key: library.figure_png("pack", report.pack.id, key))
        return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{report.id}.pdf"'})

    @app.get("/reports/{report_id}", response_class=HTMLResponse)
    def report_page(request: Request, report_id: str):
        report = library.load_report(report_id)
        return render(request, "report.html", report=report)

    return app


def _sources(deck) -> List[Dict[str, str]]:
    out = []
    for d in deck.definitions:
        out.append({"key": d.key, "label": d.label, "page": str(d.page)})
    for p in deck.principles:
        out.append({"key": p.key, "label": p.label, "page": str(p.pages[0])})
    for n in deck.iter_nodes():
        if n.kind != "front-matter":
            out.append({"key": n.key, "label": n.label, "page": str(n.pages[0]) if n.pages else ""})
    for f in deck.figures:
        out.append({"key": f.key, "label": deck.source_label(f.key), "page": str(f.page)})
    return out
