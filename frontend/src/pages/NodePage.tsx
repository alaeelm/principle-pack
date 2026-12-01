import { Link, useParams } from "react-router-dom";
import { ErrorMessage, Loading, usePageTitle } from "../components/ui";
import { findItem, findNode, nodeChain, nodeLabel, tidy } from "../util";
import { useWorkspace } from "./useWorkspace";

export default function NodePage({ kind }: { kind: "draft" | "pack" }) {
  const { key = "" } = useParams();
  const { base, data: ws, error, loading, reload } = useWorkspace(kind);
  const node = ws ? findNode(ws.deck, key) : undefined;
  usePageTitle(node ? nodeLabel(node) : "");
  if (error) return <ErrorMessage error={error} onRetry={reload} />;
  if (loading && !ws) return <Loading />;
  if (!ws) return null;
  if (!node) return <ErrorMessage error={new Error(`There is no part ${key} in this deck.`)} />;
  const chain = nodeChain(ws.deck, key).slice(0, -1);
  let lastHeading: string | null | undefined = "__none__";
  return (
    <>
      <p className="small crumbs"><Link to={base}>{ws.name}</Link>{chain.map((n) => <span key={n.key}> › <Link to={`${base}/nodes/${n.key}`}>{nodeLabel(n)}</Link></span>)}</p>
      <h1>{nodeLabel(node)}</h1>
      <p className="sub">Page{node.pages.length > 1 ? "s" : ""} {node.pages.join(", ")}</p>
      <div className="grid2">
        <div>
          {node.children.length > 0 && <div className="panel"><b>Parts</b><ul>{node.children.map((c) => <li key={c.key}><Link to={`${base}/nodes/${c.key}`}>{nodeLabel(c)}</Link> <span className="small">p.{c.pages.join(", ")}</span></li>)}</ul></div>}
          {node.figure_keys.map((k) => {
            const f = ws.deck.figures.find((x) => x.key === k);
            return <div key={k} className="panel"><b>{f?.title ?? "Figure"}</b><br /><img className="figure-img" src={`${ws.asset_base}/figures/${k}.png`} alt={f?.title ?? "Figure"} /></div>;
          })}
          <section className="panel">
            <h2>Text of this part ({node.statements.length} statements)</h2>
            {node.statements.length === 0 ? <p className="small">This part holds no prose; see its items or parts.</p> : node.statements.map((s, i) => {
              const showHeading = s.heading !== lastHeading;
              lastHeading = s.heading;
              return (
                <div key={i}>
                  {showHeading && s.heading && <h3>{s.heading}</h3>}
                  <p>{s.kind === "bullet" && "• "}{tidy(s.text)} <span className="small">(p.{s.page})</span></p>
                </div>
              );
            })}
          </section>
          {node.item_keys.length > 0 && (
            <div className="panel"><b>Items printed here</b><ul>{node.item_keys.map((k) => {
              const it = findItem(ws.deck, k);
              if (!it) return null;
              return <li key={k}><span className={`badge ${it.kind}`}>{it.kind === "principle" ? "Principle" : "Definition"}</span> <Link to={`${base}/items/${k}`}>{it.printed_id ?? ("concept" in it ? it.concept : "")}</Link> — {it.headline}</li>;
            })}</ul></div>
          )}
        </div>
        <aside className="panel"><b>Source slides</b>
          <div className="thumbs">{node.pages.map((pg) => <a key={pg} href={`${ws.asset_base}/pages/${pg}.png`} target="_blank" rel="noreferrer"><img src={`${ws.asset_base}/pages/${pg}.png`} alt={`Slide ${pg}`} loading="lazy" /></a>)}</div>
        </aside>
      </div>
    </>
  );
}
