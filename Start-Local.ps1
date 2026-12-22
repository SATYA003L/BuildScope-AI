$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

$env:BUILDSCOPE_LOAD_ENV = "1"
$env:Path += ";C:\Program Files\Tesseract-OCR"

& ".\.venv\Scripts\python.exe" -m streamlit run dashboard.py --server.address 127.0.0.1
