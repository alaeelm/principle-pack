"""Shared fixtures for the Principle Pack acceptance tests.

The tests use the two files supplied with the Expression of Need, copied to
samples/ under the names the Expression of Need uses.
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
DECK_PATH = SAMPLES / "condition-grading.pdf"
NOTE_PATH = SAMPLES / "method-note-zone-north.docx"

EXPECTED_PRINCIPLE_IDS = [
    "3.7", "4.1", "4.2", "4.3", "5.1", "5.2", "5.3", "5.4",
    "6.1", "6.2", "6.2 (bis)", "6.2 (ter)", "6.2 (quater)", "6.3", "6.4",
    "6.5 (a)", "6.5 (b)", "4.3", "7.5", "7.6", "7.7",
]
EXPECTED_PRINCIPLE_KEYS = [
    "p-3.7", "p-4.1", "p-4.2", "p-4.3", "p-5.1", "p-5.2", "p-5.3", "p-5.4",
    "p-6.1", "p-6.2", "p-6.2-bis", "p-6.2-ter", "p-6.2-quater", "p-6.3", "p-6.4",
    "p-6.5-a", "p-6.5-b", "p-4.3~2", "p-7.5", "p-7.6", "p-7.7",
]


@pytest.fixture(autouse=True)
def _no_real_credentials(monkeypatch):
    """Tests never call Anthropic: a credential exported in the shell is hidden from every test."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)


@pytest.fixture(scope="session")
def deck_bytes():
    return DECK_PATH.read_bytes()


@pytest.fixture(scope="session")
def note_bytes():
    return NOTE_PATH.read_bytes()


@pytest.fixture(scope="session")
def deck(deck_bytes):
    from principle_pack.deck import read_deck

    return read_deck(deck_bytes, "condition-grading.pdf")


@pytest.fixture(scope="session")
def figure_images(deck_bytes, deck):
    from principle_pack.deck import render_figure_images

    return render_figure_images(deck_bytes, deck)


@pytest.fixture(scope="session")
def readings(deck):
    from principle_pack.reading import build_all_readings

    return build_all_readings(deck)


@pytest.fixture(scope="session")
def method_note(note_bytes):
    from principle_pack.documents import read_document

    return read_document(note_bytes, "method-note-zone-north.docx")


@pytest.fixture
def library(tmp_path):
    from principle_pack.library import Library

    return Library(tmp_path / "data")


@pytest.fixture
def draft(library, deck_bytes):
    from principle_pack.service import prepare_draft

    return prepare_draft(library, deck_bytes, "condition-grading.pdf")


def accept_all(library, draft, reviewer="Reviewer A"):
    """Accept every principle of a draft that is still pending or revised."""
    for p in draft.deck.principles:
        if draft.status_of(p.key) in ("pending", "revised"):
            draft.accept(p.key, reviewer)
    library.save_draft(draft)
    return draft


@pytest.fixture
def validated_draft(library, draft):
    return accept_all(library, draft)


@pytest.fixture
def saved_pack(library, validated_draft):
    from principle_pack.service import save_pack

    pack_id = save_pack(library, validated_draft.id, "Condition grading NCS-WMG-2024")
    return library.load_pack(pack_id)


@pytest.fixture
def synthetic_pack_id(library):
    from deckgen import build_synthetic_deck
    from principle_pack.service import save_pack

    from principle_pack.service import prepare_draft

    draft = prepare_draft(library, build_synthetic_deck(), "synthetic.pdf")
    accept_all(library, draft)
    return save_pack(library, draft.id, "Synthetic rules")
