from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

ProviderName = Literal["auto", "openai", "gemini", "ollama", "local"]


def _load_dotenv(env_path: Path) -> None:
    """Load simple KEY=VALUE pairs from .env if present without overriding env."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


ROOT_DIR = Path(__file__).resolve().parents[2]
_load_dotenv(ROOT_DIR / ".env")


@dataclass
class Settings:
    """Mutable runtime settings so users can configure LLM/RAG providers via .env or UI."""

    llm_provider: ProviderName = field(
        default_factory=lambda: os.getenv("LLM_PROVIDER", "auto").lower()  # type: ignore[return-value]
    )
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
    openai_embedding_model: str = field(
        default_factory=lambda: os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
    )

    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    gemini_embedding_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_EMBEDDING_MODEL", "text-embedding-004")
    )

    ollama_base_url: str = field(
        default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
    )
    ollama_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b"))
    ollama_embedding_model: str = field(
        default_factory=lambda: os.getenv("OLLAMA_EMBEDDING_MODEL", "nomic-embed-text")
    )

    data_dir: Path = field(
        default_factory=lambda: ROOT_DIR / os.getenv("DATA_DIR", "data")
    )
    max_sql_rows: int = field(
        default_factory=lambda: int(os.getenv("MAX_SQL_ROWS", "500"))
    )

    def resolved_provider(self) -> Literal["openai", "gemini", "ollama", "local"]:
        """Resolve 'auto' to the highest-priority configured provider."""
        if self.llm_provider != "auto":
            if self.llm_provider == "openai" and not self.openai_api_key:
                return "local"
            if self.llm_provider == "gemini" and not self.gemini_api_key:
                return "local"
            return self.llm_provider  # type: ignore[return-value]
        if self.openai_api_key:
            return "openai"
        if self.gemini_api_key:
            return "gemini"
        return "local"

    def active_model_label(self) -> str:
        provider = self.resolved_provider()
        if provider == "openai":
            return f"OpenAI ({self.openai_model})"
        if provider == "gemini":
            return f"Gemini ({self.gemini_model})"
        if provider == "ollama":
            return f"Ollama ({self.ollama_model})"
        return "Local Semantic SQL + Hybrid RAG"


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
