"""The Claude rule reader: verified against the PDF, compared with the layout reader (tested with a fake client)."""
import copy
import json
from types import SimpleNamespace

import fitz
import pytest

from principle_pack.deck import DeckError
from principle_pack.deck.ai_extract import PdfText, build_deck
from principle_pack.service import extract_deck, prepare_draft
from test_claude_engine import FakeClient


def as_extraction(deck):
    """The JSON Claude is asked to return, built from a known-good reading of the deck."""
    def section_rows(nodes, parent=""):
        rows = []
        for n in nodes:
            rows.append({"number": n.number or "", "title": n.title, "kind": n.kind, "start_page": n.pages[0], "parent_number": parent})
            rows += section_rows(n.children, n.number or "")
        return rows
    number_of = {n.key: (n.number or "") for n in deck.iter_nodes()}
    return {
        "metadata": {"code": deck.metadata.code, "title": deck.metadata.title, "issue_date": deck.metadata.issue_date,
                     "publisher": deck.metadata.publisher},
        "sections": section_rows(deck.structure),
        "definitions": [{"printed_id": d.printed_id or "", "concept": d.concept, "headline": d.headline, "bullets": d.bullets,
                         "reference": d.reference, "page": d.page, "section_number": number_of.get(d.node_key, "")}
                        for d in deck.definitions],
        "principles": [{"printed_id": p.printed_id, "headline": p.headline, "bullets": p.bullets, "caption": p.caption or "",
                        "is_figure": p.body_kind == "figure", "figure_box": [0.1, 0.38, 0.42, 0.55] if p.body_kind == "figure" else [],
                        "figure_description": ["Boxes 1 to 5 are performing grades; box F stands apart."] if p.body_kind == "figure" else [],
                        "reference": p.reference, "pages": p.pages, "section_number": number_of.get(p.node_key, "")}
                       for p in deck.principles],
        "cited_documents": [{"cited_as": e.cited_as, "document": e.document, "description": e.description, "page": e.page}
                            for e in deck.legend],
    }


def reply(payload):
    return lambda kw: SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(payload))],
                                      stop_reason="end_turn", stop_details=None, model="claude-opus-5-5")


@pytest.fixture(scope="module")
def good(deck):
    return as_extraction(deck)


def test_request_sends_the_pdf_and_asks_for_verbatim_json(deck_bytes, good):
    client = FakeClient(reply(good))
    extract_deck(deck_bytes, "condition-grading.pdf", "claude", client)
    kw = client.calls[0]
    doc = kw["messages"][0]["content"][0]
    assert doc["type"] == "document" and doc["source"]["media_type"] == "application/pdf"
    assert kw["output_config"]["format"]["type"] == "json_schema" and kw["model"] == "claude-opus-5-5"
    assert "character for character" in kw["system"]


def test_claude_only_reading_gives_the_same_rules(deck_bytes, deck, good):
    ai = extract_deck(deck_bytes, "condition-grading.pdf", "claude", FakeClient(reply(good)))
    assert ai.extraction.method == "claude"
    assert [p.printed_id for p in ai.principles] == [p.printed_id for p in deck.principles]
    assert [p.key for p in ai.principles] == [p.key for p in deck.principles]
    assert ai.extraction.unverified == []
    assert "duplicate-id" in [f.code for f in ai.principle("p-4.3~2").flags]
    fig = ai.figure("fig-p-4.2")
    assert fig.description and ai.principle("p-4.2").body_kind == "figure"
    assert len(ai.definitions) == 10 and ai.node("s-7.1").title == "Overlapping inspection windows"


def test_claude_only_reading_feeds_the_normal_workflow(library, deck_bytes, good):
    draft = prepare_draft(library, deck_bytes, "condition-grading.pdf", extraction="claude", client=FakeClient(reply(good)))
    r = draft.reading("p-4.2")
    assert r.added[0].kind == "figure" and "Claude" in r.added[0].rationale
    assert any(c.text == "section 9" and c.status == "unresolved" for c in draft.reading("p-6.4").citations)


