"""Report renderers: Markdown, JSON, standalone HTML and PDF. All carry R1–R4."""
import io
from collections import Counter
from html import escape
from typing import Callable, Optional

import fitz

from ..model import Finding, Report
from .common import STATUS_LABELS, STATUSES


def _occurrence_labels(report: Report):
    seen = Counter()
    totals = Counter(f.printed_id for f in report.findings)
    out = {}
    for f in report.findings:
        seen[f.printed_id] += 1
        if totals[f.printed_id] > 1:
            out[f.principle_key] = f" (occurrence {seen[f.printed_id]} of the printed identifier {f.printed_id})"
        else:
            out[f.principle_key] = ""
    return out


def to_json(report: Report) -> str:
    return report.model_dump_json(indent=2)


def to_markdown(report: Report) -> str:
    d, p, e = report.document, report.pack, report.engine
    occ = _occurrence_labels(report)
    lines = [
        f"# Evaluation report: {d.filename}",
        "",
        f"- **Document evaluated:** {d.filename}" + (f" — {d.title}" if d.title else "") + (f" ({d.reference})" if d.reference else ""),
        f"- **Document SHA-256:** `{d.sha256}`",
        f"- **Pack applied:** {p.name} (pack ID `{p.id}`, validated {p.validated_at})",
        f"- **Source standard of the pack:** {p.source_filename}" + (f" ({p.code})" if p.code else ""),
        f"- **Pack content SHA-256:** `{p.content_sha256}`",
        f"- **Engine:** {e.label}",
        f"- **Generated:** {report.created_at}",
        "",
        "## Summary",
        "",
        "| Result | Principles |",
        "|---|---|",
    ]
    for s in STATUSES:
        lines.append(f"| {STATUS_LABELS[s]} | {report.summary.get(s, 0)} |")
    if report.notes:
        lines += ["", "## Notes", ""] + [f"- {n}" for n in report.notes]
    lines += ["", f"## Principles ({len(report.findings)})", ""]
    for f in report.findings:
        lines += _md_finding(f, occ[f.principle_key])
    return "\n".join(lines).rstrip() + "\n"


def _md_finding(f: Finding, occurrence: str):
    out = [f"### {f.printed_id}{occurrence}", ""]
    out.append(f"**Wording** (key `{f.principle_key}`{', figure principle' if f.body_kind == 'figure' else ''}):")
    out.append("")
    out.append(f"> **{f.headline}**")
    if f.caption:
        out.append(f"> {f.caption}")
    for b in f.bullets:
        out.append(f"> - {b}")
    out += ["", f"**Result:** {f.status_label}", "", f"**How the document addresses it:** {f.explanation}", ""]
    if f.evidence:
        out.append("**Supporting passage" + ("s" if len(f.evidence) > 1 else "") + ":**")
        out.append("")
        for e in f.evidence:
            out.append(f"- “{e.quote}” — {e.location}")
    else:
        out.append("**Supporting passage:** No passage. The document does not address this principle.")
    if f.engine:
        out += ["", f"_Judged by: {'Claude' if f.engine == 'claude' else 'offline rules engine'}._"]
    for n in f.notes:
        out.append(f"_Note: {n}_")
    out.append("")
    return out


CSS = """
body { font-family: Helvetica, Arial, sans-serif; font-size: 10pt; color: #1f2328; line-height: 1.4; }
h1 { font-size: 17pt; margin: 0 0 6pt 0; }
h2 { font-size: 12.5pt; margin: 14pt 0 6pt 0; color: #12805c; }
h3 { font-size: 11pt; margin: 12pt 0 4pt 0; }
table { border-collapse: collapse; width: 100%; }
td, th { border: 1px solid #d0d7de; padding: 3pt 5pt; text-align: left; vertical-align: top; }
.meta td:first-child { width: 28%; font-weight: bold; }
.wording { background: #f6f8fa; padding: 5pt 7pt; margin: 4pt 0; }
.status { font-weight: bold; }
.quote { font-style: italic; }
.small { font-size: 8.5pt; color: #57606a; }
"""


