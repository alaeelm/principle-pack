import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { ErrorMessage, Loading, useAsync, usePageTitle } from "../components/ui";
import { formatTime, VERDICT_LABELS, VERDICTS } from "../util";

export default function EvaluationPage() {
  usePageTitle("Evaluation");
  const { id = "" } = useParams();
  const { data, error, loading, reload } = useAsync(() => api.evaluation(id), [id]);
  if (error) return <ErrorMessage error={error} onRetry={reload} />;
  if (loading && !data) return <Loading />;
  if (!data) return null;
  const reports = data.reports ?? [];
  return (
    <>
      <h1>Evaluation of {reports.length} documents</h1>
      <p className="sub">Checked on {formatTime(data.created_at)} against <Link to={`/library/${data.pack_id}`}>{reports[0]?.pack.name ?? data.pack_id}</Link></p>
      <div className="panel">
        <table>
          <thead><tr><th>Document</th><th>Results</th></tr></thead>
          <tbody>{reports.map((r) => (
            <tr key={r.id}><td><Link to={`/reports/${r.id}`}>{r.document.filename}</Link></td>
              <td className="small">{VERDICTS.map((v) => `${VERDICT_LABELS[v]}: ${r.summary[v] ?? 0}`).join(", ")}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </>
  );
}
