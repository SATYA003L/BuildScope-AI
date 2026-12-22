import unittest
from pathlib import Path
from streamlit.testing.v1 import AppTest

class Dashboard(unittest.TestCase):
    def test_sample_generate_review_and_agent(self):
        path=Path(__file__).resolve().parents[1]/"dashboard.py"
        at=AppTest.from_file(str(path),default_timeout=30).run()
        self.assertFalse(at.exception)
        next(b for b in at.button if b.label=="Generate estimate").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(next(m.value for m in at.metric if m.label=="Calculated rows"),"4")
        next(x for x in at.text_input if x.label=="Decision reason").set_value("Checked drawing and schedule")
        next(x for x in at.checkbox if x.label.startswith("I compared")).check()
        next(b for b in at.button if b.label=="Approve").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(next(m.value for m in at.metric if m.label=="Approved rows"),"1")
        next(b for b in at.button if b.label=="Find cited answer").click().run()
        self.assertFalse(at.exception)
        self.assertTrue(any("14 days" in t.value for t in at.text))
        next(x for x in at.text_input if x.label=="Question or task").set_value("Calculate the cost estimate")
        next(b for b in at.button if b.label=="Run read-only agent").click().run()
        self.assertFalse(at.exception)
        next(b for b in at.button if b.label=="Send agent estimate to review").click().run()
        self.assertFalse(at.exception)

    def test_vision_answer_compact_diagnostics(self):
        app = '''
import dashboard
from buildscope.models import Chunk, Claim, Citation
from buildscope.verification import verify_claim
class DB:
    def document(self, doc): return {"name": "drawing_detail_scan.png"}
    def image_path(self, doc, page): return None
texts = [
    "Element | Work | Count | Length | Width | Depth | Dimension Unit\\nF03 | concrete | 1 | 1800 | 1300 | 300 | mm",
    "Length: 1800\\nWidth: 1300\\nElement: F03\\nWork: concrete\\nCount: 1\\nDepth: 300\\nDimension unit: mm",
]
claims = []
for i, text in enumerate(texts):
    c = Chunk(id=f"doc:1:{i}", document_id="doc", page=1, source="vision", text=text)
    claim, error = verify_claim(Claim(text=text, citations=[Citation(chunk_id=c.id, quote=text)]), {c.id:c})
    claims.append(claim)
dashboard.show_answer({"status":"evidence_found", "mode":"model + cited excerpt fallback",
    "latency_ms":1200, "reason":None, "claims":claims,
    "warnings":["Claim is not an exact evidence excerpt; semantic review required"]}, DB())
'''
        at = AppTest.from_string(app, default_timeout=30).run()
        self.assertFalse(at.exception)
        self.assertEqual(sum(t.value=="1,800 × 1,300 × 300 mm" for t in at.text), 1)
        self.assertEqual(len(at.warning), 0)
        self.assertTrue(any(
            "Source review required" in caption.value
            for caption in at.caption
        ))
        self.assertEqual(sum(e.label=="drawing_detail_scan.png • page 1" for e in at.expander), 1)
        diag = next(e for e in at.expander if e.label=="Answer diagnostics")
        self.assertTrue(any("semantic review required" in t.value for t in diag.text))
