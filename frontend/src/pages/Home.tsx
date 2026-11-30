import { Link } from "react-router-dom";
import { api } from "../api";
import { useAsync, usePageTitle } from "../components/ui";
import { formatTime } from "../util";

export default function Home() {
  usePageTitle("");
  const { data } = useAsync(() => Promise.all([api.drafts(), api.packs(), api.reports()]), []);
  const [drafts, packs, reports] = data ?? [[], [], []];
  return (
    <>
      <h1>Principle Pack</h1>
      <p className="sub">Turn a standard issued as a slide deck into a validated principle pack, keep it in the library, and evaluate other documents against it.</p>
      <div className="hero">
        <section className="panel">
          <h2>1 · Prepare a pack</h2>
          <p>Read the deck, check each principle's enriched reading against its sources, accept or return each principle, then save the validated pack to the library.</p>
          <Link className="btn" to="/prepare">Prepare from a deck</Link>
          {drafts.length > 0 && (
            <>
              <h3>Drafts</h3>
              <ul>{drafts.slice(0, 6).map((d) => (
                <li key={d.id}><Link to={`/drafts/${d.id}`}>{d.name}</Link> <span className="small">· {d.progress.accepted} / {d.progress.total} accepted</span></li>
              ))}</ul>
            </>
          )}
        </section>
        <section className="panel">
          <h2>2 · Evaluate documents</h2>
          <p>Choose a saved pack from the library and evaluate one or more documents against it. Each document gets a report.</p>
          <Link className="btn" to="/evaluate">Evaluate documents</Link>
          {packs.length > 0 && (
            <>
              <h3>Saved packs</h3>
              <ul>{packs.slice(0, 6).map((p) => (
                <li key={p.id}><Link to={`/library/${p.id}`}>{p.name}</Link> <span className="small">· {p.principle_count} principles · validated {formatTime(p.validated_at)}</span></li>
              ))}</ul>
            </>
          )}
          {reports.length > 0 && (
            <>
              <h3>Recent reports</h3>
              <ul>{reports.slice(0, 6).map((r) => (
                <li key={r.id}><Link to={`/reports/${r.id}`}>{r.document.filename}</Link> <span className="small">· against {r.pack.name}</span></li>
              ))}</ul>
            </>
          )}
        </section>
      </div>
    </>
  );
}
