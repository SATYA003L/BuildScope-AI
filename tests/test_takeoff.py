import tempfile,unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from buildscope.config import Settings
from buildscope.models import Chunk, Citation
from buildscope.providers import Provider
from buildscope.ingestion import ingest
from buildscope.storage import Store,Conflict
from buildscope.takeoff import build_estimate, TakeoffReview, Extracted, Measurement
from buildscope.estimate_store import Estimates
from buildscope.exports import estimate_csv,totals
from buildscope.agent import run_agent,Plan,ToolCall
from buildscope.retrieval import Retriever

SAMPLES=Path(__file__).resolve().parents[1]/"buildscope"/"static"
M_HEADER="Element | Work | Count | Length | Width | Depth | Dimension Unit"
R_HEADER="Work | Unit | Rate | Currency"
def chunk(key,text,source="table"):
    return Chunk(id=key,document_id="drawing",page=1,source=source,text=text)
def measurement(key,row,source="table"):
    return chunk(key,M_HEADER+"\n"+row,source)
def rate(key,row):
    return chunk(key,R_HEADER+"\n"+row)

class Takeoff(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Store(Path(tmp.name)); self.cfg=Settings(provider="demo",embedder="hash")
        self.provider=Provider(self.cfg)
        for name in ["drawing.pdf","rates.pdf"]:
            ingest((SAMPLES/name).read_bytes(),name,self.db,self.cfg,self.provider)
        self.chunks=self.db.chunks()
    def calculate(self,chunks=None):
        return build_estimate(self.chunks if chunks is None else chunks,self.provider)["rows"]
    def test_exact_amounts_and_citations(self):
        rows=self.calculate()
        self.assertEqual({x["element"]:Decimal(x["amount"]) for x in rows},{"C01":Decimal(7020),"E01":Decimal(2100),"M01":Decimal(16560),"P01":Decimal(4320)})
        for row in rows:
            self.assertEqual(len(row["citations"]),2)
            self.assertEqual(len({x["chunk_id"].split(":")[0] for x in row["citations"]}),2)
    def test_conflict_blocks(self):
        rows=self.calculate(self.chunks+[measurement("other","C01 | concrete | 4 | 1800 | 1300 | 300 | mm")])
        self.assertTrue(any("conflicting dimensions" in f for r in rows if r["element"]=="C01" for f in r["flags"]))
        rows=self.calculate(self.chunks+[rate("other","concrete | m3 | 6000 | INR")])
        self.assertTrue(any("conflicting rates" in f for r in rows if r["element"]=="C01" for f in r["flags"]))
    def test_missing_inputs(self):
        rows=self.calculate([measurement("a","X | concrete | 1 | 2 | 3 | - | m")])
        self.assertEqual(len(rows),1)
        self.assertIsNone(rows[0]["quantity"])
        self.assertTrue(any("Missing explicit depth" in f for f in rows[0]["flags"]))
        self.assertTrue(any("no explicit matching rate" in f for f in rows[0]["flags"]))
        self.assertEqual(self.calculate([measurement("a","X | concrete | - | 2 | 3 | 1 | m")]),[])
    def test_unit_mismatch(self):
        rows=self.calculate([measurement("a","X | concrete | 1 | 2 | 3 | 1 | m"),rate("b","concrete | m2 | 5000 | INR")])
        self.assertIsNone(rows[0]["amount"])
    def test_review_audit_stale_export(self):
        e=Estimates(self.db); ids=e.save(self.calculate())
        self.assertEqual(e.save(self.calculate()),ids)
        row=e.get(ids)[0]
        payload=TakeoffReview(action="approve",reviewer="test",note="checked drawing and rate",expected_version=1)
        e.review(row["id"],payload)
        self.assertEqual(len(e.history(row["id"])),1)
        with self.assertRaises(Conflict):e.review(row["id"],payload)
        records=e.get(ids)
        self.assertEqual(sum(totals(records).values()),Decimal(row["payload"]["amount"]))
        self.assertEqual(len(estimate_csv(records).splitlines()),2)
        blocked=e.save(self.calculate([measurement("a","X | concrete | 1 | 2 | 3 | 1 | m")]))[0]
        with self.assertRaises(ValueError):e.review(blocked,payload)
        changed=e.save(self.calculate(self.chunks+[measurement("new","C01 | concrete | 4 | 1800 | 1300 | 300 | mm")]))
        self.assertTrue(all(x["status"]=="pending" for x in e.get(changed)))
    def test_scan_requires_review(self):
        with patch.object(Provider,"enabled",True),patch.object(Provider,"vision",return_value=M_HEADER+"\nE02 | excavation | 1 | 2 | 1.5 | 1 | m"):
            source=ingest((SAMPLES/"drawing_scan.png").read_bytes(),"scan.png",self.db,self.cfg,self.provider)
        chunks=self.db.chunks([source["id"]])+[rate("b","excavation | m3 | 350 | INR")]
        rows=self.calculate(chunks)
        self.assertEqual(Decimal(rows[0]["amount"]),Decimal(1050))
        self.assertTrue(any("vision transcription" in f for f in rows[0]["flags"]))
    def test_model_unbound_observation(self):
        c=chunk("native","Concrete grade M25, no dimension schedule","native")
        fake=Measurement(element="fake",work="concrete",count=10,length=55,width=2,depth=3,dimension_unit="m",citation=Citation(chunk_id=c.id,quote=c.text))
        with patch.object(Provider,"enabled",True),patch.object(Provider,"structured",return_value=Extracted(measurements=[fake])):
            result=build_estimate([c],self.provider)
        self.assertEqual(result["rows"],[])
        self.assertTrue(any("Unbound" in w for w in result["warnings"]))
    def test_agent(self):
        r=run_agent("Generate cost estimate",self.chunks,self.provider,Retriever(self.cfg))
        self.assertEqual(len(r["results"]["calculate_estimate"]["rows"]),4)
        with patch.object(Provider,"enabled",True),patch.object(Provider,"structured",side_effect=[Plan(calls=[ToolCall(tool="calculate_estimate"),ToolCall(tool="calculate_estimate")]),Extracted(),Extracted()]):
            r=run_agent("Calculate estimate",self.chunks,self.provider,Retriever(self.cfg))
        self.assertEqual(len(r["results"]),1)
        self.assertEqual(r["trace"][0]["mode"],"model")
    def test_annotated_detail_without_table(self):
        d=ingest((SAMPLES/"drawing_detail.pdf").read_bytes(),"detail.pdf",self.db,self.cfg,self.provider)
        rates=[x for x in self.chunks if x.text.startswith("Work | Unit | Rate | Currency")]
        rows=self.calculate(self.db.chunks([d["id"]])+rates)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["element"],"F03")
        self.assertEqual(Decimal(rows[0]["amount"]),Decimal(3510))
    def test_ambiguous_mixed_units(self):
        c=chunk("a","Element: F1\nWork: concrete\nCount: 1\nLength: 3 m\nWidth: 200\nDepth: 300\nDimension unit: mm","native")
        self.assertEqual(self.calculate([c]),[])
