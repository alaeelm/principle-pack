# Principle Pack

Principle Pack turns a standard issued as a slide deck into a **validated principle pack**, stores the pack in a **library**, and **evaluates** other documents against a pack chosen from that library. Each evaluation produces a **report** in HTML, Markdown, JSON and PDF.

Sample inputs are in `samples/`: a standard, `condition-grading.pdf` (NCS-WMG-2024, issued 12 March 2024), and a document to evaluate, `method-note-zone-north.docx`.

- **Specification:** [SPEC.md](SPEC.md) lists every requirement, how each edge case of the sample standard is handled, and the expected evaluation of the sample document.
- **Tests:** `tests/` and `frontend/src/test/` hold the acceptance tests, mapped to the requirements in the specification.

## Run it locally

Requirements: Python 3.9 or later. No database server or Node.js is needed to run the app.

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

The React app lives in `frontend/`: Vite, React 18, TypeScript in strict mode, React Router and Vitest. Its production build in `frontend/dist` is served by the Python app, so running the app needs no Node.js. Changing the front end requires Node.js 20 or later:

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
- The offline engine is a screening aid; Claude is the intended evaluator. The tests exercise the Claude integration with a test double of the Anthropic SDK.
- There is no authentication; the tool is designed to run locally. Reviewer names are entered with each action.
