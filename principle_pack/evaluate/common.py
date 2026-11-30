"""Statuses, finding skeletons and verbatim evidence verification shared by both engines."""
import re
from typing import List, Optional

from ..model import Document, Evidence, Finding, PackPrinciple
from ..reading.citations import REF_RE
from ..textutil import find_verbatim, split_sentences

STATUSES = ("consistent", "partial", "conflicts", "not_addressed")
STATUS_LABELS = {
    "consistent": "Addressed — consistent",
    "partial": "Addressed — partially",
    "conflicts": "Addressed — conflicts",
    "not_addressed": "Not addressed",
}


class EngineUnavailable(RuntimeError):
    """The requested engine cannot run (for example Claude without an Anthropic credential)."""


def finding(p: PackPrinciple, status: str, explanation: str, evidence: List[Evidence], engine: str, notes=None) -> Finding:
    return Finding(
        principle_key=p.key, printed_id=p.printed_id, headline=p.headline, bullets=list(p.bullets), caption=p.caption,
        body_kind=p.body_kind, figure_key=p.figure_key, wording=p.wording, status=status,
        status_label=STATUS_LABELS[status], explanation=explanation.strip(),
        evidence=[] if status == "not_addressed" else evidence, engine=engine, notes=list(notes or []),
    )


def verify_quote(doc: Document, passage_id: str, quote: str) -> Optional[Evidence]:
    """Return evidence whose quote is the exact document text, relocating it if the passage id is wrong."""
    quote = (quote or "").strip().strip("“”\"")
    if len(quote) < 3:
        return None
    candidates = []
    first = doc.passage(passage_id)
    if first is not None:
        candidates.append(first)
    candidates.extend(p for p in doc.passages if p is not first)
    for p in candidates:
        span = find_verbatim(p.text, quote)
        if span:
            return Evidence(passage_id=p.id, location=p.location, quote=p.text[span[0]:span[1]])
    return None


def requirement_units(p: PackPrinciple) -> List[str]:
    """Sentences of the headline, caption and bullets, without those that only point elsewhere ('See section 6.2.')."""
    units = []
    candidates = [p.headline] + (split_sentences(p.caption) if p.caption else []) + list(p.bullets)
    sentences = [s for text in candidates for s in split_sentences(text or "")]
    for t in sentences:
        t = t.strip()
        if not t:
            continue
        stripped = REF_RE.sub(" ", t)
        if re.match(r"^(see|this (split )?follows|the scale is shown in)\b", t, re.IGNORECASE) and len(re.findall(r"[A-Za-z]{3,}", stripped)) <= 4:
            continue
        units.append(t)
    return units