def test_invented_rule_is_dropped_and_reworded_text_is_flagged(deck_bytes, good):
    bad = copy.deepcopy(good)
    bad["principles"].append({"printed_id": "9.9", "headline": "Every pipe is replaced after ten years of service.",
                              "bullets": ["Replacement is booked in advance."], "caption": "", "is_figure": False, "figure_box": [],
                              "figure_description": [], "reference": "", "pages": [28], "section_number": "6"})
    p51 = next(p for p in bad["principles"] if p["printed_id"] == "5.1")
    p51["headline"] = "The inspection window covers at least three consecutive years for every segment."
    ai = extract_deck(deck_bytes, "condition-grading.pdf", "claude", FakeClient(reply(bad)))
    assert "9.9" not in [p.printed_id for p in ai.principles]
    assert any("9.9" in n and "dropped" in n for n in ai.extraction.notes)
    assert "unverified-text" in [f.code for f in ai.principle("p-5.1").flags]
    assert any("Principle 5.1" in u and "headline" in u for u in ai.extraction.unverified)


def test_auto_mode_keeps_the_layout_reading_and_reports_differences(deck_bytes, good):
    partial = copy.deepcopy(good)
    partial["principles"] = [p for p in partial["principles"] if p["printed_id"] != "6.5 (b)"]
    deck = extract_deck(deck_bytes, "condition-grading.pdf", "auto", FakeClient(reply(partial)))
    assert deck.extraction.method == "layout+claude"
    assert deck.principle("p-6.5-b") is not None
    assert deck.extraction.differences == ["Principle 6.5 (b) was found by the layout reader only."]


def test_auto_mode_reports_agreement(deck_bytes, good):
    deck = extract_deck(deck_bytes, "condition-grading.pdf", "auto", FakeClient(reply(good)))
    assert deck.extraction.differences == []
    assert any("agrees" in n for n in deck.extraction.notes)


def test_unknown_layout_falls_back_to_claude():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), "R1. Every visitor signs the register at the gate.", fontsize=11)
    page.insert_text((72, 120), "R2. Badges are returned on leaving the site.", fontsize=11)
    data = doc.tobytes()
    plain = {"metadata": {"code": "", "title": "Site rules", "issue_date": "", "publisher": ""},
             "sections": [{"number": "", "title": "Site rules", "kind": "section", "start_page": 1, "parent_number": ""}],
             "definitions": [], "cited_documents": [],
             "principles": [{"printed_id": "R1", "headline": "Every visitor signs the register at the gate.", "bullets": [],
                             "caption": "", "is_figure": False, "figure_box": [], "figure_description": [], "reference": "",
                             "pages": [1], "section_number": ""},
                            {"printed_id": "R2", "headline": "Badges are returned on leaving the site.", "bullets": [],
                             "caption": "", "is_figure": False, "figure_box": [], "figure_description": [], "reference": "",
                             "pages": [1], "section_number": ""}]}
    assert extract_deck(data, "site.pdf", "layout").principles == []
    deck = extract_deck(data, "site.pdf", "auto", FakeClient(reply(plain)))
    assert [p.printed_id for p in deck.principles] == ["R1", "R2"]
    assert deck.extraction.method == "claude" and "layout reader found no principle" in deck.extraction.notes[0]


def test_claude_failure_keeps_the_layout_reading(deck_bytes):
    def boom(kw):
        raise __import__("anthropic").APIConnectionError(request=__import__("httpx").Request("POST", "https://api.anthropic.com"))
    deck = extract_deck(deck_bytes, "condition-grading.pdf", "auto", FakeClient(boom))
    assert len(deck.principles) == 21 and deck.extraction.method == "layout"
    assert any("not available" in n for n in deck.extraction.notes)
    with pytest.raises(DeckError):
        extract_deck(deck_bytes, "condition-grading.pdf", "claude", FakeClient(boom))


def test_claude_mode_without_credentials_is_refused(deck_bytes):
    with pytest.raises(DeckError):
        extract_deck(deck_bytes, "condition-grading.pdf", "claude", None)


def test_auto_without_credentials_uses_the_layout_reader_only(deck_bytes):
    deck = extract_deck(deck_bytes, "condition-grading.pdf", "auto", None)
    assert deck.extraction.method == "layout" and len(deck.principles) == 21


def test_pdf_text_matching_tolerates_interleaved_cells(deck_bytes):
    pdf = PdfText(deck_bytes)
    assert pdf.find("Every segment receives exactly one condition grade for an inspection window.", [17]) == 17
    assert pdf.find("Every segment receives exactly two condition grades.", [17]) is None
