"""The structured-output contract.

`MediaID` is used twice: its JSON Schema is sent to Ollama as the `format` constraint
(so decoding is grammar-restricted to valid JSON of this shape), and the reply is then
validated against the same model. The grammar stops malformed JSON; the validators stop
well-formed nonsense such as a movie with an episode number.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Kind = Literal["movie", "episode", "series", "unknown"]
EpisodeNo = Annotated[int, Field(ge=0, le=5000)]


class MediaID(BaseModel):
    """What one filename (or release folder name) refers to."""

    model_config = ConfigDict(extra="forbid")

    kind: Kind = Field(
        description="movie; episode (one file of a show); series (season pack or whole-show folder); unknown"
    )
    title: str = Field(default="", max_length=120, description="Title as the filename spells it, cleaned up")
    year: int | None = Field(default=None, ge=1880, le=2100, description="Year, only if it is in the filename")
    season: int | None = Field(default=None, ge=0, le=100, description="Season number, null if none in the filename")
    episodes: list[EpisodeNo] = Field(
        default_factory=list, max_length=12, description="Episode numbers in this file, ascending"
    )

    @model_validator(mode="after")
    def _consistent(self) -> "MediaID":
        self.title = " ".join(self.title.split())
        if self.kind == "unknown":
            return self
        if not self.title:
            raise ValueError("title is empty")
        if self.kind == "movie" and (self.season is not None or self.episodes):
            raise ValueError("a movie cannot have a season or episode numbers")
        if self.kind == "episode" and not self.episodes:
            raise ValueError("kind 'episode' needs at least one episode number")
        if self.kind == "series" and self.episodes:
            raise ValueError("kind 'series' is a season pack or show folder; a single file is kind 'episode'")
        if self.episodes != sorted(set(self.episodes)):
            raise ValueError("episodes must be unique and ascending")
        return self


def ollama_format() -> dict:
    """JSON Schema handed to Ollama's `format` field."""
    return MediaID.model_json_schema()


class CallStats(BaseModel):
    """Timing and token counts Ollama reports for one /api/chat call."""

    prompt_tokens: int = 0
    gen_tokens: int = 0
    prompt_s: float = 0.0
    gen_s: float = 0.0
    load_s: float = 0.0
    total_s: float = 0.0


class Identification(BaseModel):
    """Pipeline result for one name. Only status == 'identified' may be acted on."""

    name: str
    status: Literal["identified", "needs_review", "rejected"]
    source: Literal["rules", "llm", "none"]
    media: MediaID | None = None
    reasons: list[str] = Field(default_factory=list)
    attempts: int = 0
    calls: list[CallStats] = Field(default_factory=list)
    latency_s: float = 0.0
