"""BuildScope AI: Python-only Streamlit workspace, no custom HTML/CSS/JS."""
import os
import hmac
import hashlib
import math
from copy import deepcopy
import threading
import time
import json
import tempfile
from pathlib import Path
from decimal import Decimal
from dataclasses import replace
import streamlit as st

from buildscope.config import Settings
from buildscope.storage import Store, Conflict
from buildscope.providers import Provider, ModelError
from buildscope.ingestion import ingest
from buildscope.retrieval import Retriever
from buildscope.takeoff import build_estimate, TakeoffReview
from buildscope.estimate_store import Estimates
from buildscope.boq import extract
from buildscope.models import BOQDraft, ReviewPatch
from buildscope.verification import verify_boq
from buildscope.qa import answer
from buildscope.presentation import present_claims, dimension_text, parse_boq_excerpt
from buildscope.agent import run_agent
from buildscope.id_review import review_controls, resolve
from buildscope.exports import estimate_csv, boq_csv, totals

SAMPLES=Path(__file__).resolve().parent/"buildscope"/"static"
st.set_page_config(page_title="BuildScope AI | Quantity takeoff",page_icon="📐",layout="wide")


@st.cache_resource
def cloud_budget():
    # Per model, per process. No document data or credentials are shared.
    return threading.Lock(), {}


def visitor_mode():
    return os.getenv("BUILDSCOPE_PUBLIC_AI", "0") == "1"


class CloudProvider(Provider):
    def __init__(self, config):
        super().__init__(config)
        self.requests_used = 0
        self.cache_hits = 0
        self._answers = {}

    def structured(self, system, user, schema):
        # Only reuse validated responses for identical prompts in this workspace.
        payload = json.dumps([self.config.text_model, system, user, schema.model_json_schema()], sort_keys=True)
        key = hashlib.sha256(payload.encode()).digest()
        if key in self._answers:
            self.cache_hits += 1
            return deepcopy(self._answers[key])
        result = super().structured(system, user, schema)
        if len(self._answers) >= 24:
            self._answers.pop(next(iter(self._answers)))
        self._answers[key] = deepcopy(result)
        return result

    def _response_received(self, model, response):
        if response.status_code != 429:
            return
        try:
            delay = float(response.headers.get("retry-after", "60"))
            if not math.isfinite(delay) or delay < 0:
                delay = 60
        except ValueError:
            delay = 60
        lock, models = cloud_budget()
        with lock:
            bucket = models[model]
            bucket["until"] = max(bucket["until"], time.monotonic() + delay)

    def _chat(self, system, user, model, schema=None, image=None):
        lock, models = cloud_budget()
        with lock:
            now = time.monotonic()
            bucket = models.setdefault(model, {"calls": [], "until": 0})
            calls = bucket["calls"]
            calls[:] = [t for t in calls if now - t < 60]
            until = max(bucket["until"], calls[0]+60 if len(calls)>=10 else 0)
            if until > now:
                raise ModelError(f"Groq is paused for this model. Try again in {math.ceil(until-now)} seconds or use Sample project.")
            calls.append(now)
            self.requests_used += 1
        return super()._chat(system, user, model, schema, image)


def new_workspace(private, cloud=False):
    temp=tempfile.TemporaryDirectory(prefix="buildscope-")
    cfg=Settings(max_upload_bytes=25*1024**2,max_pages=100,max_documents=10,max_chunks=5000,max_vision_pages=12)
    if not private: cfg=replace(cfg,provider="demo",embedder="hash",vision_mode="off",ocr_enabled=False)
    db=Store(Path(temp.name))
    if cloud and private:
        cfg=replace(cfg, provider="openai_compatible", base_url="https://api.groq.com/openai/v1",
                    api_key=os.environ["BUILDSCOPE_GROQ_KEY"], text_model="openai/gpt-oss-20b",
                    vision_model="qwen/qwen3.8-27b", embedder="hash", ocr_enabled=False,
                    vision_mode="auto", max_upload_bytes=6*1024**2, max_pages=15,
                    max_documents=4, max_vision_pages=2, max_chunks=1000, request_timeout=30)
        if visitor_mode():
            cfg=replace(cfg, max_upload_bytes=10*1024**2, max_pages=15, max_documents=3, max_vision_pages=3)
        model=CloudProvider(cfg)
    else:
        model=Provider(cfg)
    state={"temp":temp,"db":db,"cfg":cfg,"provider":model,"retriever":Retriever(cfg),"ids":[],"last":None}
    if not private:
        for name in ("drawing.pdf","rates.pdf","tender.pdf","drawing_detail.pdf"):
            path=SAMPLES/name
            ingest(path.read_bytes(),name,db,cfg,model)
    return state

