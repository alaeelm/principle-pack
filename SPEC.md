# Principle Pack — Specification

Version 1.0 · 25 November 2026 · Agreed after the interview recorded in section 3.

Principle Pack turns a standard issued as a slide deck into a **validated principle pack**, stores the pack in a **library**, and **evaluates** other documents against a pack chosen from that library. Every evaluation produces a **report**. This specification answers the Expression of Need (needs N1–N7, report contents R1–R4, video checks A1–A5, deliverables D1–D2).

---

## 1. Inputs

| Role | File in this repository | What it is |
|---|---|---|
| Standard (source of the pack) | `samples/condition-grading.pdf` | NCS-WMG-2024, *Practice rules: condition grading of water mains*, issued 12 March 2024. 34 slides, selectable text. |
| Document to evaluate | `samples/method-note-zone-north.docx` | MN-ZN-2024-07, *Method note: condition grading of distribution mains*, Zone North, v1.0. |

The application accepts any slide deck that follows the same publishing conventions (section divider slides, `ID / PRINCIPLES / REFERENCE` tables, `ID / CONCEPT / DEFINITION / REFERENCE` tables) and any DOCX, PDF, TXT or Markdown document for evaluation.

## 2. Outcome in one paragraph

A preparer uploads the deck. Principle Pack shows the deck's structure in deck order, every definition and every principle under its printed identifier, and an enriched reading of each principle whose added sentences are quoted from the deck with their source. A reviewer accepts each principle or returns it with a note; a returned principle is revised in the app and reviewed again. When every principle is accepted the pack is validated and can be saved to the library. Later, anyone opens the library, chooses a saved pack, uploads one or more documents and receives one report per document. Each report names the document and the pack, lists every principle of the pack with its identifier and wording, states how the document addresses it, and quotes the supporting passage, or states that the principle is not addressed.

## 3. Decisions taken in the interview

| Topic | Decision |
|---|---|
| Technology | Python 3.9 (the interpreter available on the target Mac), FastAPI, server-rendered HTML with Jinja2, SQLite for the library, PyMuPDF for reading and rendering PDF, pytest for tests. No Node.js, no build step. |
| Use of AI | Hybrid. Deck reading and enrichment are deterministic: every added sentence is quoted from the deck, so no rule can be invented. The document evaluation uses Claude (`claude-opus-5-5`) when an Anthropic credential is configured; every passage Claude cites is verified verbatim against the document. An offline rules engine produces the report when no credential is present, so tests and demos never depend on the network. |
| Revision | The reviewer returns a principle with a mandatory note. The enriched reading is edited in the app; each edited sentence must carry a source tag that resolves to the deck and must be supported by that source. The principle then goes back for review. |
| Report formats | HTML page in the app, plus downloadable Markdown, JSON and PDF. |

## 4. Glossary

| Term | Meaning in this specification |
|---|---|
| Deck | The standard as a PDF slide deck. |
| Structure | The ordered tree of front matter, sections, subsections and appendices of the deck. |
| Item | A definition or a principle extracted from a deck table. |
| Printed identifier | The identifier exactly as printed in the ID cell (for example `6.2 (quater)`), or none when the table has no ID cell. |
| Key | A unique internal identifier (for example `p-4.3~2`). Keys exist because printed identifiers are not unique in the supplied deck. |
| Wording | The principle text exactly as printed: headline, bullets and, for a figure principle, its caption. |
| Named target | A defined concept, another principle, a section or an appendix that the wording names. |
| Added sentence | A unit of text brought into the enriched reading, quoted verbatim from the deck, with its source key, source label and page. A figure interpretation sentence is the only kind of added sentence that is not a quotation; its source is the figure. |
| Enriched reading | The wording plus the added sentences plus the citations with their status. |
| Citation | A reference made by the principle: a named target in the wording, or the content of the Reference column. A citation is **resolved** when its target is in the deck and **unresolved** otherwise. |
| Draft | A pack under preparation and review. Drafts can change. |
| Pack | A validated draft saved to the library. Packs never change after they are saved. |
| Report | The result of evaluating one document against one pack. |