def to_html(report: Report, figure_url: Optional[Callable[[str], str]] = None, figure_src: Optional[Callable[[str], str]] = None) -> str:
    d, p, e = report.document, report.pack, report.engine
    occ = _occurrence_labels(report)
    h = [f"<html><head><meta charset='utf-8'><title>Evaluation report: {escape(d.filename)}</title><style>{CSS}</style></head><body>"]
    h.append(f"<h1>Evaluation report: {escape(d.filename)}</h1>")
    h.append("<table class='meta'>")
    rows = [
        ("Document evaluated", f"{d.filename}" + (f" — {d.title}" if d.title else "") + (f" ({d.reference})" if d.reference else "")),
        ("Document SHA-256", d.sha256),
        ("Pack applied", f"{p.name} (pack ID {p.id})"),
        ("Pack validated", p.validated_at),
        ("Source standard of the pack", p.source_filename + (f" ({p.code})" if p.code else "")),
        ("Pack content SHA-256", p.content_sha256),
        ("Engine", e.label),
        ("Generated", report.created_at),
    ]
    for k, v in rows:
        h.append(f"<tr><td>{escape(k)}</td><td>{escape(v)}</td></tr>")
    h.append("</table><h2>Summary</h2><table><tr><th>Result</th><th>Principles</th></tr>")
    for s in STATUSES:
        h.append(f"<tr><td>{escape(STATUS_LABELS[s])}</td><td>{report.summary.get(s, 0)}</td></tr>")
    h.append("</table>")
    if report.notes:
        h.append("<h2>Notes</h2>" + "".join(f"<p class='small'>{escape(n)}</p>" for n in report.notes))
    h.append(f"<h2>Principles ({len(report.findings)})</h2>")
    for f in report.findings:
        h.append(f"<h3>{escape(f.printed_id)}{escape(occ[f.principle_key])}</h3>")
        h.append("<div class='wording'>")
        h.append(f"<p><b>{escape(f.headline)}</b></p>")
        if f.figure_key and (figure_url or figure_src):
            src = (figure_src or figure_url)(f.figure_key)
            h.append(f"<p><img src='{escape(src)}' width='300' alt='Figure of principle {escape(f.printed_id)}'/></p>")
        if f.caption:
            h.append(f"<p>{escape(f.caption)}</p>")
        if f.bullets:
            h.append("<ul>" + "".join(f"<li>{escape(b)}</li>" for b in f.bullets) + "</ul>")
        h.append("</div>")
        h.append(f"<p class='status'>Result: {escape(f.status_label)}</p>")
        h.append(f"<p>{escape(f.explanation)}</p>")
        if f.evidence:
            h.append("<ul>" + "".join(f"<li><span class='quote'>“{escape(ev.quote)}”</span> <span class='small'>— {escape(ev.location)}</span></li>" for ev in f.evidence) + "</ul>")
        else:
            h.append("<p class='small'>No passage. The document does not address this principle.</p>")
        for n in f.notes:
            h.append(f"<p class='small'>Note: {escape(n)}</p>")
    h.append("</body></html>")
    return "".join(h)


def to_pdf(report: Report, figure_png: Optional[Callable[[str], bytes]] = None) -> bytes:
    archive = fitz.Archive()
    names = {}
    if figure_png:
        for f in report.findings:
            if f.figure_key and f.figure_key not in names:
                try:
                    data = figure_png(f.figure_key)
                except Exception:  # a missing image must not block the report
                    continue
                name = f"{f.figure_key}.png"
                archive.add(data, name)
                names[f.figure_key] = name
    html = to_html(report, figure_src=(lambda key: names.get(key, "")) if names else None)
    story = fitz.Story(html=html, user_css=CSS, archive=archive)
    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    page = fitz.paper_rect("a4")
    where = page + (42, 42, -42, -42)
    more = True
    while more:
        device = writer.begin_page(page)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()
    return buf.getvalue()
