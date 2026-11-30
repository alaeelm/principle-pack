"""Command line: python -m principle_pack {serve,inspect,packs,evaluate}."""
import argparse
import json
import sys
from pathlib import Path

from . import __version__, config


def cmd_serve(args) -> int:
    import uvicorn

    from .web.app import create_app

    app = create_app(data_dir=args.data_dir)
    print(f"Principle Pack {__version__}: open http://{args.host}:{args.port} (library in {args.data_dir or config.data_dir()})")
    if config.has_anthropic_credentials():
        print(f"Evaluation engine: Claude ({config.claude_model()}); the offline rules engine stays available.")
    else:
        print("Evaluation engine: offline rules engine (no Anthropic credential found in the environment or .env).")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def cmd_inspect(args) -> int:
    from .reading import build_all_readings
    from .service import extract_deck

    data = Path(args.deck).read_bytes()
    deck = extract_deck(data, Path(args.deck).name, args.extraction)
    readings = build_all_readings(deck)
    if args.json:
        print(json.dumps({"deck": deck.model_dump(mode="json"),
                          "readings": {k: r.model_dump(mode="json") for k, r in readings.items()}}, indent=2, ensure_ascii=False))
        return 0
    m = deck.metadata
    print(f"{m.code} · {m.title} · issued {m.issue_date} · {deck.page_count} pages\n")
    print("STRUCTURE (deck order)")
    for n in deck.structure:
        _print_node(n, 1)
    print(f"\nDEFINITIONS ({len(deck.definitions)})")
    for d in deck.definitions:
        print(f"  {d.printed_id or '—':6} {d.concept}: {d.headline}  [p.{d.page}]")
    print(f"\nPRINCIPLES ({len(deck.principles)})")
    for p in deck.principles:
        r = readings[p.key]
        unresolved = [c.text for c in r.citations if c.status != 'resolved' and c.kind != 'this-issue']
        flags = ", ".join(f.code for f in p.flags)
        print(f"  {p.printed_id:13} {p.headline}  [p.{'–'.join(map(str, p.pages))}{', figure' if p.body_kind == 'figure' else ''}{', ' + flags if flags else ''}]")
        for s in r.added:
            print(f"      + {s.text[:110]}  ← {s.source_label}, p.{s.page}")
        for u in unresolved:
            print(f"      ! unresolved: {u}")
    for w in deck.warnings:
        print(f"WARNING: {w}")
    ex = deck.extraction
    print(f"\nEXTRACTION: {ex.method}" + (f" ({ex.model})" if ex.model else ""))
    for line in ex.notes + ex.differences + ex.unverified:
        print(f"  - {line}")
    return 0


def _print_node(n, depth: int) -> None:
    label = "Front matter — " + n.title if n.kind == "front-matter" else n.label
    pages = f"p.{n.pages[0]}" + (f"–{n.pages[-1]}" if len(n.pages) > 1 else "")
    items = f"  items: {', '.join(n.item_keys)}" if n.item_keys else ""
    print("  " * depth + f"{label} ({pages}){items}")
    for c in n.children:
        _print_node(c, depth + 1)


def cmd_packs(args) -> int:
    from .library import Library

    lib = Library(args.data_dir or config.data_dir())
    packs = lib.list_packs()
    if not packs:
        print("The library is empty.")
    for p in packs:
        print(f"{p.id}  {p.name}  ({p.principle_count} principles, source {p.source_filename}, validated {p.validated_at})")
    return 0


def cmd_evaluate(args) -> int:
    from .evaluate.report import to_json, to_markdown, to_pdf
    from .library import Library
    from .service import EvaluationError, evaluate_documents

    lib = Library(args.data_dir or config.data_dir())
    docs = [(Path(d).name, Path(d).read_bytes()) for d in args.documents]
    try:
        evaluation = evaluate_documents(lib, args.pack, docs, engine=args.engine)
    except EvaluationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for rid in evaluation.report_ids:
        report = lib.load_report(rid)
        stem = out / f"{Path(report.document.filename).stem}-{report.id}"
        stem.with_suffix(".md").write_text(to_markdown(report), encoding="utf-8")
        stem.with_suffix(".json").write_text(to_json(report), encoding="utf-8")
        stem.with_suffix(".pdf").write_bytes(to_pdf(report, figure_png=lambda k: lib.figure_png("pack", report.pack.id, k)))
        print(f"{report.document.filename}: {report.engine.label}; " + ", ".join(f"{k} {v}" for k, v in report.summary.items()))
        print(f"  written: {stem}.md, .json, .pdf")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m principle_pack", description="Principle Pack " + __version__)
    parser.add_argument("--data-dir", default=None, help="library directory (default: $PRINCIPLE_PACK_DATA_DIR or ./data)")
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve", help="start the web application")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(func=cmd_serve)
    i = sub.add_parser("inspect", help="print the structure, items and enriched readings of a deck")
    i.add_argument("deck")
    i.add_argument("--json", action="store_true")
    i.add_argument("--extraction", choices=["auto", "layout", "claude"], default="layout",
                   help="rule reader: layout (default), claude, or auto (layout checked by Claude)")
    i.set_defaults(func=cmd_inspect)
    p = sub.add_parser("packs", help="list the packs in the library")
    p.set_defaults(func=cmd_packs)
    e = sub.add_parser("evaluate", help="evaluate documents against a saved pack and write the reports")
    e.add_argument("--pack", required=True, help="pack id (see 'packs')")
    e.add_argument("--engine", choices=["auto", "claude", "offline"], default="auto")
    e.add_argument("--out", default="reports")
    e.add_argument("documents", nargs="+")
    e.set_defaults(func=cmd_evaluate)
    args = parser.parse_args(argv)
    loaded = config.load_env_file()
    if loaded:
        print("Loaded from .env: " + ", ".join(sorted(loaded)))
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
