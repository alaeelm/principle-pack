import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { ErrorMessage, Loading, Problems, ReviewBadge, useAsync, usePageTitle } from "../components/ui";
import type { DeckNode, Workspace as WorkspaceData } from "../types";
import { formatTime, pageRange, VERDICT_LABELS, VERDICTS } from "../util";
import { useWorkspace } from "./useWorkspace";

function Tree({ nodes, ws, base }: { nodes: DeckNode[]; ws: WorkspaceData; base: string }) {
  return (
    <ol className="tree">
      {nodes.map((n) => (
        <li key={n.key}>
          <div className="node-line">
            <span className="node-num">{n.kind === "front-matter" ? "" : n.number ?? ""}</span>
            <Link to={`${base}/nodes/${n.key}`}><b>{n.title}</b></Link>
            <span className="node-kind">{n.kind === "front-matter" ? "front matter" : n.kind}</span>
            <span className="small">{pageRange(n.pages)}</span>
          </div>
          {(n.item_keys.length > 0 || n.figure_keys.length > 0) && (
            <div className="chips">
              {n.item_keys.map((k) => {
                const p = ws.deck.principles.find((x) => x.key === k);
                const d = ws.deck.definitions.find((x) => x.key === k);
                return p ? <Link key={k} className="chip p" to={`${base}/items/${k}`} title={`Principle ${p.printed_id}`}>P {p.printed_id}</Link>
                  : d ? <Link key={k} className="chip d" to={`${base}/items/${k}`} title="Definition">D {d.printed_id ?? d.concept}</Link> : null;
              })}
              {n.figure_keys.map((f) => <span key={f} className="chip fig">figure</span>)}
            </div>
          )}
          {n.children.length > 0 && <Tree nodes={n.children} ws={ws} base={base} />}
        </li>
      ))}
    </ol>
  );
}

function SaveForm({ ws }: { ws: WorkspaceData }) {
  const navigate = useNavigate();
  const [name, setName] = useState(ws.name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { pack_id } = await api.save(ws.id, name);
      navigate(`/library/${pack_id}`);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }
  return (
    <form className="panel" id="save" onSubmit={submit} aria-label="Save to the library">
      <h2>Save to the library</h2>
      <p className="small">The saved pack keeps the standard, its structure, definitions and accepted principles. It cannot be changed afterwards.</p>
      <Problems error={error} />
      <label htmlFor="pack-name">Pack name</label>
      <input id="pack-name" type="text" value={name} onChange={(e) => setName(e.target.value)} />
      <p><button className="btn" type="submit" disabled={!ws.validated || busy} title={ws.validated ? "" : "Accept every principle first"}>Save validated pack</button></p>
    </form>
  );
}

function PackReports({ packId }: { packId: string }) {
  const { data } = useAsync(() => api.reports(packId), [packId]);
  return (
    <div className="panel">
      <h2>Reports produced from this pack</h2>
      {!data || data.length === 0 ? <p className="small">No document has been evaluated against this pack yet.</p> : (
        <table>
          <thead><tr><th>Document</th><th>Generated</th><th>Results</th></tr></thead>
          <tbody>{data.map((r) => (
            <tr key={r.id}><td><Link to={`/reports/${r.id}`}>{r.document.filename}</Link></td><td>{formatTime(r.created_at)}</td>
              <td className="small">{VERDICTS.map((v) => `${VERDICT_LABELS[v]}: ${r.summary[v] ?? 0}`).join(", ")}</td></tr>
          ))}</tbody>
        </table>
      )}
    </div>
  );
}

