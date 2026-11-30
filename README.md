# Principle Pack

Principle Pack turns a standard issued as a slide deck into a **validated principle pack**, stores the pack in a **library**, and **evaluates** other documents against a pack chosen from that library. Each evaluation produces a **report** in HTML, Markdown, JSON and PDF.

It was built for the Expression of Need *Principle Pack*: the standard is `condition-grading.pdf` (NCS-WMG-2024, issued 12 March 2024) and the document to evaluate is `method-note-zone-north.docx`. Both are in `samples/`, copied from the files supplied with the need.

- **Specification:** [SPEC.md](SPEC.md) lists every requirement, the decisions taken on the deck's edge cases, and a hand-written reference reading of the method note.
- **Tests:** `tests/` holds the acceptance tests; each test file maps to needs N1–N7, R1–R4 and A1–A5.

## Run it locally

You need Python 3.9 or later; the project was tested with the system Python 3.9.6 on macOS arm64. No database server, Node.js or account is required.

```bash
cd principle-pack
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m principle_pack serve
```

Open <http://127.0.0.1:8000>. It opens the React app at `/app`. The original server-rendered pages remain at `/classic`. The library is kept in `./data/library.db`; set `PRINCIPLE_PACK_DATA_DIR` or pass `--data-dir` to use another folder.

### Evaluating with Claude

