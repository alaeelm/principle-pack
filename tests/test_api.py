"""The JSON API behind the React front end, and how the built front end is served."""
import pytest
from fastapi.testclient import TestClient

from conftest import DECK_PATH, EXPECTED_PRINCIPLE_KEYS, NOTE_PATH
from principle_pack.web.app import create_app


@pytest.fixture
def api(tmp_path):
    with TestClient(create_app(data_dir=tmp_path / "data", frontend_dist=tmp_path / "no-dist")) as c:
        yield c


def _sample(api):
    r = api.post("/api/drafts/sample", data={"extraction": "layout"})
    assert r.status_code == 201
    return r.json()


def test_status(api):
    s = api.get("/api/status").json()
    assert s["claude_available"] is False and s["model"] == "claude-opus-5-5" and s["version"]


def test_create_draft_by_upload_and_by_sample(api):
    with open(DECK_PATH, "rb") as fh:
        r = api.post("/api/drafts", files={"file": ("condition-grading.pdf", fh, "application/pdf")}, data={"extraction": "layout"})
    assert r.status_code == 201
    d = r.json()
    assert d["kind"] == "draft" and d["progress"] == {"accepted": 0, "total": 21}
    assert [p["key"] for p in d["deck"]["principles"]] == EXPECTED_PRINCIPLE_KEYS
    assert d["readings"]["p-4.2"]["added"][0]["kind"] == "figure"
    assert d["asset_base"] == f"/drafts/{d['id']}" and d["sources"]
    assert _sample(api)["deck"]["metadata"]["code"] == "NCS-WMG-2024"
    assert len(api.get("/api/drafts").json()) == 2


def test_upload_rejects_non_pdf(api):
    r = api.post("/api/drafts", files={"file": ("x.txt", b"hello", "text/plain")})
    assert r.status_code == 400 and "PDF" in r.json()["detail"]


def test_review_workflow_and_save(api):
    d = _sample(api)
    base = f"/api/drafts/{d['id']}/principles"
    r = api.post(f"{base}/p-5.4/return", json={"reviewer": "Ana", "note": ""})
    assert r.status_code == 400 and "note" in r.json()["detail"].lower()
    r = api.post(f"{base}/p-5.4/return", json={"reviewer": "Ana", "note": "Trim it."})
    assert r.status_code == 200 and r.json()["reviews"]["p-5.4"]["status"] == "returned"
    assert "[d-3.3]" in api.get(f"{base}/p-5.4/edit-text").json()["text"]
    r = api.post(f"{base}/p-5.4/revise", json={"editor": "Ben", "text": "No tag here"})
    assert r.status_code == 400 and r.json()["problems"] and "source tag" in r.json()["problems"][0]
    r = api.post(f"{base}/p-5.4/revise", json={"editor": "Ben", "text": '"The continuous run of calendar years of failure history used to give a segment its condition grade." [d-3.3]'})
    assert r.status_code == 200 and r.json()["readings"]["p-5.4"]["version"] == 2
    r = api.post(f"/api/drafts/{d['id']}/save", json={"name": "Too early"})
    assert r.status_code == 409
    for key in EXPECTED_PRINCIPLE_KEYS:
        r = api.post(f"{base}/{key}/accept", json={"reviewer": "Ana"})
        assert r.status_code == 200, key
    assert r.json()["validated"] is True and r.json()["next_key"] is None
    r = api.post(f"/api/drafts/{d['id']}/save", json={"name": "Pack A"})
    assert r.status_code == 201
    pack_id = r.json()["pack_id"]
    pack = api.get(f"/api/packs/{pack_id}").json()
    assert pack["kind"] == "pack" and pack["name"] == "Pack A" and pack["asset_base"] == f"/library/{pack_id}"
    assert pack["readings"]["p-5.4"]["version"] == 2 and pack["reviews"]["p-5.4"]["status"] == "accepted"
    assert [p["id"] for p in api.get("/api/packs").json()] == [pack_id]
    assert api.get(f"/api/drafts/{d['id']}").json()["saved_pack_ids"] == [pack_id]


def test_evaluation_and_reports(api):
    d = _sample(api)
    for key in EXPECTED_PRINCIPLE_KEYS:
        api.post(f"/api/drafts/{d['id']}/principles/{key}/accept", json={"reviewer": "Ana"})
    pack_id = api.post(f"/api/drafts/{d['id']}/save", json={"name": "Pack"}).json()["pack_id"]
    with open(NOTE_PATH, "rb") as fh:
        r = api.post("/api/evaluations", data={"pack_id": pack_id, "engine": "offline"},
                     files=[("files", ("method-note-zone-north.docx", fh, "application/octet-stream"))])
    assert r.status_code == 201
    ev = r.json()
    full = api.get(f"/api/evaluations/{ev['id']}").json()
    assert len(full["reports"]) == 1
    report = api.get(f"/api/reports/{ev['report_ids'][0]}").json()
    assert report["document"]["filename"] == "method-note-zone-north.docx" and len(report["findings"]) == 21
    listed = api.get(f"/api/reports?pack_id={pack_id}").json()
    assert listed[0]["id"] == report["id"] and listed[0]["pack"]["id"] == pack_id
    r = api.post("/api/evaluations", data={"pack_id": pack_id, "engine": "offline"})
    assert r.status_code == 400


def test_api_not_found_is_json(api):
    for url in ("/api/drafts/nope", "/api/packs/nope", "/api/reports/nope", "/api/evaluations/nope"):
        r = api.get(url)
        assert r.status_code == 404 and r.json()["detail"]


def test_built_front_end_is_served_at_app(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Principle Pack</title><div id=root></div>")
    (dist / "assets" / "app-1234.js").write_text("console.log(1)")
    with TestClient(create_app(data_dir=tmp_path / "data", frontend_dist=dist)) as c:
        r = c.get("/", follow_redirects=False)
        assert r.status_code == 307 and r.headers["location"] == "/app/"
        for url in ("/app/", "/app/drafts/abc", "/app/library"):
            r = c.get(url)
            assert r.status_code == 200 and "<div id=root>" in r.text and r.headers["cache-control"] == "no-cache"
        a = c.get("/app/assets/app-1234.js")
        assert a.status_code == 200 and "immutable" in a.headers["cache-control"]
        assert c.get("/classic").status_code == 200
