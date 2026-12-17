"""identify(): prechecks -> rules -> LLM with validation, retries and a safe fallback.

The contract with the caller: only `status == "identified"` may lead to a rename.
Everything else (bad JSON, schema violations, hallucination-guard failures, Ollama
being down) ends as `needs_review` with the reasons attached, never as an exception
in the middle of a file move.
"""
from __future__ import annotations

import time
from typing import Callable, Literal

from pydantic import ValidationError

from . import guards, rules
from .llm import ChatClient, LLMError, build_messages
from .schema import Identification, MediaID, ollama_format

Mode = Literal["rules", "llm", "hybrid"]
_SCHEMA = ollama_format()


def _short(e: ValidationError) -> str:
    parts = []
    for err in e.errors()[:3]:
        loc = ".".join(str(x) for x in err.get("loc", ())) or "answer"
        parts.append(f"{loc}: {err['msg']}")
    return "; ".join(parts)


def _ask_llm(name: str, client: ChatClient, max_retries: int, sleep: Callable[[float], None],
             res: Identification) -> MediaID | None:
    messages = build_messages(name)
    for attempt in range(1, max_retries + 2):
        res.attempts = attempt
        try:
            raw, stats = client.chat(messages, _SCHEMA)
        except LLMError as e:
            res.reasons.append(f"attempt {attempt}: {e}")
            if attempt <= max_retries:
                sleep(min(2 ** (attempt - 1), 8))
            continue
        res.calls.append(stats)
        try:
            media = MediaID.model_validate_json(raw)
            media, notes = guards.check(media, name)
        except ValidationError as e:
            err = f"schema: {_short(e)}"
        except guards.GuardError as e:
            err = f"guard: {e}"
        else:
            res.reasons.extend(notes)
            return media
        res.reasons.append(f"attempt {attempt}: {err}")
        # Show the model its own answer and what was wrong with it, then ask again.
        messages = messages + [
            {"role": "assistant", "content": raw},
            {"role": "user", "content": f"That answer was rejected: {err}. Reply again with corrected JSON for: {name}"},
        ]
    return None


def identify(name: str, client: ChatClient | None = None, *, mode: Mode = "hybrid",
             max_retries: int = 2, sleep: Callable[[float], None] = time.sleep) -> Identification:
    t0 = time.perf_counter()
    res = Identification(name=name, status="needs_review", source="none")
    try:
        _run(name, client, mode, max_retries, sleep, res)
    finally:
        res.latency_s = time.perf_counter() - t0
    return res


def _run(name, client, mode, max_retries, sleep, res: Identification) -> None:
    # 1. Safety prechecks run in every mode.
    why = rules.reject_reason(name)
    if why:
        res.status, res.source, res.reasons = "rejected", "rules", [why]
        return
    if rules.is_generic(name):
        res.source = "rules"
        res.reasons.append("generic folder name: nothing to identify it by")
        return

    # 2. Deterministic parser.
    if mode in ("rules", "hybrid"):
        media, why = rules.parse(name)
        if media is not None:
            try:
                media, notes = guards.check(media, name)
            except guards.GuardError as e:
                why = f"rule result failed guard: {e}"
            else:
                res.status, res.source, res.media = "identified", "rules", media
                res.reasons.extend(notes)
                return
        res.reasons.append(f"rules abstained: {why}")
        if mode == "rules":
            return

    # 3. LLM fallback.
    if client is None:
        res.reasons.append("no LLM client configured")
        return
    stem = rules.strip_site(name)
    media = _ask_llm(stem, client, max_retries, sleep, res)
    res.source = "llm"
    if media is None:
        res.reasons.append("no valid answer after retries: sent to manual review")
    elif media.kind == "unknown":
        res.media = media
        res.reasons.append("model could not identify it")
    else:
        res.status, res.media = "identified", media
