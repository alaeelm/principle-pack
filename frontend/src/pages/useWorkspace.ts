import { useParams } from "react-router-dom";
import { api } from "../api";
import { useAsync } from "../components/ui";

/** The draft or saved pack named in the URL (/drafts/:id or /library/:id). */
export function useWorkspace(kind: "draft" | "pack") {
  const { id = "" } = useParams();
  const result = useAsync(() => (kind === "draft" ? api.draft(id) : api.pack(id)), [kind, id]);
  const base = kind === "draft" ? `/drafts/${id}` : `/library/${id}`;
  return { id, base, ...result };
}
