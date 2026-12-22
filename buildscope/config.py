"""Environment-only configuration. Never store API keys in documents or responses."""
from dataclasses import dataclass, field
import os
from pathlib import Path
from dotenv import load_dotenv

# Load local configuration without overriding system settings.
if os.getenv("BUILDSCOPE_LOAD_ENV") == "1":
    load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)



@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("BUILDSCOPE_DATA_DIR", ".buildscope")))
    provider: str = field(default_factory=lambda: os.getenv("BUILDSCOPE_PROVIDER", "demo"))
    base_url: str = field(default_factory=lambda: os.getenv("BUILDSCOPE_BASE_URL", "http://localhost:11434"))
    api_key: str = field(default_factory=lambda: os.getenv("BUILDSCOPE_API_KEY", ""), repr=False)
    text_model: str = field(default_factory=lambda: os.getenv("BUILDSCOPE_TEXT_MODEL", "qwen2.5:7b"))
    vision_model: str = field(default_factory=lambda: os.getenv("BUILDSCOPE_VISION_MODEL", "qwen2.5vl:7b"))
    embedder: str = field(default_factory=lambda: os.getenv("BUILDSCOPE_EMBEDDER", "hash"))
    embedding_model: str = field(default_factory=lambda: os.getenv("BUILDSCOPE_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"))
    vision_mode: str = field(default_factory=lambda: os.getenv("BUILDSCOPE_VISION_MODE", "auto"))
    ocr_enabled: bool = field(default_factory=lambda: os.getenv("BUILDSCOPE_OCR", "0") == "1")
    max_upload_bytes: int = 25 * 1024 * 1024
    max_pages: int = 100
    max_documents: int = 50
    max_chunks: int = 15000
    max_vision_pages: int = 12
    max_page_chars: int = 40000
    request_timeout: float = 90

    def __post_init__(self):
        if self.provider not in {"demo", "ollama", "openai_compatible"}:
            raise ValueError("Unknown provider")
        if self.embedder not in {"hash", "sentence_transformer"}:
            raise ValueError("Unknown embedder")
        if self.vision_mode not in {"off", "auto", "all"}:
            raise ValueError("Unknown vision mode")
