"""N6 — the validated pack is saved in a library and several packs can be stored and reopened (FR-23 to FR-26)."""
import hashlib

import pytest

from principle_pack.library import Library, NotValidatedError
from principle_pack.service import save_pack


def test_unvalidated_draft_cannot_be_saved(library, draft):
    with pytest.raises(NotValidatedError):
        save_pack(library, draft.id, "Too early")
    assert library.list_packs() == []


def test_saved_pack_contains_everything(saved_pack, deck_bytes, library):
    pack = saved_pack
    c = pack.content
    assert pack.name == "Condition grading NCS-WMG-2024"
    # source standard
    assert pack.source.filename == "condition-grading.pdf"
    assert pack.source.sha256 == hashlib.sha256(deck_bytes).hexdigest()
    assert library.pack_source_bytes(pack.id) == deck_bytes
    assert c.metadata.code == "NCS-WMG-2024"
    # structure, definitions, principles
    assert [n.title for n in c.structure if n.kind != "front-matter"][0] == "Context, objectives and scope"
    assert len(c.definitions) == 10
    assert len(c.principles) == 21
    p = c.principle("p-6.2-quater")
    assert p.printed_id == "6.2 (quater)"
    assert p.wording.startswith("Where a year in the window has fewer than eight segments")
    assert p.review.status == "accepted"
    assert p.reading.added  # accepted enriched reading
    assert [h.action for h in p.review.history] == ["accept"]
    # unresolved citations remain unresolved
    p64 = c.principle("p-6.4")
    assert any(ci.text == "section 9" and ci.status == "unresolved" for ci in p64.reading.citations)
    # figure kept as that figure
    assert c.principle("p-4.2").body_kind == "figure"
    assert library.figure_png("pack", pack.id, "fig-p-4.2")[:4] == b"\x89PNG"
    assert pack.validated_at and pack.reviewers == ["Reviewer A"]
    assert len(pack.content_sha256) == 64


def test_pack_reopens_after_restart(saved_pack, tmp_path):
    fresh = Library(tmp_path / "data")
    again = fresh.load_pack(saved_pack.id)
    assert again.content_sha256 == saved_pack.content_sha256
    assert again.content.model_dump() == saved_pack.content.model_dump()


def test_content_hash_matches_content(saved_pack):
    assert saved_pack.content_sha256 == saved_pack.compute_content_sha256()


def test_several_packs_are_stored_and_listed(library, validated_draft, synthetic_pack_id):
    second = save_pack(library, validated_draft.id, "Second copy")
    summaries = library.list_packs()
    names = sorted(s.name for s in summaries)
    assert names == sorted(["Second copy", "Synthetic rules"])
    assert library.load_pack(second).content.metadata.code == "NCS-WMG-2024"
    assert library.load_pack(synthetic_pack_id).content.metadata.code == "SYN-001"
    s = next(s for s in summaries if s.name == "Second copy")
    assert s.principle_count == 21 and s.definition_count == 10 and s.source_filename == "condition-grading.pdf"


def test_saving_twice_creates_two_packs(library, validated_draft):
    a = save_pack(library, validated_draft.id, "Pack A")
    b = save_pack(library, validated_draft.id, "Pack B")
    assert a != b
    assert library.load_pack(a).content_sha256 == library.load_pack(b).content_sha256


def test_pack_does_not_change_when_the_draft_changes(library, saved_pack, validated_draft):
    validated_draft.return_for_revision("p-5.4", "Reviewer B", "Reopen after save.")
    validated_draft.revise("p-5.4", "Editor", "")
    library.save_draft(validated_draft)
    library.delete_draft(validated_draft.id)
    again = library.load_pack(saved_pack.id)
    assert again.content_sha256 == saved_pack.content_sha256
    assert again.content.principle("p-5.4").reading.added == saved_pack.content.principle("p-5.4").reading.added
    assert again.content.principle("p-5.4").review.status == "accepted"


def test_saved_reading_is_the_accepted_revision(library, draft):
    draft.return_for_revision("p-4.1", "Reviewer A", "Keep the definition only.")
    draft.revise("p-4.1", "Editor B", '"A band on the network scale that groups segments with a similar long-run failure rate." [d-3.1]')
    draft.accept("p-4.1", "Reviewer A")
    for p in draft.deck.principles:
        if draft.status_of(p.key) == "pending":
            draft.accept(p.key, "Reviewer A")
    library.save_draft(draft)
    pack = library.load_pack(save_pack(library, draft.id, "With revision"))
    p = pack.content.principle("p-4.1")
    assert p.reading.version == 2
    assert [s.source_key for s in p.reading.added] == ["d-3.1"]
    assert [h.action for h in p.review.history] == ["return", "revise", "accept"]
    assert sorted(pack.reviewers) == ["Editor B", "Reviewer A"]


def test_library_has_no_update_for_packs():
    assert not any(name.startswith("update_pack") for name in dir(Library))


def test_draft_records_the_pack_it_was_saved_as(library, validated_draft):
    pack_id = save_pack(library, validated_draft.id, "Linked")
    assert library.load_draft(validated_draft.id).data.saved_pack_ids == [pack_id]
