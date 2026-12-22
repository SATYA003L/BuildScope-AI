"""Persistent estimate snapshots and append-only audit with optimistic concurrency."""
import json, hashlib
from .storage import now, Conflict
from .takeoff import fingerprint

class Estimates:
    def __init__(self,store):
        self.store=store
        with store.connect() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS estimates (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL, status TEXT NOT NULL,
                version INTEGER NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS estimate_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT, estimate_id TEXT NOT NULL REFERENCES estimates(id),
                reviewer TEXT NOT NULL, note TEXT NOT NULL, action TEXT NOT NULL,
                previous TEXT NOT NULL, current TEXT NOT NULL, created_at TEXT NOT NULL
            );
            """)
    def save(self, rows):
        # The entire snapshot participates in identity: changing selected revisions/rates
        # invalidates earlier approvals and prevents reuse of old rows.
        snapshot=hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()
        ids=[]
        with self.store.connect() as c:
            for n,row in enumerate(rows):
                key=hashlib.sha256(f"{snapshot}:{n}:{fingerprint(row)}".encode()).hexdigest()
                c.execute("INSERT OR IGNORE INTO estimates VALUES(?,?,?,?,?)",
                          (key,json.dumps(row),"pending",1,now()))
                ids.append(key)
        return ids
    def get(self,ids):
        if not ids:return []
        with self.store.connect() as c:
            return [{**dict(r),"payload":json.loads(r["payload"])} for r in c.execute(
                "SELECT * FROM estimates WHERE id IN ("+",".join("?" for _ in ids)+") ORDER BY created_at,id",ids)]
    def review(self,key,request):
        if not request.reviewer.strip() or not request.note.strip(): raise ValueError("Name and reason required.")
        with self.store.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            r=c.execute("SELECT * FROM estimates WHERE id=?",(key,)).fetchone()
            if not r: raise KeyError(key)
            if r["version"]!=request.expected_version: raise Conflict("Review changed. Refresh.")
            if request.action=="approve" and any(s.startswith("BLOCK:") for s in json.loads(r["payload"])["flags"]):
                raise ValueError("Resolve blocking evidence issues before approval.")
            result="approved" if request.action=="approve" else "rejected"
            c.execute("UPDATE estimates SET status=?,version=version+1 WHERE id=?",(result,key))
            c.execute("INSERT INTO estimate_audit(estimate_id,reviewer,note,action,previous,current,created_at) VALUES(?,?,?,?,?,?,?)",
                      (key,request.reviewer,request.note,request.action,r["status"],result,now()))
    def history(self,key):
        with self.store.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM estimate_audit WHERE estimate_id=? ORDER BY id",(key,))]
