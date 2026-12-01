import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { ErrorMessage, Loading, Problems, ReviewBadge, usePageTitle } from "../components/ui";
import type { Definition, Principle, Reading, ReviewState, Workspace } from "../types";
import { findItem, formatTime, KIND_LABELS, tidy, nodeChain, nodeLabel, rememberName, rememberedName, sourceHref, unresolved, wordingParts } from "../util";
import { useWorkspace } from "./useWorkspace";

function SlideThumbs({ base, pages }: { base: string; pages: number[] }) {
  return (
    <div className="panel">
      <b>Source slide{pages.length > 1 ? "s" : ""}</b>
      <div className="thumbs">{pages.map((pg) => (
        <a key={pg} href={`${base}/pages/${pg}.png`} target="_blank" rel="noreferrer"><img src={`${base}/pages/${pg}.png`} alt={`Slide ${pg}`} loading="lazy" /></a>
      ))}</div>
    </div>
  );
}

function DefinitionView({ ws, item }: { ws: Workspace; item: Definition }) {
  return (
    <>
      <div className="item-head"><span className="item-id">{item.printed_id ?? "—"}</span><span className="badge definition">Definition</span><h1>{item.concept}</h1></div>
      <p className="sub">{item.printed_id ? `Definition ${item.printed_id}` : "No printed identifier"}, page {item.page}{item.reference && `. Reference: ${item.reference}`}</p>
      <div className="grid2">
        <div className="panel"><div className="wording"><div className="headline">{item.headline}</div><ul>{item.bullets.map((b) => <li key={b}>{b}</li>)}</ul></div></div>
        <aside><SlideThumbs base={ws.asset_base} pages={[item.page]} /></aside>
      </div>
    </>
  );
}

function ReadingView({ reading, base }: { reading: Reading; base: string }) {
  const figs = reading.added.filter((s) => s.kind === "figure");
  const mats = reading.added.filter((s) => s.kind === "material");
  const missing = unresolved(reading);
  return (
    <section className="panel" aria-labelledby="reading-title">
      <h2 id="reading-title">Enriched reading{reading.edited && <> <span className="badge s-revised">version {reading.version}, revised by {reading.edited_by}</span></>}</h2>
      <p className="small">Highlighted terms link to the material quoted below. Every quotation comes from the standard and shows its source.</p>
      <p className="reading-text">{wordingParts(reading).map((part, i) => {
        if (!part.citation) return <span key={i}>{part.text}</span>;
        const c = part.citation;
        if (c.status !== "resolved") return <mark key={i} className={`cite ${c.status === "ambiguous" ? "cite-ambiguous" : "cite-missing"}`} title={c.note}>{part.text} <span className="tag">unresolved</span></mark>;
        return part.target ? <a key={i} className="cite cite-ok" href={`#${part.target}`} title={c.note}>{part.text}</a> : <mark key={i} className="cite cite-ok" title={c.note}>{part.text}</mark>;
      })}</p>
      {figs.length > 0 && (
        <>
          <h3>Interpretation of the figure</h3>
          {figs[0].rationale && <p className="small">{figs[0].rationale}</p>}
          <ol className="added">{figs.map((s) => (
            <li key={s.id} id={s.id} className="fig">{s.text}</li>
          ))}</ol>
        </>
      )}
      <h3>Quoted from the standard ({mats.length})</h3>
      {mats.length === 0 ? <p className="small">No material is brought in.</p> : (
        <ol className="added">{mats.map((s) => (
          <li key={s.id} id={s.id}><span className="quote">“{s.text}”</span>
            <div className="source">Source: <Link className="src" to={sourceHref(base, s.source_key)}>{tidy(s.source_label)}, page {s.page}</Link>
              {s.via && <span className="small">for “{s.via}”</span>}</div>
          </li>
        ))}</ol>
      )}
      {missing.length > 0 && (
        <>
          <h3>Unresolved citations ({missing.length})</h3>
          {missing.map((c) => (
            <div key={c.text + c.origin} className="unres">
              <h4>Unresolved: “{c.text}” <span className="small">({c.origin === "wording" ? "named in the wording" : "Reference column"})</span></h4>
              <div>{tidy(c.note)}</div>
              {c.context.length > 0 && (
                <>
                  <div className="small">Related mentions in the standard:</div>
                  <ul className="ctx">{c.context.map((l, i) => <li key={i}>{tidy(l.text)} <span className="small">(page {l.page})</span></li>)}</ul>
                </>
              )}
            </div>
          ))}
        </>
      )}
    </section>
  );
}

