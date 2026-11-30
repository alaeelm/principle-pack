// Shapes returned by the JSON API (mirrors principle_pack/model.py).

export interface Flag { code: string; message: string }
export interface Statement { text: string; page: number; kind: string; heading?: string | null }
export interface DeckNode {
  key: string; kind: "front-matter" | "section" | "subsection" | "appendix"; number?: string | null; title: string;
  pages: number[]; children: DeckNode[]; statements: Statement[]; item_keys: string[]; figure_keys: string[];
}
export interface Label { text: string; bbox: number[] }
export interface Figure {
  key: string; owner_key: string; page: number; bbox: number[]; labels: Label[]; caption?: string | null;
  title?: string | null; description: string[];
}
export interface Definition {
  key: string; kind: "definition"; printed_id?: string | null; concept: string; headline: string; bullets: string[];
  reference: string; page: number; node_key: string;
}
export interface Principle {
  key: string; kind: "principle"; printed_id: string; occurrence: number; headline: string; bullets: string[];
  caption?: string | null; body_kind: "text" | "figure"; figure_key?: string | null; reference: string;
  pages: number[]; node_key: string; flags: Flag[];
}
export interface DeckMetadata { code: string; title: string; subtitle: string; issue_date: string; publisher: string }
export interface Extraction { method: string; model?: string | null; notes: string[]; differences: string[]; unverified: string[] }
export interface Deck {
  filename: string; sha256: string; page_count: number; metadata: DeckMetadata; structure: DeckNode[];
  definitions: Definition[]; principles: Principle[]; figures: Figure[]; warnings: string[]; extraction: Extraction;
}
export interface ContextLine { text: string; source_key: string; page: number }
export interface Citation {
  text: string; origin: "wording" | "reference"; kind: string; status: "resolved" | "unresolved" | "ambiguous";
  target_keys: string[]; note: string; context: ContextLine[]; flags: string[]; start?: number | null; end?: number | null;
}
export interface AddedSentence {
  id: string; kind: "material" | "figure"; text: string; quote?: string | null; source_key: string; source_label: string;
  page: number; via?: string | null; rationale?: string | null;
}
export interface Reading {
  principle_key: string; wording: string; added: AddedSentence[]; citations: Citation[]; version: number;
  edited: boolean; edited_by?: string | null;
}
export type ReviewStatus = "pending" | "accepted" | "returned" | "revised";
export interface ReviewEvent { action: string; actor: string; at: string; note: string; reading_version: number }
export interface ReviewState { status: ReviewStatus; history: ReviewEvent[] }
export interface SourceRef { key: string; label: string; page: string }

export interface Workspace {
  kind: "draft" | "pack"; id: string; name: string; created_at: string; validated_at?: string;
  reviewers?: string[]; content_sha256?: string;
  source: { filename: string; sha256: string; size: number; page_count: number };
  progress: { accepted: number; total: number }; validated: boolean; next_key: string | null;
  saved_pack_ids: string[]; deck: Deck; readings: Record<string, Reading>; reviews: Record<string, ReviewState>;
  sources: SourceRef[]; asset_base: string;
}
export interface DraftSummary {
  id: string; name: string; created_at: string; source_filename: string;
  progress: { accepted: number; total: number }; validated: boolean; saved_pack_ids: string[];
}
export interface PackSummary {
  id: string; name: string; created_at: string; validated_at: string; source_filename: string; code: string;
  title: string; principle_count: number; definition_count: number; content_sha256: string;
}
export type Verdict = "consistent" | "partial" | "conflicts" | "not_addressed";
export interface Evidence { passage_id: string; location: string; quote: string }
export interface Finding {
  principle_key: string; printed_id: string; headline: string; bullets: string[]; caption?: string | null;
  body_kind: string; figure_key?: string | null; wording: string; status: Verdict; status_label: string;
  explanation: string; evidence: Evidence[]; engine: string; notes: string[];
}
export interface Report {
  id: string; evaluation_id: string; created_at: string;
  document: { filename: string; sha256: string; title: string; reference: string; passage_count: number };
  pack: { id: string; name: string; content_sha256: string; source_filename: string; source_sha256: string; code: string;
          validated_at: string; principle_count: number };
  engine: { kind: string; model?: string | null; label: string }; findings: Finding[];
  summary: Record<Verdict, number>; notes: string[];
}
export interface ReportSummary {
  id: string; created_at: string; document: Report["document"]; pack: { id: string; name: string };
  engine: Report["engine"]; summary: Record<Verdict, number>;
}
export interface Evaluation { id: string; pack_id: string; created_at: string; engine_requested: string; report_ids: string[]; reports?: Report[] }
export interface Status { version: string; claude_available: boolean; model: string; max_upload_mb: number }
