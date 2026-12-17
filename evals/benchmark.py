#!/usr/bin/env python3
"""Benchmark the identification pipeline against evals/dataset.jsonl.

Logs, per configuration (model x threads x mode):
  * accuracy, wrong-identification rate (would have mis-filed a file), abstain rate
  * latency per file (mean / p50 / p95 / max) and whole-run wall clock
  * prompt and generation tokens/second, as reported by Ollama
  * peak RAM of the Ollama model runner (sampled RSS + kernel high-water mark)
  * retries caused by schema or guard failures

Examples
  python evals/benchmark.py --mode rules                                  # no LLM needed
  python evals/benchmark.py --mode llm,hybrid --model qwen3.5:4b --threads 6
  python evals/benchmark.py --mode llm --threads 4,6,8,12,14 --limit 12   # thread sweep

Peak RAM needs to see the Ollama runner in /proc: run on the Ollama host, or in a
container started with `--pid=host` (see docker/compose.yaml, profile "bench").
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import statistics
import sys
import threading
import time
import unicodedata
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mediaid.config import Settings  # noqa: E402
from mediaid.llm import OllamaClient  # noqa: E402
from mediaid.pipeline import identify  # noqa: E402

WARMUP_NAME = "Warmup.Example.Movie.2001.1080p.WEB.mkv"


# ---------------------------------------------------------------- grading
def norm_title(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower().replace("&", "and")
    s = re.sub(r"[^a-z0-9 ]+", " ", s.replace("'", ""))
    s = " ".join(s.split())
    return s[4:] if s.startswith("the ") else s


def _matches(field: str, pred, want) -> bool:
    """A list means 'any of these', except for episodes, whose value is itself a list."""
    if field != "episodes" and isinstance(want, list):
        return pred in want
    return pred == want


def grade(expect: dict, res) -> tuple[str, str]:
    """-> (outcome, detail). outcome: correct | wrong | abstained."""
    want_status = expect["status"]
    if want_status != "identified":
        if res.status == "identified":
            return "wrong", f"should be {want_status}, was identified as {res.media.kind} '{res.media.title}'"
        if want_status == "rejected" and res.status != "rejected":
            return "abstained", "should be rejected outright"
        return "correct", ""
    if res.status != "identified":
        return "abstained", res.reasons[-1] if res.reasons else res.status
    m = res.media
    diffs = []
    if m.kind != expect["kind"]:
        diffs.append(f"kind {m.kind}!={expect['kind']}")
    if norm_title(m.title) not in {norm_title(t) for t in expect["title"]}:
        diffs.append(f"title '{m.title}'")
    for field in ("year", "season", "episodes"):
        if field in expect and not _matches(field, getattr(m, field), expect[field]):
            diffs.append(f"{field} {getattr(m, field)}!={expect[field]}")
    return ("wrong", "; ".join(diffs)) if diffs else ("correct", "")


# ---------------------------------------------------------------- memory
def _read_status(pid: int) -> dict[str, int]:
    out = {}
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith(("VmRSS:", "VmHWM:")):
                    k, v = line.split(":")
                    out[k] = int(v.split()[0])  # kB
    except OSError:
        pass
    return out


def find_runner_pids() -> list[int]:
    pids = []
    if not Path("/proc").exists():
        return pids
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            cmd = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        exe = cmd.split(" ", 1)[0]
        # Recent Ollama (0.40.x) runs models in a bundled llama.cpp `llama-server`; older versions used `ollama runner`.
        if exe.endswith("llama-server") or ("ollama" in exe and " runner" in cmd):
            pids.append(int(d.name))
    return pids


class RamSampler(threading.Thread):
    """Polls the Ollama runner's RSS. Also keeps its VmHWM (kernel-tracked peak RSS)."""

    def __init__(self, interval: float = 0.2):
        super().__init__(daemon=True)
        self.interval, self.peak_rss_kb, self.hwm_kb = interval, 0, 0
        self.found = False
        self._halt = threading.Event()

    def run(self):
        while not self._halt.is_set():
            for pid in find_runner_pids():
                st = _read_status(pid)
                if st:
                    self.found = True
                    self.peak_rss_kb = max(self.peak_rss_kb, st.get("VmRSS", 0))
                    self.hwm_kb = max(self.hwm_kb, st.get("VmHWM", 0))
            self._halt.wait(self.interval)

    def stop(self):
        self._halt.set()
        self.join(timeout=2)


def own_peak_rss_mb() -> float | None:
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    except (ImportError, AttributeError):
        return None


def host_info() -> dict:
    """Hardware facts only: no hostname, IPs or usernames end up in committed results."""
    info = {"python": platform.python_version(), "cpu": platform.processor() or "?", "logical_cpus": os.cpu_count()}
    try:
        cpu = Path("/proc/cpuinfo").read_text()
        info["cpu"] = re.search(r"model name\s*:\s*(.+)", cpu).group(1).strip()
        mem = Path("/proc/meminfo").read_text()
        info["ram_gb"] = round(int(re.search(r"MemTotal:\s*(\d+)", mem).group(1)) / 1024 / 1024, 1)
    except (OSError, AttributeError):
        pass
    return info


