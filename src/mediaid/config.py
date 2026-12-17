"""Runtime settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    ollama_url: str = "http://localhost:11434"
    model: str = "qwen3.5:4b"
    threads: int = 0  # 0 = Ollama's default
    num_ctx: int = 2048
    max_retries: int = 2
    timeout_s: float = 120.0

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ.get
        return cls(
            ollama_url=env("OLLAMA_URL", cls.ollama_url).rstrip("/"),
            model=env("MEDIAID_MODEL", cls.model),
            threads=int(env("MEDIAID_THREADS", cls.threads)),
            num_ctx=int(env("MEDIAID_NUM_CTX", cls.num_ctx)),
            max_retries=int(env("MEDIAID_MAX_RETRIES", cls.max_retries)),
            timeout_s=float(env("MEDIAID_TIMEOUT", cls.timeout_s)),
        )
