"""Retry / fallback behaviour with a scripted fake model: no Ollama needed."""
import json

from mediaid.llm import LLMError
from mediaid.pipeline import identify
from mediaid.schema import CallStats


class FakeClient:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = 0
        self.seen = []

    def chat(self, messages, schema):
        self.calls += 1
        self.seen.append(messages[-1]["content"])
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return (r if isinstance(r, str) else json.dumps(r)), CallStats(gen_tokens=10, gen_s=1.0)


GOOD = {"kind": "episode", "title": "Spy x Family", "year": None, "season": None, "episodes": [37]}
NAME = "[SubsGroup] Spy x Family - 37 [1080p][ABCD1234].mkv"


def run(name, client, **kw):
    return identify(name, client, mode="hybrid", sleep=lambda s: None, **kw)


def test_valid_first_try():
    c = FakeClient(GOOD)
    r = run(NAME, c)
    assert (r.status, r.source, r.attempts, c.calls) == ("identified", "llm", 1, 1)
    assert r.media.episodes == [37]


def test_malformed_json_then_valid():
    c = FakeClient('{"kind": "episode", "title": "Spy x Fam', GOOD)
    r = run(NAME, c)
    assert r.status == "identified" and r.attempts == 2
    assert "schema" in r.reasons[-1] or any("schema" in x for x in r.reasons)


def test_schema_violation_then_valid():
    bad = {**GOOD, "kind": "movie"}  # movie with episodes -> model validator rejects
    r = run(NAME, FakeClient(bad, GOOD))
    assert r.status == "identified" and r.attempts == 2


def test_hallucinated_episode_never_identified():
    bad = {**GOOD, "episodes": [38]}  # 38 is nowhere in the filename
    c = FakeClient(bad, bad, bad)
    r = run(NAME, c, max_retries=2)
    assert r.status == "needs_review" and c.calls == 3
    assert any("episode 38" in x for x in r.reasons)


def test_swapped_title_rejected():
    bad = {**GOOD, "title": "Naruto"}
    r = run(NAME, FakeClient(bad, bad, bad))
    assert r.status == "needs_review"


def test_year_not_in_name_is_dropped_not_trusted():
    ans = {"kind": "movie", "title": "Paprika", "year": 2006, "season": None, "episodes": []}
    r = run("Paprika.mkv", FakeClient(ans))
    assert r.status == "identified" and r.media.year is None


def test_ollama_down_ends_in_review_not_exception():
    c = FakeClient(LLMError("connection refused"), LLMError("connection refused"), LLMError("connection refused"))
    r = run(NAME, c)
    assert r.status == "needs_review" and r.attempts == 3


def test_unknown_kind_goes_to_review():
    r = run("Paprika.mkv", FakeClient({"kind": "unknown", "title": ""}))
    assert r.status == "needs_review"


def test_executable_never_reaches_model():
    c = FakeClient()
    r = run("Show.S01E01.1080p.WEB.exe", c)
    assert r.status == "rejected" and c.calls == 0


def test_rules_handle_easy_names_without_model():
    c = FakeClient()
    r = run("Breaking.Bad.S03E07.720p.HDTV.x264-GRP.mkv", c)
    assert (r.status, r.source, c.calls) == ("identified", "rules", 0)


SITE = "www.Example-Tracker.org - "


def test_site_prefix_keeps_bracketed_title_for_model():
    # Only the website name is stripped: the [tags] after it may be the title itself.
    c = FakeClient({"kind": "episode", "title": "Hunter x Hunter", "year": None, "season": None, "episodes": [1]})
    r = run(SITE + "[Hunter x Hunter][01][1080p].mkv", c)
    assert "[Hunter x Hunter][01]" in c.seen[0]
    assert (r.status, r.media.title, r.media.episodes) == ("identified", "Hunter x Hunter", [1])


def test_site_prefix_keeps_bracketed_year():
    c = FakeClient({"kind": "movie", "title": "Parasite", "year": 2019, "season": None, "episodes": []})
    r = run(SITE + "[2019] Parasite.mkv", c)
    assert r.status == "identified" and r.media.year == 2019


def test_site_text_cannot_be_passed_off_as_title():
    c = FakeClient(*[{"kind": "movie", "title": "Example Tracker", "year": 2024, "season": None, "episodes": []}] * 3)
    r = identify(SITE + "Some Film 2024 1080p WEB.mkv", c, mode="llm", sleep=lambda s: None)
    assert r.status == "needs_review"
