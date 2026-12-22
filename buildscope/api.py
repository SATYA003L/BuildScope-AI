import os, csv, io, secrets, threading
from pathlib import Path
from fastapi import FastAPI, HTTPException, UploadFile, Request
from fastapi.responses import FileResponse, Response
from .config import Settings
from .storage import Store, Conflict
from .providers import Provider
from .retrieval import Retriever
from .ingestion import ingest
from .qa import answer
from .boq import extract
from .verification import verify_boq
from .models import AskRequest, ExtractRequest, ReviewPatch, BOQDraft
import base64

cfg=Settings(max_upload_bytes=6*1024**2,max_pages=12,max_documents=10,max_chunks=2000,max_vision_pages=3)
store=Store(cfg.data_dir)
provider=Provider(cfg)
retriever=Retriever(cfg)
lock=threading.Lock()
app=FastAPI(title="BuildScope AI")
password=os.getenv("BUILDSCOPE_PASSWORD","")
if os.getenv("RENDER") and not password.strip():
    raise RuntimeError("Set BUILDSCOPE_PASSWORD in Render")
static=Path(__file__).parent/"static"

@app.middleware("http")
async def protect(request:Request,call_next):
    if request.url.path not in {"/health","/","/sample","/demo","/demo-page/1","/demo-page/2"}:
        expected="Basic "+base64.b64encode(("reviewer:"+password).encode()).decode()
        if password and not secrets.compare_digest(request.headers.get("authorization","").encode(),expected.encode()):
            return Response(status_code=401,headers={"WWW-Authenticate":'Basic realm="BuildScope"'})
        if request.method=="POST" and request.headers.get("x-buildscope")!="1":
            return Response("Missing X-BuildScope header",403)
        if int(request.headers.get("content-length") or 0)>cfg.max_upload_bytes+65536:
            return Response("Upload too large",413)
    response=await call_next(request)
    response.headers["Cache-Control"]="no-store"
    response.headers["X-Frame-Options"]="DENY"
    return response

@app.get("/health")
def health(): return {"ok":True}

@app.get("/")
def home(): return {"service":"BuildScope AI API","docs":"/docs","dashboard":"Run streamlit run dashboard.py"}

@app.get("/sample")
def sample(): return FileResponse(static/"tender.pdf",filename="tender.pdf")

@app.get("/workspace")
def workspace():
    return dict(documents=store.documents(),items=store.list_items(),provider=cfg.provider,embedder=cfg.embedder)

@app.post("/upload")
def upload(file:UploadFile):
    with lock:
        try:
            return ingest(file.file.read(cfg.max_upload_bytes+1),file.filename or "upload",store,cfg,provider)
        except (ValueError,RuntimeError,OSError,ZeroDivisionError) as e:
            raise HTTPException(422,"Check file format, page count and workspace limits.") from e

@app.get("/pages/{doc}/{page}")
def page(doc:str,page:int):
    path=store.image_path(doc,page)
    if not path: raise HTTPException(404)
    return FileResponse(path)

@app.post("/ask")
def ask(body:AskRequest):
    return answer(body.question,store.chunks(body.document_ids),retriever,provider,body.k)

@app.post("/extract")
def boq(body:ExtractRequest):
    with lock:
        return extract(store.chunks(body.document_ids),provider,store)

@app.get("/audit/{key}")
def audit(key:str): return store.audit(key)

@app.post("/review/{key}")
def review(key:str,body:ReviewPatch):
    evidence={c.id:c for c in store.chunks()}
    try:
        row=store.review(key,body,lambda item:verify_boq(item,evidence))
        return dict(row,webhook=notify(row))
    except KeyError: raise HTTPException(404)
    except Conflict as e: raise HTTPException(409,str(e))
    except ValueError as e: raise HTTPException(422,str(e))

@app.get("/approved.csv")
def export():
    out=io.StringIO()
    writer=csv.writer(out)
    fields=list(BOQDraft.model_fields)[:-1]
    writer.writerow(["id","version",*fields,"evidence"])
    def safe(value):
        s=str(value) if value is not None else ""
        return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s
    for row in store.list_items():
        if row["status"]=="approved":
            p=row["payload"]
            writer.writerow([row["id"],row["version"],*[safe(p[k]) for k in fields],
                             " ".join(c["chunk_id"] for c in p["citations"])])
    return Response(out.getvalue(),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=approved.csv"})

import tempfile
from functools import lru_cache
from .models import Chunk
import httpx

@lru_cache(maxsize=1)
def fixture():
    tmp=tempfile.TemporaryDirectory()
    db=Store(Path(tmp.name))
    demo=Provider(Settings(provider="demo",embedder="hash"))
    ingest((static/"tender.pdf").read_bytes(),"tender.pdf",db,cfg,demo)
    items=extract(db.chunks(),demo,db)["items"]
    return tmp,db,demo,items,Retriever(demo.config)

@app.get("/demo-page/{number}")
def preview(number:int):
    db=fixture()[1]
    path=db.image_path(db.documents()[0]["id"],number)
    if not path: raise HTTPException(404)
    return FileResponse(path)

@app.post("/demo")
def demo(body:AskRequest):
    _,db,model,items,engine=fixture()
    return dict(items=items,answer=answer(body.question,db.chunks(),engine,model,3))

def notify(row):
    url=os.getenv("BUILDSCOPE_WEBHOOK","")
    if not url.startswith("https://"): return "disabled"
    try:
        httpx.post(url,json={k:row[k] for k in ("id","version","status")},timeout=4).raise_for_status()
        return "sent"
    except httpx.HTTPError:
        return "failed"

from .takeoff import build_estimate, TakeoffReview
from .estimate_store import Estimates
from .agent import run_agent
from .exports import estimate_csv

@app.post("/takeoff")
def takeoff(body: ExtractRequest):
    with lock:
        result=build_estimate(store.chunks(body.document_ids),provider)
        ids=Estimates(store).save(result["rows"])
        return dict(result,ids=ids)

@app.post("/estimate-review/{key}")
def estimate_review(key: str,body: TakeoffReview):
    try:
        service=Estimates(store)
        service.review(key,body)
        row=service.get([key])[0]
        return dict(row,webhook=notify(row))
    except KeyError: raise HTTPException(404)
    except Conflict as e: raise HTTPException(409,str(e))
    except ValueError as e: raise HTTPException(422,str(e))

@app.post("/agent")
def agent(body: AskRequest):
    return run_agent(body.question,store.chunks(body.document_ids),provider,retriever)
