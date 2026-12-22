import unittest, tempfile, os
from unittest.mock import patch
from fastapi.testclient import TestClient
from buildscope import api
from buildscope.models import Claim,Citation
from buildscope.verification import verify_claim

class Workflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.scope=patch.multiple(api,store=api.Store(api.Path(tmp.name)),password="test",provider=api.Provider(api.Settings(provider="demo")),retriever=api.Retriever(api.Settings(embedder="hash")))
        self.scope.start()
        self.addCleanup(self.scope.stop)
        self.c=TestClient(api.app,headers={"X-BuildScope":"1","Authorization":"Basic cmV2aWV3ZXI6dGVzdA=="})
    def test_public(self):
        c=TestClient(api.app)
        for url in ["/","/health","/sample","/demo-page/1"]:
            self.assertEqual(c.get(url).status_code,200)
        for url in ["/workspace","/approved.csv","/pages/abc/1","/audit/a"]:
            self.assertEqual(c.get(url).status_code,401)
        self.assertEqual(len(c.post("/demo",json={"question":"curing period"}).json()["items"]),3)
    def test_review(self):
        c=self.c
        def upload():return c.post("/upload",files={"file":("sample.pdf",c.get("/sample").content)}).json()
        d=upload()
        self.assertTrue(upload()["duplicate"])
        rows=c.post("/extract",json={"document_ids":[d["id"]]}).json()["items"]
        self.assertEqual(len(rows),3)
        def approve(row):
            return c.post("/review/"+row["id"],json=dict(action="approve",reviewer="tester",note="checked",expected_version=1)).status_code
        self.assertEqual(approve(rows[2]),422)
        self.assertEqual(approve(rows[0]),200)
        self.assertEqual(approve(rows[0]),409)
        self.assertEqual(len(c.get("/audit/"+rows[0]["id"]).json()),1)
        result=c.get("/approved.csv").text
        self.assertIn("Excavation",result)
        self.assertNotIn("Masonry",result)
    def test_citation(self):
        x=api.fixture()[1].chunks()[0]
        claim=Claim(text="99999",citations=[Citation(chunk_id=x.id,quote=x.text)])
        self.assertIsNone(verify_claim(claim,{x.id:x})[0])
    def test_vision(self):
        from dataclasses import replace
        with patch.object(api,"cfg",replace(api.cfg,ocr_enabled=False,vision_mode="auto")),patch.object(api.Provider,"enabled",True),patch.object(api.Provider,"vision",return_value="Description | Qty | Unit\nSteel | 5 | kg"):
            r=self.c.post("/upload",files={"file":("scan.png",self.c.get("/demo-page/1").content)})
            self.assertEqual(r.status_code,200)
            self.assertEqual(api.store.chunks()[0].source,"vision")