def get_workspace(private, cloud=False):
    name="private_workspace" if private else "demo_workspace"
    if name not in st.session_state: st.session_state[name]=new_workspace(private, cloud)
    return st.session_state[name]

def show_evidence(citations,db):
    pages={}
    for cite in citations:
        doc,page,*_=cite["chunk_id"].split(":")
        try: page=int(page)
        except ValueError: continue
        quotes=pages.setdefault((doc,page),[])
        if cite["quote"] not in quotes: quotes.append(cite["quote"])
    for (doc,page),quotes in pages.items():
        record=db.document(doc)
        if not record: continue
        with st.expander(f"{record['name']} • page {page}"):
            img=db.image_path(doc,page)
            if img: st.image(str(img),caption=f"{record['name']} — page {page}")
            for quote in quotes: st.text(quote)


def show_diagnostics(label, *, warnings=(), trace=None, details=None):
    warnings=list(dict.fromkeys(warnings))
    if not warnings and trace is None and not details: return
    with st.expander(label,expanded=False):
        for key,value in (details or {}).items(): st.text(f"{key}: {value}")
        for msg in warnings: st.text(msg)
        if trace is not None:
            st.caption("Executed tools")
            st.json(trace,expanded=False)


def show_estimate_notices(result,label="Estimate diagnostics"):
    if not result["rows"]:
        st.warning("No supported labeled dimensions were found. Check the selected drawing or upload a dimension schedule.")
    elif result["warnings"]:
        st.caption("Some model observations may have been omitted. Check the source coverage and review flags before approval.")
    show_diagnostics(label,warnings=result["warnings"],trace=result["trace"])


def webhook(row_id,status,version,private):
    # Public sample never sends webhooks. Private owner controls trusted destination.
    url=os.getenv("BUILDSCOPE_WEBHOOK","")
    if private and url.startswith("https://"):
        import httpx
        try:
            httpx.post(url,json={"id":row_id,"status":status,"version":version},timeout=4).raise_for_status()
        except httpx.HTTPError: st.warning("Decision saved locally, but webhook delivery failed.")

def show_answer(result,db):
    display=present_claims(result["claims"])
    if result["status"]=="evidence_found":
        st.subheader("Document answer")
        st.caption(f"Cited source evidence · {result['latency_ms']/1000:.2f} s")
        if display["measurements"]:
            st.caption("Labeled measurements — source units retained")
            for m in display["measurements"]:
                with st.container(border=True):
                    st.text(f"{m.element} · {m.work.title()}")
                    st.text(dimension_text(m))
                    axes="Length × width × depth/thickness" if m.depth is not None else "Length × width"
                    st.caption(f"{axes} · Count: {m.count}")
        for excerpt in display["excerpts"]:
            row = parse_boq_excerpt(excerpt)

            if row is None:
                st.text(excerpt)
                continue

            from buildscope.presentation import boq_currency_evidence

            currency_evidence = boq_currency_evidence(
                excerpt, display["citations"], db
            )

            if currency_evidence:
                row["currency"] = currency_evidence["currency"]

            currency = "\u20b9" if row["currency"] == "INR" else ""

            with st.container(border=True):
                st.caption("Extracted BOQ item")
                st.text(row["description"])

                c1, c2, c3 = st.columns(3)

                c1.metric(
                    "Quantity",
                    f"{row['quantity']:,.2f} {row['unit']}"
                )

                c2.metric(
                    "Unit rate",
                    f"{currency}{row['rate']:,.2f}/{row['unit']}"
                )

                c3.metric(
                    "Listed amount",
                    f"{currency}{row['amount']:,.2f}"
                )

                if currency_evidence:
                    st.caption("Currency identified from the cited source page.")
                    with st.expander("Currency source evidence"):
                        st.text(currency_evidence["quote"])
                        st.caption(f"Page {currency_evidence['page']}")
                elif not row["currency"]:
                    st.caption("Currency could not be established from the source.")

                st.caption("Confirm field associations against the original BOQ.")

                with st.expander("Original source evidence"):
                    st.text(row["source_text"])
        if display["conflicting"]:
            st.error("Different measurements were found for the same element. Confirm the correct drawing revision.")
        if display["review_required"]:
            st.caption("Source review required: confirm extracted values against the original document.")
        if "fallback" in result["mode"] or result["mode"]=="retrieved dimension excerpts":
            st.caption("Answer based on retrieved document evidence.")
        st.caption("Sources")
        show_evidence(display["citations"],db)
    else:
        st.info(result["reason"] or "No verified source evidence found.")
    show_diagnostics("Answer diagnostics",warnings=result["warnings"],details={
        "Mode":result["mode"],"Status":result["status"],"Latency (ms)":result["latency_ms"],
    })


