"""Optional offline Tesseract OCR adapter. Requires the system executable.
OCR is not an LLM or a geometric measurement tool. All transcribed evidence needs review."""
import shutil
import subprocess

def available():
    return shutil.which("tesseract") is not None

def transcribe(png:bytes)->str:
    binary=shutil.which("tesseract")
    if not binary:raise RuntimeError("Tesseract is not installed or is not on PATH.")
    try:
        p=subprocess.run([binary,"stdin","stdout","--psm","11"],input=png,capture_output=True,timeout=25,check=True)
    except (OSError,subprocess.SubprocessError) as exc:
        raise RuntimeError("OCR failed or exceeded its time limit.") from exc
    return p.stdout.decode("utf-8",errors="replace")[:40000]
