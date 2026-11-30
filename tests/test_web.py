"""End-to-end through the web application (A1–A5)."""
import re

import pytest
from fastapi.testclient import TestClient

from conftest import DECK_PATH, NOTE_PATH, EXPECTED_PRINCIPLE_KEYS
from principle_pack.web.app import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    app = create_app(data_dir=tmp_path / "data")
    with TestClient(app) as c:
        yield c


def _upload_deck(client):
    with open(DECK_PATH, "rb") as fh:
        r = client.post("/prepare", files={"file": ("condition-grading.pdf", fh, "application/pdf")}, follow_redirects=False)
    assert r.status_code == 303
    m = re.match(r"/drafts/([\w-]+)$", r.headers["location"])
    assert m
    return m.group(1)


def test_home_and_navigation(client):
    r = client.get("/classic")
    assert r.status_code == 200
    assert "Prepare" in r.text and "Library" in r.text and "Evaluate" in r.text


def test_deck_upload_rejects_non_pdf(client):
    r = client.post("/prepare", files={"file": ("x.txt", b"hello", "text/plain")})
    assert r.status_code == 400


def test_full_workflow(client):
    draft_id = _upload_deck(client)

    # A1: structure in deck order
    page = client.get(f"/drafts/{draft_id}").text
    titles = ["Context, objectives and scope", "Overview of the grading process", "Definitions",
              "Definition of condition grades", "Mapping a segment", "Construction of the inspection sample",
              "Cutting the inspection sample", "Homogeneity of a condition grade", "Calculation of observed failure rates",
              "The yearly failure rate", "The margin of caution", "Appendix", "Overlapping inspection windows",
              "Condition scale", "Retention of grade records", "Flushing after a repair", "Rules carried by the appendix"]
    positions = [page.index(t) for t in titles]
    assert positions == sorted(positions)
    assert "0 / 21" in page

    # A2: a principle identified as a principle
    r = client.get(f"/drafts/{draft_id}/items/p-4.1")
    assert r.status_code == 200 and "Principle" in r.text and "4.1" in r.text

    # A3: enriched principle that brings in another principle, with sources
    r = client.get(f"/drafts/{draft_id}/items/p-4.2")
    assert "Every segment receives exactly one condition grade for an inspection window." in r.text
    assert "Principle 4.1" in r.text and "p.17" in r.text
    assert f"/drafts/{draft_id}/figures/fig-p-4.2.png" in r.text
    assert client.get(f"/drafts/{draft_id}/figures/fig-p-4.2.png").headers["content-type"] == "image/png"

    # A4: unresolved citation
    r = client.get(f"/drafts/{draft_id}/items/p-6.4")
    assert "Unresolved" in r.text and "section 9" in r.text

    # sources can be checked: definition page, node page and slide image
    assert "Thin year" in client.get(f"/drafts/{draft_id}/items/d-3.7").text
    assert "Margin of caution" in client.get(f"/drafts/{draft_id}/nodes/s-6.2").text or "margin of caution" in client.get(f"/drafts/{draft_id}/nodes/s-6.2").text
    assert client.get(f"/drafts/{draft_id}/pages/17.png").headers["content-type"] == "image/png"

    # saving too early is refused
    r = client.post(f"/drafts/{draft_id}/save", data={"name": "Too early"})
    assert r.status_code == 409

    # N5: return one principle, revise it, then accept all
    r = client.post(f"/drafts/{draft_id}/items/p-5.4/return", data={"reviewer": "Ana", "note": "Trim the appendix material."}, follow_redirects=False)
    assert r.status_code == 303
    edit_page = client.get(f"/drafts/{draft_id}/items/p-5.4").text
    assert "Save revision" in edit_page
    r = client.post(f"/drafts/{draft_id}/items/p-5.4/revise", data={"editor": "Ben", "text": "No source here."})
    assert r.status_code == 400 and "source tag" in r.text.lower()
    r = client.post(f"/drafts/{draft_id}/items/p-5.4/revise", data={"editor": "Ben", "text": '"The continuous run of calendar years of failure history used to give a segment its condition grade." [d-3.3]'}, follow_redirects=False)
    assert r.status_code == 303
    for key in EXPECTED_PRINCIPLE_KEYS:
        r = client.post(f"/drafts/{draft_id}/items/{key}/accept", data={"reviewer": "Ana"}, follow_redirects=False)
        assert r.status_code == 303, key
    assert "21 / 21" in client.get(f"/drafts/{draft_id}").text

    # N6: save to the library
    r = client.post(f"/drafts/{draft_id}/save", data={"name": "Condition grading pack"}, follow_redirects=False)
    assert r.status_code == 303
    pack_id = r.headers["location"].rsplit("/", 1)[-1]
    lib = client.get("/library").text
    assert "Condition grading pack" in lib
    assert "Condition grading pack" in client.get(f"/library/{pack_id}").text
    assert client.get(f"/library/{pack_id}/source").content[:5] == b"%PDF-"

    # N7 / A5: evaluate the method note against the saved pack
    with open(NOTE_PATH, "rb") as fh:
        r = client.post("/evaluate", data={"pack_id": pack_id, "engine": "offline"},
                        files=[("files", ("method-note-zone-north.docx", fh, "application/octet-stream"))], follow_redirects=False)
    assert r.status_code == 303
    location = r.headers["location"]
    report_page = client.get(location, follow_redirects=True)
    assert report_page.status_code == 200
    html = report_page.text
    assert "method-note-zone-north.docx" in html and "Condition grading pack" in html
    for pid in ("3.7", "6.2 (quater)", "7.7"):
        assert pid in html
    assert "Not addressed" in html
    report_id = re.search(r"/reports/([\w-]+)\.md", html).group(1)
    md = client.get(f"/reports/{report_id}.md")
    assert md.status_code == 200 and "text/markdown" in md.headers["content-type"]
    js = client.get(f"/reports/{report_id}.json")
    assert js.json()["pack"]["id"] == pack_id
    pdf = client.get(f"/reports/{report_id}.pdf")
    assert pdf.content[:5] == b"%PDF-" and pdf.headers["content-type"] == "application/pdf"


def test_evaluate_page_lists_packs_and_engine_notice(client):
    r = client.get("/evaluate")
    assert r.status_code == 200
    assert "offline" in r.text.lower()


def test_unknown_pages_return_404(client):
    assert client.get("/drafts/nope").status_code == 404
    assert client.get("/library/nope").status_code == 404
    assert client.get("/reports/nope").status_code == 404
