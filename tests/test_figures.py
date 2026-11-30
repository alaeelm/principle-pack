"""N4 — a principle whose body is a figure is kept as that figure, with its wording (FR-14, FR-15)."""
import re

import fitz  # PyMuPDF

FIGURE_LABELS = {"Lowest rate", "Highest rate", "1", "2", "3", "4", "5", "F", "Performing grades", "Not returned to service"}


def test_only_principle_4_2_has_a_figure_body(deck):
    kinds = {p.key: p.body_kind for p in deck.principles}
    assert kinds["p-4.2"] == "figure"
    assert [k for k, v in kinds.items() if v == "figure"] == ["p-4.2"]
    assert deck.principle("p-4.2").figure_key == "fig-p-4.2"


def test_figure_wording_is_kept(deck):
    p = deck.principle("p-4.2")
    assert p.headline == "Performing grades"
    assert p.caption == (
        "Grades 1 to 5 are performing grades. Grade F has not been returned to service. "
        "The scale is shown in appendix 7.2. This split follows principle 4.1."
    )
    assert p.bullets == []
    assert p.wording.startswith("Performing grades. Grades 1 to 5 are performing grades.")


def test_figure_labels_and_region(deck):
    fig = deck.figure("fig-p-4.2")
    assert fig.page == 17
    assert {l.text for l in fig.labels} == FIGURE_LABELS
    x0, y0, x1, y1 = fig.bbox
    # the region covers the six boxes and stops above the caption
    assert x0 <= 98.5 and x1 >= 335 and y0 <= 220 and y1 < 300


def test_figure_is_rendered_as_png(figure_images):
    png = figure_images["fig-p-4.2"]
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    pix = fitz.Pixmap(png)
    assert pix.width > 300 and pix.height > 100


def test_figure_interpretation_is_text_traced_to_the_figure(readings):
    reading = readings["p-4.2"]
    figure_lines = [s for s in reading.added if s.kind == "figure"]
    assert len(figure_lines) >= 3
    assert all(s.source_key == "fig-p-4.2" and s.page == 17 for s in figure_lines)
    text = " ".join(s.text for s in figure_lines)
    for token in ("1", "5", "F", "Performing grades", "Not returned to service", "Lowest rate", "Highest rate"):
        assert token in text
    assert "dashed" in text.lower()
    # figure sentences come first in the enriched reading
    assert reading.added[0].kind == "figure"


def test_figure_interpretation_quotes_only_labels_of_the_figure(readings, deck):
    labels = {l.text for l in deck.figure("fig-p-4.2").labels}
    for s in readings["p-4.2"].added:
        if s.kind != "figure":
            continue
        for quoted in re.findall(r"[“\"]([^”\"]+)[”\"]", s.text):
            assert quoted in labels


def test_appendix_figure_is_stored_on_its_node_not_as_a_principle(deck, figure_images):
    node = deck.node("s-7.2")
    assert "fig-s-7.2" in node.figure_keys
    fig = deck.figure("fig-s-7.2")
    assert fig.page == 32
    assert {"1", "5", "F", "Performing grades", "Not returned to service"} <= {l.text for l in fig.labels}
    assert figure_images["fig-s-7.2"][:4] == b"\x89PNG"
    assert all(p.figure_key != "fig-s-7.2" for p in deck.principles)
