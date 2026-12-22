from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock
import pytest
from buildscope.models import Chunk
from buildscope.takeoff import build_estimate
from buildscope.agent import run_agent
from buildscope.providers import ModelError
from buildscope.storage import Store
from buildscope.config import Settings
from buildscope.ingestion import ingest
from buildscope.ocr import available
from buildscope.estimate_store import Estimates
from buildscope.exports import totals, estimate_csv
from buildscope.takeoff import TakeoffReview

def sample(id="B07",length=1800):
    return [Chunk(id="d:1:"+str(i),document_id="d",page=1,source=src,text=f"Element: {name}\nWork: concrete\nCount: 1\nLength: {n}\nWidth: 1300\nDepth: 300\nDimension unit: mm"+(f"\nAll labels apply to {id} only." if i==0 else "")) for i,(src,name,n) in enumerate([("ocr",id.replace("0","O"),length),("vision",id,1800)])]+[Chunk(id="r:1:0",document_id="r",page=1,source="table",text="Work | Unit | Rate | Currency\nconcrete | m3 | 5000 | INR")]

def test_scope(tmp_path):
    rows=build_estimate(sample(),Mock(enabled=False))["rows"]
    r,=rows
    assert r["element"]=="B07" and r["amount"]=="3510.00" and r["id_resolution"]["method"]=="explicit page scope"
    assert "BO7" in str(r["alternative_evidence"])
    store=Estimates(Store(tmp_path)); ids=store.save(rows)
    assert totals(store.get(ids))=={}
    store.review(ids[0],TakeoffReview(action="approve",reviewer="AB",note="Checked",expected_version=1))
    assert totals(store.get(ids))=={"INR":Decimal(3510)}
    assert len(estimate_csv(store.get(ids)).splitlines())==2

@pytest.mark.parametrize("case",["different_lengths","other_page","contradiction","same_channel","rate_conflict"])
def test_ambiguous(case):
    c=sample(length=1900 if case=="different_lengths" else 1800)
    if case=="other_page": c[1].page=2
    if case=="contradiction": c[1].text+="\nAll labels apply to BO7 only."
    if case=="same_channel": c[1].source="ocr"
    if case=="rate_conflict": c.append(c[-1].model_copy(update={"id":"r:1:1","text":c[-1].text.replace("5000","6500")}))
    rows=build_estimate(c,Mock(enabled=False))["rows"]
    assert len(rows)==2 and all(r["amount"] is None for r in rows)

@pytest.mark.skipif(not available(),reason="Requires Tesseract")
@pytest.mark.parametrize("vision",[True,False])
def test_uploaded_scan_and_agent(tmp_path,vision):
    db=Store(tmp_path)
    cfg=Settings(provider="demo",ocr_enabled=True,vision_mode="auto")
    api=Mock(enabled=True)
    api.structured.side_effect=ModelError("HTTP 429")
    if vision: api.vision.return_value=sample("F03")[1].text
    else: api.vision.side_effect=ModelError("HTTP 429")
    for name in ["drawing_detail_scan.png","rates.pdf"]:
        ingest((Path(__file__).parents[1]/"buildscope"/"static"/name).read_bytes(),name,db,cfg,api)
    rows=build_estimate(db.chunks(),api)["rows"]
    row,=rows
    assert row["element"]=="F03" and Decimal(row["quantity"])==Decimal(".702") and row["amount"]=="3510.00"
    assert api.structured.call_count==0
    result=run_agent("Calculate the concrete quantity and total cost",db.chunks(),api,None)
    assert result["results"]["calculate_estimate"]["rows"]==rows
