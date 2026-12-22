"""Resolve lookalike element labels only after source inspection."""
from collections import defaultdict
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json

def guard_ids(rows, groups, allowed, warnings):
    buckets = defaultdict(list)
    for row in rows:
        buckets[(row["element"].casefold().replace("o","0"),row["work"])].append(row)
    for candidates in buckets.values():
        if len(candidates)<2:
            continue
        evidence = [allowed[m.citation.chunk_id] for r in candidates
                    for m in groups[(" ".join(r["element"].casefold().split()),r["work"])]]
        if not any(c.source in {"ocr","vision"} for c in evidence):
            continue
        names = [x["element"] for x in candidates]
        fields = {(m["count"],Decimal(m["length"]),Decimal(m["width"]),
                   Decimal(m["depth"]) if m["depth"] is not None else None,m["dimension_unit"])
                  for r in candidates for m in [r["measurement"]]}
        safe = (len(candidates)==2 and len(fields)==1 and
                len({(c.document_id,c.page) for c in evidence})==1 and
                all(not any(f.startswith("BLOCK:") and not f.startswith("BLOCK: no explicit matching rate") for f in r["flags"]) for r in candidates))
        key = sha256(json.dumps(candidates,sort_keys=True).encode()).hexdigest()
        for r in candidates:
            if safe:
                r["id_check"]={"key":key,"labels":names,"draft":r["amount"]}
            r["amount"]=None
            r["flags"].append("BLOCK: Similar element IDs " + ", ".join(names) +
                (". Confirm the drawing below." if safe else ". Check dimensions, sources and revisions."))
        if not safe:
            warnings.append("Unresolved element IDs require corrected source evidence: "+", ".join(names))

def resolve(result, decisions):
    out=deepcopy(result)
    rows=out["rows"]
    for key,decision in decisions.items():
        pair=[r for r in rows if r.get("id_check",{}).get("key")==key]
        if len(pair)!=2:
            continue
        choice,who=decision
        if not who.strip() or choice not in [r["element"] for r in pair]+[None]:
            raise ValueError("Check the selected ID and reviewer.")
        for row in pair:
            if choice is not None and row["element"]!=choice:
                rows.remove(row)
                continue
            check=row.pop("id_check")
            row["amount"]=check["draft"]
            row["flags"]=[f for f in row["flags"] if not f.startswith("BLOCK: Similar element IDs ")]
            row["id_resolution"]={"labels":check["labels"],"kept":choice or "both","reviewer":who,"key":key}
            row["flags"].append("REVIEW: Drawing checked by "+who+". Confirm the selected ID before approval.")
            row["alternative_evidence"]=list({(c["chunk_id"],c["quote"]):c for p in pair for c in p["alternative_evidence"]}.values())
    for step in out["trace"]:
        if step["tool"]=="evidence_and_conflict_checks":
            step["blocked"]=sum(any(f.startswith("BLOCK:") for f in r["flags"]) for r in rows)
        if step["tool"]=="decimal_quantity_calculator":
            step["calculated"]=sum(r["quantity"] is not None for r in rows)
        if step["tool"]=="resolve_rate_schedule":
            step["matched"]=sum(r["rate"] is not None for r in rows)
    return out

def review_controls(state, db, est, show_evidence):
    import streamlit as st
    seen=set()
    for row in state["last"]["rows"]:
        check=row.get("id_check")
        if not check or check["key"] in seen:
            continue
        key=check["key"]
        seen.add(key)
        names=check["labels"]
        with st.container(border=True):
            st.subheader("Check the element ID")
            st.text(" / ".join(names)+" — identical dimensions on one page. Pricing is paused.")
            pair=[r for r in state["last"]["rows"] if r.get("id_check",{}).get("key")==key]
            show_evidence([r["measurement"]["citation"] for r in pair],db)
            pick=st.radio("What does the drawing show?",["Unclear"]+["Only "+n for n in names]+["Two distinct elements"],key="pick_"+key)
            who=st.text_input("Checked by",max_chars=80,key="who_"+key)
            checked=st.checkbox("I checked the original drawing, ID and count.",key="checked_"+key)
            missing=[]
            if pick=="Unclear": missing.append("choose the ID")
            if not who.strip(): missing.append("enter your name")
            if not checked: missing.append("confirm the drawing")
            if missing: st.caption("To continue, " + ", ".join(missing) + ".")
            if st.button("Apply to draft",key="apply_"+key,disabled=bool(missing)):
                decision=(None if pick=="Two distinct elements" else pick[5:],who.strip())
                state.setdefault("id_choices",{})[key]=decision
                state["last"]=resolve(state["last"],state["id_choices"])
                state["ids"]=est.save(state["last"]["rows"])
                state["agent"]=None
                st.rerun()