## 5. Architecture

```
PREPARE                                                       EVALUATE
deck.pdf ─► 1 Source intake ─► 2 Principle reading ─► 3 Human validation ─► 4 Library ─► 5 Document evaluation ─► report
            (structure,        (named targets,        (accept / return,      (frozen      (choose pack, one or more
             definitions,       quoted material,       revise, re-review)     packs)       documents, Claude or
             principles,        citations, figure                                          offline rules)
             figures)           interpretation)
```

The library is the hand-off: preparation ends with a saved pack, evaluation starts by choosing one.

| Module | Responsibility |
|---|---|
| `principle_pack/deck/` | Read the PDF: layout primitives, tables, structure, items, figures and figure rendering. |
| `principle_pack/reading/` | Find named targets and citations, build enriched readings, validate edited readings. |
| `principle_pack/review.py` | Review state machine and validation rule. |
| `principle_pack/library.py` | SQLite storage of drafts, packs, figures, evaluations and reports. |
| `principle_pack/documents.py` | Turn DOCX, PDF, TXT or Markdown documents into located passages. |
| `principle_pack/evaluate/` | Evaluation engines (Claude, offline rules), evidence verification, report model and renderers. |
| `principle_pack/web/` | FastAPI application and templates. |
| `principle_pack/__main__.py` | Command line: `serve`, `inspect`, `evaluate`, `packs`. |

## 6. Functional requirements

Each requirement lists the need it serves. Section 10 maps every requirement to its tests.

### 6.1 Source intake (N1, N2, A1, A2)

- **FR-1 Upload.** The preparer uploads a PDF deck (maximum 25 MB). A non-PDF or unreadable file is refused with a message. The bundled sample deck can also be loaded with one click.
- **FR-2 Deck metadata.** The draft records the file name, SHA-256, page count, and the cover's code (`NCS-WMG-2024`), title, subtitle, issue date (`12 MARCH 2024`) and publisher.
- **FR-3 Structure in deck order (N1, A1).** The structure lists, in page order:
  - front matter: every slide before the first section divider (Cover, Document content, Document version, Standard amendments);
  - sections from the section divider slides (`Section N.` and its title), each with its page range;
  - subsections from headings `Section N.M. Title`, and appendices from headings or slide titles `Appendix N.M. Title`;
  - an unnumbered part of an appendix when a slide title matches an unnumbered contents entry (`Rules carried by the appendix`).
  A section whose title is *Appendix* is marked as an appendix, and so are its parts. Each node lists its pages, its prose statements, its items and its figures.
- **FR-4 Contents cross-check.** When the deck has a contents slide, each contents entry is matched to a structure node. Unmatched entries or nodes are reported as warnings on the draft page. The supplied deck produces no warning.
- **FR-5 Definitions (N2).** Every row of a table whose header contains `CONCEPT` and `DEFINITION` becomes a definition with: printed identifier (or none), concept, headline (the bold defining sentence, joined across wrapped lines), bullets, Reference cell, page and structure node. The supplied deck yields ten definitions: 3.1 to 3.7, plus *Missing year*, *Exclusion* and *Merged grade*, which have no printed identifier.
- **FR-6 Principles (N2, A2).** Every row of a table whose header contains `PRINCIPLES` becomes a principle with: printed identifier, key, headline, bullets, caption (figure principles only), body kind (`text` or `figure`), Reference cell, pages and structure node. A principle is never created from any other table (amendments, version, legends, worked examples). The supplied deck yields 21 principles in this order: `3.7, 4.1, 4.2, 4.3, 5.1, 5.2, 5.3, 5.4, 6.1, 6.2, 6.2 (bis), 6.2 (ter), 6.2 (quater), 6.3, 6.4, 6.5 (a), 6.5 (b), 4.3, 7.5, 7.6, 7.7`.
- **FR-7 Identifier handling.**
  - An identifier wrapped over two lines in its cell is joined (`6.2` + `(quater)` → `6.2 (quater)`).
  - When a table has no ID column, a green bold identifier at the start of the row is the printed identifier (principles 7.5, 7.6, 7.7).
  - A printed identifier used by two principles keeps that printed identifier on both; the second receives the key suffix `~2` and both carry a *duplicate identifier* flag naming the other's page (4.3 on pages 17 and 29).
  - A definition and a principle may share a printed identifier; they remain separate items of different kinds (3.7).
