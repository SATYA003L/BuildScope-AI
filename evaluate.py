"""Run from the project root. Optional first argument is a labeled JSON file."""
import json,sys,tempfile
from pathlib import Path
from buildscope.api import Store, Settings, Provider, Retriever, ingest, answer, extract
cases=json.loads(Path(sys.argv[1] if len(sys.argv)>1 else "evaluation/cases.json").read_text())
cfg=Settings()
with tempfile.TemporaryDirectory() as tmp:
    db=Store(Path(tmp))
    model=Provider(cfg)
    engine=Retriever(cfg)
    pdf=Path(cases["document"])
    ingest(pdf.read_bytes(),pdf.name,db,cfg,model)
    chunks=db.chunks()
    hits=[];correct=[];latencies=[];abstain=[]
    for q,page,expected in cases["questions"]:
        a=answer(q,chunks,engine,model,3)
        latencies.append(a["latency_ms"])
        if page is None:
            abstain.append(a["status"]=="abstained")
            continue
        hits.append(any(r["chunk"]["page"]==page for r in a["retrieved"]))
        correct.append(any(expected.lower() in c["text"].lower() and any(s["page"]==page for s in c["citations"]) for c in a["claims"]))
    rows=extract(chunks,model,db)["items"]
    found={(r["payload"]["description"],str(r["payload"]["quantity"]),r["payload"]["unit"]) for r in rows}
    gold=set(map(tuple,cases["rows"]))
    def score(a):return sum(a)/len(a) if a else None
    print(json.dumps(dict(provider=cfg.provider,embedder=cfg.embedder,page_hit_at_3=score(hits),answer_match=score(correct),abstention=score(abstain),boq_precision=len(found&gold)/max(1,len(found)),boq_recall=len(found&gold)/max(1,len(gold)),query_ms=latencies),indent=2))
