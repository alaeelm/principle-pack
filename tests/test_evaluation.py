"""N7 / R1–R4 / A5 — evaluating documents against one chosen saved pack (FR-27 to FR-35)."""
import pytest

from conftest import EXPECTED_PRINCIPLE_IDS
from principle_pack.evaluate import STATUSES
from principle_pack.service import EvaluationError, evaluate_documents
from principle_pack.textutil import normalize


@pytest.fixture
def report(library, saved_pack, note_bytes):
    evaluation = evaluate_documents(
        library, saved_pack.id, [("method-note-zone-north.docx", note_bytes)], engine="offline"
    )
    assert len(evaluation.report_ids) == 1
    return library.load_report(evaluation.report_ids[0])


def _finding(report, key):
    return next(f for f in report.findings if f.principle_key == key)


def test_report_names_the_document_and_the_pack(report, saved_pack, note_bytes):
    import hashlib

    assert report.document.filename == "method-note-zone-north.docx"
    assert report.document.sha256 == hashlib.sha256(note_bytes).hexdigest()
    assert report.document.title == "Method note: condition grading of distribution mains"
    assert report.document.reference == "MN-ZN-2024-07"
    assert report.pack.id == saved_pack.id
    assert report.pack.name == saved_pack.name
    assert report.pack.content_sha256 == saved_pack.content_sha256
    assert report.pack.source_filename == "condition-grading.pdf"
    assert report.pack.validated_at == saved_pack.validated_at
    assert report.engine.kind == "offline"


def test_every_principle_of_the_pack_with_identifier_and_wording(report, saved_pack):
    assert [f.printed_id for f in report.findings] == EXPECTED_PRINCIPLE_IDS
    for f in report.findings:
        p = saved_pack.content.principle(f.principle_key)
        assert f.wording == p.wording
        assert f.headline == p.headline


def test_each_principle_states_how_the_document_addresses_it(report):
    for f in report.findings:
        assert f.status in STATUSES
        assert f.status_label
        assert f.explanation.strip()
    assert sum(report.summary.values()) == 21


def test_passages_are_verbatim_and_located(report, method_note):
    full = normalize(method_note.text)
    for f in report.findings:
        for e in f.evidence:
            assert normalize(e.quote) in full, (f.printed_id, e.quote)
            assert e.location and e.passage_id.startswith("p")


def test_not_addressed_has_no_passage_and_addressed_has_one(report):
    for f in report.findings:
        if f.status == "not_addressed":
            assert f.evidence == []
        else:
            assert f.evidence, f.printed_id


def test_offline_engine_finds_the_clear_conflicts(report):
    expectations = {
        "p-5.1": "last three calendar years",
        "p-6.3": "twelve months",
        "p-4.3": "Materials and diameters are not separated",
        "p-5.3": "Materials and diameters are not separated",
        "p-6.2": "counts twice",
    }
    for key, phrase in expectations.items():
        f = _finding(report, key)
        assert f.status == "conflicts", (key, f.status, f.explanation)
        assert any(phrase in e.quote for e in f.evidence), (key, [e.quote for e in f.evidence])
    assert _finding(report, "p-6.5-b").status == "not_addressed"


def test_offline_report_says_it_is_heuristic(report):
    assert "offline" in report.engine.label.lower()
    assert any("heuristic" in n.lower() for n in report.notes)


def test_principles_applied_come_from_the_saved_pack(library, saved_pack, note_bytes, monkeypatch, validated_draft):
    import principle_pack.deck as deck_module

    library.delete_draft(validated_draft.id)

    def boom(*a, **k):
        raise AssertionError("evaluation must not read the deck")

    monkeypatch.setattr(deck_module, "read_deck", boom)
    evaluation = evaluate_documents(library, saved_pack.id, [("note.docx", note_bytes)], engine="offline")
    rep = library.load_report(evaluation.report_ids[0])
    assert [f.principle_key for f in rep.findings] == [p.key for p in saved_pack.content.principles]


def test_several_documents_against_one_pack(library, saved_pack, note_bytes):
    other = "# Grading note\n\nEach segment is graded on the last five calendar years.\n".encode()
    evaluation = evaluate_documents(
        library, saved_pack.id, [("method-note-zone-north.docx", note_bytes), ("short-note.md", other)], engine="offline"
    )
    assert len(evaluation.report_ids) == 2
    reports = [library.load_report(r) for r in evaluation.report_ids]
    assert [r.document.filename for r in reports] == ["method-note-zone-north.docx", "short-note.md"]
    assert {r.pack.id for r in reports} == {saved_pack.id}
    assert library.load_evaluation(evaluation.id).pack_id == saved_pack.id


def test_the_standard_itself_is_refused(library, saved_pack, deck_bytes):
    with pytest.raises(EvaluationError) as err:
        evaluate_documents(library, saved_pack.id, [("condition-grading.pdf", deck_bytes)], engine="offline")
    assert "standard" in str(err.value).lower()


def test_unknown_pack_is_refused(library, note_bytes):
    with pytest.raises(EvaluationError):
        evaluate_documents(library, "nope", [("n.docx", note_bytes)], engine="offline")


def test_report_is_stored_with_the_document(library, report, note_bytes):
    assert library.report_document_bytes(report.id) == note_bytes
    assert library.load_report(report.id).model_dump() == report.model_dump()


def test_offline_engine_is_deterministic(library, saved_pack, note_bytes):
    a = evaluate_documents(library, saved_pack.id, [("n.docx", note_bytes)], engine="offline")
    b = evaluate_documents(library, saved_pack.id, [("n.docx", note_bytes)], engine="offline")
    fa = [f.model_dump() for f in library.load_report(a.report_ids[0]).findings]
    fb = [f.model_dump() for f in library.load_report(b.report_ids[0]).findings]
    assert fa == fb
