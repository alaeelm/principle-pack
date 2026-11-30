"""Edited readings: one added sentence per line, each ending with a source tag such as [d-3.7]."""
import re
from typing import List, Optional

from ..model import AddedSentence, Deck, Reading
from ..textutil import contains_verbatim, content_tokens, normalize

TAG_RE = re.compile(r"\[([A-Za-z0-9.~_-]+)\]\s*$")
QUOTE_RE = re.compile(r"[“\"]([^”\"]+)[”\"]")
SUPPORT_THRESHOLD = 0.6
MAX_ATTRIBUTION_WORDS = 8


class EditError(ValueError):
    """An edited reading failed the traceability check; `problems` lists one message per faulty line."""

    def __init__(self, problems: List[str]):
        self.problems = problems
        super().__init__(" ".join(problems))


def reading_to_edit_text(reading: Reading) -> str:
    lines = []
    for s in reading.added:
        if s.kind == "material" and s.quote and normalize(s.text) == normalize(s.quote):
            lines.append(f"“{s.quote}” [{s.source_key}]")
        else:
            lines.append(f"{s.text} [{s.source_key}]")
    return "\n".join(lines)


def support_ratio(text: str, source: str) -> float:
    tokens = content_tokens(text)
    if not tokens:
        return 1.0
    src = set(content_tokens(source))
    return sum(1 for t in tokens if t in src) / len(tokens)


def _page_of(deck: Deck, key: str, text: str) -> int:
    node = deck.node(key)
    if node is not None:
        for n in node.iter():
            for s in n.statements:
                if contains_verbatim(s.text, text) or contains_verbatim(text, s.text):
                    return s.page
    pages = deck.source_pages(key)
    return pages[0] if pages else 0


def apply_edit(deck: Deck, reading: Reading, text: str, editor: str) -> Reading:
    """Validate an edited reading and return the new version; raise EditError listing every problem."""
    problems: List[str] = []
    added: List[AddedSentence] = []
    for n, raw in enumerate((text or "").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        m = TAG_RE.search(line)
        if not m:
            problems.append(f"Line {n}: there is no source tag such as [d-3.1] at the end of the sentence.")
            continue
        key, body = m.group(1), line[: m.start()].strip()
        if not deck.has_source(key):
            problems.append(f"Line {n}: [{key}] is an unknown source; use a key listed under Available sources.")
            continue
        if not body:
            problems.append(f"Line {n}: the sentence is empty.")
            continue
        label = deck.source_label(key)
        quotes = QUOTE_RE.findall(body)
        if key.startswith("fig-"):
            labels = {l.text for l in deck.figure(key).labels}
            if labels:
                bad = [q for q in quotes if q not in labels]
            else:
                bad = [q for q in quotes if not contains_verbatim(deck.source_text(key), q)]
            if bad:
                problems.append(f"Line {n}: the quoted label “{bad[0]}” is not found in the figure.")
                continue
            fig = deck.figure(key)
            added.append(AddedSentence(id=f"s{len(added) + 1}", kind="figure", text=body, quote=None, source_key=key,
                                       source_label=label, page=fig.page, via=None,
                                       rationale=f"Interpretation of the figure, edited by {editor}."))
            continue
        source = deck.source_text(key)
        bad = [q for q in quotes if not contains_verbatim(source, q)]
        if bad:
            problems.append(f"Line {n}: the quotation “{bad[0]}” is not found in {label}.")
            continue
        remainder = QUOTE_RE.sub(" ", body)
        check_text = body if not quotes else remainder
        needs_check = (not quotes) or len(remainder.split()) > MAX_ATTRIBUTION_WORDS
        if needs_check:
            ratio = support_ratio(check_text, source)
            if ratio < SUPPORT_THRESHOLD:
                problems.append(f"Line {n}: the sentence is not supported by {label}: only {ratio:.0%} of its words appear in that source.")
                continue
        whole_quote = len(quotes) == 1 and normalize(body).strip('"') == normalize(quotes[0])
        sentence = quotes[0] if whole_quote else body
        quote = quotes[0] if quotes else None
        added.append(AddedSentence(id=f"s{len(added) + 1}", kind="material", text=sentence, quote=quote, source_key=key,
                                   source_label=label, page=_page_of(deck, key, quote or sentence), via=None,
                                   rationale=f"Edited by {editor}."))
    if problems:
        raise EditError(problems)
    return Reading(principle_key=reading.principle_key, wording=reading.wording, added=added,
                   citations=reading.citations, version=reading.version + 1, edited=True, edited_by=editor)
