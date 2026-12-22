import csv, io
from decimal import Decimal
from collections import defaultdict

def safe(value):
    s="" if value is None else str(value)
    return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s

def estimate_csv(records):
    fields=["element","work","quantity","unit","rate","currency","amount","formula"]
    out=io.StringIO();w=csv.writer(out)
    w.writerow([*fields,"review_version","evidence_chunk_ids"])
    for row in records:
        if row["status"]!="approved":continue
        payload=row["payload"]
        w.writerow([*(safe(payload[x]) for x in fields),row["version"]," ".join(c["chunk_id"] for c in payload["citations"])])
    return out.getvalue()

def totals(records,approved_only=True):
    values=defaultdict(Decimal)
    for r in records:
        if approved_only and r["status"]!="approved":continue
        p=r["payload"]
        if p["amount"] is not None and p["currency"]:values[p["currency"]]+=Decimal(p["amount"])
    return dict(values)

def boq_csv(records):
    fields=["description","quantity","unit","rate","currency","amount"]
    out=io.StringIO();w=csv.writer(out)
    w.writerow([*fields,"review_version","evidence_chunk_ids"])
    for row in records:
        if row["status"]!="approved":continue
        payload=row["payload"]
        w.writerow([*(safe(payload[x]) for x in fields),row["version"]," ".join(c["chunk_id"] for c in payload["citations"])])
    return out.getvalue()