- **FR-8 Continued rows.** A row at the top of a table with an empty ID cell continues the last row of the previous slide's table of the same kind (principle 5.2 spans pages 22–23; its Reference `NCS` is printed on page 23).
- **FR-8b Second reader (Claude).** Rules can also be extracted by Claude, so a rulebook with another layout, or a changed one, can still be read. The prepare page offers three modes:
  - *automatic* (default): the layout reader runs; when an Anthropic credential is configured Claude reads the PDF independently, and every difference between the two readings is listed on the draft page for the reviewer. When the layout reader finds no principle table, Claude's reading is used instead.
  - *layout reader only*: no network.
  - *Claude only*.
  Claude returns the structure, definitions, principles, figure boxes and figure descriptions as structured JSON. Every text it returns is checked against the PDF's own words, in order, allowing a few words of other table cells in between. An item with no text found in the PDF is dropped and listed; an item with some text not found is kept and flagged *unverified text*. A figure read by Claude is cropped from the box it gives and described in Claude's own sentences, marked as such for the reviewer. If Claude is unavailable, automatic mode keeps the layout reading and says so.
- **FR-9 Item display (A2).** Items are listed with their printed identifier and a kind badge (*Principle* or *Definition*). Opening an item shows its full text, its page, its structure node and an image of the source slide.

### 6.2 Principle reading (N3, N4, A3, A4)

- **FR-10 Named targets.** The wording of each principle is scanned for:
  - other principles: `principle 4.1`, `principle 6.2 (bis)`;
  - sections and appendices: `section 5`, `section 4.1`, `appendix 7.1`, `annex 7.2` (plural lists such as `sections 5.1 and 5.2` are expanded);
  - defined concepts: the concept name of any definition, case-insensitive, singular or plural, longest match first, without overlaps (`long-run failure rate` wins over `failure`).
  Only the wording is scanned. The Reference column is a citation (FR-13), never a source of material.
- **FR-11 Material brought in (N3).** For each named target, in order of first mention:
  - a defined concept brings in the definition's headline;
  - a principle brings in that principle's headline;
  - a section or appendix brings in up to two of its prose statements (bullets, paragraphs, table rows, figure captions, including those of its subsections), ranked by BM25 relevance to the principle's wording; ties keep deck order. Item tables are not prose: another principle is brought in only when it is named.
  A second statement is kept only when its score reaches 60 % of the best one. Each added sentence is the verbatim deck text with its source key, source label, page and the words that named it, plus the shared terms that selected it. Nothing else is added; no recursion is performed.
- **FR-12 Unresolved targets (N3, A4).** A named target absent from the deck (for example `section 9` in principle 6.4) is recorded as an unresolved citation and shown with a visible *Unresolved* marker. No material is brought in for it. The marker lists, as context, the deck statements that mention the missing target (for section 9: the version table on page 3, the amendments table on page 4, the scope slide on page 7). Context never replaces the target.
- **FR-13 Reference column.** The Reference cell is classified using the deck's legend of cited documents:
  - blank → *this issue* (the row was written for the standard);
  - `NCS` → *series*: names the series, no specific target, unresolved;
  - `PMA, art. …`, `MW/GL/2019/04, …`, `NCS-TRK-2019, …` → *external document*: target not supplied, unresolved; the legend row describing the document is attached as context;
  - a part of the deck (`Appendix 7.4` on principle 5.3) → *internal*: resolved to that node and flagged *irregular*, because the deck states that a Reference cell names one of four documents or is blank.
