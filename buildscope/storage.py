"""SQLite persistence and immutable evidence, with transactional review audit."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

from .models import Chunk, ReviewPatch

def now():
    return datetime.now(timezone.utc).isoformat()

class Conflict(Exception):
    pass

class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.images = self.root / "pages"
        self.images.mkdir(exist_ok=True)
        self.db = self.root / "buildscope.sqlite"
        with self.connect() as c:
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS documents(
                id TEXT PRIMARY KEY, name TEXT NOT NULL, digest TEXT UNIQUE NOT NULL,
                pages INTEGER NOT NULL, warnings TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS chunks(
                id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
                page INTEGER NOT NULL, source TEXT NOT NULL, text TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(document_id,page);
            CREATE TABLE IF NOT EXISTS items(
                id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, payload TEXT NOT NULL,
                status TEXT NOT NULL, version INTEGER NOT NULL, flags TEXT NOT NULL,
                created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS audit(
                id INTEGER PRIMARY KEY AUTOINCREMENT, item_id TEXT REFERENCES items(id),
                reviewer TEXT NOT NULL, action TEXT NOT NULL, note TEXT NOT NULL,
                before_json TEXT NOT NULL, after_json TEXT NOT NULL, created_at TEXT NOT NULL);
            """)
    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.db, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()
    def find_document(self, digest):
        with self.connect() as c:
            r = c.execute("SELECT * FROM documents WHERE digest=?", (digest,)).fetchone()
            return self._document(r) if r else None
    @staticmethod
    def _document(r):
        return {**dict(r), "warnings": json.loads(r["warnings"])}
    def documents(self):
        with self.connect() as c:
            return [self._document(r) for r in c.execute("SELECT * FROM documents ORDER BY created_at DESC")]
    def document(self, doc_id):
        with self.connect() as c:
            r = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
            return self._document(r) if r else None
    def add_document(self, doc, chunks, max_documents, max_chunks):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT COUNT(*) FROM documents").fetchone()[0] >= max_documents:
                raise ValueError("Document limit reached")
            if c.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] + len(chunks) > max_chunks:
                raise ValueError("Index chunk limit reached")
            c.execute("INSERT INTO documents VALUES(?,?,?,?,?,?)", (
                doc["id"], doc["name"], doc["digest"], doc["pages"], json.dumps(doc["warnings"]), now()))
            c.executemany("INSERT INTO chunks VALUES(?,?,?,?,?)",
                [(x.id,x.document_id,x.page,x.source,x.text) for x in chunks])
    def chunks(self, ids=()):
        query = "SELECT * FROM chunks"
        args = tuple(ids)
        if args:
            query += " WHERE document_id IN (" + ",".join("?" for _ in args) + ")"
        with self.connect() as c:
            return [Chunk(**dict(r)) for r in c.execute(query + " ORDER BY document_id,page,id", args)]
    def image_path(self, doc_id, page):
        doc = self.document(doc_id)
        if doc is None or not 1 <= page <= doc["pages"]:
            return None
        path = self.images / doc_id / f"{page}.png"
        return path if path.is_file() else None
    @staticmethod
    def item_dict(row):
        return {**dict(row), "payload": json.loads(row["payload"]), "flags": json.loads(row["flags"])}
    def list_items(self):
        with self.connect() as c:
            return [self.item_dict(r) for r in c.execute("SELECT * FROM items ORDER BY created_at,id")]
    def add_item(self, draft, flags, fingerprint):
        with self.connect() as c:
            c.execute("INSERT OR IGNORE INTO items VALUES(?,?,?,?,?,?,?)",
                (uuid4().hex,fingerprint,draft.model_dump_json(),"pending",1,json.dumps(flags),now()))
            return self.item_dict(c.execute("SELECT * FROM items WHERE fingerprint=?", (fingerprint,)).fetchone())
    def review(self, item_id, patch: ReviewPatch, validate):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
            if row is None:
                raise KeyError(item_id)
            before = self.item_dict(row)
            if before["version"] != patch.expected_version:
                raise Conflict("Item changed; reload before reviewing")
            if patch.action == "revise":
                payload = patch.corrected.model_dump(mode="json")
                flags = validate(patch.corrected)
                status = "pending"
            else:
                payload, flags = before["payload"], before["flags"]
                status = {"approve":"approved","reject":"rejected"}[patch.action]
                if status == "approved" and any(f.startswith("BLOCK:") for f in flags):
                    raise ValueError("Resolve blocking validation issues before approval")
            c.execute("UPDATE items SET payload=?, flags=?, status=?,version=version+1 WHERE id=?",
                (json.dumps(payload),json.dumps(flags),status,item_id))
            after = self.item_dict(c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone())
            c.execute("INSERT INTO audit(item_id,reviewer,action,note,before_json,after_json,created_at) VALUES(?,?,?,?,?,?,?)",
                (item_id,patch.reviewer,patch.action,patch.note,json.dumps(before),json.dumps(after),now()))
            return after
    def audit(self,item_id):
        with self.connect() as c:
            return [{**dict(r),"before_json":json.loads(r["before_json"]),"after_json":json.loads(r["after_json"])}
                    for r in c.execute("SELECT * FROM audit WHERE item_id=? ORDER BY id",(item_id,))]
