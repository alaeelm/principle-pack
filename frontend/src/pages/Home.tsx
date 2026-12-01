import { Link } from "react-router-dom";
import { api } from "../api";
import { useAsync, usePageTitle } from "../components/ui";
import { formatTime } from "../util";

export default function Home() {
  usePageTitle("");
  const { data } = useAsync(() => Promise.all([api.drafts(), api.packs(), api.reports()]), []);
  const [drafts, packs, reports] = data ?? [[], [], []];
  const open = drafts.filter((d) => d.saved_pack_ids.length === 0);
  return (
    <div className="hero">
      <section>
        <h1>Check documents against the standard they must follow</h1>
        <p className="lead">Turn a standard into a reviewed set of rules once, then test every method note, procedure or renewal file against it, with the passage that proves each result.</p>
        <ol className="steps">
          <li>
            <h2>Prepare</h2>
            <p>Upload the standard. Its sections, definitions and principles are extracted, each with the material it refers to.</p>
            <Link className="btn" to="/prepare">Prepare a pack</Link>
          </li>
          <li>
            <h2>Review</h2>
            <p>Accept each principle or return it with a note. Once all are accepted, save the pack to the library.</p>
          </li>
          <li>
            <h2>Evaluate</h2>
            <p>Choose a saved pack and upload documents. Each one receives a report, principle by principle.</p>
            <Link className="btn ghost" to="/evaluate">Evaluate documents</Link>
          </li>
        </ol>
      </section>
      <section className="recent" aria-label="Recent work">
        {open.length > 0 && (
          <>
            <h3>Drafts in review</h3>
            <ul>{open.slice(0, 5).map((d) => (
              <li key={d.id}><Link to={`/drafts/${d.id}`}>{d.name}</Link><div className="small">{d.progress.accepted} of {d.progress.total} principles accepted</div></li>
            ))}</ul>
          </>
        )}
        {packs.length > 0 && (
          <>
            <h3>Saved packs</h3>
            <ul>{packs.slice(0, 5).map((p) => (
              <li key={p.id}><Link to={`/library/${p.id}`}>{p.name}</Link><div className="small">{p.principle_count} principles, validated {formatTime(p.validated_at)}</div></li>
            ))}</ul>
          </>
        )}
        {reports.length > 0 && (
          <>
            <h3>Recent reports</h3>
            <ul>{reports.slice(0, 5).map((r) => (
              <li key={r.id}><Link to={`/reports/${r.id}`}>{r.document.filename}</Link><div className="small">Checked against {r.pack.name}</div></li>
            ))}</ul>
          </>
        )}
      </section>
    </div>
  );
}
