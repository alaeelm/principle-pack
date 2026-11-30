"""FR-33 — the Claude engine, tested with a test double that mimics the Anthropic SDK."""
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

import anthropic
from principle_pack.evaluate import EngineUnavailable, evaluate_document
from principle_pack.textutil import normalize

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "reference_reading.json").read_text())


class FakeStream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


class FakeMessages:
    """Mimics client.beta.messages: stream(**kwargs) as a context manager with get_final_message()."""

    def __init__(self, responder):
        self.responder = responder
        self.calls = []

    def stream(self, **kwargs):
        self.calls.append(kwargs)
        return FakeStream(self.responder(kwargs))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responder(kwargs)


def all_text(kwargs):
    system = kwargs["system"]
    parts = [b["text"] for b in system] if isinstance(system, list) else [system]
    for m in kwargs["messages"]:
        content = m["content"]
        parts.extend([content] if isinstance(content, str) else [b.get("text", "") for b in content])
    return "\n".join(parts)


class FakeClient:
    def __init__(self, responder):
        self.beta = SimpleNamespace(messages=FakeMessages(responder))

    @property
    def calls(self):
        return self.beta.messages.calls


def _passage_for(doc, quote):
    for p in doc.passages:
        if normalize(quote) in normalize(p.text):
            return p.id
    raise AssertionError(f"quote not in document: {quote}")


def reference_payload(doc, mutate=None):
    findings = []
    for f in FIXTURE["findings"]:
        findings.append({
            "principle_key": f["key"],
            "status": f["status"],
            "explanation": f["explanation"],
            "evidence": [{"passage_id": _passage_for(doc, q), "quote": q} for q in f["quotes"]],
        })
    if mutate:
        mutate(findings)
    return {"findings": findings}


def text_response(payload, stop_reason="end_turn"):
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=json.dumps(payload))],
        stop_reason=stop_reason,
        stop_details=None,
        model="claude-opus-5-5",
        usage=SimpleNamespace(input_tokens=1, output_tokens=1),
    )


def test_request_shape(saved_pack, method_note):
    client = FakeClient(lambda kw: text_response(reference_payload(method_note)))
    evaluate_document(saved_pack, method_note, engine="claude", client=client)
    assert len(client.calls) == 1
    kw = client.calls[0]
    assert kw["model"] == "claude-opus-5-5"
    assert kw["thinking"] == {"type": "adaptive"}
    assert kw["output_config"]["effort"] == "high"
    assert kw["output_config"]["format"]["type"] == "json_schema"
    schema = kw["output_config"]["format"]["schema"]
    assert schema["properties"]["findings"]["items"]["properties"]["status"]["enum"] == [
        "consistent", "partial", "conflicts", "not_addressed"]
    assert "server-side-fallback-2026-07-01" in kw["betas"] and kw["fallbacks"] == "default"
    system_text = " ".join(b["text"] for b in kw["system"]) if isinstance(kw["system"], list) else kw["system"]
    assert "only" in system_text.lower()
    assert kw["system"][-1].get("cache_control") == {"type": "ephemeral"}  # the pack is cached across documents
    prompt = all_text(kw)
    for p in saved_pack.content.principles:
        assert f'key="{p.key}"' in prompt
        assert p.headline in prompt
    for passage in method_note.passages:
        assert f'id="{passage.id}"' in prompt
        assert passage.text in prompt  # untruncated document
    assert "section 9" in prompt  # unresolved citation is disclosed to the model


def test_claude_findings_are_used_after_verification(saved_pack, method_note):
    client = FakeClient(lambda kw: text_response(reference_payload(method_note)))
    report = evaluate_document(saved_pack, method_note, engine="claude", client=client)
    assert report.engine.kind == "claude" and report.engine.model == "claude-opus-5-5"
    expected = {f["key"]: f["status"] for f in FIXTURE["findings"]}
    assert {f.principle_key: f.status for f in report.findings} == expected
    assert report.summary == {"consistent": 2, "partial": 2, "conflicts": 13, "not_addressed": 4}
    assert all(f.engine == "claude" for f in report.findings)
    full = normalize(method_note.text)
    for f in report.findings:
        for e in f.evidence:
            assert normalize(e.quote) in full
            assert e.location


