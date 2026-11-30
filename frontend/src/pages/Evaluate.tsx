import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { ErrorMessage, Loading, Problems, useAsync, usePageTitle } from "../components/ui";
import { formatTime } from "../util";

export default function Evaluate() {
  usePageTitle("Evaluate");
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { data: packs, error, loading, reload } = useAsync(() => api.packs(), []);
  const [packId, setPackId] = useState(params.get("pack") ?? "");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);
  useEffect(() => {
    if (!packId && packs?.length) setPackId(packs[0].id);
  }, [packs, packId]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!files.length) return setFailure(new Error("Choose at least one document to evaluate."));
    setBusy(true);
    setFailure(null);
    try {
      const ev = await api.evaluate(packId, "auto", files);
      navigate(ev.report_ids.length === 1 ? `/reports/${ev.report_ids[0]}` : `/evaluations/${ev.id}`);
    } catch (e) {
      setFailure(e);
      setBusy(false);
    }
  }

  if (error) return <ErrorMessage error={error} onRetry={reload} />;
  if (loading && !packs) return <Loading />;
  return (
    <>
      <h1>Evaluate documents</h1>
      <p className="sub">Check one or more documents against a pack from the library. Each document receives its own report.</p>
      <Problems error={failure} />
      {!packs || packs.length === 0 ? (
        <div className="alert warn">The library is empty. <Link to="/prepare">Prepare and save a pack first.</Link></div>
      ) : (
        <form className="panel" onSubmit={submit} aria-label="Evaluate documents">
          <fieldset disabled={busy}>
            <label htmlFor="pack">Pack</label>
            <select id="pack" value={packId} onChange={(e) => setPackId(e.target.value)}>
              {packs.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.principle_count} principles · validated {formatTime(p.validated_at)}</option>)}
            </select>
            <label htmlFor="files">Documents (DOCX, PDF, TXT or Markdown)</label>
            <input id="files" type="file" multiple accept=".docx,.pdf,.txt,.md" onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
            {files.length > 0 && <p className="small">{files.map((f) => f.name).join(", ")}</p>}
            <p><button className="btn" type="submit">Evaluate</button></p>
          </fieldset>
          {busy && <Loading what="Evaluating. This can take about a minute per document" />}
        </form>
      )}
    </>
  );
}
