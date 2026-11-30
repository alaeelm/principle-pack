import { Link } from "react-router-dom";
import { api } from "../api";
import { ErrorMessage, Loading, useAsync, usePageTitle } from "../components/ui";
import { formatTime } from "../util";

export default function Library() {
  usePageTitle("Library");
  const { data, error, loading, reload } = useAsync(() => Promise.all([api.packs(), api.drafts()]), []);
  if (error) return <ErrorMessage error={error} onRetry={reload} />;
  if (loading && !data) return <Loading />;
  const [packs, drafts] = data ?? [[], []];
  return (
    <>
      <h1>Pack library</h1>
      <p className="sub">Validated packs are stored here and never change. Choose one to read it again or to evaluate documents against it.</p>
      <div className="panel">
        {packs.length === 0 ? (
          <p>No pack has been saved yet. <Link to="/prepare">Prepare one from a deck.</Link></p>
        ) : (
          <table>
            <thead><tr><th>Pack</th><th>Source standard</th><th>Validated</th><th>Content</th><th /></tr></thead>
            <tbody>{packs.map((p) => (
              <tr key={p.id}>
                <td><Link to={`/library/${p.id}`}><b>{p.name}</b></Link></td>
                <td>{p.source_filename}<div className="small">{p.code}</div></td>
                <td>{formatTime(p.validated_at)}</td>
                <td>{p.principle_count} principles<br /><span className="small">{p.definition_count} definitions</span></td>
                <td><Link className="btn ghost" to={`/evaluate?pack=${p.id}`}>Evaluate</Link></td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
      {drafts.length > 0 && (
        <>
          <h2>Drafts</h2>
          <div className="panel">
            <table>
              <thead><tr><th>Draft</th><th>Source</th><th>Status</th></tr></thead>
              <tbody>{drafts.map((d) => (
                <tr key={d.id}>
                  <td><Link to={`/drafts/${d.id}`}>{d.name}</Link></td>
                  <td>{d.source_filename}</td>
                  <td>{d.saved_pack_ids.length > 0
                    ? <>Saved to the library · <Link to={`/library/${d.saved_pack_ids[d.saved_pack_ids.length - 1]}`}>open pack</Link></>
                    : d.validated ? "Validated · not saved yet" : `In review · ${d.progress.accepted} / ${d.progress.total} accepted`}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
