"""Claude engine: one structured request per document; every quoted passage is verified verbatim afterwards."""
import json
from html import escape
from typing import Dict, List, Optional, Tuple

import anthropic

from ..config import claude_model
from ..model import Document, Pack
from .common import STATUSES

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 64000

SYSTEM = """You assess whether a document follows a validated principle pack.

The pack was prepared from a standard and validated by a human reviewer. Each principle has its printed identifier, its wording, and an enriched reading: sentences quoted from the standard, each with its source. Some citations are unresolved because their target is not in the standard; judge such a principle on its wording alone.

Judge only against the principles as worded in the pack. Do not add requirements from your own knowledge of the domain or of any other standard, and do not judge one principle by the content of another.

For every principle, choose exactly one status:
- consistent: the document addresses the requirement and what it says agrees with it.
- partial: the document addresses part of the requirement, says nothing about the rest, and contradicts none of it.
- conflicts: the document states a practice that contradicts the requirement, in whole or in part.
- not_addressed: nothing in the document bears on the requirement.

Evidence rules:
- For consistent, partial and conflicts, give one to three quotes that support the status.
- Copy each quote character for character from a single passage, and set passage_id to that passage's id.
- Quote the shortest span that carries the point, usually one sentence.
- For not_addressed, give an empty evidence list.

Write each explanation in one to three plain sentences: what in the document agrees with the requirement, what conflicts with it, and what is missing. Name the document's practice concretely."""

SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "principle_key": {"type": "string"},
                    "status": {"type": "string", "enum": list(STATUSES)},
                    "explanation": {"type": "string"},
                    "evidence": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"passage_id": {"type": "string"}, "quote": {"type": "string"}},
                            "required": ["passage_id", "quote"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["principle_key", "status", "explanation", "evidence"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["findings"],
    "additionalProperties": False,
}


class ClaudeUnavailable(RuntimeError):
    """Claude could not produce a usable answer; the caller falls back to the offline engine."""


def pack_block(pack: Pack) -> str:
    c = pack.content
    out = [f'<pack name="{escape(pack.name)}" standard="{escape(c.metadata.code)}" principles="{len(c.principles)}">']
    for p in c.principles:
        out.append(f'<principle key="{p.key}" printed_id="{escape(p.printed_id)}">')
        out.append(f"<wording>{escape(p.wording)}</wording>")
        if p.body_kind == "figure":
            out.append("<note>The body of this principle is a figure; the enriched reading starts with an interpretation of it.</note>")
        if p.reading.added:
            out.append("<enriched_reading>")
            for s in p.reading.added:
                out.append(f"- {escape(s.text)} (source: {escape(s.source_label)}, page {s.page})")
            out.append("</enriched_reading>")
        unresolved = [ci for ci in p.reading.citations if ci.status != "resolved" and ci.kind != "this-issue"]
        for ci in unresolved:
            out.append(f"<unresolved_citation>{escape(ci.text)}: {escape(ci.note)}</unresolved_citation>")
        out.append("</principle>")
    out.append("</pack>")
    return "\n".join(out)


def document_block(doc: Document) -> str:
    out = [f'<document filename="{escape(doc.filename)}" title="{escape(doc.title)}">']
    for p in doc.passages:
        out.append(f'<passage id="{p.id}" location="{escape(p.location)}">{p.text}</passage>')
    out.append("</document>")
    return "\n".join(out)


class ClaudeJudge:
    def __init__(self, client=None, model: Optional[str] = None):
        self.client = client if client is not None else anthropic.Anthropic()
        self.model = model or claude_model()

    def request(self, pack: Pack, doc: Document) -> dict:
        return dict(
            model=self.model,
            max_tokens=MAX_TOKENS,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            thinking={"type": "adaptive"},
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
            system=[
                {"type": "text", "text": SYSTEM},
                {"type": "text", "text": pack_block(pack), "cache_control": {"type": "ephemeral"}},
            ],
            messages=[{
                "role": "user",
                "content": (document_block(doc) + "\n\nReturn exactly one finding for each of the "
                            f"{len(pack.content.principles)} principles of the pack, using the principle keys given, in pack order."),
            }],
        )

    def judge(self, pack: Pack, doc: Document) -> Tuple[List[dict], str]:
        kwargs = self.request(pack, doc)
        try:
            with self.client.beta.messages.stream(**kwargs) as stream:
                message = stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise ClaudeUnavailable("Claude rejected the Anthropic credential; the offline engine was used.") from exc
        except anthropic.RateLimitError as exc:
            raise ClaudeUnavailable("Claude is rate limited; the offline engine was used.") from exc
        except anthropic.APIStatusError as exc:
            raise ClaudeUnavailable(f"Claude returned an API error ({exc.status_code}); the offline engine was used.") from exc
        except anthropic.APIConnectionError as exc:
            raise ClaudeUnavailable("Claude could not be reached (connection error); the offline engine was used.") from exc
        stop = getattr(message, "stop_reason", None)
        if stop == "refusal":
            raise ClaudeUnavailable("Claude declined the request (refusal); the offline engine was used.")
        if stop == "max_tokens":
            raise ClaudeUnavailable("Claude's answer was cut off before it was complete; the offline engine was used.")
        text = next((b.text for b in getattr(message, "content", []) if getattr(b, "type", None) == "text"), None)
        try:
            data = json.loads(text or "")
            findings = data["findings"]
            if not isinstance(findings, list):
                raise TypeError("findings is not a list")
        except (ValueError, KeyError, TypeError) as exc:
            raise ClaudeUnavailable("Claude returned an answer that is not valid JSON for the report; the offline engine was used.") from exc
        return findings, getattr(message, "model", None) or self.model
