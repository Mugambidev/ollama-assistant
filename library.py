"""Saved documents: split into passages, embedded once, then searched for each question."""
import hashlib
import os
import sqlite3
import uuid
from contextlib import closing

import numpy as np
from llama_index.core import SimpleDirectoryReader
from llama_index.core.node_parser import SentenceSplitter

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    embed_model TEXT NOT NULL,
    added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (sha256, embed_model)
);
CREATE TABLE IF NOT EXISTS passages (
    id INTEGER PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page TEXT,
    text TEXT NOT NULL,
    embedding BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS passages_document ON passages(document_id);
"""


class UnreadableDocument(Exception):
    """A document that can't be added, with a message that can be shown to the user."""


def read_passages(path):
    try:
        pages = SimpleDirectoryReader(input_files=[path], raise_on_error=True).load_data()
    except Exception as error:
        raise UnreadableDocument("That file could not be read. Try a PDF, DOCX, TXT or Markdown file.") from error
    passages = []
    for page in pages:
        for text in SentenceSplitter(chunk_size=400, chunk_overlap=50).split_text(page.text):
            if text.strip():
                passages.append((page.metadata.get("page_label"), text))
    if not passages:
        raise UnreadableDocument("No text was found. Scanned documents need text recognition first.")
    return passages


def normalise(vectors):
    vectors = np.asarray(vectors, dtype=np.float32)
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-9)


class Library:
    def __init__(self, folder, embed_model, embed):
        """`embed(texts, is_query)` returns one vector for each text."""
        os.makedirs(folder, exist_ok=True)
        self.path = os.path.join(folder, "library.db")
        self.embed_model = embed_model
        self.embed = embed
        with closing(self.connect()) as db:
            db.executescript(SCHEMA)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def list(self):
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT id, name, added_at, embed_model FROM documents ORDER BY name COLLATE NOCASE, added_at"
            ).fetchall()
        # Vectors from different models can't be compared, so those documents must be added again
        return [
            {"id": r["id"], "name": r["name"], "added_at": r["added_at"], "usable": r["embed_model"] == self.embed_model}
            for r in rows
        ]

    def add(self, name, path):
        """Return the document, and whether it is new."""
        with open(path, "rb") as file:
            sha256 = hashlib.file_digest(file, "sha256").hexdigest()
        existing = self._find(sha256)
        if existing:
            return existing, False

        passages = read_passages(path)
        vectors = normalise(self.embed([text for _, text in passages], is_query=False))
        document_id = uuid.uuid4().hex
        try:
            with closing(self.connect()) as db, db:
                db.execute(
                    "INSERT INTO documents (id, name, sha256, embed_model) VALUES (?, ?, ?, ?)",
                    (document_id, name, sha256, self.embed_model),
                )
                db.executemany(
                    "INSERT INTO passages (document_id, page, text, embedding) VALUES (?, ?, ?, ?)",
                    [(document_id, page, text, vector.tobytes()) for (page, text), vector in zip(passages, vectors)],
                )
        except sqlite3.IntegrityError:
            # The same file was added by another request in the meantime
            existing = self._find(sha256)
            if existing:
                return existing, False
            raise
        return {"id": document_id, "name": name}, True

    def _find(self, sha256):
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT id, name FROM documents WHERE sha256 = ? AND embed_model = ?", (sha256, self.embed_model)
            ).fetchone()
        return dict(row) if row else None

    def remove(self, document_id):
        with closing(self.connect()) as db, db:
            return db.execute("DELETE FROM documents WHERE id = ?", (document_id,)).rowcount > 0

    def search(self, queries, document_ids, limit):
        """Return the passages closest to any of the queries, best first."""
        marks = ",".join("?" * len(document_ids))
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT d.name, p.page, p.text, p.embedding FROM passages p JOIN documents d ON d.id = p.document_id "
                f"WHERE d.embed_model = ? AND d.id IN ({marks}) ORDER BY p.id",
                (self.embed_model, *document_ids),
            ).fetchall()
        if not rows:
            return []
        vectors = np.stack([np.frombuffer(row["embedding"], dtype=np.float32) for row in rows])
        scores = (vectors @ normalise(self.embed(queries, is_query=True)).T).max(axis=1)
        best = np.argsort(-scores, kind="stable")[:limit]
        return [{"document": rows[i]["name"], "page": rows[i]["page"], "text": rows[i]["text"]} for i in best]
