import unittest
from unittest.mock import Mock
from buildscope.config import Settings
from buildscope.models import AnswerDraft, Claim, Citation, Chunk
from buildscope.qa import answer
from buildscope.retrieval import Retriever

class QAFallback(unittest.TestCase):
    def setUp(self):
        self.chunk = Chunk(id="d:1:1",document_id="d",page=1,source="vision",text="Element | Work | Count | Length | Width | Depth | Dimension Unit\nF03 | concrete | 1 | 1800 | 1300 | 300 | mm")
        self.retriever=Retriever(Settings(provider="demo",embedder="hash"))
        self.provider=Mock(enabled=True)
    def test_paraphrase_shows_verified_original(self):
        self.provider.structured.return_value=AnswerDraft(claims=[Claim(text="The footing measures 1.8 by 1.3 by 0.3 metres.",citations=[Citation(chunk_id=self.chunk.id,quote=self.chunk.text)])])
        result=answer("What are the dimensions of the concrete footing?",[self.chunk],self.retriever,self.provider)
        self.assertEqual(result["status"],"evidence_found")
        self.assertEqual(result["mode"],"model + cited excerpt fallback")
        self.assertEqual(result["claims"][0]["text"],self.chunk.text)
        self.assertTrue(result["claims"][0]["citations"][0]["review_required"])
        self.assertNotIn("1.8",result["claims"][0]["text"])
    def test_dimension_model_abstention_uses_labeled_excerpt(self):
        self.provider.structured.return_value=AnswerDraft(claims=[],abstain_reason="Cannot verify")
        result=answer("What are the footing dimensions?",[self.chunk],self.retriever,self.provider)
        self.assertEqual(result["status"],"evidence_found")
        self.assertEqual(result["mode"],"retrieved dimension excerpts")
    def test_unrelated_question_no_fake_answer(self):
        self.provider.structured.return_value=AnswerDraft(claims=[Claim(text="The solar flux is 65.",citations=[Citation(chunk_id=self.chunk.id,quote="Solar flux: 65")])])
        result=answer("Solar flux?",[self.chunk],self.retriever,self.provider)
        self.assertEqual(result["status"],"abstained")
    def test_valid_exact_quote(self):
        self.provider.structured.return_value=AnswerDraft(claims=[Claim(text=self.chunk.text,citations=[Citation(chunk_id=self.chunk.id,quote=self.chunk.text)])])
        result=answer("What are the concrete dimensions?",[self.chunk],self.retriever,self.provider)
        self.assertEqual(result["mode"],"model")
        self.assertEqual(result["claims"][0]["text"],self.chunk.text)
