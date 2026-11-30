"""N2 / A2 — every definition and every principle as its own item, under the printed identifier (FR-5 to FR-9)."""
from conftest import EXPECTED_PRINCIPLE_IDS, EXPECTED_PRINCIPLE_KEYS


def test_definitions_with_printed_identifiers(deck):
    defs = deck.definitions
    assert [d.printed_id for d in defs] == ["3.1", "3.2", "3.3", "3.4", "3.5", "3.6", "3.7", None, None, None]
    assert [d.concept for d in defs] == [
        "Condition grade", "Failure", "Inspection window", "Long-run failure rate",
        "Margin of caution", "Segment", "Thin year", "Missing year", "Exclusion", "Merged grade",
    ]
    assert [d.reference for d in defs] == [
        "NCS", "PMA, art. 18", "MW/GL/2019/04, §12", "NCS", "MW/GL/2019/04, §40",
        "PMA, art. 4.(1)", "NCS", "MW/GL/2019/04, §12", "NCS", "",
    ]
    assert [d.page for d in defs] == [12, 12, 12, 13, 13, 13, 14, 21, 21, 21]
    assert [d.key for d in defs][:2] == ["d-3.1", "d-3.2"]
    assert deck.definition("d-missing-year").concept == "Missing year"


def test_definition_headline_and_bullets(deck):
    failure = deck.definition("d-3.2")
    assert failure.headline == "An unplanned loss of containment on a water main that requires a crew to restore service."
    assert len(failure.bullets) == 8
    assert failure.bullets[0] == "A planned shutdown is not a failure. A valve exercise is not a failure."
    assert failure.bullets[-1] == "See section 6.1 for what enters the numerator of the yearly failure rate."
    assert failure.node_key == "s-3"


def test_unnumbered_definition_headline_joined_across_lines(deck):
    missing = deck.definition("d-missing-year")
    assert missing.printed_id is None
    assert missing.headline == (
        "A calendar year of the inspection window for which no usable history exists: "
        "the register has a gap of more than 90 days, or the main was not yet laid."
    )
    assert missing.bullets == ["It is written as missing, with the reason.", "It is not a year of zero failures."]
    assert missing.node_key == "s-5"


def test_principles_in_deck_order_under_printed_identifiers(deck):
    assert [p.printed_id for p in deck.principles] == EXPECTED_PRINCIPLE_IDS
    assert [p.key for p in deck.principles] == EXPECTED_PRINCIPLE_KEYS


def test_principle_keys_are_unique(deck):
    keys = [p.key for p in deck.principles]
    assert len(keys) == len(set(keys))


def test_duplicate_printed_identifier_is_kept_and_flagged(deck):
    first, second = deck.principle("p-4.3"), deck.principle("p-4.3~2")
    assert first.printed_id == second.printed_id == "4.3"
    assert first.pages == [17] and second.pages == [29]
    assert first.headline.startswith("All segments of the same material and the same diameter class")
    assert second.headline.startswith("A year that is missing from the failure register")
    assert "duplicate-id" in [f.code for f in first.flags]
    assert "duplicate-id" in [f.code for f in second.flags]
    assert any("29" in f.message for f in first.flags if f.code == "duplicate-id")
    assert any("17" in f.message for f in second.flags if f.code == "duplicate-id")
    assert second.occurrence == 2 and first.occurrence == 1


def test_definition_and_principle_share_identifier_3_7(deck):
    definition = deck.definition("d-3.7")
    principle = deck.principle("p-3.7")
    assert definition.concept == "Thin year"
    assert principle.headline == (
        "A thin year is named in the grading file with the number of segments "
        "the condition grade held on 1 January of that year."
    )
    assert principle.bullets == [
        "The thin year stays in the window and in the mean.",
        "The margin that follows from it is written on its own line.",
        "A year that is not thin is not named.",
        "See section 6.2.",
    ]
    assert principle.node_key == "s-3"


def test_identifier_wrapped_over_two_lines_is_joined(deck):
    p = deck.principle("p-6.2-quater")
    assert p.printed_id == "6.2 (quater)"
    assert p.headline == (
        "Where a year in the window has fewer than eight segments in the condition grade, "
        "apply the margin of caution for that year only."
    )
    assert p.bullets[-1] == "See section 6.2."