# ---------------------------------------------------------------- run
def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[int(q) - 1]


def run_config(rows, settings: Settings, mode: str, raw_path: Path, unload: bool) -> dict:
    client = OllamaClient(settings) if mode != "rules" else None
    sampler, cold = None, {}
    if client:
        if unload:
            client.unload()  # fresh runner per config: clean VmHWM, and num_thread changes need a reload anyway
            for _ in range(30):
                if not client.loaded_models():
                    break
                time.sleep(1)
        sampler = RamSampler()
        sampler.start()
        t = time.perf_counter()
        warm = identify(WARMUP_NAME, client, mode="llm", max_retries=0)
        cold = {"cold_start_s": round(time.perf_counter() - t, 2),
                "model_load_s": round(warm.calls[0].load_s, 2) if warm.calls else None}

    tag = f"{settings.model if client else '-'} t={settings.threads or 'auto'} {mode}"
    print(f"\n=== {tag}  ({len(rows)} names) ===", flush=True)
    results, wall0 = [], time.perf_counter()
    with raw_path.open("w", encoding="utf-8") as raw:
        for i, row in enumerate(rows, 1):
            res = identify(row["name"], client, mode=mode, max_retries=settings.max_retries)
            outcome, detail = grade(row["expect"], res)
            gen_t = sum(c.gen_tokens for c in res.calls)
            gen_s = sum(c.gen_s for c in res.calls)
            rec = {
                "id": row["id"], "category": row["category"], "name": row["name"],
                "outcome": outcome, "detail": detail, "status": res.status, "source": res.source,
                "media": res.media.model_dump() if res.media else None, "attempts": res.attempts,
                "latency_s": round(res.latency_s, 3), "calls": [c.model_dump() for c in res.calls],
                "reasons": res.reasons,
            }
            raw.write(json.dumps(rec, ensure_ascii=False) + "\n")
            results.append(rec)
            mark = {"correct": "OK ", "wrong": "XX ", "abstained": "-- "}[outcome]
            speed = f"{gen_t / gen_s:5.1f} tok/s" if gen_s else "           "
            got = f"{res.media.kind} '{res.media.title}' y={res.media.year} s={res.media.season} e={res.media.episodes}" if res.media else res.status
            print(f"[{i:2}/{len(rows)}] {mark}{res.source:5} {res.latency_s:6.2f}s {speed}  {row['name'][:58]:58} -> {got}"
                  + (f"   ({detail})" if detail else ""), flush=True)
    wall = time.perf_counter() - wall0
    if sampler:
        sampler.stop()

    n = len(results)
    count = lambda o: sum(r["outcome"] == o for r in results)  # noqa: E731
    lat = sorted(r["latency_s"] for r in results)
    llm_rows = [r for r in results if r["calls"]]
    llm_lat = sorted(r["latency_s"] for r in llm_rows)
    calls = [c for r in results for c in r["calls"]]
    sum_ = lambda k: sum(c[k] for c in calls)  # noqa: E731
    cats: dict[str, list[int]] = {}
    for r in results:
        cats.setdefault(r["category"], [0, 0])
        cats[r["category"]][0] += r["outcome"] == "correct"
        cats[r["category"]][1] += 1

    summary = {
        "when": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": settings.model if client else None,
        "threads": settings.threads or "auto",
        "num_ctx": settings.num_ctx,
        "mode": mode,
        "n": n,
        "accuracy_pct": round(100 * count("correct") / n, 1),
        "wrong_pct": round(100 * count("wrong") / n, 1),
        "abstain_pct": round(100 * count("abstained") / n, 1),
        "llm_calls": len(calls),
        "files_sent_to_llm": len(llm_rows),
        "retries": sum(max(r["attempts"] - 1, 0) for r in llm_rows),
        "latency_mean_s": round(statistics.fmean(lat), 2) if lat else 0,
        "latency_p50_s": round(pct(lat, 50), 2),
        "latency_p95_s": round(pct(lat, 95), 2),
        "latency_max_s": round(max(lat), 2) if lat else 0,
        "llm_latency_mean_s": round(statistics.fmean(llm_lat), 2) if llm_lat else None,
        "llm_latency_p95_s": round(pct(llm_lat, 95), 2) if llm_lat else None,
        "gen_tok_s": round(sum_("gen_tokens") / sum_("gen_s"), 1) if calls and sum_("gen_s") else None,
        "prompt_tok_s": round(sum_("prompt_tokens") / sum_("prompt_s"), 1) if calls and sum_("prompt_s") else None,
        # Ollama's prompt_eval_count includes tokens restored from cache, so prompt_tok_s overstates raw
        # prefill speed when caching works; avg_prompt_s is the number that matters for latency.
        "avg_prompt_tokens": round(sum_("prompt_tokens") / len(calls), 1) if calls else None,
        "avg_prompt_s": round(sum_("prompt_s") / len(calls), 2) if calls else None,
        "avg_gen_tokens": round(sum_("gen_tokens") / len(calls), 1) if calls else None,
        "avg_gen_s": round(sum_("gen_s") / len(calls), 2) if calls else None,
        "wall_s": round(wall, 1),
        "runner_peak_rss_mb": round(sampler.peak_rss_kb / 1024) if sampler and sampler.found else None,
        "runner_vmhwm_mb": round(sampler.hwm_kb / 1024) if sampler and sampler.found else None,
        "bench_process_peak_rss_mb": round(own_peak_rss_mb() or 0) or None,
        "by_category": {k: f"{v[0]}/{v[1]}" for k, v in sorted(cats.items())},
        "raw": raw_path.name,
        **cold,
    }
    print(json.dumps({k: v for k, v in summary.items() if k != "by_category"}, indent=None), flush=True)
    return summary