def reconcile_scope(rows, groups, allowed, trace):
    """Use an explicit single-element scope note only on the measurement page.
    The original measurement and alternative quotes remain immutable.
    """
    import re
    from .verification import norm
    note = re.compile(r"(?im)^[ \t]*all labels apply to ([A-Za-z0-9_-]{1,80}) only\b[.]?")
    pages = defaultdict(list)
    for c in allowed.values():
        pages[(c.document_id,c.page)].append(c)
    processed=set()
    for row in list(rows):
        check=row.get("id_check")
        if check:
            if check["key"] in processed:
                continue
            processed.add(check["key"])
            pair=[r for r in rows if r.get("id_check")==check]
        else:
            pair=[row]
        if any(any(f.startswith("BLOCK:") and not f.startswith("BLOCK: no explicit matching rate") and not f.startswith("BLOCK: Similar element IDs ") for f in r["flags"]) for r in pair):
            continue
        if not check and any(f.startswith("BLOCK:") and not f.startswith("BLOCK: no explicit matching rate") for f in row["flags"]):
            continue
        observed=[allowed[m.citation.chunk_id] for r in pair for m in groups[(norm(r["element"]),r["work"])]]
        where={(c.document_id,c.page) for c in observed}
        if len(where)!=1 or not any(c.source in {"ocr","vision"} for c in observed):
            continue
        page=pages[next(iter(where))]
        notes=[(m[1],c,m[0].strip()) for c in page for m in note.finditer(c.text)]
        if not notes:
            continue
        labels={norm(x[0]) for x in notes}
        key=lambda s:norm(s).replace("o","0")
        if any(key(x)!=key(row["element"]) for x in labels):
            continue
        if len(labels)!=1:
            if not check:
                row["flags"].append("BLOCK: Contradictory element scope notes.")
                row["amount"]=None
            continue
        target,c,quote=notes[0]
        if any(x.source not in {"ocr","vision"} and norm(m.element)!=norm(target)
               for r in pair for m in groups[(norm(r["element"]),r["work"])]
               for x in [allowed[m.citation.chunk_id]]):
            continue
        if not check and norm(row["element"])==norm(target):
            continue
        # No automated combination of multiple labels from the same extraction channel.
        channels=[{allowed[m.citation.chunk_id].source for m in groups[(norm(r["element"]),r["work"])]} for r in pair]
        if check and (len(pair)!=2 or channels[0]&channels[1] or
                      norm(target) not in {norm(r["element"]) for r in pair}):
            continue
        keep=next((r for r in pair if norm(r["element"])==norm(target)),row)
        raw_ids=[r["element"] for r in pair]
        proof={"chunk_id":c.id,"quote":quote}
        keep["alternative_evidence"]=list({(a["chunk_id"],a["quote"]):a for r in pair for a in r["alternative_evidence"]}.values())
        keep["alternative_evidence"].append(proof)
        keep["citations"].append(proof)
        if check:
            keep["amount"]=keep.pop("id_check")["draft"]
            keep["flags"]=[f for f in keep["flags"] if not f.startswith("BLOCK: Similar element IDs ")]
            for r in pair:
                if r is not keep: rows.remove(r)
        keep["element"]=target
        keep["id_resolution"]={"labels":raw_ids,"kept":target,"method":"explicit page scope","evidence":proof}
        keep["flags"].append("REVIEW: Draft ID follows the drawing's single-element note. Confirm the ID and count before approval.")
        trace.append({"tool":"reconcile_page_scope","observed":raw_ids,"draft_id":target})