export default function Workspace({ kind }: { kind: "draft" | "pack" }) {
  const { base, data: ws, error, loading, reload } = useWorkspace(kind);
  usePageTitle(ws?.name ?? "");
  if (error) return <ErrorMessage error={error} onRetry={reload} />;
  if (loading && !ws) return <Loading />;
  if (!ws) return null;
  const { deck } = ws;
  const ex = deck.extraction;
  const pct = ws.progress.total ? Math.round((100 * ws.progress.accepted) / ws.progress.total) : 0;
  return (
    <>
      <h1>{ws.name}</h1>
      <p className="sub">{kind === "draft" ? "Draft in review. " : "Saved pack. "}{deck.principles.length} principles and {deck.definitions.length} definitions from {ws.source.filename}, {deck.page_count} pages{deck.metadata.issue_date && `, issued ${deck.metadata.issue_date.toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase())}`}.</p>

      {kind === "draft" ? (
        <div className="panel">
          <b>Review progress: {ws.progress.accepted} / {ws.progress.total} principles accepted</b>
          <div className="progress" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Review progress"><div style={{ width: `${pct}%` }} /></div>
          {ws.saved_pack_ids.length > 0 ? (
            <div className="alert ok">This draft is saved to the library. <Link to={`/library/${ws.saved_pack_ids[ws.saved_pack_ids.length - 1]}`}>Open the saved pack</Link>. Changes made here do not alter it.</div>
          ) : ws.validated ? (
            <div className="alert ok">Every principle is accepted. The pack is validated and can be saved to the library.</div>
          ) : (
            <p className="small">A pack is validated only when every principle has been accepted.{" "}
              {ws.next_key && <Link className="btn ghost" to={`${base}/items/${ws.next_key}`}>Review next principle</Link>}</p>
          )}
        </div>
      ) : (
        <div className="panel">
          <b>Validated {formatTime(ws.validated_at)}</b> by {(ws.reviewers ?? []).join(", ")}
          <p className="small">Saved packs cannot be changed. <a href={`${ws.asset_base}/source`}>Download the source standard</a> or <a href={`${ws.asset_base}/pack.json`}>Export as JSON</a></p>
          <Link className="btn" to={`/evaluate?pack=${ws.id}`}>Evaluate documents against this pack</Link>
        </div>
      )}

      <div className="panel">
        <b>Extraction check: </b>
        {ex.method === "layout+claude" ? (ex.differences.length ? "the two independent readings differ." : "two independent readings agree.") : ex.method === "claude" ? "every extracted text was matched against the PDF." : "single reading."}
        {ex.differences.length > 0 && <div className="alert warn"><b>The two readers disagree on {ex.differences.length} point{ex.differences.length > 1 ? "s" : ""}. Check these before accepting:</b><ul>{ex.differences.map((d) => <li key={d}>{d}</li>)}</ul></div>}
        {ex.unverified.length > 0 && <div className="alert warn"><b>Text Claude returned that is not found word for word in the PDF:</b><ul>{ex.unverified.map((d) => <li key={d}>{d}</li>)}</ul></div>}
      </div>

      {deck.warnings.length > 0 && <div className="alert warn"><b>Reading warnings</b><ul>{deck.warnings.map((w) => <li key={w}>{w}</li>)}</ul></div>}

      <section className="panel" aria-labelledby="structure-title">
        <h2 id="structure-title">Structure of the standard</h2>
        <p className="small">Sections and appendices in the order of the standard, with the principles (P) and definitions (D) in each part.</p>
        <Tree nodes={deck.structure} ws={ws} base={base} />
      </section>

      <section className="panel" aria-labelledby="principles-title">
        <h2 id="principles-title">Principles ({deck.principles.length})</h2>
        <table>
          <thead><tr><th>Number</th><th>First sentence</th><th>Page</th><th>Review</th></tr></thead>
          <tbody>{deck.principles.map((p) => (
            <tr key={p.key}>
              <td className="pid"><Link to={`${base}/items/${p.key}`}>{p.printed_id}</Link>{p.flags.filter((f) => f.code === "duplicate-id").map((f) => <div key={f.message}><span className="badge flag" title={f.message}>number used twice</span></div>)}</td>
              <td>{p.headline}{p.body_kind === "figure" && <> <span className="badge figure">figure</span></>}</td>
              <td>{p.pages.join("–")}</td>
              <td><ReviewBadge status={ws.reviews[p.key].status} /></td>
            </tr>
          ))}</tbody>
        </table>
      </section>

      <section className="panel" aria-labelledby="definitions-title">
        <h2 id="definitions-title">Definitions ({deck.definitions.length})</h2>
        <table>
          <thead><tr><th>Number</th><th>Term</th><th>Definition</th><th>Page</th></tr></thead>
          <tbody>{deck.definitions.map((d) => (
            <tr key={d.key}>
              <td className="pid"><Link to={`${base}/items/${d.key}`}>{d.printed_id ?? "—"}</Link></td>
              <td><b>{d.concept}</b></td>
              <td>{d.headline}</td>
              <td>{d.page}</td>
            </tr>
          ))}</tbody>
        </table>
      </section>

      {kind === "draft" ? <SaveForm ws={ws} /> : <PackReports packId={ws.id} />}
    </>
  );
}
