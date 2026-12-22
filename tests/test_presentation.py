import unittest
from buildscope.presentation import dimension_text, present_claims
from buildscope.models import Chunk, Claim, Citation
from buildscope.verification import verify_claim

TABLE = "Element | Work | Count | Length | Width | Depth | Dimension Unit\nF03 | concrete | 1 | 1800 | 1300 | 300 | mm"
BLOCK = "Length: 1800\nWidth: 1300\nElement: F03\nWork: concrete\nCount: 1\nDepth: 300\nDimension unit: mm"


def verified(text, index=0, source="vision"):
    chunk = Chunk(id=f"doc:1:{index}", document_id="doc", page=1, source=source, text=text)
    data, error = verify_claim(Claim(text=text, citations=[Citation(chunk_id=chunk.id, quote=text)]), {chunk.id: chunk})
    assert not error
    return data


class Presentation(unittest.TestCase):
    def test_equivalent_readings_collapse_and_retain_sources(self):
        display = present_claims([verified(TABLE), verified(BLOCK, 1)])
        self.assertEqual(len(display["measurements"]), 1)
        self.assertEqual(dimension_text(display["measurements"][0]), "1,800 × 1,300 × 300 mm")
        self.assertEqual(len(display["citations"]), 2)
        self.assertTrue(display["review_required"])
        self.assertFalse(display["conflicting"])
        self.assertFalse(display["excerpts"])

    def test_conflict_not_hidden(self):
        display = present_claims([verified(TABLE), verified(BLOCK.replace("1800", "1900"), 1)])
        self.assertEqual(len(display["measurements"]), 2)
        self.assertTrue(display["conflicting"])

    def test_generic_text_preserved(self):
        display = present_claims([verified("Cure concrete for 14 days.", source="native")])
        self.assertEqual(display["excerpts"], ["Cure concrete for 14 days."])
        self.assertFalse(display["review_required"])
