"""N5 — a reviewer accepts a principle or returns it for revision; validated only when all are accepted (FR-17 to FR-22)."""
import pytest

from principle_pack.reading.trace import EditError, reading_to_edit_text
from principle_pack.review import ReviewError


def test_new_draft_is_pending_and_not_validated(draft):
    assert all(draft.status_of(p.key) == "pending" for p in draft.deck.principles)
    assert draft.progress == (0, 21)
    assert not draft.is_validated


def test_accept_one_principle(draft):
    draft.accept("p-4.1", "Reviewer A")
    assert draft.status_of("p-4.1") == "accepted"
    assert draft.progress == (1, 21)
    assert not draft.is_validated


def test_accept_requires_reviewer_name(draft):
    with pytest.raises(ReviewError):
        draft.accept("p-4.1", "  ")


def test_unknown_principle_is_refused(draft):
    with pytest.raises(ReviewError):
        draft.accept("p-99.9", "Reviewer A")


def test_return_requires_a_note(draft):
    with pytest.raises(ReviewError):
        draft.return_for_revision("p-4.1", "Reviewer A", "")
    draft.return_for_revision("p-4.1", "Reviewer A", "Bring in the scale from section 4.")
    assert draft.status_of("p-4.1") == "returned"


def test_returned_principle_must_be_revised_before_acceptance(draft):
    draft.return_for_revision("p-4.1", "Reviewer A", "Too much material from section 5.")
    with pytest.raises(ReviewError):
        draft.accept("p-4.1", "Reviewer A")


def test_only_returned_principles_can_be_revised(draft):
    text = reading_to_edit_text(draft.reading("p-4.1"))
    with pytest.raises(ReviewError):
        draft.revise("p-4.1", "Editor", text)


def test_revision_round_trip(draft):
    key = "p-4.1"
    draft.return_for_revision(key, "Reviewer A", "Keep only the definition of condition grade.")
    lines = [l for l in reading_to_edit_text(draft.reading(key)).splitlines() if "[d-3.1]" in l]
    assert len(lines) == 1
    draft.revise(key, "Editor B", "\n".join(lines))
    reading = draft.reading(key)
    assert draft.status_of(key) == "revised"
    assert reading.version == 2 and reading.edited
    assert [s.source_key for s in reading.added] == ["d-3.1"]
    draft.accept(key, "Reviewer A")
    assert draft.status_of(key) == "accepted"
    actions = [(h.action, h.actor, h.reading_version) for h in draft.history(key)]
    assert actions == [("return", "Reviewer A", 1), ("revise", "Editor B", 2), ("accept", "Reviewer A", 2)]
    assert draft.history(key)[0].note == "Keep only the definition of condition grade."


@pytest.mark.parametrize(
    "line, problem",
    [
        ("A sentence without any source tag.", "source tag"),
        ('"A band on the network scale." [x-unknown]', "unknown source"),
        ('"A band that moves every year." [d-3.1]', "not found"),
        ("Every pressure zone keeps a private scale of twelve bands. [d-3.1]", "not supported"),
    ],
)
def test_revision_is_checked_for_traceability(draft, line, problem):
    draft.return_for_revision("p-4.1", "Reviewer A", "Rework.")
    with pytest.raises(EditError) as err:
        draft.revise("p-4.1", "Editor B", line)
    assert problem in str(err.value).lower()
    assert draft.status_of("p-4.1") == "returned"
    assert draft.reading("p-4.1").version == 1


def test_paraphrase_supported_by_its_source_is_accepted(draft):
    draft.return_for_revision("p-4.1", "Reviewer A", "Rephrase.")
    draft.revise("p-4.1", "Editor B", "A condition grade is a band on the network scale for segments with a similar long-run failure rate. [d-3.1]")
    assert draft.status_of("p-4.1") == "revised"


def test_figure_lines_may_only_quote_figure_labels(draft):
    draft.return_for_revision("p-4.2", "Reviewer A", "Rework the interpretation.")
    with pytest.raises(EditError):
        draft.revise("p-4.2", "Editor B", 'The box labelled "Grade 6" is a performing grade. [fig-p-4.2]')
    draft.revise("p-4.2", "Editor B", 'Box F stands apart under the label "Not returned to service". [fig-p-4.2]')
    assert draft.reading("p-4.2").added[0].kind == "figure"


def test_unresolved_citations_survive_a_revision(draft):
    draft.return_for_revision("p-6.4", "Reviewer A", "Drop the context.")
    draft.revise("p-6.4", "Editor B", "")
    reading = draft.reading("p-6.4")
    assert reading.added == []
    unresolved = [c.text for c in reading.citations if c.status == "unresolved"]
    assert "section 9" in unresolved and "NCS-TRK-2019, §3" in unresolved


def test_validated_only_when_every_principle_is_accepted(draft):
    keys = [p.key for p in draft.deck.principles]
    for key in keys[:-1]:
        draft.accept(key, "Reviewer A")
    assert not draft.is_validated
    assert draft.pending_keys() == [keys[-1]]
    draft.accept(keys[-1], "Reviewer A")
    assert draft.is_validated
    assert draft.progress == (21, 21)


def test_returning_an_accepted_principle_unvalidates_the_draft(validated_draft):
    assert validated_draft.is_validated
    validated_draft.return_for_revision("p-5.4", "Reviewer B", "Second look needed.")
    assert not validated_draft.is_validated


def test_draft_state_survives_persistence(library, draft):
    draft.accept("p-3.7", "Reviewer A")
    draft.return_for_revision("p-4.1", "Reviewer A", "Check.")
    library.save_draft(draft)
    again = library.load_draft(draft.id)
    assert again.status_of("p-3.7") == "accepted"
    assert again.status_of("p-4.1") == "returned"
    assert again.history("p-4.1")[0].note == "Check."
