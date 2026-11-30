"""FR-29 — documents to evaluate are split into located passages."""
from docxgen import make_docx, para

from principle_pack.documents import DocumentError, read_document


def _by_text(doc, start):
    found = [p for p in doc.passages if p.text.startswith(start)]
    assert found, start
    return found[0]


def test_method_note_identity(method_note, note_bytes):
    import hashlib

    assert method_note.filename == "method-note-zone-north.docx"
    assert method_note.sha256 == hashlib.sha256(note_bytes).hexdigest()
    assert method_note.title == "Method note: condition grading of distribution mains"
    assert method_note.reference == "MN-ZN-2024-07"


def test_paragraph_passages_carry_their_heading(method_note):
    p = _by_text(method_note, "Each segment is graded on the last three calendar years")
    assert p.text == (
        "Each segment is graded on the last three calendar years before the grading year. "
        "Three years keeps the grade close to current condition and avoids carrying old failures. "
        "A main laid inside the window is graded on the years since it was laid."
    )
    assert p.kind == "paragraph"
    assert p.location == "4.2 Inspection window, paragraph 1"


def test_list_items_and_table_rows(method_note):
    flush = _by_text(method_note, "A flush after a repair is logged")
    assert flush.kind == "list-item" and flush.location == "5. Counting failures, item 3"
    row = _by_text(method_note, "Window:")
    assert row.kind == "table-row"
    assert row.text == "Window: First and last calendar year, with missing years named"
    assert row.location == "7. Grading file and records, table row “Window”"
    meta = _by_text(method_note, "Reference:")
    assert meta.kind == "metadata" and meta.text == "Reference: MN-ZN-2024-07"
    review = _by_text(method_note, "Role: Prepared by")
    assert review.text == "Role: Prepared by; Name: Zone North grading lead; Date: 21 May 2024"


def test_passage_ids_are_unique_and_ordered(method_note):
    ids = [p.id for p in method_note.passages]
    assert ids == [f"p{i}" for i in range(1, len(ids) + 1)]
    headings = [p.text for p in method_note.passages if p.kind == "heading"]
    assert headings[:3] == ["1. Purpose", "2. Scope", "3. Network scale"]


def test_full_text_contains_every_passage(method_note):
    for p in method_note.passages:
        assert p.text in method_note.text


def test_tracked_changes_and_hidden_text():
    body = (
        para("Rules", "Heading1")
        + '<w:p><w:r><w:t xml:space="preserve">Keep </w:t></w:r>'
        + '<w:del w:id="1" w:author="x"><w:r><w:delText>three</w:delText></w:r></w:del>'
        + '<w:ins w:id="2" w:author="x"><w:r><w:t>five</w:t></w:r></w:ins>'
        + '<w:r><w:t xml:space="preserve"> years.</w:t></w:r>'
        + '<w:r><w:rPr><w:vanish/></w:rPr><w:t xml:space="preserve"> Secret hidden text.</w:t></w:r></w:p>'
    )
    doc = read_document(make_docx(body), "changes.docx")
    texts = [p.text for p in doc.passages]
    assert "Keep five years." in texts
    assert "three" not in doc.text and "Secret" not in doc.text


def test_text_and_markdown_documents():
    doc = read_document("# Scope\n\nWe keep five years.\n\n- Flushes are logged.\n".encode(), "note.md")
    assert [p.kind for p in doc.passages] == ["heading", "paragraph", "list-item"]
    assert doc.passages[1].location == "Scope, paragraph 1"


def test_pdf_document(deck_bytes):
    doc = read_document(deck_bytes, "any.pdf")
    assert doc.passages and doc.passages[0].location.startswith("page 1")


def test_unsupported_or_broken_files_are_refused():
    import pytest

    with pytest.raises(DocumentError):
        read_document(b"\x00\x01", "x.exe")
    with pytest.raises(DocumentError):
        read_document(b"not a zip", "broken.docx")
