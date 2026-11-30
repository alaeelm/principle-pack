"""Evaluate one document against one saved pack and build the report."""
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from ..config import has_anthropic_credentials
from ..model import Document, DocumentInfo, EngineInfo, Finding, Pack, PackInfo, Report
from . import offline
from .claude import ClaudeJudge, ClaudeUnavailable
from .common import STATUSES, EngineUnavailable, finding, verify_quote


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def evaluate_document(pack: Pack, doc: Document, engine: str = "auto", client=None) -> Report:
    """Judge every principle of `pack` against `doc`. engine: auto | claude | offline."""
    engine = (engine or "auto").lower()
    if engine not in ("auto", "claude", "offline"):
        raise ValueError(f"Unknown engine '{engine}'.")
    use_claude = engine == "claude" or (engine == "auto" and has_anthropic_credentials())
    if engine == "claude" and client is None and not has_anthropic_credentials():
        raise EngineUnavailable("The Claude engine needs ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN; choose the offline engine or configure a credential.")

    offline_findings = {f.principle_key: f for f in offline.judge_all(pack, doc)}
    notes: List[str] = []
    info = EngineInfo(kind="offline", model=None, label=offline.LABEL)
    findings: List[Finding] = [offline_findings[p.key] for p in pack.content.principles]

    if use_claude:
        judge = ClaudeJudge(client=client)
        try:
            raw, model = judge.judge(pack, doc)
        except ClaudeUnavailable as exc:
            notes.append(str(exc))
        else:
            info = EngineInfo(kind="claude", model=model, label=f"Claude ({model})")
            findings = _merge(pack, doc, raw, offline_findings, notes)
            notes.append("Each quoted passage was verified verbatim against the document before it was kept.")

    if info.kind == "offline":
        notes.insert(0, offline.NOTE)
    summary = {s: sum(1 for f in findings if f.status == s) for s in STATUSES}
    c = pack.content
    return Report(
        id="rp-" + uuid.uuid4().hex[:12], created_at=_now(),
        document=DocumentInfo(filename=doc.filename, sha256=doc.sha256, title=doc.title, reference=doc.reference,
                              passage_count=len(doc.passages)),
        pack=PackInfo(id=pack.id, name=pack.name, content_sha256=pack.content_sha256, source_filename=pack.source.filename,
                      source_sha256=pack.source.sha256, code=c.metadata.code, validated_at=pack.validated_at,
                      principle_count=len(c.principles)),
        engine=info, findings=findings, summary=summary, notes=notes,
    )


def _merge(pack: Pack, doc: Document, raw: List[dict], offline_findings: Dict[str, Finding], notes: List[str]) -> List[Finding]:
    by_key: Dict[str, dict] = {}
    for item in raw:
        if isinstance(item, dict) and isinstance(item.get("principle_key"), str) and item["principle_key"] not in by_key:
            by_key[item["principle_key"]] = item
    known = {p.key for p in pack.content.principles}
    extra = [k for k in by_key if k not in known]
    if extra:
        notes.append(f"Claude returned findings for unknown principle keys, which were ignored: {', '.join(sorted(extra))}.")
    out: List[Finding] = []
    for p in pack.content.principles:
        item = by_key.get(p.key)
        fallback = offline_findings[p.key]
        if item is None:
            out.append(fallback.model_copy(update={"notes": fallback.notes + ["Claude returned no finding for this principle; the offline engine's finding is shown."]}))
            continue
        status = item.get("status")
        if status not in STATUSES:
            out.append(fallback.model_copy(update={"notes": fallback.notes + [f"Claude returned an unknown status ({status!r}); the offline engine's finding is shown."]}))
            continue
        evidence, dropped = [], 0
        for ev in item.get("evidence") or []:
            if not isinstance(ev, dict):
                continue
            verified = verify_quote(doc, str(ev.get("passage_id", "")), str(ev.get("quote", "")))
            if verified is None:
                dropped += 1
            elif verified.quote not in [e.quote for e in evidence]:
                evidence.append(verified)
        item_notes = []
        if dropped:
            item_notes.append(f"{dropped} quote(s) from Claude could not be verified in the document and were dropped.")
        if status != "not_addressed" and not evidence:
            out.append(fallback.model_copy(update={"notes": fallback.notes + item_notes + [
                "Claude's supporting passage could not be verified verbatim; the offline engine's finding is shown."]}))
            continue
        out.append(finding(p, status, str(item.get("explanation", "")).strip() or "No explanation was given.",
                           evidence, "claude", item_notes))
    return out
