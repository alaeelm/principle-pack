"""Generate a small synthetic slide deck that follows the Northline publishing conventions.

The content is different from the supplied deck, so a parser that passes on both is not
tied to the sample's text.
"""
import fitz

W, H = 960, 540
GREEN = (0x12 / 255, 0x80 / 255, 0x5C / 255)
DARK = (0x20 / 255, 0x21 / 255, 0x24 / 255)
GRAY = (0x62 / 255, 0x66 / 255, 0x6D / 255)
RULE = (0.835, 0.847, 0.863)
FILL = (0.925, 0.933, 0.941)
BOX = (0.965, 0.969, 0.973)
WHITE = (1, 1, 1)


def _text(page, x, y, text, size=10.5, bold=False, color=DARK):
    page.insert_text(fitz.Point(x, y), text, fontname="hebo" if bold else "helv", fontsize=size, color=color)


def _chrome(page, number, title, label, code="SYN-001"):
    page.draw_rect(fitz.Rect(0, 0, W, 7), color=None, fill=GREEN)
    _text(page, 44, 38, title, size=17, bold=True)
    _text(page, 860, 38, label, size=8, bold=True, color=GRAY)
    page.draw_line((44, 54), (916, 54), color=RULE, width=0.8)
    page.draw_line((44, 504), (916, 504), color=RULE, width=0.6)
    _text(page, 44, 514, f"SYNTHETIC STANDARDS 01/01/2025 · {code}", size=7.5, color=GRAY)
    _text(page, 910, 514, str(number), size=7.5, color=GRAY)


def _bullet(page, x, y, text, size=10.5):
    page.draw_circle(fitz.Point(x - 9, y - 3.5), 1.8, color=None, fill=GREEN)
    _text(page, x, y, text, size=size)


def _divider(page, number, n, title):
    page.draw_line((44, 504), (916, 504), color=RULE, width=0.6)
    _text(page, 64, 260, str(n), size=150, bold=True, color=GREEN)
    _text(page, 214, 250, f"Section {n}.", size=30, bold=True)
    _text(page, 214, 290, title, size=26)
    _text(page, 44, 514, "SYNTHETIC STANDARDS 01/01/2025 · SYN-001", size=7.5, color=GRAY)
    _text(page, 910, 514, str(number), size=7.5, color=GRAY)


def _table_header(page, y0, cols):
    page.draw_rect(fitz.Rect(44, y0, 916, y0 + 20), color=None, fill=FILL)
    for x, label in cols:
        _text(page, x, y0 + 13, label, size=9, bold=True, color=GRAY)


