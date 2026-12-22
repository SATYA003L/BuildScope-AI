from buildscope.takeoff import build_estimate, TakeoffReview
from buildscope.id_review import resolve
from buildscope.models import Chunk
from buildscope.estimate_store import Estimates
from buildscope.storage import Store
from buildscope.exports import estimate_csv,totals
from buildscope.agent import run_agent
from buildscope.providers import ModelError
from unittest.mock import Mock
from decimal import Decimal
import pytest

def inputs(length=1800,other="FO3",rate=5000):
    return [Chunk(id="d:1:"+str(i),document_id="d",page=1,source=src,text=f"Element: {label}\nWork: concrete\nCount: 1\nLength: {n}\nWidth: 1300\nDepth: 300\nDimension unit: mm") for i,(src,label,n) in enumerate([("ocr","FO3" if other=="FO3" else other,length),("vision","F03",1800)])]+[Chunk(id="r:1:0",document_id="r",page=1,source="table",text=f"Work | Unit | Rate | Currency\nconcrete | m3 | {rate} | INR")]

def calc(**kw):
    return build_estimate(inputs(**kw),Mock(enabled=False))

def test_review_and_export(tmp_path):
    result=calc()
    store=Estimates(Store(tmp_path))
    ids=store.save(result["rows"])
    assert all(r["amount"] is None for r in result["rows"])
    decision=TakeoffReview(action="approve",reviewer="AB",note="Checked",expected_version=1)
    with pytest.raises(ValueError): store.review(ids[0],decision)
    key=result["rows"][0]["id_check"]["key"]
    fixed=resolve(result,{key:("F03","AB")})
    r,=fixed["rows"]
    assert r["element"]=="F03" and Decimal(r["quantity"])==Decimal(".702")
    assert r["amount"]=="3510.00" and len(r["alternative_evidence"])==3
    new,=store.save([r])
    assert totals(store.get([new]))=={}
    store.review(new,decision)
    assert totals(store.get([new]))=={"INR":Decimal(3510)}
    assert len(estimate_csv(store.get([new])).splitlines())==2

def test_distinct():
    result=calc()
    rows=resolve(result,{result["rows"][0]["id_check"]["key"]:(None,"AB")})["rows"]
    assert len(rows)==2 and all(r["amount"]=="3510.00" for r in rows)
    assert len(calc(other="F04")["rows"])==2

def test_changed_evidence():
    key=calc()["rows"][0]["id_check"]["key"]
    rows=resolve(calc(rate=6000),{key:("F03","AB")})["rows"]
    assert all(r["amount"] is None for r in rows)
    assert all("id_check" not in r and r["amount"] is None for r in calc(length=1900)["rows"])

def test_agent_429():
    provider=Mock(enabled=True)
    provider.structured.side_effect=ModelError("HTTP 429")
    result=run_agent("Calculate the concrete quantity and total cost",inputs(),provider,None)
    key=calc()["rows"][0]["id_check"]["key"]
    row,=resolve(result["results"]["calculate_estimate"],{key:("F03","AB")})["rows"]
    assert row["amount"]=="3510.00"
    assert provider.structured.call_count==1
