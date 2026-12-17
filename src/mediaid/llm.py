"""Ollama client and prompt for the fallback stage.

Uses only the standard library for HTTP so the whole project depends on pydantic alone.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Protocol

from .config import Settings
from .schema import CallStats

SYSTEM_PROMPT = """You identify what a media filename refers to, for a Jellyfin library. Reply with JSON only.

Fields:
- kind: "movie"; "episode" (one file of a TV show or anime); "series" (a season pack or a whole-show folder, not a single episode); "unknown" (not enough information, e.g. a generic folder name).
- title: the show or movie title as the filename spells it. Turn dots and underscores into spaces and drop release junk (resolution, source, codec, audio, language tags, release group, website names). Keep the title's own punctuation and numbers. Never translate it or replace it with a different title.
- year: only if a year appears in the filename, else null. For a show whose name carries a year ("Doctor.Who.2005"), that year.
- season: the season number for episodes and season packs; null if the filename has none (e.g. anime with absolute episode numbers).
- episodes: episode numbers contained in this file, ascending; [] for movies and series.

A 4-digit number right after a movie title is its year, never a season and episode ("Alien.1979" is not S19E79).
When the filename gives no hint whether it is a movie or a show, use what you know about the title.
If you cannot tell what it is, answer {"kind": "unknown", "title": ""}."""

# Few-shot examples. None of these titles occur in evals/dataset.jsonl.
FEW_SHOT: list[tuple[str, dict]] = [
    ("Interstellar.2014.IMAX.2160p.UHD.BluRay.x265-GRP.mkv",
     {"kind": "movie", "title": "Interstellar", "year": 2014, "season": None, "episodes": []}),
    ("The.Expanse.S02E04.Godspeed.1080p.AMZN.WEB-DL.DDP5.1.H.264-GRP.mkv",
     {"kind": "episode", "title": "The Expanse", "year": None, "season": 2, "episodes": [4]}),
    ("[SubsGroup] Naruto Shippuden - 412 [720p][0A1B2C3D].mkv",
     {"kind": "episode", "title": "Naruto Shippuden", "year": None, "season": None, "episodes": [412]}),
    ("Sherlock.S02.1080p.BluRay.x264-GRP",
     {"kind": "series", "title": "Sherlock", "year": None, "season": 2, "episodes": []}),
    ("Downloads (3)",
     {"kind": "unknown", "title": "", "year": None, "season": None, "episodes": []}),
]


def build_messages(name: str) -> list[dict]:
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
    for example, answer in FEW_SHOT:
        msgs.append({"role": "user", "content": example})
        msgs.append({"role": "assistant", "content": json.dumps(answer)})
    msgs.append({"role": "user", "content": name})
    return msgs


class LLMError(RuntimeError):
    """Transport-level failure: connection refused, timeout, HTTP error, model missing."""


class ChatClient(Protocol):
    def chat(self, messages: list[dict], schema: dict) -> tuple[str, CallStats]: ...


class OllamaClient:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or Settings.from_env()

    def _post(self, path: str, body: dict, timeout: float) -> dict:
        req = urllib.request.Request(
            self.s.ollama_url + path,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:200]
            raise LLMError(f"HTTP {e.code} from Ollama: {detail}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise LLMError(f"cannot reach Ollama at {self.s.ollama_url}: {e}") from e
        if isinstance(data, dict) and data.get("error"):
            raise LLMError(str(data["error"]))
        return data

    def chat(self, messages: list[dict], schema: dict) -> tuple[str, CallStats]:
        options = {
            "temperature": 0,          # deterministic: same filename, same answer
            "seed": 7,
            "num_ctx": self.s.num_ctx,
            "num_predict": 160,        # a full answer is ~40-60 tokens; this caps runaway output
            "presence_penalty": 0,     # model default is 1.5; a correct answer *should* repeat the filename's words
        }
        if self.s.threads > 0:
            options["num_thread"] = self.s.threads
        data = self._post(
            "/api/chat",
            {
                "model": self.s.model,
                "messages": messages,
                "format": schema,      # grammar-constrained decoding to this JSON Schema
                "think": False,        # Qwen 3.5 thinks by default; a reasoning trace would multiply output tokens (the slow part on CPU)
                "stream": False,
                "keep_alive": "15m",
                "options": options,
            },
            self.s.timeout_s,
        )
        ns = 1e9
        stats = CallStats(
            prompt_tokens=data.get("prompt_eval_count", 0),
            gen_tokens=data.get("eval_count", 0),
            prompt_s=data.get("prompt_eval_duration", 0) / ns,
            gen_s=data.get("eval_duration", 0) / ns,
            load_s=data.get("load_duration", 0) / ns,
            total_s=data.get("total_duration", 0) / ns,
        )
        return data.get("message", {}).get("content", ""), stats

    # Used by the benchmark to get clean per-configuration memory numbers.
    def unload(self) -> None:
        self._post("/api/generate", {"model": self.s.model, "keep_alive": 0}, 60)

    def loaded_models(self) -> list[dict]:
        req = urllib.request.Request(self.s.ollama_url + "/api/ps")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r).get("models", [])

    def version(self) -> str:
        req = urllib.request.Request(self.s.ollama_url + "/api/version")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r).get("version", "?")