- **FR-14 Figure principles (N4).** A principle whose row contains vector drawings other than bullets and rules has body kind `figure`. The figure region is rendered as a PNG and stored with the item, together with the figure's text labels and the wording (headline and caption). Principle 4.2 is the only figure principle in the supplied deck. The appendix figure 7.2 is stored on its structure node and is not a principle.
- **FR-15 Figure interpretation (N4).** The enriched reading of a figure principle starts with a text interpretation of the figure, derived from its drawing and labels: boxes in reading order, end labels, bracketed groups, dashed separators, differently styled boxes and labels under boxes. Each interpretation sentence cites the figure. Any label it quotes must exist in the figure. A figure that the interpreter does not recognise receives a plain list of its labels and a note asking the reviewer to complete the interpretation.
- **FR-16 Traceability (N3, A3).** Every added sentence resolves to a deck item, node or figure and a page; every quotation is found verbatim in its source (comparison ignores whitespace, typographic quotes and dashes). The UI shows each added sentence with a source chip linking to the source.

### 6.3 Human validation (N5)

- **FR-17 Review states.** Each principle has a review status: `pending` → `accepted`, or `pending` → `returned` → `revised` → `accepted` (or `returned` again). An accepted principle can be returned again; a pack already saved from the draft is not affected, and the draft records the packs saved from it.
- **FR-18 Accept.** Accepting needs a reviewer name and is allowed from `pending` or `revised`.
- **FR-19 Return.** Returning needs a reviewer name and a non-empty note.
- **FR-20 Revise.** Only a returned principle (or a revised one not yet reviewed again) can be revised. The edited reading is written one added sentence per line, ending with a source tag such as `[d-3.7]`. A revision is refused when a line has no tag, the tag is unknown, a quotation is not found verbatim in the tagged source, or a line without quotation has less than 60 % of its content words in the source (figure lines are exempt from that last rule, but any quoted label must exist in the figure). Citations, including unresolved ones, are computed from the wording and cannot be edited away. A valid revision increments the reading version and sets the status to `revised`.
- **FR-21 History.** Every accept, return and revision is recorded with reviewer, time, note and reading version.
- **FR-22 Validation rule.** A draft is validated only when every principle is `accepted`. The draft page shows progress (accepted / total) and lists principles still to review.

### 6.4 Pack library (N6)

- **FR-23 Save.** A validated draft can be saved under a name. Saving an unvalidated draft is refused (HTTP 409 in the UI).
- **FR-24 Pack contents.** A saved pack contains: the source standard (file name, SHA-256 and the original bytes), deck metadata, structure, every definition, every principle with printed identifier, wording, accepted enriched reading, citations (unresolved ones remain unresolved), flags and review history, every figure image with labels and interpretation, the reviewers, the validation time and a SHA-256 of the pack content.
- **FR-25 Immutability.** Packs are never updated. Saving twice creates two packs. Changing or deleting the draft afterwards does not change the pack.
- **FR-26 Several packs.** The library lists every saved pack with name, source, code, validation time and counts. Any pack can be reopened, including after an application restart.

### 6.5 Document evaluation (N7, R1–R4, A5)

- **FR-27 Choose the pack.** Evaluation starts from the library by choosing one saved pack.
- **FR-28 Documents.** One or more documents are uploaded together (DOCX, PDF, TXT, MD; 25 MB each). Each produces its own report. A document whose bytes or extracted text equal the pack's source standard is refused, because only documents other than the standard are evaluated.
- **FR-29 Passages.** A document is split into located passages: title lines, metadata table rows, headings, paragraphs, list items and table rows, each with a location such as `§4.2 Inspection window, paragraph 1`. Deleted tracked changes and hidden text are excluded; inserted tracked changes are included.
- **FR-30 Principles applied.** The principles applied are read from the saved pack in the library, in pack order, with their wording and accepted enriched reading. Nothing is read from the deck or the draft.
- **FR-31 Findings (R2, R3).** For each principle the report holds exactly one finding with: printed identifier, key, wording, status and explanation. Statuses:

  | Status | Label | Meaning |
  |---|---|---|
  | `consistent` | Addressed — consistent | The document addresses the requirement and agrees with it. |
  | `partial` | Addressed — partially | The document addresses part of the requirement and is silent on the rest. |
  | `conflicts` | Addressed — conflicts | The document states a practice that contradicts the requirement, in whole or in part. |
  | `not_addressed` | Not addressed | The document says nothing that bears on the requirement. |

