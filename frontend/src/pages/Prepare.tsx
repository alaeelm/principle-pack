import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { Loading, Problems, useAsync, usePageTitle } from "../components/ui";

export default function Prepare() {
  usePageTitle("Prepare");
  const navigate = useNavigate();
  const status = useAsync(() => api.status(), []);
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function run(action: () => Promise<{ id: string }>) {
    setBusy(true);
    setError(null);
    try {
      const draft = await action();
      navigate(`/drafts/${draft.id}`);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  function upload(event: FormEvent) {
    event.preventDefault();
    if (!file) return setError(new Error("Choose a PDF file first."));
    if (!file.name.toLowerCase().endsWith(".pdf")) return setError(new Error("The standard must be a PDF file."));
    void run(() => api.createDraft(file, name, "auto"));
  }

  return (
    <>
      <h1>Prepare a pack</h1>
      <p className="sub">Upload a standard. Principle Pack extracts its structure, definitions and principles for you to review.</p>
      <Problems error={error} />
      {busy && <Loading what="Reading the standard. This can take up to a minute" />}
      <div className="cols">
        <form className="panel" onSubmit={upload} aria-label="Upload a standard">
          <h2>Upload a standard</h2>
          <label htmlFor="file">Standard (PDF, up to {status.data?.max_upload_mb ?? 25} MB)</label>
          <input id="file" type="file" accept="application/pdf,.pdf" disabled={busy} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <label htmlFor="name">Pack name (optional)</label>
          <input id="name" type="text" value={name} disabled={busy} placeholder="Defaults to the standard's code and title" onChange={(e) => setName(e.target.value)} />
          <p><button className="btn" type="submit" disabled={busy}>Read the standard</button></p>
        </form>
        <section className="panel">
          <h2>Use the sample standard</h2>
          <p>Condition grading of water mains, NCS-WMG-2024, issued 12 March 2024.</p>
          <p><button className="btn ghost" type="button" disabled={busy} onClick={() => void run(() => api.createSample("auto"))}>Read the sample standard</button></p>
        </section>
      </div>
    </>
  );
}