function Citations({ reading, base }: { reading: Reading; base: string }) {
  return (
    <section className="panel" aria-labelledby="citations-title">
      <h2 id="citations-title">Citations</h2>
      <table>
        <thead><tr><th>Cited</th><th>From</th><th>Kind</th><th>Status</th><th>Note</th></tr></thead>
        <tbody>{reading.citations.map((c, i) => (
          <tr key={i}>
            <td><b>{c.text || "(blank cell)"}</b></td>
            <td className="small">{c.origin === "wording" ? "wording" : "Reference column"}</td>
            <td className="small">{KIND_LABELS[c.kind] ?? c.kind}</td>
            <td><span className={`badge ${c.status === "resolved" ? "resolved" : "unresolved"}`}>{c.status}</span>{c.flags.map((f) => <span key={f} className="badge irregular"> {f}</span>)}</td>
            <td className="small">{tidy(c.note)} {c.status === "resolved" && c.target_keys[0] && <Link to={sourceHref(base, c.target_keys[0])}>open</Link>}</td>
          </tr>
        ))}</tbody>
      </table>
    </section>
  );
}

function ReviewPanel({ ws, item, review, onChange }: { ws: Workspace; item: Principle; review: ReviewState; onChange: (w: Workspace, next?: string | null) => void }) {
  const [reviewer, setReviewer] = useState(rememberedName());
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const status = review.status;

  async function act(action: "accept" | "return") {
    if (!reviewer.trim()) return setError(new Error("Type your name as reviewer first."));
    if (action === "return" && !note.trim()) return setError(new Error("Write a note that explains what to revise."));
    setBusy(true);
    setError(null);
    rememberName(reviewer.trim());
    try {
      const updated = await api.review(ws.id, item.key, action, reviewer.trim(), note);
      setNote("");
      onChange(updated, action === "accept" ? updated.next_key : undefined);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="panel">
      <h2>Review</h2>
      <p><ReviewBadge status={status} /></p>
      {ws.kind === "pack" ? <p className="small">This pack is saved. Its review is closed.</p> : status === "returned" ? (
        <div className="alert warn small"><b>Returned by {review.history[review.history.length - 1]?.actor}:</b> {review.history[review.history.length - 1]?.note}
          <div>Revise the enriched reading in the editor beside it, then save the revision.</div></div>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); void act("accept"); }} aria-label="Review this principle">
          <Problems error={error} />
          <label htmlFor="reviewer">Reviewer</label>
          <input id="reviewer" type="text" value={reviewer} onChange={(e) => setReviewer(e.target.value)} autoComplete="name" />
          <label htmlFor="note">Note <span className="small">(required to return the principle)</span></label>
          <textarea id="note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why it is accepted, or what is wrong with the enriched reading" />
          <div className="review-actions">
            {(status === "pending" || status === "revised") && <button className="btn" type="submit" disabled={busy}>Accept principle {item.printed_id}</button>}
            <button className="btn warn" type="button" disabled={busy} onClick={() => void act("return")}>Return for revision</button>
          </div>
        </form>
      )}
      <h3>History</h3>
      {review.history.length === 0 ? <p className="small">No review action yet.</p> : (
        <ol className="history">{review.history.map((h, i) => (
          <li key={i}><b>{h.action === "accept" ? "Accepted" : h.action === "return" ? "Returned" : "Revised"}</b> by {h.actor}, {formatTime(h.at)}{h.note && <><br /><span className="small">{h.note}</span></>}</li>
        ))}</ol>
      )}
    </div>
  );
}

function ReviseEditor({ ws, item, onChange }: { ws: Workspace; item: Principle; onChange: (w: Workspace) => void }) {
  const [text, setText] = useState<string | null>(null);
  const [editor, setEditor] = useState(rememberedName());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const review = ws.reviews[item.key];
  const last = review.history[review.history.length - 1];
  useEffect(() => {
    let alive = true;
    api.editText(ws.id, item.key).then((r) => alive && setText(r.text), (e) => alive && setError(e));
    return () => { alive = false; };
  }, [ws.id, item.key]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!editor.trim()) return setError(new Error("Type your name as editor first."));
    setBusy(true);
    setError(null);
    rememberName(editor.trim());
    try {
      onChange(await api.revise(ws.id, item.key, editor.trim(), text ?? ""));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="panel editor" onSubmit={submit} aria-label="Revise the enriched reading">
      <h2>Revise the enriched reading</h2>
      {last && <div className="alert warn small"><b>Returned by {last.actor}:</b> {last.note}</div>}
      <Problems error={error} />
      <label htmlFor="edit-text">Added sentences, one per line, each ending with its source tag</label>
      {text === null ? <Loading what="Loading the current reading" /> : <textarea id="edit-text" rows={12} value={text} onChange={(e) => setText(e.target.value)} />}
      <p className="small">Each line must end with a source tag. Quotations must match the source exactly.</p>
      <label htmlFor="editor">Editor</label>
      <input id="editor" type="text" value={editor} onChange={(e) => setEditor(e.target.value)} autoComplete="name" />
      <p><button className="btn" type="submit" disabled={busy || text === null}>Save revision</button></p>
      <details><summary className="small">Source tags you can use ({ws.sources.length})</summary>
        <ul className="small">{ws.sources.map((s) => <li key={s.key}><span className="mono">[{s.key}]</span> {tidy(s.label)}{s.page && `, page ${s.page}`}</li>)}</ul>
      </details>
    </form>
  );
}