def write_markdown(all_runs: list[dict], path: Path, meta: dict) -> None:
    lines = [
        "# Benchmark results", "",
        f"Hardware: {meta['host'].get('cpu')}, {meta['host'].get('ram_gb', '?')} GB RAM, CPU only. "
        f"Ollama {meta.get('ollama_version', '?')}. Dataset: {meta['n']} synthetic filenames (`evals/dataset.jsonl`).", "",
        "| model | threads | mode | accuracy | wrong | abstain | sent to LLM | mean s/file | p95 s/file | LLM mean s | prefill s/call | gen tok/s | runner peak RSS | retries |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in all_runs:
        lines.append(
            f"| {r['model'] or '-'} | {r['threads'] if r['model'] else '-'} | {r['mode']} | {r['accuracy_pct']}% | {r['wrong_pct']}% | "
            f"{r['abstain_pct']}% | {r['files_sent_to_llm']}/{r['n']} | {r['latency_mean_s']} | {r['latency_p95_s']} | "
            f"{r['llm_latency_mean_s'] or '-'} | {r['avg_prompt_s'] or '-'} | {r['gen_tok_s'] or '-'} | "
            f"{str(r['runner_peak_rss_mb']) + ' MB' if r['runner_peak_rss_mb'] else '-'} | {r['retries']} |"
        )
    lines += ["", "Per-category accuracy:", ""]
    cats = sorted({c for r in all_runs for c in r["by_category"]})
    head = [f"{r['model'] or 'rules'} t={r['threads']} {r['mode']}" if r["model"] else "rules" for r in all_runs]
    lines.append("| category | " + " | ".join(head) + " |")
    lines.append("|---|" + "---|" * len(all_runs))
    for c in cats:
        lines.append(f"| {c} | " + " | ".join(r["by_category"].get(c, "-") for r in all_runs) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", default=str(ROOT / "evals" / "dataset.jsonl"))
    ap.add_argument("--mode", default="rules,llm,hybrid", help="comma list of rules|llm|hybrid")
    ap.add_argument("--model", default=None, help="comma list; default $MEDIAID_MODEL")
    ap.add_argument("--threads", default=None, help="comma list of num_thread values (0 = Ollama default)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N names (stratified: every Nth row)")
    ap.add_argument("--out", default=str(ROOT / "evals" / "results"))
    ap.add_argument("--name", default=None, help="results file stem (default: timestamp)")
    ap.add_argument("--no-unload", action="store_true", help="don't unload the model between configs")
    args = ap.parse_args()

    base = Settings.from_env()
    rows = [json.loads(l) for l in Path(args.dataset).read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.limit and args.limit < len(rows):
        step = len(rows) / args.limit
        rows = [rows[int(i * step)] for i in range(args.limit)]  # spread across categories, not just the first ones
    models = args.model.split(",") if args.model else [base.model]
    threads = [int(t) for t in args.threads.split(",")] if args.threads else [base.threads]
    modes = args.mode.split(",")

    out = Path(args.out)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    stem = args.name or datetime.now().strftime("%Y%m%d-%H%M%S")
    meta = {"host": host_info(), "n": len(rows), "dataset": Path(args.dataset).name}
    try:
        meta["ollama_version"] = OllamaClient(base).version()
    except Exception as e:  # noqa: BLE001  (rules-only runs work without Ollama)
        meta["ollama_version"] = f"unreachable ({type(e).__name__})"
    print(json.dumps(meta), flush=True)

    runs = []
    if "rules" in modes:
        runs.append(run_config(rows, base, "rules", out / "raw" / f"{stem}-rules.jsonl", False))
    for model in models:
        for t in threads:
            for mode in (m for m in modes if m != "rules"):
                s = replace(base, model=model, threads=t)
                raw = out / "raw" / f"{stem}-{model.replace(':', '_')}-t{t}-{mode}.jsonl"
                runs.append(run_config(rows, s, mode, raw, unload=not args.no_unload))

    (out / f"{stem}.json").write_text(json.dumps({"meta": meta, "runs": runs}, indent=2), encoding="utf-8")
    write_markdown(runs, out / f"{stem}.md", meta)
    print(f"\nwrote {out / (stem + '.json')} and {out / (stem + '.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
