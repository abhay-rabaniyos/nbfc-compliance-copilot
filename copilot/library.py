"""Persist uploaded documents and feedback entirely on this machine."""
from base64 import b64decode
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from pdfplumber.utils.exceptions import PdfminerException
from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError

from .ingest import LOCAL, Passage, document_passages
from .tracing import redact

UPLOAD_LIMIT = 25 * 1024 * 1024


def field(payload, name, maximum, required=True):
    value = payload.get(name, "")
    if not isinstance(value, str) or len(value.strip()) > maximum or (required and not value.strip()):
        raise ValueError(f"Enter a valid {name.replace('_', ' ')} (up to {maximum} characters).")
    return value.strip()


class Library:
    def __init__(self, path=LOCAL / "library.sqlite"):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY, digest TEXT UNIQUE NOT NULL, filename TEXT NOT NULL,
                    metadata TEXT NOT NULL, content BLOB NOT NULL, passages TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS answers (
                    id TEXT PRIMARY KEY, sources TEXT NOT NULL,
                    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS feedback (
                    answer_id TEXT PRIMARY KEY REFERENCES answers(id), rating TEXT NOT NULL,
                    comment TEXT NOT NULL, updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS traces (
                    answer_id TEXT PRIMARY KEY REFERENCES answers(id), detail TEXT NOT NULL
                );
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def parse(self, filename, content, metadata):
        with TemporaryDirectory(dir=self.path.parent) as directory:
            path = Path(directory) / ("source" + Path(filename).suffix.lower())
            path.write_bytes(content)
            try:
                passages = list(document_passages(path, metadata))
            except (BadZipFile, PdfminerException, PackageNotFoundError, XMLSyntaxError,
                    OSError, RuntimeError, ValueError, KeyError) as error:
                raise ValueError("The file could not be indexed. Check the format and local OCR setup.") from error
        if not passages:
            raise ValueError("No indexable text was found.")
        return json.dumps([asdict(passage) for passage in passages])

    def upload(self, payload):
        filename = Path(field(payload, "filename", 200)).name
        suffix = Path(filename).suffix.lower()
        if suffix not in {".pdf", ".docx", ".html"}:
            raise ValueError("Choose a PDF, DOCX, or HTML file.")
        metadata = {key: field(payload, key, limit) for key, limit in (
            ("title", 200), ("issuer", 120), ("version", 40), ("effective_date", 10)
        )}
        kind = payload.get("document_type", "internal policy")
        if kind not in ("internal policy", "SOP", "regulation"):
            raise ValueError("Choose a document type.")
        metadata["document_type"] = kind
        try:
            if date.fromisoformat(metadata["effective_date"]).isoformat() != metadata["effective_date"]:
                raise ValueError
        except ValueError as error:
            raise ValueError("Use YYYY-MM-DD for the effective date.") from error
        content = b64decode(field(payload, "content", 4 * ((UPLOAD_LIMIT + 2) // 3)), validate=True)
        if not 0 < len(content) <= UPLOAD_LIMIT:
            raise ValueError("Choose a file up to 25 MiB.")
        if (suffix == ".pdf" and not content.startswith(b"%PDF-")) or (
            suffix == ".docx" and not content.startswith(b"PK")
        ):
            raise ValueError("The file content does not match its extension.")
        if suffix == ".docx":
            try:
                with ZipFile(BytesIO(content)) as archive:
                    if sum(item.file_size for item in archive.infolist()) > 100 * 1024 * 1024:
                        raise ValueError("The expanded DOCX exceeds 100 MiB.")
            except BadZipFile as error:
                raise ValueError("The DOCX file is invalid.") from error
        digest = hashlib.sha256(content).hexdigest()
        with self.connection() as db:
            if db.execute("SELECT 1 FROM documents WHERE digest = ?", (digest,)).fetchone():
                raise ValueError("This file is already in the library. Re-index or restore it from Documents.")
        metadata.update(id="upload-" + uuid4().hex, status="active")
        passages = self.parse(filename, content, metadata)
        with self.connection() as db:
            try:
                db.execute(
                    "INSERT INTO documents (id,digest,filename,metadata,content,passages) VALUES (?,?,?,?,?,?)",
                    (metadata["id"], digest, filename, json.dumps(metadata), content, passages),
                )
            except sqlite3.IntegrityError as error:
                raise ValueError("This file is already in the library.") from error
        return metadata["id"]

    def documents(self):
        with self.connection() as db:
            rows = db.execute("SELECT filename,metadata,passages,active FROM documents ORDER BY rowid DESC").fetchall()
        return [{**json.loads(row["metadata"]), "filename": row["filename"],
                 "chunks": len(json.loads(row["passages"])),
                 "status": "ready" if row["active"] else "retired"} for row in rows]

    def passages(self):
        with self.connection() as db:
            rows = db.execute("SELECT passages FROM documents WHERE active = 1").fetchall()
        return [Passage(**passage) for row in rows for passage in json.loads(row["passages"])]

    def manage(self, document_id, action):
        if not isinstance(document_id, str) or not isinstance(action, str):
            raise ValueError("Choose an uploaded document and an action.")
        if action == "reindex":
            with self.connection() as db:
                row = db.execute("SELECT filename,content,metadata FROM documents WHERE id = ?",
                                 (document_id,)).fetchone()
            if row is None:
                raise ValueError("Uploaded document not found.")
            passages = self.parse(row["filename"], row["content"], json.loads(row["metadata"]))
            with self.connection() as db:
                db.execute("UPDATE documents SET passages = ? WHERE id = ?", (passages, document_id))
            return
        if action not in {"retire", "restore"}:
            raise ValueError("Unknown document action.")
        with self.connection() as db:
            updated = db.execute("UPDATE documents SET active = ? WHERE id = ?",
                                 (action == "restore", document_id))
            if updated.rowcount != 1:
                raise ValueError("Uploaded document not found.")

    def record_answer(self, citations, trace=None):
        answer_id = uuid4().hex
        sources = [{key: citation[key] for key in ("id", "document", "page", "section")}
                   for citation in citations]
        with self.connection() as db:
            db.execute("INSERT INTO answers (id,sources) VALUES (?,?)",
                       (answer_id, json.dumps(redact(sources))))
            if trace is not None:
                db.execute("INSERT INTO traces VALUES (?,?)", (answer_id, json.dumps(redact(trace))))
        return answer_id

    def trace(self, answer_id):
        with self.connection() as db:
            row = db.execute("SELECT detail FROM traces WHERE answer_id = ?", (answer_id,)).fetchone()
        return json.loads(row["detail"]) if row else None

    def rate(self, payload):
        answer_id = field(payload, "answer_id", 32)
        rating = field(payload, "rating", 10)
        comment = field(payload, "comment", 1000, required=False)
        if rating not in {"helpful", "unhelpful"}:
            raise ValueError("Choose Helpful or Needs work.")
        with self.connection() as db:
            if db.execute("SELECT 1 FROM answers WHERE id = ?", (answer_id,)).fetchone() is None:
                raise ValueError("This answer could not be found.")
            db.execute("""
                INSERT INTO feedback (answer_id,rating,comment) VALUES (?,?,?)
                ON CONFLICT(answer_id) DO UPDATE SET rating=excluded.rating,
                    comment=excluded.comment, updated=CURRENT_TIMESTAMP
            """, (answer_id, rating, redact(comment)))

    def feedback(self):
        with self.connection() as db:
            rows = db.execute("""
                SELECT feedback.*, answers.sources FROM feedback
                JOIN answers ON answers.id = feedback.answer_id ORDER BY updated DESC
            """).fetchall()
        return [{**dict(row), "sources": json.loads(row["sources"])} for row in rows]
