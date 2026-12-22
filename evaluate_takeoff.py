"""Independent synthetic answer key. Measures deterministic run, not live vision accuracy."""
import json,tempfile,time,os,sys
from contextlib import redirect_stdout
from pathlib import Path
from decimal import Decimal
from dataclasses import replace
from buildscope.config import Settings
from buildscope.storage import Store
from buildscope.ingestion import ingest
from buildscope.providers import Provider
from buildscope.takeoff import build_estimate
from buildscope.qa import answer
from buildscope.retrieval import Retriever

P=Path(__file__).resolve().parent
labels=json.loads((P/"evaluation/takeoff_cases.json").read_text())
# Explicitly separate offline benchmark from external model experiments.
cfg=Settings() if os.getenv("BUILDSCOPE_EVAL_LIVE")=="1" else replace(Settings(),provider="demo",embedder="hash",vision_mode="off")
results=[]
with tempfile.TemporaryDirectory() as folder:
    db=Store(Path(folder)); provider=Provider(cfg); retriever=Retriever(cfg)
    for scenario in labels:
        ids=[]; started=time.perf_counter()
        for f in scenario["files"]:
            path=P/"buildscope"/"static"/f
            with redirect_stdout(sys.stderr):
                ids.append(ingest(path.read_bytes(),f,db,cfg,provider)["id"])
        chunks=db.chunks(ids)
        start_calc=time.perf_counter()
        r=build_estimate(chunks,provider)
        calc_ms=round((time.perf_counter()-start_calc)*1000,2)
        expectations=scenario["expected"]
        rows={p["element"]:p for p in r["rows"]}
        matched=sum(1 for k,v in expectations.items() if k in rows and rows[k]["quantity"] is not None and rows[k]["amount"] is not None and Decimal(rows[k]["quantity"])==Decimal(v["quantity"]) and Decimal(rows[k]["amount"])==Decimal(v["amount"]) and v["unit"]==rows[k]["unit"])
        citations=sum(1 for p in rows.values() if len({c["chunk_id"].split(":")[0] for c in p["citations"]})==2)
        results.append({"case":scenario["name"],"expected_rows":len(expectations),"returned_rows":len(rows),"exact_quantity_unit_amount_matches":matched,"rows_with_cross_document_citations":citations,"calculation_ms":calc_ms,"ingestion_and_calculation_ms":round((time.perf_counter()-started)*1000,2)})
report={"provider":cfg.provider,"embedder":cfg.embedder,"dataset":"synthetic labeled sample drawings and rates","cases":results}
print(json.dumps(report,indent=2))
if any(r["returned_rows"]!=r["expected_rows"] or r["exact_quantity_unit_amount_matches"]!=r["expected_rows"] or r["rows_with_cross_document_citations"]!=r["expected_rows"] for r in results):
    raise SystemExit("Evaluation mismatch")
