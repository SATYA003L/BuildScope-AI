"""Deterministic evidence checks. These are NOT a semantic entailment guarantee."""
import re
from decimal import Decimal, InvalidOperation
from .models import Citation, Claim, BOQDraft
from .retrieval import tokens

def norm(text):
    return " ".join(text.casefold().split())

def numbers(text):
    result=set()
    for token in re.findall(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?",text):
        try:
            result.add(Decimal(token.replace(",","")))
        except InvalidOperation:
            pass
    return result

def check_citation(citation: Citation, allowed):
    chunk=allowed.get(citation.chunk_id)
    if chunk is None:
        return None,"Unknown or out-of-scope citation"
    if norm(citation.quote) not in norm(chunk.text):
        return None,"Quoted text is absent from source chunk"
    return chunk,None

def verify_claim(claim: Claim, allowed):
    sources=[]
    for citation in claim.citations:
        chunk,error=check_citation(citation,allowed)
        if error:
            return None,error
        sources.append(chunk)
    evidence=" ".join(c.quote for c in claim.citations)
    if not numbers(claim.text)<=numbers(evidence):
        return None,"Claim introduces unsupported numeric values"
    # Strong condition: only literal claims are automatically displayed as verified.
    if norm(claim.text) not in norm(evidence):
        return None,"Claim is not an exact evidence excerpt; semantic review required"
    return {"text":claim.text,"citations":[{**c.model_dump(),"document_id":s.document_id,"page":s.page,
                 "source":s.source,"review_required":s.source in {"vision","ocr"}}
                for c,s in zip(claim.citations,sources)],
            "verification":"vision_review_required" if any(s.source in {"vision","ocr"} for s in sources) else "exact_excerpt"},None

def verify_boq(item: BOQDraft, allowed):
    flags=[]
    sources=[]
    for citation in item.citations:
        chunk,error=check_citation(citation,allowed)
        if error:
            flags.append("BLOCK: "+error)
        else:
            sources.append(chunk)
    evidence=" ".join(c.quote for c in item.citations)
    if norm(item.description) not in norm(evidence):
        flags.append("BLOCK: description is not a literal source excerpt")
    values=numbers(evidence)
    for field in ("quantity","rate","amount"):
        value=getattr(item,field)
        if value is not None and value not in values:
            flags.append(f"BLOCK: {field} is absent from quoted numeric evidence")
    if not re.search(r"(?<!\w)"+re.escape(norm(item.unit))+r"(?!\w)",norm(evidence)):
        flags.append("BLOCK: unit absent from quoted source")
    if item.currency and not re.search(r"(?<!\w)"+re.escape(norm(item.currency))+r"(?!\w)",norm(evidence)):
        flags.append("BLOCK: currency absent from quoted source")
    if item.rate is not None and item.amount is not None and abs(item.quantity*item.rate-item.amount)>Decimal("0.01"):
        flags.append("BLOCK: quantity × rate does not equal stated amount")
    if not sources:
        flags.append("BLOCK: no valid evidence")
    if any(c.source in {"vision","ocr"} for c in sources):
        flags.append("REVIEW: vision/OCR transcription; inspect the original page")
    if item.rate is None or item.amount is None:
        flags.append("REVIEW: incomplete pricing; missing fields have not been invented")
    flags.append("REVIEW: confirm quantity/unit/description belong to the same item and revision")
    return flags