- **FR-32 Evidence (R4).** Every finding other than `not_addressed` quotes at least one supporting passage with its location; every quote is a verbatim extract of the document. A `not_addressed` finding states so and has no passage.
- **FR-33 Claude engine.** Used when the engine is `claude`, or `auto` with `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` set. One request per document to `claude-opus-5-5` (overridable with `PRINCIPLE_PACK_MODEL`) with adaptive thinking, effort `high`, structured JSON output, and the server-side refusal fallback. The prompt contains every principle of the pack (key, printed identifier, wording, accepted added sentences, unresolved citations) and every passage of the document, untruncated. The model is told to judge only against the pack. The pack block is marked for prompt caching, so several documents evaluated against the same pack reuse it. The answer is verified:
  - a quote must be found verbatim in the cited passage, or elsewhere in the document (the location is then corrected); otherwise it is dropped;
  - a finding other than `not_addressed` left without a verified quote, a missing finding, or an unknown status is replaced by the offline engine's finding for that principle, with a note;
  - a refusal, an API error or invalid JSON makes the whole report fall back to the offline engine, with a note.
- **FR-34 Offline rules engine.** Deterministic and network-free. For each requirement unit (headline, bullets, caption; cross-reference-only bullets ignored), it retrieves the best matching document sentences (weighted term coverage, concept definitions used as query expansion), then detects conflicts:
  - quantity conflicts: same unit with a different value, such as five years against three years, or 24 months against twelve months;
  - polarity conflicts: one side negated and the other not, on strongly overlapping content;
  - contrast pairs: for example *equal weight* against *counts twice*.
  Retrieval ignores numbers and generic verbs, treats multi-word defined concepts as one term, and maps a few plain-English equivalents (retain and keep, delete and remove). The engine derives the status from matched units and detected conflicts, and writes the explanation from those facts. Reports state which engine produced them.
- **FR-35 Report header (R1).** A report names the document (file name, SHA-256, title and reference when found) and the pack (name, pack ID, content SHA-256, source standard file name, validation time), the engine (offline rules or Claude with model ID), the generation time and a count per status.

### 6.6 Report formats

- **FR-36** The report is shown as an HTML page and can be downloaded as Markdown, JSON and PDF. All four carry the same content (R1–R4); the HTML and PDF include the figure image of figure principles.

### 6.7 User interface

| Page | Route | Purpose |
|---|---|---|
| Home | `/` | Two workflows: Prepare, Evaluate. |
| Prepare | `/prepare` | Upload a deck or load the sample. |
| Draft | `/drafts/{id}` | Structure in deck order, definitions, principles with review status, progress, warnings, save form. |
| Principle | `/drafts/{id}/items/{key}` | Wording, figure, enriched reading with source chips, citations, review panel, revision editor, history, slide image. |
| Source | `/drafts/{id}/items/{key}` for definitions and `/drafts/{id}/nodes/{key}` for structure nodes | Full source text and slide image, so a reviewer can check every added sentence. |
| Library | `/library` | Saved packs. |
| Pack | `/library/{pack_id}` | Read-only pack, evaluation form. |
| Evaluate | `/evaluate` | Choose a pack, upload documents, choose the engine. |
| Report | `/reports/{id}` | Report with downloads `.md`, `.json`, `.pdf`. |

### 6.8 Command line

`python -m principle_pack serve` starts the app; `inspect deck.pdf` prints the structure, items and readings; `packs` lists the library; `evaluate --pack ID doc.docx [--engine offline|claude|auto]` writes a report.

## 7. How the supplied deck is read: edge cases and decisions

