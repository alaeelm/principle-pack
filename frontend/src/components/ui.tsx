import { Component, useCallback, useEffect, useRef, useState, type ErrorInfo, type ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import { ApiError } from "../api";
import type { ReviewStatus, Verdict } from "../types";
import { REVIEW_LABELS, VERDICT_LABELS } from "../util";

export function Layout({ children }: { children: ReactNode }) {
  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <header className="top">
        <div className="wrap">
          <Link className="brand" to="/">Principle Pack</Link>
          <nav aria-label="Main">
            <NavLink to="/prepare">Prepare</NavLink>
            <NavLink to="/library">Library</NavLink>
            <NavLink to="/evaluate">Evaluate</NavLink>
          </nav>
        </div>
      </header>
      <main id="main" className="wrap">{children}</main>
      <footer>Principle Pack</footer>
    </>
  );
}

interface BoundaryState { error: Error | null }
export class ErrorBoundary extends Component<{ children: ReactNode }, BoundaryState> {
  state: BoundaryState = { error: null };
  static getDerivedStateFromError(error: Error): BoundaryState {
    return { error };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Principle Pack crashed", error, info.componentStack);
  }
  render() {
    if (this.state.error) {
      return (
        <div className="panel" role="alert">
          <h1>Something went wrong</h1>
          <p>The page could not be displayed: {this.state.error.message}</p>
          <button className="btn" onClick={() => window.location.reload()}>Reload the page</button>
        </div>
      );
    }
    return this.props.children;
  }
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return <p className="loading" role="status" aria-live="polite"><span className="spinner" aria-hidden="true" /> {what}…</p>;
}

export function ErrorMessage({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof Error ? error.message : String(error);
  const notFound = error instanceof ApiError && error.status === 404;
  return (
    <div className="alert bad" role="alert">
      {notFound ? "There is nothing at this address. It may have been deleted, or the link is wrong." : message}
      {onRetry && !notFound && <> <button className="link" onClick={onRetry}>Try again</button></>}
      {notFound && <> <Link to="/">Back to the start page</Link></>}
    </div>
  );
}

export function Problems({ error }: { error: unknown }) {
  if (!error) return null;
  const problems = error instanceof ApiError ? error.problems : [];
  return (
    <div className="alert bad" role="alert">
      <b>{error instanceof Error ? error.message : String(error)}</b>
      {problems.length > 0 && <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
    </div>
  );
}

export function ReviewBadge({ status }: { status: ReviewStatus }) {
  return <span className={`badge s-${status}`}>{REVIEW_LABELS[status]}</span>;
}

export function VerdictBadge({ status }: { status: Verdict }) {
  return <span className={`badge r-${status}`}>{VERDICT_LABELS[status]}</span>;
}

/** Load data with loading, error and reload states; ignores answers that arrive after unmount or a newer request. */
export function useAsync<T>(load: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<{ data?: T; error?: unknown; loading: boolean }>({ loading: true });
  const counter = useRef(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(load, deps);
  const reload = useCallback(() => {
    const id = ++counter.current;
    setState((s) => ({ data: s.data, loading: true }));
    run().then(
      (data) => id === counter.current && setState({ data, loading: false }),
      (error) => id === counter.current && setState({ error, loading: false }),
    );
  }, [run]);
  useEffect(() => {
    reload();
    return () => {
      counter.current++;
    };
  }, [reload]);
  const setData = useCallback((data: T) => setState({ data, loading: false }), []);
  return { ...state, reload, setData };
}

export function usePageTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} · Principle Pack` : "Principle Pack";
  }, [title]);
}
