"""Exact ID gate for labeled drawing questions. No fuzzy element substitution."""
import re
from .models import Claim, Citation
from .verification import verify_claim, norm
from .takeoff import build_estimate, parse_measurement
from .retrieval import tokens

class Offline:
    enabled = False

def ids(question):
    return list(dict.fromkeys(re.findall(r"(?i)(?<![\w-])(?:[a-z]{1,5}-?\d{1,6}[a-z]?|fo\d{1,5})(?![\w-])",question.upper())))

def dimension_intent(q):
    return bool(re.search(r"\b(?:dimensions?|measurements?|length|width|breadth|depth|size|thickness|height|large|wide|long|deep)\b",q,re.I)) and not re.search(r"\b(?:period|completion|duration|warranty|delivery|deadline|how long (?:will|does|until))\b",q,re.I)

def lookup(q,chunks,start):
    import time
    requested=ids(q)
    if not dimension_intent(q) and not any(re.fullmatch(r"(?:C?F|FO|CFO)-?\d+[A-Z]?",e) for e in requested):
        return
    allowed={c.id:c for c in chunks}
    out=build_estimate(chunks,Offline())
    rows=out["rows"]
    def response(reason=None,claims=None):
        return dict(status="evidence_found" if claims else "abstained",claims=claims or [],
                    reason=reason,warnings=[],mode="local element lookup",retrieved=[],
                    latency_ms=round(1000*(time.perf_counter()-start),2))
    if requested:
        missing=[e for e in requested if e not in {r["element"].upper() for r in rows}]
        if missing:
            return response("No verified labeled measurement for "+", ".join(missing)+
                " in the selected files. Check the drawing and element ID. A diagram label alone is insufficient.")
        rows=[r for r in rows if r["element"].upper() in requested]
    if not dimension_intent(q) and not re.search(r"\b(?:count|how many)\b",q,re.I):
        return response("Specify length, width, depth or count for this element. Use Quantity takeoff for pricing.")
    if re.search(r"\b(?:warranty|price|cost|rate|diameter|steel|reinforcement|rebar|height|grade|cover|spacing)\b",q,re.I):
        return response("The labeled measurement fields cannot establish that property. Check the source drawing.")
    terms=set(tokens(q))
    subjects=terms & {"concrete","plaster","masonry","excavation"}
    if subjects:
        rows=[r for r in rows if r["work"] in subjects]
    if terms & {"column","beam","wall","slab","roof","door","window","pile","pipe","stair","lintel","balcony","garage"}:
        rows=[r for r in rows if terms.intersection(tokens(r["measurement"]["citation"]["quote"])) & {"column","beam","wall","slab","roof","door","window","pile","pipe","stair","lintel","balcony","garage"}]
    if not rows:
        return response("No matching labeled dimensions in the selected files. Check the drawing and its units.")
    if any(any(f.startswith("BLOCK:") and "rate" not in f for f in r["flags"]) for r in rows):
        return response("The selected readings are incomplete or conflict. Check the drawing IDs, units and revision.")
    if not requested and len(rows)>1:
        return response("Several elements match. Specify an ID from the schedule: "+", ".join(r["element"] for r in rows))
    if not requested and len(rows)==1 and len([c for c in chunks if parse_measurement(c)])==1:
        # Preserve provider support for a single unambiguous generic measurement.
        if not rows[0].get("id_resolution") and terms & {"footing","concrete","foundation"}:
            return
    claims=[]
    for r in rows:
        if any(w in terms for w in ("depth","thickness","deep")) and not r["measurement"]["depth"]:
            return response("The requested depth is not labeled.")
        if norm(r["measurement"]["element"])!=norm(r["element"]):
            return response("The OCR label and page note disagree. Check the original ID before using the dimensions.")
        cite=Citation(**r["measurement"]["citation"])
        citations=[cite]
        if r.get("id_resolution"):
            citations.append(Citation(**r["id_resolution"]["evidence"]))
        item,error=verify_claim(Claim(text=cite.quote,citations=citations),allowed)
        if error: return response("Could not verify the source quotation.")
        claims.append(item)
    return response(claims=claims)