def display_money(values):
    return " / ".join(f"{c} {v:,.2f}" for c,v in sorted(values.items())) or "—"

def main(public=False):
    st.title("BuildScope AI")
    st.caption("Construction documents → measured quantities → reviewed estimate")
    password=os.getenv("BUILDSCOPE_PASSWORD","")
    visitor = public and visitor_mode()
    if public:
        # Fail closed on missing secrets. Leave the default sample fully offline.
        key=os.getenv("BUILDSCOPE_GROQ_KEY","")
        ready=(visitor or len(password.strip()) >= 16) and key.startswith("gsk_") and len(key)>20
        private=ready and st.sidebar.radio("Workspace", ["Sample project", "AI workspace"])=="AI workspace"
    else:
        private=st.sidebar.radio("Workspace",["Sample project","Private workspace"])=="Private workspace"
    if private and not visitor and (public or password or os.getenv("RENDER")):
        if not password:
            st.warning("Private uploads are disabled until the owner sets BUILDSCOPE_PASSWORD.");st.stop()
        if not st.session_state.get("authenticated"):
            entered=st.text_input("Workspace password",type="password")
            if st.button("Unlock"):
                if hmac.compare_digest(entered.encode(),password.encode()):
                    st.session_state.authenticated=True;st.rerun()
                else:st.error("Incorrect password.")
            st.stop()
        if st.sidebar.button("Lock private workspace"):
            st.session_state.authenticated=False
            st.session_state.pop("private_workspace",None)
            st.rerun()
    samples_only = visitor and os.getenv("BUILDSCOPE_SAMPLES_ONLY") == "1"
    if public and private:
        if st.sidebar.button("Clear AI workspace"):
            old = st.session_state.pop("private_workspace", None)
            if old:
                old["temp"].cleanup()
            st.session_state.clear()
            st.rerun()
        st.info("This demo uses temporary server storage. Use public, non-sensitive examples only. "
                "Questions, selected excerpts and page images may go to Groq if you opt in. "
                "Use a demo alias for review. Clearing removes the app workspace, not provider logs or downloaded copies.")
        st.markdown("[Groq data handling](https://console.groq.com/docs/your-data)")
    state=get_workspace(private, cloud=public)
    if public and private:
        if visitor:
            st.caption("Only bundled samples are enabled." if samples_only else "Use public examples only. Up to 3 documents, 10 MB and 15 pages each. Vision covers up to 3 pages per file.")
            usage = st.sidebar.empty()
            def show_usage():
                ai = state["provider"]
                usage.caption(f"Session · {ai.requests_used} Groq attempts · {ai.cache_hits} cached responses. A task may use multiple calls.")
            show_usage()
        else:
            st.caption("Groq AI workspace · 4 documents · 6 MB and 15 pages per file · up to 2 vision pages per file. Use non-sensitive examples only.")
        st.sidebar.caption("Groq · GPT-OSS 20B and Qwen vision · Up to 10 requests/minute per model. Shared Groq quotas apply.")
    db,cfg,provider,retriever=(state[k] for k in ("db","cfg","provider","retriever"))
    est=Estimates(db)
    st.sidebar.caption(f"Provider: {cfg.provider} · Retrieval: {cfg.embedder}")
    st.sidebar.caption("Session-isolated temporary storage. Export before closing or restarting.")
    if not private:
        st.info("Interactive synthetic residential example. No API key or model calls. Prices are illustrative.")
        for file in ("drawing.pdf","drawing_detail.pdf","rates.pdf","tender.pdf","drawing_scan.png","drawing_detail_scan.png"):
            st.sidebar.download_button(f"Download {file}",(SAMPLES/file).read_bytes(),file_name=file,key="sample_"+file)
    if private:
        if public and not samples_only:
            st.caption("Selecting files uploads them to the hosted app before processing. Do not upload client plans, personal data or secrets.")
        uploads=[] if samples_only else st.file_uploader("Upload drawings, specifications and rate schedules",type=["pdf","png","jpeg","jpg"],accept_multiple_files=True)
        consent=not provider.enabled or st.checkbox("Allow my questions, selected document text and page images to be sent to Groq." if public else "Allow selected document text and page images to be sent to the configured model provider.")
        if visitor and not db.documents():
            if st.button("Load sample footing and rates"):
                offline = Provider(replace(cfg, provider="demo", vision_mode="off"))
                for filename in ("drawing_detail.pdf","rates.pdf"):
                    ingest((SAMPLES/filename).read_bytes(), filename, db, offline.config, offline)
                st.rerun()
        excess = visitor and (len(uploads or []) > cfg.max_documents or any(f.size > cfg.max_upload_bytes for f in uploads or []))
        if excess:
            st.error("Select at most three files up to 10 MB each.")
        if not samples_only and st.button("Process uploaded documents",disabled=not uploads or not consent or excess):
            for upload in uploads:
                try:
                    if visitor and len(db.documents()) >= cfg.max_documents:
                        st.info("Three documents already loaded. Use the selected sources.")
                        break
                    with st.spinner(f"Processing {upload.name}"):
                        result=ingest(upload.getvalue(),upload.name,db,cfg,provider)
                    count=result.get("chunk_count","existing")
                    if count==0: st.warning(f"{upload.name}: no searchable evidence. Check the source or vision settings.")
                    else: st.success(f"{upload.name}: {count} evidence chunks")
                    if any("transcription" in msg for msg in result["warnings"]):
                        st.caption("Image-derived text needs source review.")
                    if any("no searchable evidence" in msg or "limit reached" in msg for msg in result["warnings"]) and count!=0:
                        st.warning("Some pages could not be fully indexed. Check document diagnostics.")
                    show_diagnostics(f"{upload.name} — processing diagnostics",warnings=result["warnings"])
                except Exception as exc:
                  st.error(f"{upload.name}: {type(exc).__name__}. Check file and workspace limits.")
                  with st.expander("Error diagnostics"):
                      st.caption("Check the file format, encryption and page limits.")
    documents=db.documents()
    names={x["id"]:x["name"] for x in documents}
    if not documents:
        st.info("Load the sample to begin." if samples_only else "Upload at least one document to begin.");return
    detail=False
    if not private:
        detail=st.sidebar.radio("Drawing set",["Footing detail","Residential extension"],index=0 if public else 1)=="Footing detail"
    defaults={"drawing_detail.pdf","rates.pdf"} if detail else {"drawing.pdf","rates.pdf"}
    selection=st.multiselect("Select current drawing revision and rate documents",list(names),
                             default=[d for d in names if private or names[d] in defaults],
                             format_func=lambda i:names[i],key=f"scope_{private}_{len(documents)}_{detail}")
    # RAG and extraction are limited to chosen documents. A scope change clears active review snapshot.
    if state.get("scope")!=tuple(sorted(selection)):
        state.update(scope=tuple(sorted(selection)),id_choices={},ids=[],last=None,qa=None,agent=None,boq_ids=[])
    chunks=db.chunks(selection) if selection else []
    permitted=not private or consent
    st.caption(f"{len(selection)} selected documents • {len(chunks)} evidence chunks")
    a,b,c,d=st.tabs(["Quantity takeoff","Document Q&A / agent","Existing BOQ review","Source library"])
    with a:
        st.subheader("Dimension-to-cost estimate")
        st.caption("Supported: excavation, concrete, masonry volumes and gross plaster area. No pixel-scale measurements, taxes or deductions.")
        if st.button("Generate estimate",type="primary",disabled=not chunks or not permitted):
            with st.spinner("Extracting dimensions, joining rates and checking calculations"):
                result=resolve(build_estimate(chunks,provider),state.get("id_choices",{}))
                state["ids"]=est.save(result["rows"])
                state["last"]=result
        if state["last"]:
            review_controls(state,db,est,show_evidence)
            if state.get("id_choices") and st.button("Recheck element IDs"):
                state.update(id_choices={},last=None,ids=[],agent=None)
                st.rerun()
            show_estimate_notices(state["last"])
        records=[r for r in est.get(state["ids"]) if not r["payload"].get("id_check")]
        if records:
            x,y,z,w=st.columns(4)
            x.metric("Calculated rows",len(records))
            y.metric("Approved rows",sum(r["status"]=="approved" for r in records))
            w.metric("Draft priced subtotal",display_money(totals([r for r in records if r["status"]!="rejected" and not any(f.startswith("BLOCK:") for f in r["payload"]["flags"])],approved_only=False)))
            z.metric("Approved subtotal",display_money(totals(records)))
            st.dataframe([{"Element":p["element"],"Work":p["work"],"Quantity":p["quantity"],"Unit":p["unit"],"Rate":p["rate"],"Currency":p["currency"],"Amount":p["amount"],"Review":r["status"]} for r in records for p in [r["payload"]]],hide_index=True,width="stretch")
            for r in records:
                p=r["payload"]; key=r["id"]
                with st.container(border=True):
                    st.markdown(f"**{p['element']} · {p['work'].title()}**")
                    st.text(f"{p['formula']} = {p['quantity']} {p['unit']} | {p['currency'] or ''} {p['amount'] or '—'}")
                    for flag in p["flags"]:
                        (st.error if flag.startswith("BLOCK:") else st.caption)(flag)
                    show_evidence(p["alternative_evidence"],db)
                    st.write("Status:",r["status"])
                    with st.form("review_"+key):
                        who=st.text_input("Reviewer",value="Reviewer",max_chars=80)
                        note=st.text_input("Decision reason",max_chars=1000)
                        confirm=st.checkbox("I compared dimensions, rate and revision with the source and checked gross scope.")
                        blocked=any(f.startswith("BLOCK:") for f in p["flags"])
                        col1,col2=st.columns(2)
                        approve=col1.form_submit_button("Approve",disabled=blocked)
                        reject=col2.form_submit_button("Reject")
                        if approve or reject:
                            try:
                                if approve and not confirm:raise ValueError("Confirm source inspection before approving.")
                                est.review(key,TakeoffReview(action="approve" if approve else "reject",reviewer=who,note=note,expected_version=r["version"]))
                                webhook(key,"approved" if approve else "rejected",r["version"]+1,private and not public)
                                st.rerun()
                            except (ValueError,Conflict) as exc:st.error(str(exc))
                    history=est.history(key)
                    if history:
                        with st.expander("Audit history"):st.dataframe(history,hide_index=True)
            st.download_button("Export approved estimate (CSV)",estimate_csv(records),"approved-estimate.csv","text/csv",disabled=not any(r["status"]=="approved" for r in records))
            st.download_button("Export evidence and review history (JSON)",json.dumps([dict(r,history=est.history(r["id"])) for r in records],indent=2),"estimate-audit.json","application/json")
            st.caption("Draft subtotal excludes blocked rows and is not a final estimate. To correct dimensions or rates, upload a corrected source and select only the approved revision. Changed estimate snapshots require new approvals.")
        elif not state["last"]: st.info("Generate an estimate to see the itemized calculations and review controls.")
    with b:
        st.subheader("Ask about selected documents")
        question=st.text_input("Question or task",value="What are the dimensions of F03?" if detail else "What is the curing period?",max_chars=500,key=f"question_{private}_{detail}")
        if state.get("last_question")!=question:
            state.update(qa=None,agent=None,last_question=question)
        st.caption("Searching: " + ", ".join(names[d] for d in selection))
        col1,col2=st.columns(2)
        if col1.button("Find cited answer",disabled=not chunks or not permitted or len(question.strip())<3):
            state["agent"]=None
            with st.spinner("Retrieving evidence"):state["qa"]=answer(question,chunks,retriever,provider)
        if col2.button("Run read-only agent",disabled=not chunks or not permitted or len(question.strip())<3):
            state["qa"]=None
            with st.spinner("Planning and executing bounded tools"):state["agent"]=run_agent(question,chunks,provider,retriever)
        if state.get("qa"):show_answer(state["qa"],db)
        if state.get("agent"):
            for tool,result in state["agent"]["results"].items():
                if tool=="search_documents":show_answer(result,db)
                else:
                    result=resolve(result,state.get("id_choices",{}))
                    st.subheader("Draft estimate")
                    priced = [{"payload": row} for row in result["rows"]
                              if not any(flag.startswith("BLOCK:") for flag in row["flags"])]
                    st.metric("Draft priced subtotal", display_money(totals(priced, approved_only=False)))
                    st.caption("Excludes blocked and unpriced rows. Review before approval.")
                    if any(r.get("id_check") for r in result["rows"]): st.info("Send to review and confirm the element ID in Quantity takeoff.")
                    st.dataframe([{k.title():v for k,v in r.items() if k in {"element","work","quantity","unit","amount","currency"}} for r in result["rows"]],hide_index=True)
                    if any(f.startswith("BLOCK:") for r in result["rows"] for f in r["flags"]):
                        st.error("Some estimate rows are blocked. Inspect them in Quantity takeoff.")
                    if result["rows"]: st.caption("Draft quantities and pricing require source review before approval.")
                    show_estimate_notices(result,"Agent estimate diagnostics")
                    if st.button("Send agent estimate to review",key="agent_to_review"):
                        state["last"]=result;state["ids"]=est.save(result["rows"]);st.rerun()
            show_diagnostics("Agent workflow diagnostics",trace=state["agent"]["trace"])
    with c:
        st.subheader("Review stated quantities and amounts")
        st.caption("Select the tender document as well to inspect its existing BOQ. This workflow is separate from calculated takeoff.")
        if st.button("Extract stated BOQ",disabled=not chunks or not permitted):
            with st.spinner("Extracting stated quantities"):
                result=extract(chunks,provider,db)
                state["boq_ids"]=[r["id"] for r in result["items"]]
                if not result["items"]: st.warning("No stated BOQ items were extracted. Check the source and extraction diagnostics.")
                elif result["warnings"]: st.caption("Some candidates may have been omitted. Confirm BOQ coverage before approval.")
                show_diagnostics("BOQ extraction diagnostics",warnings=result["warnings"])
        evidence={x.id:x for x in chunks}
        stated_rows=[r for r in db.list_items() if r["id"] in state.get("boq_ids",[])]
        for r in stated_rows:
            p=r["payload"];key=r["id"]
            with st.container(border=True):
                st.write(p["description"],p["quantity"],p["unit"],p["amount"],p["currency"],r["status"])
                for flag in r["flags"]:(st.error if flag.startswith("BLOCK:") else st.caption)(flag)
                show_evidence(p["citations"],db)
                with st.form("boq_"+key):
                    reviewer=st.text_input("Reviewer",value="Reviewer",max_chars=80)
                    note=st.text_input("Reason",max_chars=1000)
                    action=st.selectbox("Decision",["approve","reject","revise"])
                    revised=st.text_area("Structured fields (edit only for revise)",json.dumps(p,indent=2))
                    compared=st.checkbox("I inspected the source.")
                    if st.form_submit_button("Save decision"):
                        try:
                            if not note.strip() or not reviewer.strip():raise ValueError("Enter reviewer and reason.")
                            if action=="approve" and not compared:raise ValueError("Confirm source inspection.")
                            patch=ReviewPatch(action=action,reviewer=reviewer,note=note,expected_version=r["version"],corrected=BOQDraft.model_validate_json(revised) if action=="revise" else None)
                            saved=db.review(key,patch,lambda item:verify_boq(item,evidence))
                            webhook(key,saved["status"],saved["version"],private and not public)
                            st.rerun()
                        except (ValueError,Conflict) as exc:st.error(str(exc))
                with st.expander("Audit history"):st.json(db.audit(key))
        if stated_rows:
            st.download_button("Export approved stated BOQ",boq_csv(stated_rows),"approved-stated-boq.csv","text/csv",disabled=not any(r["status"]=="approved" for r in stated_rows))
    with d:
        for doc in documents:
            with st.expander(doc["name"]):
                show_diagnostics("Document processing diagnostics",warnings=doc["warnings"])
                page=st.number_input("Page",min_value=1,max_value=doc["pages"],value=1,key="page_"+doc["id"])
                img=db.image_path(doc["id"],page)
                if img: st.image(str(img))
                for ch in db.chunks([doc["id"]]):
                    if ch.page==page:st.text(f"{ch.source} | {ch.text}")

    if visitor and private:
        show_usage()

if __name__=="__main__":main()

