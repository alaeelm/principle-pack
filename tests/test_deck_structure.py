"""N1 / A1 — the structure of the deck, sections and appendices, in deck order (FR-2 to FR-4)."""


def _top(deck):
    return [n for n in deck.structure if n.kind != "front-matter"]


def test_deck_metadata(deck):
    assert deck.page_count == 34
    assert deck.filename == "condition-grading.pdf"
    assert len(deck.sha256) == 64
    md = deck.metadata
    assert md.code == "NCS-WMG-2024"
    assert "CONDITION GRADING" in md.title.upper()
    assert "WATER MAINS" in md.title.upper()
    assert md.issue_date == "12 MARCH 2024"
    assert "NORTHLINE" in md.publisher.upper()


def test_front_matter_in_deck_order(deck):
    front = [n for n in deck.structure if n.kind == "front-matter"]
    assert [(n.title, n.pages) for n in front] == [
        ("Cover", [1]),
        ("Document content", [2]),
        ("Document version", [3]),
        ("Standard amendments", [4]),
    ]
    # Front matter comes before every section.
    kinds = [n.kind for n in deck.structure]
    assert kinds[:4] == ["front-matter"] * 4


def test_sections_in_deck_order_with_page_ranges(deck):
    assert [(n.number, n.title, n.pages[0], n.pages[-1]) for n in _top(deck)] == [
        ("1", "Context, objectives and scope", 5, 8),
        ("2", "Overview of the grading process", 9, 10),
        ("3", "Definitions", 11, 14),
        ("4", "Definition of condition grades", 15, 17),
        ("5", "Construction of the inspection sample", 18, 23),
        ("6", "Calculation of observed failure rates", 24, 29),
        ("7", "Appendix", 30, 34),
    ]


def test_section_kinds_mark_the_appendix(deck):
    kinds = {n.number: n.kind for n in _top(deck)}
    assert kinds["7"] == "appendix"
    assert all(kinds[str(i)] == "section" for i in range(1, 7))


def test_subsections_and_appendices(deck):
    children = {n.number: [(c.number, c.title, c.pages, c.kind) for c in n.children] for n in _top(deck)}
    assert children["1"] == [] and children["2"] == [] and children["3"] == []
    assert children["4"] == [("4.1", "Mapping a segment", [16], "subsection")]
    assert children["5"] == [
        ("5.1", "Cutting the inspection sample", [19], "subsection"),
        ("5.2", "Homogeneity of a condition grade", [20], "subsection"),
    ]
    assert children["6"] == [
        ("6.1", "The yearly failure rate", [25], "subsection"),
        ("6.2", "The margin of caution", [26], "subsection"),
    ]
    assert children["7"] == [
        ("7.1", "Overlapping inspection windows", [31], "appendix"),
        ("7.2", "Condition scale", [32], "appendix"),
        ("7.3", "Retention of grade records", [33], "appendix"),
        ("7.4", "Flushing after a repair", [33], "appendix"),
        (None, "Rules carried by the appendix", [34], "appendix"),
    ]


def test_node_keys_are_unique_and_resolvable(deck):
    keys = [n.key for n in deck.iter_nodes()]
    assert len(keys) == len(set(keys))
    assert deck.node("s-4.1").title == "Mapping a segment"
    assert deck.node("s-7.4").title == "Flushing after a repair"
    assert deck.node("s-9") is None


def test_structure_matches_contents_slide(deck):
    assert [w for w in deck.warnings if "contents" in w.lower()] == []


def test_nodes_carry_prose_statements(deck):
    s51 = deck.node("s-5.1")
    texts = [s.text for s in s51.statements]
    assert any(t.startswith("Five consecutive calendar years are the minimum inspection window") for t in texts)
    # wrapped lines are joined into one statement
    assert "Five consecutive calendar years are the minimum inspection window, counted back from 1 January of the grading year." in texts
    # content of the right-hand column that follows the subsection heading belongs to it
    assert any("The register extract used for the cut is identified by its date." in t for t in texts)
    # the lead paragraph before the heading belongs to section 5, not to 5.1
    s5 = deck.node("s-5")
    assert any(t == "The inspection sample is the set of segments whose history will be counted." for t in (s.text for s in s5.statements))
    assert all(s.page in s51.pages for s in s51.statements)


def test_appendix_tables_are_statements(deck):
    s73 = deck.node("s-7.3")
    texts = " | ".join(s.text for s in s73.statements)
    assert "24 months from the date the grade was issued" in texts
    assert "Laptop copy of the grading file" in texts


def test_front_matter_tables_are_kept(deck):
    titles = [t.title for t in deck.front_tables]
    assert "Document version" in titles
    assert "Documents named from the Reference column" in titles
    assert "Standard amendments" in titles
    legend = {e.cited_as: e for e in deck.legend}
    assert legend["NCS-TRK-2019"].document == "Trunk-main standard, 2019"
    assert legend["NCS"].description.startswith("This series.")
    assert "Blank cell" in legend
