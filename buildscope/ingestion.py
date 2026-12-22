"""PDF/image ingestion: native text + layout tables + optional vision transcription."""
import hashlib
import io
import re
import shutil
from pathlib import Path
from uuid import uuid4
import fitz
from PIL import Image
from .models import Chunk
from .providers import ModelError
from .ocr import transcribe

Image.MAX_IMAGE_PIXELS = 40_000_000

def tables_on_page(page):
    """Convert detected tables into header-aware pipe rows (one row per evidence chunk)."""
    if not hasattr(page, "find_tables"):
        return []
    rows = []
    for table in page.find_tables().tables:
        matrix = table.extract()
        if len(matrix) < 2:
            continue
        def clean(cell):
            return re.sub(r"\s+", " ", str(cell or "")).strip().replace("|","/")
        header = " | ".join(map(clean,matrix[0]))
        for row in matrix[1:]:
            values = " | ".join(map(clean,row))
            if values.strip(" |"):
                rows.append(header + "\n" + values)
    return rows

def chunk_text(text, limit=900, overlap=120):
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return []
    pieces = []
    pos = 0
    while pos < len(text):
        end = min(len(text), pos+limit)
        if end < len(text):
            boundary = max(text.rfind("\n",pos+limit//2,end),text.rfind(" ",pos+limit//2,end))
            if boundary > pos:
                end = boundary
        pieces.append(text[pos:end].strip())
        if end == len(text):
            break
        pos = max(pos+1,end-overlap)
    return pieces

def vision_chunks(text):
    """Retain table headers alongside consecutive rows, plus general visible prose."""
    lines = text.splitlines()
    header = None
    result = []
    normal = []
    for line in lines:
        if "|" in line:
            row = line.strip().strip("|").strip()
            if not row or all(c in "-:| " for c in row):
                continue
            if header is None or (re.search(r"\b(?:description|item|qty|quantity|element|work|rate)\b",row,re.I) and re.search(r"\b(?:unit|length|quantity|qty|currency)\b",row,re.I)):
                header = row
            else:
                result.append(header+"\n"+row)
        else:
            header = None
            normal.append(line)
    return result + chunk_text("\n".join(normal))

def ingest(data, filename, store, settings, provider):
    if not data or len(data)>settings.max_upload_bytes:
        raise ValueError("File empty or exceeds upload size limit")
    digest = hashlib.sha256(data).hexdigest()
    existing = store.find_document(digest)
    if existing:
        return {**existing,"duplicate":True}
    doc_id = uuid4().hex
    directory = store.images / doc_id
    directory.mkdir()
    doc = None
    warnings = []
    chunks = []
    used_vision = 0
    try:
        if data.startswith(b"%PDF"):
            doc = fitz.open(stream=data,filetype="pdf")
            if doc.needs_pass or not 1 <= len(doc) <= settings.max_pages:
                raise ValueError("Encrypted, empty, or oversized PDF")
            n = len(doc)
        else:
            with Image.open(io.BytesIO(data)) as original:
                if original.format not in {"PNG","JPEG"} or original.width * original.height > 40_000_000:
                    raise ValueError("Upload only PDF, PNG, or JPEG")
                image = original.convert("RGB")
                image.thumbnail((1800,1800))
            n = 1
        for i in range(n):
            page_number=i+1
            native = ""
            rows = []
            image_heavy = doc is None
            if doc is not None:
                page = doc[i]
                native = page.get_text(sort=True)[:settings.max_page_chars]
                image_heavy = bool(page.get_images(full=True))
                try:
                    rows = tables_on_page(page)
                except Exception:
                    warnings.append(f"Page {page_number}: table layout detection failed; native text retained.")
                # Bound pixel dimensions for unusually large engineering drawings.
                scale = min(2.0, 1800/max(page.rect.width,page.rect.height,1))
                png = page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False).tobytes("png")
            else:
                buf = io.BytesIO()
                image.save(buf,format="PNG")
                png = buf.getvalue()
            (directory/f"{page_number}.png").write_bytes(png)
            segments = [("table",r) for r in rows[:300]] + [("native",t) for t in chunk_text(native)]
            wants_vision = settings.vision_mode=="all" or (settings.vision_mode=="auto" and (len(native.strip())<80 or image_heavy))
            # Local OCR first for pages with insufficient native text.
            if settings.ocr_enabled and len(native.strip()) < 80:
                try:
                    text = transcribe(png)
                    segments.extend(
                        ("ocr", t) for t in chunk_text(text, limit=1200, overlap=250)
                    )
                    warnings.append(
                        f"Page {page_number}: OCR transcription requires source inspection."
                    )
                except RuntimeError as exc:
                    warnings.append(f"Page {page_number}: {exc}")

            # Use vision selectively when evidence remains insufficient.
            evidence_chars = sum(len(t) for _, t in segments)

            wants_vision = (
                settings.vision_mode == "all"
                or (
                    settings.vision_mode == "auto"
                    and (evidence_chars < 80 or doc is None)
                )
            )

            if wants_vision and provider.enabled:
                if used_vision >= settings.max_vision_pages:
                    warnings.append(
                        f"Page {page_number}: vision page limit reached."
                    )
                else:
                    used_vision += 1
                    try:
                        transcription = provider.vision(png)[
                            :settings.max_page_chars
                        ]
                        segments.extend(
                            ("vision", t)
                            for t in vision_chunks(transcription)
                        )
                        warnings.append(
                            f"Page {page_number}: vision transcription must be checked against the page image."
                        )
                    except ModelError as exc:
                        warnings.append(f"Page {page_number}: {exc}")

                        if "HTTP 429" in str(exc):
                            used_vision = settings.max_vision_pages
                            warnings.append(
                                "Further vision requests paused for this document due to provider rate limits."
                            )
            if not segments:
                warnings.append(f"Page {page_number}: no searchable evidence; review source image.")
            for j,(source,text) in enumerate(segments):
                if text.strip():
                    chunks.append(Chunk(id=f"{doc_id}:{page_number}:{j}",document_id=doc_id,page=page_number,source=source,text=text))
        metadata={"id":doc_id,"name":Path(filename.replace("\\","/")).name[:200] or "document",
                  "digest":digest,"pages":n,"warnings":warnings}
        store.add_document(metadata,chunks,settings.max_documents,settings.max_chunks)
        return {**store.document(doc_id),"duplicate":False,"chunk_count":len(chunks)}
    except Exception:
        shutil.rmtree(directory,ignore_errors=True)
        existing=store.find_document(digest)
        if existing:
            return {**existing,"duplicate":True}
        raise
    finally:
        if doc is not None:
            doc.close()