| Situation in the deck | Decision | Reason |
|---|---|---|
| `4.3` is printed on two different principles (page 17, scale per material and diameter class; page 29, missing years). | Both are kept under the printed identifier `4.3`, keys `p-4.3` and `p-4.3~2`, both flagged *duplicate identifier*. | N2 requires the identifier printed on the page; renumbering would invent an identifier. |
| `3.7` is both a definition (*Thin year*) and a principle. | Two items of different kinds. | They are printed in two different tables. |
| *Missing year*, *Exclusion*, *Merged grade* (page 21) have no ID column. | Definitions with no printed identifier, keyed by concept. | They are in a `CONCEPT / DEFINITION / REFERENCE` table. |
| `6.2 (quater)` wraps over two lines in its ID cell. | Joined. | The cell is one identifier. |
| Principle 5.2 continues on page 23 without an ID. | Merged into 5.2; pages 22–23. | Continued table row. |
| Principles 7.5–7.7 print the identifier inside the text column. | Identifier taken from the leading green bold text. | Same table semantics, different layout. |
| Amendments table lists `Annex 7.2`. | Not a principle; the amendments table is front matter. | Only `PRINCIPLES` tables define principles. |
| Figure 7.2 on page 32. | Appendix figure stored on node 7.2, not a principle. | It is not in a principles table. |
| Principle 4.2's body is a drawing. | Figure principle: image, labels, wording, text interpretation. | N4. |
| Principle 6.4 names `section 9`, withdrawn in version 2. | Unresolved, with deck mentions as context. | N3, A4: an absent target stays visibly unresolved. |
| Reference `NCS-TRK-2019, §3`, `PMA, art. …`, `MW/GL/2019/04, …`. | Unresolved external documents with the legend description. | Not supplied with the deck. |
| Reference `Appendix 7.4` on 5.3. | Internal, resolved, flagged irregular; not used as material. | The deck says the Reference column names one of four documents; the wording of 5.3 does not name appendix 7.4. |
| `section 4.1` versus `principle 4.1`. | The keyword decides: section → structure node, principle → item. | Both exist with the same number. |

## 8. Data model (summary)

- **Draft** — id, name, source (file name, SHA-256, bytes), deck (metadata, structure, definitions, principles, figures, front tables, warnings), readings per principle, review per principle, ids of the packs saved from it, timestamps.
- **Pack** — id, name, created and validated time, source, content JSON (same shape as the draft content with accepted readings and history), content SHA-256. Figures stored as PNG blobs keyed by pack and figure key.
- **Report** — id, evaluation id, pack id, document (name, SHA-256, bytes), report JSON (header, findings, summary, engine, notes).

## 9. Non-functional requirements

- **NFR-1 Local.** Runs on macOS with Python 3.9; one command to install, one to start; no account or network needed except for the optional Claude engine.
- **NFR-2 Privacy.** Document text leaves the machine only when the Claude engine is selected; the UI states which engine will be used before an evaluation is launched.
- **NFR-3 Determinism.** Parsing, enrichment and the offline engine give identical output for identical input.
- **NFR-4 Safety.** Uploads are size-limited; XML is parsed with `defusedxml`; templates auto-escape; DOCX parts are size-checked before decompression.
- **NFR-5 Performance.** Preparing the sample deck takes under 10 seconds; an offline evaluation under 5 seconds.
- **NFR-6 Tests.** `python -m pytest` passes without network access and without an API key.

## 10. Acceptance tests

