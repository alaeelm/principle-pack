"""FR-36 — the report as HTML, Markdown, JSON and PDF, each with R1–R4."""
import json

import fitz
import pytest

from principle_pack.evaluate.report import to_html, to_json, to_markdown, to_pdf
from principle_pack.service import evaluate_documents


@pytest.fixture
def report(library, saved_pack, note_bytes):
    ev = evaluate_documents(library, saved_pack.id, [("method-note-zone-north.docx", note_bytes)], engine="offline")
    return library.load_report(ev.report_ids[0])


def test_markdown(report):
    md = to_markdown(report)
    assert "method-note-zone-north.docx" in md
    assert report.pack.name in md and report.pack.id in md
    for f in report.findings:
        assert f"### {f.printed_id}" in md
        assert f.headline in md
        assert f.status_label in md
        for e in f.evidence:
            assert e.quote in md
    assert "Not addressed" in md
    assert "No passage" in md


def test_json(report):
    data = json.loads(to_json(report))
    assert data["document"]["filename"] == "method-note-zone-north.docx"
    assert data["pack"]["id"] == report.pack.id
    assert len(data["findings"]) == 21
    assert {"principle_key", "printed_id", "wording", "status", "status_label", "explanation", "evidence"} <= set(data["findings"][0])


def test_html(report):
    html = to_html(report, figure_url=lambda key: f"/fig/{key}.png")
    assert "method-note-zone-north.docx" in html and report.pack.name in html
    assert "6.2 (quater)" in html
    assert '/fig/fig-p-4.2.png' in html


def test_pdf(report, library):
    pdf = to_pdf(report, figure_png=lambda key: library.figure_png("pack", report.pack.id, key))
    assert pdf[:5] == b"%PDF-"
    doc = fitz.open(stream=pdf, filetype="pdf")
    text = "".join(page.get_text() for page in doc)
    flat = " ".join(text.split())
    assert "method-note-zone-north.docx" in flat
    assert report.pack.name in flat
    assert "6.2 (quater)" in flat
    first_quote = next(e.quote for f in report.findings for e in f.evidence)
    assert " ".join(first_quote.split())[:40] in flat
    assert any(page.get_images() for page in doc)  # figure principle image
