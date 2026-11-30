"""The pack library: SQLite storage of drafts, validated packs, figures, evaluations and reports."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterator, List, Optional

from .model import DraftData, Evaluation, Pack, PackSummary, Report
from .review import Draft

SCHEMA = """
CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    data_json TEXT NOT NULL, source_blob BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS packs (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL, validated_at TEXT NOT NULL,
    source_filename TEXT NOT NULL, source_sha256 TEXT NOT NULL, source_blob BLOB NOT NULL,
    code TEXT, title TEXT, principle_count INTEGER, definition_count INTEGER,
    reviewers_json TEXT NOT NULL, content_json TEXT NOT NULL, content_sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS figures (
    owner_kind TEXT NOT NULL, owner_id TEXT NOT NULL, figure_key TEXT NOT NULL, png BLOB NOT NULL,
    PRIMARY KEY (owner_kind, owner_id, figure_key)
);
CREATE TABLE IF NOT EXISTS evaluations (
    id TEXT PRIMARY KEY, pack_id TEXT NOT NULL, created_at TEXT NOT NULL, data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY, evaluation_id TEXT, pack_id TEXT NOT NULL, created_at TEXT NOT NULL,
    document_filename TEXT NOT NULL, document_sha256 TEXT NOT NULL, document_blob BLOB NOT NULL, report_json TEXT NOT NULL
);
"""


class NotFoundError(KeyError):
    """No library entry with that identifier."""


class NotValidatedError(Exception):
    """Only a validated draft (every principle accepted) can be saved as a pack."""


class Library:
    """Packs are inserted once and never updated (there is deliberately no update method for packs)."""

    def __init__(self, data_dir):
        self.dir = Path(data_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "library.db"
        with self._db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ------------------------------------------------------------ drafts
    def create_draft(self, draft: Draft, source: bytes, figures: Dict[str, bytes]) -> None:
        with self._db() as db:
            db.execute("INSERT INTO drafts VALUES (?,?,?,?,?,?)",
                       (draft.id, draft.name, draft.data.created_at, draft.data.updated_at, draft.data.model_dump_json(), source))
            for key, png in figures.items():
                db.execute("INSERT OR REPLACE INTO figures VALUES (?,?,?,?)", ("draft", draft.id, key, png))

    def save_draft(self, draft: Draft) -> None:
        with self._db() as db:
            cur = db.execute("UPDATE drafts SET name=?, updated_at=?, data_json=? WHERE id=?",
                             (draft.name, draft.data.updated_at, draft.data.model_dump_json(), draft.id))
            if cur.rowcount == 0:
                raise NotFoundError(draft.id)

    def load_draft(self, draft_id: str) -> Draft:
        with self._db() as db:
            row = db.execute("SELECT data_json FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if row is None:
            raise NotFoundError(draft_id)
        return Draft(DraftData.model_validate_json(row["data_json"]))

    def list_drafts(self) -> List[Draft]:
        with self._db() as db:
            rows = db.execute("SELECT data_json FROM drafts ORDER BY created_at DESC").fetchall()
        return [Draft(DraftData.model_validate_json(r["data_json"])) for r in rows]

    def draft_source_bytes(self, draft_id: str) -> bytes:
        with self._db() as db:
            row = db.execute("SELECT source_blob FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if row is None:
            raise NotFoundError(draft_id)
        return bytes(row["source_blob"])

    def delete_draft(self, draft_id: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM drafts WHERE id=?", (draft_id,))
            db.execute("DELETE FROM figures WHERE owner_kind='draft' AND owner_id=?", (draft_id,))

    # ------------------------------------------------------------ figures
    def figure_png(self, owner_kind: str, owner_id: str, key: str) -> bytes:
        with self._db() as db:
            row = db.execute("SELECT png FROM figures WHERE owner_kind=? AND owner_id=? AND figure_key=?",
                             (owner_kind, owner_id, key)).fetchone()
        if row is None:
            raise NotFoundError(key)
        return bytes(row["png"])

    def figures_of(self, owner_kind: str, owner_id: str) -> Dict[str, bytes]:
        with self._db() as db:
            rows = db.execute("SELECT figure_key, png FROM figures WHERE owner_kind=? AND owner_id=?", (owner_kind, owner_id)).fetchall()
        return {r["figure_key"]: bytes(r["png"]) for r in rows}

    # ------------------------------------------------------------ packs
    def insert_pack(self, pack: Pack, source: bytes, figures: Dict[str, bytes]) -> None:
        c = pack.content
        with self._db() as db:
            db.execute("INSERT INTO packs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                pack.id, pack.name, pack.created_at, pack.validated_at, pack.source.filename, pack.source.sha256, source,
                c.metadata.code, c.metadata.title, len(c.principles), len(c.definitions), json.dumps(pack.reviewers),
                c.model_dump_json(), pack.content_sha256))
            for key, png in figures.items():
                db.execute("INSERT INTO figures VALUES (?,?,?,?)", ("pack", pack.id, key, png))

    def load_pack(self, pack_id: str) -> Pack:
        with self._db() as db:
            row = db.execute("SELECT * FROM packs WHERE id=?", (pack_id,)).fetchone()
        if row is None:
            raise NotFoundError(pack_id)
        return Pack.model_validate({
            "id": row["id"], "name": row["name"], "created_at": row["created_at"], "validated_at": row["validated_at"],
            "source": json.loads(row["content_json"])["source"], "reviewers": json.loads(row["reviewers_json"]),
            "content": json.loads(row["content_json"]), "content_sha256": row["content_sha256"],
        })

    def list_packs(self) -> List[PackSummary]:
        with self._db() as db:
            rows = db.execute("SELECT id, name, created_at, validated_at, source_filename, code, title, principle_count, "
                              "definition_count, content_sha256 FROM packs ORDER BY created_at DESC, rowid DESC").fetchall()
        return [PackSummary(**dict(r)) for r in rows]

    def pack_source_bytes(self, pack_id: str) -> bytes:
        with self._db() as db:
            row = db.execute("SELECT source_blob FROM packs WHERE id=?", (pack_id,)).fetchone()
        if row is None:
            raise NotFoundError(pack_id)
        return bytes(row["source_blob"])

    # ------------------------------------------------------------ evaluations & reports
    def save_evaluation(self, evaluation: Evaluation) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO evaluations VALUES (?,?,?,?)",
                       (evaluation.id, evaluation.pack_id, evaluation.created_at, evaluation.model_dump_json()))

    def load_evaluation(self, evaluation_id: str) -> Evaluation:
        with self._db() as db:
            row = db.execute("SELECT data_json FROM evaluations WHERE id=?", (evaluation_id,)).fetchone()
        if row is None:
            raise NotFoundError(evaluation_id)
        return Evaluation.model_validate_json(row["data_json"])

    def save_report(self, report: Report, document: bytes) -> None:
        with self._db() as db:
            db.execute("INSERT INTO reports VALUES (?,?,?,?,?,?,?,?)", (
                report.id, report.evaluation_id, report.pack.id, report.created_at, report.document.filename,
                report.document.sha256, document, report.model_dump_json()))

    def load_report(self, report_id: str) -> Report:
        with self._db() as db:
            row = db.execute("SELECT report_json FROM reports WHERE id=?", (report_id,)).fetchone()
        if row is None:
            raise NotFoundError(report_id)
        return Report.model_validate_json(row["report_json"])

    def report_document_bytes(self, report_id: str) -> bytes:
        with self._db() as db:
            row = db.execute("SELECT document_blob FROM reports WHERE id=?", (report_id,)).fetchone()
        if row is None:
            raise NotFoundError(report_id)
        return bytes(row["document_blob"])

    def list_reports(self, pack_id: Optional[str] = None) -> List[Report]:
        with self._db() as db:
            if pack_id:
                rows = db.execute("SELECT report_json FROM reports WHERE pack_id=? ORDER BY created_at DESC, rowid DESC", (pack_id,)).fetchall()
            else:
                rows = db.execute("SELECT report_json FROM reports ORDER BY created_at DESC, rowid DESC").fetchall()
        return [Report.model_validate_json(r["report_json"]) for r in rows]