def test_principle_continued_on_next_slide(deck):
    p = deck.principle("p-5.2")
    assert p.pages == [22, 23]
    assert p.bullets == [
        "The fittings are the valves, tees and ends that close the segment. The length is in metres.",
        "The diameter class is the 50 mm band that contains the nominal diameter.",
        "A change of material along the main is a new segment, not a note on the old one.",
        "A segment with unknown material is listed and excluded.",
        "A segment with an unknown diameter class, or with fittings that cannot be closed, is listed and excluded.",
        "The exclusion names the missing field. It does not leave a blank condition grade.",
        "See section 5.1 and principle 5.1.",
    ]
    assert p.reference == "NCS"
    assert "continued" in [f.code for f in p.flags]


def test_inline_identifiers_in_appendix_rules(deck):
    p75, p77 = deck.principle("p-7.5"), deck.principle("p-7.7")
    assert p75.headline == "A copy of the grading file that exists only on a laptop is not an archive copy."
    assert p77.headline == (
        "A grade whose window is cut under section 5.1 and read under section 6.2 is issued "
        "with the first and last year of the window written beside the rate."
    )
    assert p77.bullets == [
        "The mean before the margin and the rate after it are shown on separate lines.",
        "A missing year is named, not counted.",
    ]
    assert p77.reference == ""
    for key in ("p-7.5", "p-7.6", "p-7.7"):
        assert deck.principle(key).node_key == "s-7-rules-carried-by-the-appendix"


def test_reference_cells(deck):
    refs = {p.key: p.reference for p in deck.principles}
    assert refs == {
        "p-3.7": "NCS", "p-4.1": "NCS", "p-4.2": "NCS", "p-4.3": "MW/GL/2019/04, §8",
        "p-5.1": "", "p-5.2": "NCS", "p-5.3": "Appendix 7.4", "p-5.4": "MW/GL/2019/04, page 7",
        "p-6.1": "PMA, art. 18.(2).(b)", "p-6.2": "NCS", "p-6.2-bis": "MW/GL/2019/04, §40",
        "p-6.2-ter": "", "p-6.2-quater": "NCS", "p-6.3": "NCS", "p-6.4": "NCS-TRK-2019, §3",
        "p-6.5-a": "NCS", "p-6.5-b": "NCS", "p-4.3~2": "MW/GL/2019/04, §12",
        "p-7.5": "NCS", "p-7.6": "NCS", "p-7.7": "",
    }


def test_principles_attached_to_their_sections(deck):
    nodes = {p.key: p.node_key for p in deck.principles}
    assert nodes["p-3.7"] == "s-3"
    assert {nodes[k] for k in ("p-4.1", "p-4.2", "p-4.3")} == {"s-4"}
    assert {nodes[k] for k in ("p-5.1", "p-5.2", "p-5.3", "p-5.4")} == {"s-5"}
    assert nodes["p-4.3~2"] == "s-6"
    assert set(deck.node("s-4").item_keys) >= {"p-4.1", "p-4.2", "p-4.3"}


def test_a_condition_grade_principle_is_identified_as_a_principle(deck):
    p = deck.principle("p-4.1")
    assert p.kind == "principle"
    assert p.headline == "Every segment receives exactly one condition grade for an inspection window."
    assert p.bullets[0] == (
        "The condition grade is the band whose long-run failure rate is closest to the rate observed on that segment."
    )
    assert "p-4.1" not in [d.key for d in deck.definitions]
    assert deck.definition("d-3.1").kind == "definition"


def test_no_principle_comes_from_other_tables(deck):
    printed = [p.printed_id for p in deck.principles]
    assert "Annex 7.2" not in printed          # amendments table, page 4
    assert "V1" not in printed                 # version table, page 3
    assert not any(p.pages == [32] for p in deck.principles)  # legend under figure 7.2
    assert not any(p.pages == [4] for p in deck.principles)
    assert len(deck.principles) == 21


def test_wording_is_the_printed_text(deck):
    p = deck.principle("p-6.2-ter")
    assert p.wording == (
        "The margin of caution is written beside the long-run failure rate. "
        "It does not change the yearly counts. The numerator and the denominator stay as counted. "
        "A reader of the file can see the mean, the margin and the rate after the margin, separately. "
        "See principle 6.2 (bis)."
    )