def build_synthetic_deck() -> bytes:
    doc = fitz.open()
    # 1 cover
    p = doc.new_page(width=W, height=H)
    p.draw_rect(fitz.Rect(0, 0, 250, H), color=None, fill=GREEN)
    _text(p, 40, 70, "SYN-001", size=14, bold=True, color=WHITE)
    _text(p, 40, 90, "STANDARDS SERIES", size=11, color=WHITE)
    _text(p, 300, 150, "PRACTICE RULES:", size=40, bold=True)
    _text(p, 300, 200, "SYNTHETIC CHECKS", size=40, bold=True)
    _text(p, 300, 260, "FOR TESTING ONLY", size=16, color=GRAY)
    _text(p, 300, 440, "1 JANUARY 2025", size=16, bold=True, color=GREEN)
    _text(p, 40, 450, "SYNTHETIC STANDARDS BODY", size=12, bold=True, color=WHITE)
    # 2 contents
    p = doc.new_page(width=W, height=H)
    _chrome(p, 2, "Document content", "CONTENTS")
    _text(p, 44, 85, "Issued standard", size=11.5, bold=True, color=GREEN)
    _text(p, 44, 108, "1. Scope", size=13, bold=True)
    _text(p, 44, 127, "2. Rules", size=13, bold=True)
    _text(p, 56, 146, "2.1 Counting", size=13)
    _text(p, 44, 165, "3. Appendix", size=13, bold=True)
    _text(p, 56, 184, "3.1 Records", size=13)
    # 3 divider 1
    _divider(doc.new_page(width=W, height=H), 3, 1, "Scope")
    # 4 scope slide
    p = doc.new_page(width=W, height=H)
    _chrome(p, 4, "1 | Scope", "SCOPE")
    _text(p, 44, 85, "In scope", size=11, bold=True, color=GREEN)
    _bullet(p, 56, 105, "These rules cover synthetic mains in every test zone.")
    _bullet(p, 56, 121, "A widget outside a test zone is not counted.")
    # 5 divider 2
    _divider(doc.new_page(width=W, height=H), 5, 2, "Rules")
    # 6 counting slide
    p = doc.new_page(width=W, height=H)
    _chrome(p, 6, "2 | Rules (1/2)", "RULES")
    _text(p, 44, 85, "Section 2.1. Counting", size=11, bold=True, color=GREEN)
    _bullet(p, 56, 105, "Count every widget event once in the year it happens.")
    _bullet(p, 56, 121, "A repeated visit within two days is the same event.")
    # 7 definitions + principles
    p = doc.new_page(width=W, height=H)
    _chrome(p, 7, "2 | Rules (2/2)", "RULES")
    _table_header(p, 70, [(50, "ID"), (98, "CONCEPT"), (216, "DEFINITION"), (782, "REFERENCE")])
    _text(p, 50, 104, "2.5", bold=True, color=GREEN)
    _text(p, 98, 104, "Widget", bold=True)
    _text(p, 216, 104, "A unit that is counted once per year.", bold=True)
    _bullet(p, 228, 120, "A widget has one owner at a time.")
    _text(p, 782, 104, "SYN", color=GRAY)
    p.draw_line((44, 130), (916, 130), color=RULE, width=0.6)
    _table_header(p, 150, [(50, "ID"), (98, "PRINCIPLES"), (782, "REFERENCE")])
    _text(p, 50, 184, "2.2", bold=True, color=GREEN)
    _text(p, 98, 184, "Every widget is counted once per year.", bold=True)
    _bullet(p, 110, 200, "Apply section 8 before the count is issued.")
    _bullet(p, 110, 216, "See section 2.1.")
    _text(p, 782, 184, "EXT-DOC, §4", color=GRAY)
    p.draw_line((44, 226), (916, 226), color=RULE, width=0.6)
    _text(p, 50, 244, "2.3", bold=True, color=GREEN)
    _text(p, 98, 244, "A widget that changes owner keeps its count.", bold=True)
    _bullet(p, 110, 260, "This follows principle 2.2.")
    _bullet(p, 110, 276, "See appendix 9.9.")
    p.draw_line((44, 286), (916, 286), color=RULE, width=0.6)
    _text(p, 50, 304, "2.4", bold=True, color=GREEN)
    _text(p, 98, 304, "Count scale", bold=True)
    _text(p, 98, 318, "Low", size=8, color=GRAY)
    _text(p, 170, 318, "High", size=8, color=GRAY)
    for i, label in enumerate(["A", "B", "C"]):
        x = 98 + i * 38.5
        p.draw_rect(fitz.Rect(x, 324, x + 32.5, 350), color=GRAY, fill=BOX, width=0.8)
        _text(p, x + 13, 341, label, size=10.9, bold=True)
    p.draw_line((217, 322), (217, 372), color=GRAY, width=0.6, dashes="[2 2] 0")
    p.draw_rect(fitz.Rect(225, 324, 257.5, 350), color=GREEN, fill=(0.89, 0.953, 0.918), width=1.2)
    _text(p, 237, 341, "X", size=10.9, bold=True, color=GREEN)
    p.draw_line((98, 356), (207.5, 356), color=GRAY, width=0.8)
    p.draw_line((98, 352), (98, 356), color=GRAY, width=0.8)
    p.draw_line((207.5, 352), (207.5, 356), color=GRAY, width=0.8)
    _text(p, 135, 366, "Counted", size=8)
    _text(p, 222, 366, "Not counted", size=8, color=GREEN)
    _text(p, 98, 384, "Boxes A to C form the scale. Box X is outside it. See principle 2.2.")
    _text(p, 782, 304, "SYN", color=GRAY)
    p.draw_line((44, 394), (916, 394), color=RULE, width=0.6)
    # 8 divider 3
    _divider(doc.new_page(width=W, height=H), 8, 3, "Appendix")
    # 9 appendix slide
    p = doc.new_page(width=W, height=H)
    _chrome(p, 9, "3 | Records", "APPENDIX")
    _text(p, 44, 85, "Appendix 3.1. Records", size=11, bold=True, color=GREEN)
    _bullet(p, 56, 105, "Records of each widget count are kept for 12 months.")
    data = doc.tobytes()
    doc.close()
    return data
