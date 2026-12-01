import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { ErrorMessage, Loading, useAsync, usePageTitle, VerdictBadge } from "../components/ui";
import type { Verdict } from "../types";
import { formatTime, VERDICT_LABELS, VERDICTS } from "../util";

export default function ReportPage() {
  const { id = "" } = useParams();
  const { data: report, error, loading, reload } = useAsync(() => api.report(id), [id]);
  const [filter, setFilter] = useState<Verdict | "all">("all");
  usePageTitle(report ? `Report: ${report.document.filename}` : "Report");
  const findings = useMemo(() => (report?.findings ?? []).filter((f) => filter === "all" || f.status === filter), [report, filter]);
  if (error) return <ErrorMessage error={error} onRetry={reload} />;
  if (loading && !report) return <Loading />;
  if (!report) return null;
  const { document: doc, pack, engine } = report;
  return (
    <>
      <h1>Report on {doc.filename}</h1>
      <p className="sub">Download: <a href={`/reports/${report.id}.pdf`}>PDF</a>, <a href={`/reports/${report.id}.md`}>Markdown</a> or <a href={`/reports/${report.id}.json`}>JSON</a></p>
      <div className="panel">
        <table className="kv">
          <tbody>
            <tr><td>Document evaluated</td><td><b>{doc.filename}</b>{doc.title && `: ${doc.title}`}{doc.reference && ` (${doc.reference})`}</td></tr>
            <tr><td>Pack</td><td><Link to={`/library/${pack.id}`}><b>{pack.name}</b></Link>, {pack.principle_count} principles, validated {formatTime(pack.validated_at)}</td></tr>
            <tr><td>Standard</td><td>{pack.source_filename}{pack.code && ` (${pack.code})`}</td></tr>
            <tr><td>Evaluated by</td><td>{engine.kind === "claude" ? "Claude" : "Rules engine"}</td></tr>
            <tr><td>Generated</td><td>{formatTime(report.created_at)}</td></tr>
          </tbody>
        </table>
        <nav className="ledger" aria-label="Result of each principle, in the order of the standard">
          {report.findings.map((f) => (
            <a key={f.principle_key} href={`#f-${f.principle_key}`} className={`v-${f.status}`}
               title={`${f.printed_id}: ${VERDICT_LABELS[f.status]}`} aria-label={`Principle ${f.printed_id}: ${VERDICT_LABELS[f.status]}`}
               onClick={() => setFilter("all")}>
              <span aria-hidden="true">{f.printed_id.replace(/\s*\((\w+)\)/, " $1").replace("quater", "qtr")}</span>
            </a>
          ))}
        </nav>
        <div className="ledger-gap" />
        <div className="summary" role="group" aria-label="Filter by result">
          <button className={`box ${filter === "all" ? "on" : ""}`} onClick={() => setFilter("all")} aria-pressed={filter === "all"}><b>{report.findings.length}</b><span className="badge">All principles</span></button>
          {VERDICTS.map((v) => (
            <button key={v} className={`box ${filter === v ? "on" : ""}`} onClick={() => setFilter(v)} aria-pressed={filter === v}>
              <b>{report.summary[v] ?? 0}</b><VerdictBadge status={v} />
            </button>
          ))}
        </div>
        {report.notes.map((n) => <div key={n} className="alert info small">{n}</div>)}
      </div>
      <h2>{filter === "all" ? `Every principle of the pack (${report.findings.length})` : `${VERDICT_LABELS[filter]} (${findings.length})`}</h2>
      {findings.map((f) => (
        <article key={f.principle_key} id={`f-${f.principle_key}`} className={`panel finding r-${f.status}`} aria-label={`Principle ${f.printed_id}`}>
          <div className="item-head"><span className="pid big">{f.printed_id}</span>
            {f.body_kind === "figure" && <span className="badge figure">figure</span>}<VerdictBadge status={f.status} /></div>
          <div className="wording">
            <div className="headline">{f.headline}</div>
            {f.figure_key && <img className="figure-img small-fig" src={`/library/${pack.id}/figures/${f.figure_key}.png`} alt={`Figure of principle ${f.printed_id}`} />}
            {f.caption && <p>{f.caption}</p>}
            {f.bullets.length > 0 && <ul>{f.bullets.map((b) => <li key={b}>{b}</li>)}</ul>}
          </div>
          <p><b>How the document addresses it.</b> {f.explanation}</p>
          {f.evidence.length > 0 ? (
            <>
              <b>Supporting passage{f.evidence.length > 1 ? "s" : ""}</b>
              <ul className="evidence">{f.evidence.map((e) => <li key={e.passage_id + e.quote}><span className="quote">“{e.quote}”</span> <span className="small">— {e.location}</span></li>)}</ul>
            </>
          ) : <p className="small">No passage: the document does not address this principle.</p>}
          {f.notes.length > 0 && <p className="small">{f.notes.join(" ")}</p>}
        </article>
      ))}
    </>
  );
}