function PrincipleView({ ws, item, base, onChange }: { ws: Workspace; item: Principle; base: string; onChange: (w: Workspace, next?: string | null) => void }) {
  const reading = ws.readings[item.key];
  const review = ws.reviews[item.key];
  const chain = nodeChain(ws.deck, item.node_key);
  const keys = ws.deck.principles.map((p) => p.key);
  const i = keys.indexOf(item.key);
  return (
    <>
      <div className="item-head">
        <span className="item-id">{item.printed_id}</span>
        <span className="badge principle">Principle</span>
        {item.body_kind === "figure" && <span className="badge figure">body is a figure</span>}
        <ReviewBadge status={review.status} />
      </div>
      <p className="sub">{chain.length ? nodeLabel(chain[chain.length - 1]) : ""}, page{item.pages.length > 1 ? "s" : ""} {item.pages.join("–")}{item.reference && `. Reference: ${item.reference}`}</p>
      {item.flags.map((f) => <div key={f.message} className="alert warn small">{f.message}</div>)}
      <div className="grid2">
        <div>
          <section className="panel" aria-labelledby="wording-title">
            <h2 id="wording-title">Wording, as printed</h2>
            <div className="wording">
              <div className="headline">{item.headline}</div>
              {item.figure_key && <img className="figure-img" src={`${ws.asset_base}/figures/${item.figure_key}.png`} alt={`Figure of principle ${item.printed_id}`} />}
              {item.caption && <p>{item.caption}</p>}
              {item.bullets.length > 0 && <ul>{item.bullets.map((b) => <li key={b}>{b}</li>)}</ul>}
            </div>
          </section>
          {ws.kind === "draft" && review.status === "returned" && <ReviseEditor ws={ws} item={item} onChange={(w) => onChange(w)} />}
          <ReadingView reading={reading} base={base} />
          <Citations reading={reading} base={base} />
          <div className="navrow">
            <span>{i > 0 && <Link to={`${base}/items/${keys[i - 1]}`}>Previous principle</Link>}</span>
            <span>{i + 1 < keys.length && <Link to={`${base}/items/${keys[i + 1]}`}>Next principle</Link>}</span>
          </div>
        </div>
        <aside>
          <ReviewPanel ws={ws} item={item} review={review} onChange={onChange} />
          <SlideThumbs base={ws.asset_base} pages={item.pages} />
        </aside>
      </div>
    </>
  );
}

export default function ItemPage({ kind }: { kind: "draft" | "pack" }) {
  const { key = "" } = useParams();
  const navigate = useNavigate();
  const { base, data: ws, error, loading, reload, setData } = useWorkspace(kind);
  const item = ws ? findItem(ws.deck, key) : undefined;
  usePageTitle(item ? (item.kind === "principle" ? `Principle ${item.printed_id}` : `Definition ${item.concept}`) : "");
  if (error) return <ErrorMessage error={error} onRetry={reload} />;
  if (loading && !ws) return <Loading />;
  if (!ws) return null;
  if (!item) return <ErrorMessage error={new Error(`There is no item ${key} in this ${kind}.`)} />;
  const chain = nodeChain(ws.deck, item.node_key);

  function changed(updated: Workspace, next?: string | null) {
    setData(updated);
    if (next !== undefined) navigate(next ? `${base}/items/${next}` : `${base}#save`);
  }
  return (
    <>
      <p className="small crumbs"><Link to={base}>{ws.name}</Link>{chain.map((n) => <span key={n.key}> › <Link to={`${base}/nodes/${n.key}`}>{nodeLabel(n)}</Link></span>)}</p>
      {item.kind === "definition" ? <DefinitionView ws={ws} item={item} /> : <PrincipleView ws={ws} item={item} base={base} onChange={changed} />}
    </>
  );
}
