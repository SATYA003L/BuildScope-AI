from pathlib import Path
from unittest.mock import Mock
from buildscope.retrieval import Retriever
from buildscope.qa import answer
from buildscope.agent import run_agent
from buildscope.config import Settings
from buildscope.models import Chunk
from streamlit.testing.v1 import AppTest
import pytest
def data():
    return [Chunk(id=f"d:1:{i}",document_id="d",page=1,source=s,text=f"Element: {n}\nWork: concrete\nCount: 1\nLength: 1800\nWidth: 1300\nDepth: 300\nDimension unit: mm\nAll labels apply to F03 only.") for i,(s,n) in enumerate([("ocr","FO3"),("vision","F03")])]
@pytest.mark.parametrize("element",["F1","F2","F3","CF1","CF2","F030","FO3"])
def test_mismatch(element):
    model=Mock(enabled=True)
    q=f"What are the length, width and depth of footing {element} according to the footing schedule?"
    for result in (answer(q,data(),None,model),run_agent(q,data(),model,None)["results"]["search_documents"]):
        assert result["status"]=="abstained" and not result["claims"]
    model.structured.assert_not_called()
def test_matching():
    for q in ["What are the dimensions of F03?", "What are the footing dimensions?"]:
        r=answer(q,data(),None,Mock(enabled=True))
        assert len(r["claims"])==1 and "Element: F03" in r["claims"][0]["text"]
        assert r["claims"][0]["citations"][0]["review_required"]
def test_public():
    app=AppTest.from_file(str(Path(__file__).parents[1]/"public_demo.py"),default_timeout=60).run()
    def click(label): next(b for b in app.button if b.label==label).click().run()
    click("Generate estimate")
    assert not app.exception
    assert any(m.label=="Draft priced subtotal" and m.value=="INR 3,510.00" for m in app.metric)
    click("Find cited answer")
    assert any("1,800" in t.value for t in app.text)
    next(t for t in app.text_input if t.label=="Question or task").set_value("What is the depth of F1?")
    click("Find cited answer")
    assert any("No verified labeled measurement" in i.value for i in app.info)
    assert not any("1,800" in t.value for t in app.text)
    assert not app.get("file_uploader")

def test_unpriced_scope_still_blocks_cost():
    from buildscope.takeoff import build_estimate
    r,=build_estimate(data(),Mock(enabled=False))["rows"]
    assert r["amount"] is None and any(f.startswith("BLOCK: no explicit matching rate") for f in r["flags"])

def test_bare_footing_id():
    assert answer("Tell me about F1",data(),None,Mock(enabled=True))["status"]=="abstained"
