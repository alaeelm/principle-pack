"""N3 / A3 / A4 — enriched readings, traceability and unresolved citations (FR-10 to FR-13, FR-16)."""
from principle_pack.textutil import normalize


def _added_from(reading, source_key):
    return [s for s in reading.added if s.source_key == source_key]


def _citation(reading, text):
    matches = [c for c in reading.citations if c.text.lower() == text.lower()]
    assert matches, f"no citation {text!r} in {[c.text for c in reading.citations]}"
    return matches[0]


def test_every_principle_has_an_enriched_reading(deck, readings):
    assert set(readings) == {p.key for p in deck.principles}
    for p in deck.principles:
        r = readings[p.key]
        assert r.principle_key == p.key
        assert r.wording == p.wording
        assert r.version == 1


def test_every_added_sentence_is_traceable_to_the_deck(deck, readings):
    for key, reading in readings.items():
        for s in reading.added:
            assert s.source_key, (key, s.text)
            assert deck.has_source(s.source_key), (key, s.source_key)
            assert s.page in deck.source_pages(s.source_key), (key, s.source_key, s.page)
            assert s.source_label
            if s.kind == "material":
                # the added text is a verbatim extract of its source: no rule is invented
                assert s.quote and normalize(s.quote) in normalize(deck.source_text(s.source_key)), (key, s.quote)
                assert normalize(s.text) == normalize(s.quote)


def test_material_is_brought_in_only_for_targets_named_in_the_wording(deck, readings):
    for p in deck.principles:
        for s in readings[p.key].added:
            if s.kind == "material":
                assert s.via and s.via.lower() in p.wording.lower(), (p.key, s.via)


def test_principle_that_brings_in_another_principle(readings, deck):
    pairs = {
        "p-4.2": "p-4.1",
        "p-6.2": "p-6.1",
        "p-6.2-ter": "p-6.2-bis",
        "p-5.2": "p-5.1",
        "p-5.3": "p-5.2",
    }
    for citing, cited in pairs.items():
        added = _added_from(readings[citing], cited)
        assert len(added) == 1, (citing, cited)
        assert added[0].quote == deck.principle(cited).headline
        assert added[0].source_label.startswith("Principle ")
        assert _citation(readings[citing], "principle " + deck.principle(cited).printed_id).status == "resolved"


def test_defined_concepts_bring_in_their_definition(readings, deck):
    r37 = readings["p-3.7"]
    thin = _added_from(r37, "d-3.7")
    assert len(thin) == 1 and thin[0].quote == deck.definition("d-3.7").headline
    assert thin[0].via.lower() == "thin year"
    r_ter = readings["p-6.2-ter"]
    assert _added_from(r_ter, "d-3.5") and _added_from(r_ter, "d-3.4")
    r51 = readings["p-5.1"]
    missing = _added_from(r51, "d-missing-year")
    assert missing and missing[0].via.lower() == "missing years"
    assert _added_from(r51, "d-3.3")  # inspection window


def test_longest_concept_wins(readings):
    vias = [s.via.lower() for s in readings["p-6.2"].added if s.source_key.startswith("d-")]
    assert "long-run failure rate" in vias
    # "failure" inside "long-run failure rate" is not matched on its own
    assert vias.count("failure") <= 1 and "failure rate" not in vias


def test_each_target_is_brought_in_once(readings):
    for key, reading in readings.items():
        sources = [s.source_key for s in reading.added if s.kind == "material" and s.source_key.startswith(("d-", "p-"))]
        assert len(sources) == len(set(sources)), key


def test_section_and_appendix_material(readings):
    s62 = _added_from(readings["p-3.7"], "s-6.2")
    assert 1 <= len(s62) <= 2 and all(s.page == 26 for s in s62)
    assert any("fewer than eight segments" in s.quote or "six segments" in s.quote for s in s62)

    s71 = _added_from(readings["p-5.4"], "s-7.1")
    assert s71 and all(s.page == 31 for s in s71)

    s73 = _added_from(readings["p-6.3"], "s-7.3")
    assert any("24 months from the date the grade was issued" in s.quote for s in s73)

    s5 = _added_from(readings["p-4.1"], "s-5")
    assert s5 and all(18 <= s.page <= 23 for s in s5)

    s51 = _added_from(readings["p-5.2"], "s-5.1")
    assert s51 and all(s.page == 19 for s in s51)


def test_figure_principle_brings_in_appendix_7_2(readings):
    r = readings["p-4.2"]
    app = _added_from(r, "s-7.2")
    assert app and all(s.page == 32 for s in app)
    assert _citation(r, "appendix 7.2").status == "resolved"


def test_absent_section_stays_visibly_unresolved(readings, deck):
    r = readings["p-6.4"]
    c = _citation(r, "section 9")
    assert c.status == "unresolved"
    assert c.target_keys == []
    assert c.origin == "wording" and c.kind == "section"
    assert "section 9" in c.note.lower()
    # no material is brought in for the missing target
    assert not [s for s in r.added if s.via and s.via.lower() == "section 9"]
    # the deck's own mentions of section 9 are kept as context, with their pages
    assert {line.page for line in c.context} >= {3, 4, 7}
    assert deck.node("s-9") is None


def test_external_documents_are_unresolved_citations(readings):
    trk = _citation(readings["p-6.4"], "NCS-TRK-2019, §3")
    assert trk.origin == "reference" and trk.kind == "external-document" and trk.status == "unresolved"
    assert any("Trunk-main standard, 2019" in line.text for line in trk.context)
    pma = _citation(readings["p-6.1"], "PMA, art. 18.(2).(b)")
    assert pma.kind == "external-document" and pma.status == "unresolved"
    mwgl = _citation(readings["p-4.3"], "MW/GL/2019/04, §8")
    assert mwgl.kind == "external-document" and mwgl.status == "unresolved"


def test_blank_and_series_reference_cells(readings):
    blank = [c for c in readings["p-5.1"].citations if c.origin == "reference"]
    assert len(blank) == 1 and blank[0].kind == "this-issue" and blank[0].text == ""
    ncs = [c for c in readings["p-4.1"].citations if c.origin == "reference"]
    assert ncs[0].kind == "series" and ncs[0].status == "unresolved"


def test_internal_reference_cell_is_resolved_but_flagged_irregular(readings):
    r = readings["p-5.3"]
    c = _citation(r, "Appendix 7.4")
    assert c.origin == "reference" and c.kind == "internal"
    assert c.status == "resolved" and c.target_keys == ["s-7.4"]
    assert "irregular" in c.flags
    # the Reference column is never a source of material
    assert not _added_from(r, "s-7.4")


def test_section_keyword_and_principle_keyword_resolve_differently(readings):
    r43 = readings["p-4.3"]
    assert _citation(r43, "section 4.1").target_keys == ["s-4.1"]
    r42 = readings["p-4.2"]
    assert _citation(r42, "principle 4.1").target_keys == ["p-4.1"]


def test_principle_without_named_targets_gets_no_section_material(readings):
    r = readings["p-6.5-a"]
    assert not [s for s in r.added if s.source_key.startswith(("s-", "p-"))]
