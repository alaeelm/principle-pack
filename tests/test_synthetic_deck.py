"""The deck reader works on another deck that follows the same conventions (generality of N1–N4)."""
import pytest

from deckgen import build_synthetic_deck
from principle_pack.deck import read_deck, render_figure_images
from principle_pack.reading import build_all_readings


@pytest.fixture(scope="module")
def syn():
    data = build_synthetic_deck()
    deck = read_deck(data, "synthetic.pdf")
    return data, deck, build_all_readings(deck)


def test_metadata_and_structure(syn):
    _, deck, _ = syn
    assert deck.metadata.code == "SYN-001"
    assert "SYNTHETIC CHECKS" in deck.metadata.title
    assert deck.metadata.issue_date == "1 JANUARY 2025"
    assert [(n.title, n.pages) for n in deck.structure if n.kind == "front-matter"] == [("Cover", [1]), ("Document content", [2])]
    top = [(n.number, n.title, n.pages, n.kind) for n in deck.structure if n.kind != "front-matter"]
    assert top == [("1", "Scope", [3, 4], "section"), ("2", "Rules", [5, 6, 7], "section"), ("3", "Appendix", [8, 9], "appendix")]
    assert [(c.number, c.title, c.kind) for c in deck.node("s-2").children] == [("2.1", "Counting", "subsection")]
    assert [(c.number, c.title, c.kind) for c in deck.node("s-3").children] == [("3.1", "Records", "appendix")]
    assert [w for w in deck.warnings if "contents" in w.lower()] == []


def test_items(syn):
    _, deck, _ = syn
    assert [(d.printed_id, d.concept) for d in deck.definitions] == [("2.5", "Widget")]
    assert [p.printed_id for p in deck.principles] == ["2.2", "2.3", "2.4"]
    assert deck.principle("p-2.2").bullets == ["Apply section 8 before the count is issued.", "See section 2.1."]
    assert deck.principle("p-2.4").body_kind == "figure"
    assert deck.principle("p-2.4").caption == "Boxes A to C form the scale. Box X is outside it. See principle 2.2."


def test_readings_and_unresolved_targets(syn):
    _, deck, readings = syn
    r22 = readings["p-2.2"]
    status = {c.text: c.status for c in r22.citations}
    assert status["section 8"] == "unresolved"
    assert status["section 2.1"] == "resolved"
    assert status["EXT-DOC, §4"] == "unresolved"
    assert any(s.source_key == "s-2.1" for s in r22.added)
    assert any(s.source_key == "d-2.5" for s in r22.added)
    r23 = readings["p-2.3"]
    assert {c.text: c.status for c in r23.citations}["appendix 9.9"] == "unresolved"
    assert [s.quote for s in r23.added if s.source_key == "p-2.2"] == ["Every widget is counted once per year."]


def test_figure_interpretation(syn):
    data, deck, readings = syn
    text = " ".join(s.text for s in readings["p-2.4"].added if s.kind == "figure")
    for token in ("A", "B", "C", "X", "Counted", "Not counted", "Low", "High"):
        assert token in text
    assert "dashed" in text.lower()
    assert render_figure_images(data, deck)["fig-p-2.4"][:4] == b"\x89PNG"