def test_quote_with_wrong_passage_id_is_relocated(saved_pack, method_note):
    def mutate(findings):
        findings[4]["evidence"][0]["passage_id"] = "p1"  # 5.1 quote attributed to the title
    client = FakeClient(lambda kw: text_response(reference_payload(method_note, mutate)))
    report = evaluate_document(saved_pack, method_note, engine="claude", client=client)
    f = next(f for f in report.findings if f.principle_key == "p-5.1")
    assert f.engine == "claude"
    assert f.evidence[0].location == "4.2 Inspection window, paragraph 1"


def test_fabricated_quote_is_dropped_and_offline_engine_takes_over(saved_pack, method_note):
    def mutate(findings):
        findings[9]["evidence"] = [{"passage_id": "p3", "quote": "The team weights every year equally."}]
    client = FakeClient(lambda kw: text_response(reference_payload(method_note, mutate)))
    report = evaluate_document(saved_pack, method_note, engine="claude", client=client)
    f = next(f for f in report.findings if f.principle_key == "p-6.2")
    assert f.engine == "offline"
    assert any("could not be verified" in n for n in f.notes)
    assert all("weights every year equally" not in e.quote for e in f.evidence)


def test_missing_and_unknown_findings(saved_pack, method_note):
    def mutate(findings):
        del findings[0]  # 3.7 missing
        findings.append({"principle_key": "p-99", "status": "conflicts", "explanation": "x", "evidence": []})
        findings[1]["status"] = "maybe"  # 4.2 unknown status (index shifted after deletion)
    client = FakeClient(lambda kw: text_response(reference_payload(method_note, mutate)))
    report = evaluate_document(saved_pack, method_note, engine="claude", client=client)
    keys = [f.principle_key for f in report.findings]
    assert "p-99" not in keys and len(keys) == 21
    assert next(f for f in report.findings if f.principle_key == "p-3.7").engine == "offline"
    assert next(f for f in report.findings if f.principle_key == "p-4.2").engine == "offline"


def test_not_addressed_evidence_is_removed(saved_pack, method_note):
    def mutate(findings):
        findings[7]["evidence"] = [{"passage_id": "p1", "quote": "Method note"}]  # 5.4 not addressed
    client = FakeClient(lambda kw: text_response(reference_payload(method_note, mutate)))
    report = evaluate_document(saved_pack, method_note, engine="claude", client=client)
    f = next(f for f in report.findings if f.principle_key == "p-5.4")
    assert f.status == "not_addressed" and f.evidence == []


def test_refusal_falls_back_to_offline(saved_pack, method_note):
    client = FakeClient(lambda kw: text_response({"findings": []}, stop_reason="refusal"))
    report = evaluate_document(saved_pack, method_note, engine="claude", client=client)
    assert report.engine.kind == "offline"
    assert any("refus" in n.lower() for n in report.notes)


def test_api_error_falls_back_to_offline(saved_pack, method_note):
    def raise_error(kw):
        raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    report = evaluate_document(saved_pack, method_note, engine="claude", client=FakeClient(raise_error))
    assert report.engine.kind == "offline"
    assert any("claude" in n.lower() for n in report.notes)


def test_invalid_json_falls_back_to_offline(saved_pack, method_note):
    bad = SimpleNamespace(content=[SimpleNamespace(type="text", text="not json")], stop_reason="end_turn",
                          stop_details=None, model="claude-opus-5-5")
    report = evaluate_document(saved_pack, method_note, engine="claude", client=FakeClient(lambda kw: bad))
    assert report.engine.kind == "offline"


def test_auto_engine_uses_offline_without_credentials(saved_pack, method_note, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    report = evaluate_document(saved_pack, method_note, engine="auto")
    assert report.engine.kind == "offline"


def test_auto_engine_uses_claude_with_credentials(saved_pack, method_note, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    client = FakeClient(lambda kw: text_response(reference_payload(method_note)))
    report = evaluate_document(saved_pack, method_note, engine="auto", client=client)
    assert report.engine.kind == "claude"


def test_explicit_claude_without_credentials_is_refused(saved_pack, method_note, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    with pytest.raises(EngineUnavailable):
        evaluate_document(saved_pack, method_note, engine="claude")


def test_model_can_be_overridden(saved_pack, method_note, monkeypatch):
    monkeypatch.setenv("PRINCIPLE_PACK_MODEL", "claude-sonnet-5-5")
    client = FakeClient(lambda kw: text_response(reference_payload(method_note)))
    evaluate_document(saved_pack, method_note, engine="claude", client=client)
    assert client.calls[0]["model"] == "claude-sonnet-5-5"