Without a credential, documents are evaluated by the offline rules engine. That engine is deterministic and needs no network, but its verdicts are heuristic. To evaluate with Claude, export a key before starting the app:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
.venv/bin/python -m principle_pack serve
```

You can instead put the line `ANTHROPIC_API_KEY=...` in a `.env` file in this folder. The command line loads it at start-up, never prints it, and leaves a variable already set in your shell unchanged. The file is listed in `.gitignore`, so it is not committed.

The default model is `claude-opus-5-5`; set `PRINCIPLE_PACK_MODEL` to override it. With Claude selected, the pack and the document text are sent to Anthropic's API. Every passage Claude quotes is checked verbatim against the document before it enters the report. A quote that cannot be verified is dropped, and that principle falls back to the offline engine's finding.

### Reading other rulebooks

Two readers can extract the rules. The layout reader is fast and exact, but it understands only this deck family's layout. Claude reads any layout, and every text it returns is checked word for word against the PDF; anything not found is flagged, and an item with no text found is dropped. On the *Prepare* page, *Automatic* runs both readers when a key is configured and lists any disagreement on the draft page. When the layout reader finds no rules, Claude's checked reading is used. From the command line:

```bash
.venv/bin/python -m principle_pack inspect your-rulebook.pdf --extraction auto
```

## Front end (React)

The React app lives in `frontend/`: Vite, React 18, TypeScript in strict mode, React Router and Vitest. Its production build in `frontend/dist` is served by the Python app, so running the app needs no Node.js. To change the front end you need Node.js 20 or later. A copy can be installed inside the project, without admin rights, into `.tools/node`:

```bash
cd frontend
npm install
npm run dev      # dev server on http://127.0.0.1:5173/app/, calls the Python app on port 8000
npm test         # component tests
npm run build    # type check and production build into frontend/dist
```

## Run the tests

```bash
./test-all.sh                 # backend tests, then front-end type check, tests and build
.venv/bin/python -m pytest    # backend only
```

The suite runs offline and needs no API key. The Claude engine is exercised with a test double of the Anthropic SDK.

## Demo script (video, deliverable D2)

Each step names the check from the Expression of Need that it shows.

1. **Prepare.** Open *Prepare* and upload `samples/condition-grading.pdf`, or click *Read the supplied deck*.
2. **A1, structure in deck order.** The draft page opens on *Structure of the deck, in deck order*. It lists the front matter (cover, contents, version, amendments), sections 1 to 7 with their page ranges, subsections 4.1, 5.1, 5.2, 6.1 and 6.2, and appendices 7.1 to 7.4 plus *Rules carried by the appendix*.
3. **A2, a principle identified as a principle.** In the principles table, open **4.1** (*Every segment receives exactly one condition grade…*). It carries the *Principle* badge and its printed identifier. The table also shows that **4.3** is printed twice and flags both entries.
4. **A3, enriched principle with traced sentences.** Open **4.2**. Its body is a figure, kept as an image with its wording. The enriched reading starts with a text interpretation of the figure, then quotes principle 4.1 (the principle it brings in) and appendix 7.2. Each added sentence shows its source and page. Click a source chip to see the source text and the slide image. **6.2 (ter)**, which brings in principle 6.2 (bis), is another example.
5. **A4, unresolved citation.** Open **6.4**. "section 9" is marked *Unresolved* in the wording because section 9 left the standard in version 2. The deck's own mentions of it are shown as context only. The reference `NCS-TRK-2019, §3` is also unresolved, because that document is not supplied.
6. **N5, review.** On **5.4**, type a reviewer name and a note, then *Return for revision*. Edit the added sentences in the editor; each line ends with a source tag such as `[d-3.3]`. Click *Save revision*, then *Accept*. *Accept* moves to the next principle; accept the rest until the progress bar shows 21 / 21.
7. **N6, library.** Click *Save validated pack*. The pack appears in the *Library* and can be reopened at any time, including after a restart.
8. **A5, report.** Open *Evaluate*, choose the pack, upload `samples/method-note-zone-north.docx` and click *Evaluate*. The report names the document and the pack. It lists all 21 principles with identifier and wording, states the result for each, and quotes the supporting passage with its location. A principle that is not addressed says so, with no passage. Download the PDF, Markdown or JSON from the top of the report.

[SPEC.md section 11](SPEC.md#11-reference-reading-of-the-supplied-method-note) gives the expected result for every principle, so the report can be checked on camera.

## Command line

```bash
.venv/bin/python -m principle_pack inspect samples/condition-grading.pdf    # structure, items, readings
.venv/bin/python -m principle_pack packs                                    # list saved packs
.venv/bin/python -m principle_pack evaluate --pack <pack-id> --engine offline samples/method-note-zone-north.docx
```

`evaluate` writes the Markdown, JSON and PDF reports to `./reports`.

## How it works

| Step | Module | What happens |
|---|---|---|
| Source intake | `principle_pack/deck/` | PyMuPDF reads text spans with fonts, colours and positions, plus vector drawings. Section dividers, slide titles, accent headings, table header bands, row rules and bullet dots give the structure, the definitions, the principles and the figures. No deck wording is hard-coded; a synthetic deck in the tests proves it. |
| Principle reading | `principle_pack/reading/` | The wording is scanned for defined concepts, principles, sections and appendices. Each named target brings in verbatim deck text with its source and page. A target absent from the deck stays unresolved, and the Reference column is classified using the deck's legend of cited documents. |
| Human validation | `principle_pack/review.py` | A reviewer accepts or returns each principle. A revision is checked line by line for traceability. The draft is validated only when all principles are accepted. |
| Library | `principle_pack/library.py` | SQLite holds drafts, frozen packs (with the source PDF and figure images), evaluations and reports. Packs are never updated. |
| Evaluation | `principle_pack/evaluate/` | The engine is Claude with verbatim evidence verification, or the offline rules engine. Reports render as HTML, Markdown, JSON and PDF. |
| Web app | `principle_pack/web/`, `frontend/` | FastAPI serves a JSON API (`/api`), the React app (`/app`) and the classic server-rendered pages (`/classic`). |

The deck contains deliberate edge cases, and SPEC.md section 7 records how each is handled and why. The main ones:

- **Duplicate identifier:** 4.3 is printed on two principles; both keep the printed identifier and are flagged.
- **Shared identifier:** 3.7 is both a definition and a principle; they stay separate items.
- **Unnumbered definitions:** three definitions have no identifier and are keyed by concept.
- **Split identifier:** "6.2 (quater)" wraps over two lines and is joined.
- **Continued principle:** 5.2 runs across two slides and is merged.
- **Withdrawn target:** 6.4 cites the withdrawn section 9, which stays unresolved.
- **Irregular reference:** 5.3's Reference cell "Appendix 7.4" is flagged irregular and is not used as material.

## Limits

- The layout reader expects this deck family's conventions; other layouts need Claude and a key. Claude's extraction takes about a minute per rulebook.
- Figure interpretation recognises labelled rows of boxes. Other figures get their labels listed for the reviewer to complete.
- The offline engine is a screening aid; Claude is the intended evaluator. The tests exercise the Claude path with a test double; a live run on the supplied documents returned all 21 verdicts of the reference reading in SPEC.md section 11.
- There is no authentication, because the tool runs locally. Reviewer names are typed with each action.
