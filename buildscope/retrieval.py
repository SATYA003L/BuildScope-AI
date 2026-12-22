"""BM25 + optional neural embeddings with reciprocal rank fusion (RRF)."""
from collections import Counter
import hashlib
import math
import re
import threading
import numpy as np

STOP=set("a an and are as at be by can could did do does for from how i in is it me of on or please show tell than that the their this to was were what when where which who will with would you".split())
def tokens(text):
    return [w for w in re.findall(r"[\w]+(?:\.\d+)?",text.lower()) if w not in STOP]

class Retriever:
    def __init__(self, settings):
        self.settings=settings
        self.model=None
        self.lock=threading.RLock()
        self.cache={}
    def _hash(self,text):
        # No trained model: signed feature hashing. Explicitly lexical fallback.
        v=np.zeros(512,dtype=np.float32)
        for term in tokens(text):
            h=hashlib.blake2b(term.encode(),digest_size=8).digest()
            v[int.from_bytes(h[:4],"little")%512] += 1 if h[4]&1 else -1
        return v/(np.linalg.norm(v) or 1)
    def encode(self,texts):
        if self.settings.embedder=="hash":
            return np.stack([self._hash(t) for t in texts])
        with self.lock:
            if self.model is None:
                try:
                    from sentence_transformers import SentenceTransformer
                except ImportError as exc:
                    raise RuntimeError("Install the semantic extra: pip install -e '.[semantic]'") from exc
                self.model=SentenceTransformer(self.settings.embedding_model)
            return np.asarray(self.model.encode(texts,normalize_embeddings=True),dtype=np.float32)
    def _vectors(self,chunks):
        with self.lock:
            if len(self.cache)>self.settings.max_chunks:
                self.cache.clear()
            missing=[c for c in chunks if c.id not in self.cache]
            for start in range(0,len(missing),64):
                batch=missing[start:start+64]
                for chunk,vec in zip(batch,self.encode([c.text for c in batch])):
                    self.cache[chunk.id]=vec
            return np.stack([self.cache[c.id] for c in chunks])
    def search(self,query,chunks,k=6,mode="hybrid"):
        if not chunks or not tokens(query):
            return []
        terms=Counter(tokens(query)); docs=[Counter(tokens(c.text)) for c in chunks]
        count=len(docs); lengths=[sum(d.values()) for d in docs]; avg=sum(lengths)/count or 1
        df={t:sum(t in d for d in docs) for t in terms}
        scores=[]
        for d,length in zip(docs,lengths):
            s=0.0
            for t in terms:
                f=d[t]
                if f:
                    idf=math.log(1+(count-df[t]+.5)/(df[t]+.5))
                    s+=idf*(f*2.2)/(f+1.2*(.25+.75*length/avg))
            scores.append(s)
        lexical=sorted((i for i,s in enumerate(scores) if s>0),key=lambda i:(-scores[i],chunks[i].id))
        similarity=np.zeros(count)
        dense=[]
        if mode!="bm25":
            similarity=self._vectors(chunks) @ self.encode([query])[0]
            cutoff=.18 if self.settings.embedder=="sentence_transformer" else .05
            dense=sorted((i for i,s in enumerate(similarity) if s>=cutoff),key=lambda i:(-float(similarity[i]),chunks[i].id))
        fused=Counter()
        rankings={"bm25":[lexical],"dense":[dense],"hybrid":[lexical,dense]}[mode]
        for ranking in rankings:
            for rank,index in enumerate(ranking[:max(50,k)],1):
                fused[index]+=1/(60+rank)
        selected=sorted(fused,key=lambda i:(-fused[i],-scores[i],chunks[i].id))[:k]
        return [{"chunk":chunks[i],"score":round(fused[i],6),"bm25":round(scores[i],6),
                 "similarity":round(float(similarity[i]),6)} for i in selected]