| Requirement | Need | Test file |
|---|---|---|
| FR-2, FR-3, FR-4 | N1, A1 | `tests/test_deck_structure.py` |
| FR-5 to FR-9 | N2, A2 | `tests/test_deck_items.py` |
| FR-8b | N1, N2 | `tests/test_ai_extract.py` |
| FR-14, FR-15 | N4 | `tests/test_figures.py` |
| FR-10 to FR-13, FR-16 | N3, A3, A4 | `tests/test_enrichment.py` |
| FR-17 to FR-22 | N5 | `tests/test_review.py` |
| FR-23 to FR-26 | N6 | `tests/test_library.py` |
| FR-27 to FR-35 | N7, R1–R4, A5 | `tests/test_evaluation.py`, `tests/test_claude_engine.py`, `tests/test_documents.py` |
| FR-36 | R1–R4 | `tests/test_report_formats.py` |
| UI routes, end-to-end flow | A1–A5 | `tests/test_web.py` |
| Generality of the deck reader | N1–N3 | `tests/test_synthetic_deck.py` |

## 11. Reference reading of the supplied method note

This is the expected outcome of evaluating `method-note-zone-north.docx` against the pack prepared from `condition-grading.pdf`, written by hand from both documents. The test double for the Claude engine returns this reading, and the demo can be checked against it. The offline engine is heuristic and is only required to match the rows marked ✓ in the last column.

| Principle | Expected status | Key passage of the method note | Offline must match |
|---|---|---|---|
| 3.7 | conflicts | "A grade that holds few segments is flagged for the planners’ attention. No adjustment is made to its rate." | |
| 4.1 | conflicts | "After a major break, the team may re-grade the affected segment early." | |
| 4.2 | consistent | "The team uses a single scale of five performing grades, 1 to 5, and a grade F." | |
| 4.3 (p. 17) | conflicts | "Materials and diameters are not separated, so that planners see one ranked list of mains." | ✓ |
| 5.1 | conflicts | "Each segment is graded on the last three calendar years before the grading year." | ✓ |
| 5.2 | conflicts | "Where the material of a segment is not known, the team uses the material of the neighbouring segment and flags it for confirmation." | |
| 5.3 | conflicts | "Materials and diameters are not separated, so that planners see one ranked list of mains." | ✓ |
| 5.4 | not addressed | — | |
| 6.1 | conflicts | "A main laid during the year is added to the count from the day it is laid." | |
| 6.2 | conflicts | "To reflect recent behaviour, the most recent year counts twice in the mean." | ✓ |
| 6.2 (bis) | conflicts | "Each segment is graded on the last three calendar years before the grading year." | |
| 6.2 (ter) | not addressed | — | |
| 6.2 (quater) | conflicts | "No adjustment is made to its rate." | |
| 6.3 | conflicts | "The team keeps the grading file on the zone shared drive for twelve months after the grading round." | ✓ |
| 6.4 | conflicts | "Where a segment appears in both the distribution and the trunk register, the team grades it as a distribution main." | |
| 6.5 (a) | partial | "The register extract used is identified by its date." | |
| 6.5 (b) | not addressed | — | ✓ |
| 4.3 (p. 29) | consistent | "A year with a gap in the register is left out of the mean." | |
| 7.5 | not addressed | — | |
| 7.6 | conflicts | "A flush after a repair is logged as its own entry in the register, so that the crew’s time is visible." | |
| 7.7 | partial | "The rate is reported in failures per segment per year, to two decimal places, with the first and last year of the window beside it." | |

## 12. Assumptions and limits

- The layout reader relies on the publishing conventions of the Northline deck family (fonts, colours, table headers, rules, bullet dots). Decks with other conventions are read by Claude (FR-8b), checked against the PDF text; without a credential they degrade to warnings, not crashes. A live run on the supplied deck found Claude's reading identical to the layout reader's on all 21 principles and 10 definitions.
- Figure interpretation is deterministic and covers labelled scales and rows of boxes. Other figures receive a label list for the reviewer to complete.
- The offline engine is a screening aid. Its verdicts are labelled as such in every report; the Claude engine is the intended evaluator.
- The Claude path is tested with a test double. A live run on 25 November 2026 matched the reference reading of section 11 on all 21 principles. A live call needs the user's own Anthropic credential, read from the environment or from a `.env` file.
- There is no user authentication: the tool runs locally for one team. The reviewer name is typed on each action.
- Video demo (D2) is recorded by the user; `README.md` contains a step-by-step script covering A1–A5.
