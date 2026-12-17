# media-id-llm

**Identify messy media filenames for a Jellyfin library, using deterministic rules first and a small local LLM (CPU only) as a schema-validated fallback.**

This is the identification stage of my homelab media pipeline, pulled out into a standalone, tested component. It runs on a 35 W Intel mini PC with no GPU, and it is built around one rule: **a wrong rename is worse than no rename.** An LLM answer can only move a file after it passes schema validation and cross-checks against the filename. Everything else goes to a manual-review list.

| On 55 tricky filenames, i5-13500T, no GPU | rules only | LLM only (qwen3.5:4b) | **hybrid (qwen3.5:4b)** | **hybrid (qwen3:8b)** |
|---|---|---|---|---|
| Accuracy | 73% | 98% | **100%** | **100%** |
| Wrong identifications (would mis-file) | **0%** | 2% | **0%** | **0%** |
| Sent to manual review | 27% | 0% | 0% | 0% |
| Mean time per file | <1 ms | 9.16 s | 2.92 s | **1.59 s** |
| Model RAM (runner peak RSS) | 0 | 3.8 GB | 3.7 GB | 5.5 GB |

Read the [caveats](#limitations-and-honest-caveats) before quoting the 100%: it's 55 synthetic names, not a held-out production sample.

---

## Why this exists

Sonarr/Radarr's filename parser handles clean scene names well. My import log showed where it breaks:

| Pattern | Example (synthetic) | What went wrong |
|---|---|---|
| Year read as season + episode | `Blade.Runner.1982.Final.Cut…` | Parsed as **S19E82** and sent to the TV manager |
| Dotted acronyms | `S.W.A.T.2017.S07E03…`, `L.A.Confidential.1997…` | Every dot looks like a word break |
| Absolute anime numbering | `[Group] One Piece - 1089 [1080p]` | No `SxxEyy` to anchor on |
| Bare titles / folders | `Paprika.mkv`, `Cowboy Bebop` | No year and no episode marker: movie or show? |
| Year ranges | `Samurai Jack (2001-2017) - 1080p` | A show folder, or a movie collection? |
| Obfuscation and spam | `…1O8Op…` (letter O), `www.Site.org - Title…` | Breaks quality and title parsing |
| Disguised executables | `Show.S03E05.1080p.WEB.H264-GRP.exe` | Malware dressed up as an episode |
| Generic folders | `Multiple files`, `New folder (2)` | Nothing to identify |

An LLM handles most of these well, because it knows *Cowboy Bebop* is a series and *Paprika* is a film. It also hallucinates, is slow on a CPU, and sometimes returns broken JSON. This project is the engineering around those weaknesses.

## Architecture

```mermaid
flowchart LR
    A[filename or<br/>release folder] --> B{Prechecks}
    B -- ".exe/.scr/.lnk…" --> R[rejected]
    B -- "generic name" --> Q[needs_review]
    B --> C{Rules parser}
    C -- "unambiguous<br/>(73% of test set)" --> G
    C -- "abstains + reason" --> D["Qwen via Ollama<br/>format = JSON Schema<br/>think = false, temp 0"]
    D --> V{Pydantic<br/>validation}
    V -- invalid --> RT[retry with the<br/>error fed back<br/>max 2]
    RT --> D
    V --> G{Filename guards<br/>numbers & title<br/>must appear}
    G -- fail --> RT
    RT -- "retries exhausted /<br/>Ollama down" --> Q
    G -- pass --> I[identified]
    I --> N["Jellyfin path<br/>Shows/Title/Season 01/…"]
    N --> M["move (only with --apply)<br/>+ undo manifest"]
```

Deployment on the homelab:

```
┌───────────── mini PC 1: i5-13500T, 16 GB, no GPU ─────────────┐      ┌──── mini PC 2 ────┐
│  docker network (internal, no published Ollama port)           │      │ Jellyfin          │
│  ┌──────────────┐   HTTP /api/chat   ┌──────────────────────┐  │      │ Sonarr / Radarr   │
│  │ mediaid      │ ─────────────────▶ │ ollama → llama-server│  │      │ media disk        │
│  │ (this repo)  │ ◀── JSON (schema) ─│ qwen3.5:4b  Q4_K_M   │  │      └─────────▲─────────┘
│  └──────┬───────┘                    └──────────────────────┘  │                │
│         │ organize --apply: moves files into the library share ────────────────┘
└─────────┴───────────────────────────────────────────────────────┘
```

### Layers of defense against a bad rename

1. **Grammar-constrained decoding.** The Pydantic model's JSON Schema is passed as Ollama's `format`, so the sampler can only emit tokens that form JSON of that shape.
2. **Pydantic validation.** This catches valid JSON that makes no sense: a `movie` with episode numbers, an `episode` with none, a season of 400, unsorted episode lists, extra keys.
3. **Filename guards** (`src/mediaid/guards.py`). Every season and episode number must literally appear in the filename. Most of the title's words must appear in it too, so the model can't translate the title or swap in a "better-known" one. A year that isn't in the filename is dropped rather than trusted.
4. **Retry with feedback.** A rejected answer goes back to the model along with the exact validation error, up to 2 times.
5. **Safe fallback.** If retries run out, or Ollama times out, refuses the connection or returns an HTTP error, the result is `needs_review` with the reasons attached. The rename path never sees an exception.
6. **Moves are a dry run by default.** `--apply` writes an append-only undo manifest *per file*, the tool never overwrites an existing target, and `mediaid undo` reverses a run.

## Benchmark results

Measured on the homelab box itself: **Intel i5-13500T** (6 P-cores + 8 E-cores, 20 threads, 35 W), 16 GB dual-channel RAM (14.8 GB visible), Ubuntu Server, Docker, Ollama 0.40.21, CPU only (the box's existing Ollama container, see [caveats](#limitations-and-honest-caveats)). 55 synthetic filenames in [`evals/dataset.jsonl`](evals/dataset.jsonl), across 24 failure categories.

* **accuracy**: every field matches the label
* **wrong**: the pipeline *would have filed it in the wrong place* (the number that matters most)
* **abstain**: sent to manual review instead

| Configuration | Accuracy | Wrong | Abstain | Sent to LLM | Mean s/file | p95 s/file | Mean s per LLM file | Prefill s/call | Output tok/s | Runner peak RSS | Whole run |
|---|---|---|---|---|---|---|---|---|---|---|---|
| rules only | 72.7% | 0% | 27.3% | 0/55 | <0.001 | <0.001 | - | - | - | - | <0.1 s |
| qwen3.5:4b, 14 threads, LLM only | 98.2% | 1.8% | 0% | 48/55 | 9.16 | 10.95 | 10.50 | 7.77 | 12.8 | 3,847 MB | 504 s |
| qwen3.5:4b, 14 threads, **hybrid** | **100%** | **0%** | 0% | 15/55 | 2.92 | 10.87 | 10.70 | 7.95 | 12.7 | 3,696 MB | 160 s |
| qwen3:8b, 6 threads, LLM only | 98.2% | 1.8% | 0% | 48/55 | 5.47 | 7.16 | 6.27 | 1.65 | 7.6 | 5,451 MB | 301 s |
| qwen3:8b, 6 threads, **hybrid** | **100%** | **0%** | 0% | 15/55 | **1.59** | 6.28 | 5.83 | 1.27 | 7.6 | 5,450 MB | **87 s** |

Cold start (model load plus the first request) is 13–16 s for the 4B and 25–28 s for the 8B. The benchmark runs it as a separate warm-up and leaves it out of per-file latency.

**What each stage contributes**, per category ([full table](evals/results/full-qwen3.5-4b.md)):

| Category | Rules | LLM only (4B) | Hybrid (4B) |
|---|---|---|---|
| dotted acronyms (`S.W.A.T.`, `M.A.S.H.`, `S.H.I.E.L.D.`) | abstain 0/4 | 4/4 | 4/4 |
| absolute anime numbering | abstain 0/3 | 3/3 | 3/3 |
| bare titles (`Paprika.mkv`, `Cowboy Bebop`) | abstain 0/3 | 3/3 | 3/3 |
| year ranges / `Title (Year)` folders | abstain 0/3 | 3/3 | 3/3 |
| numeric titles (`2012.2009`, `Blade.Runner.2049.2017`) | 5/5 | **4/5** | 5/5 |
| multi-episode (`S02E12-E13`, `S04E03E04`) | 2/2 | 2/2 (8B: **1/2**) | 2/2 |
| site spam (`www.Example-Tracker.org - [2019] Parasite.mkv`) | abstain 2/4 | 4/4 | 4/4 |
| everything else (16 categories) | 31/31 | 31/31 | 31/31 |

The two LLM-only errors are the reason the design is hybrid:

* qwen3.5:4b read `Blade.Runner.2049.2017…` as *Blade Runner* (2017). It took 2049 for junk because it "knows" the 1982 film.
* qwen3:8b took the episode title as the show: `Friends.S02E12-E13.The.One.After.the.Superbowl…` → *The One After the Superbowl*.

Both answers were valid JSON, passed the schema, and every word appeared in the filename, so no guard could catch them. The regex parser gets both right in under a millisecond. **Rules handle what rules are good at. The model only sees the 27% of names that rules refuse to guess on, and there the model was right every time.**

Retries: 0 in all 126 live model calls of the full run, and none in the thread sweep. With grammar-constrained decoding, neither model produced invalid JSON or a schema violation on this set. The retry and fallback paths are covered by unit tests that script malformed JSON, schema violations, hallucinated episode numbers, swapped titles and Ollama outages (`tests/test_pipeline.py`).

Full per-file logs (raw model output, retries, reasons) are written to `evals/results/raw/`. Summaries are in [`evals/results/`](evals/results/).

## Hardware and quantization trade-offs

### The memory budget

The box has 16 GB (14.8 GB visible) and also runs a photo server with ML workers, DNS, monitoring and a chat front-end. I gave the LLM a **10–12 GB ceiling**, and the compose file enforces 8 GB on the Ollama container. Both models fit with room to spare:

| | qwen3.5:4b Q4_K_M | qwen3:8b Q4_K_M |
|---|---|---|
| Parameters | 4.2B (+0.33B vision projector) | 8.2B |
| File size | 3.3 GB | 5.2 GB |
| Runner peak RSS, `num_ctx` 2048 | **3.8 GB** | **5.5 GB** |
| Output speed | 12.7 tok/s | 7.6 tok/s |

**Why Q4_K_M.** On a CPU, generating each token means streaming every weight from RAM once, so output speed is roughly *memory bandwidth ÷ model size*. The measurements match that closely: 12.7 tok/s × ~2.7 GB of weights is about 34 GB/s, and 7.6 tok/s × ~5 GB is about 38 GB/s. Both models hit the same bandwidth ceiling from different directions. That makes the quantization level a direct speed knob. Q8_0 would roughly double the bytes per token and halve output speed, and FP16 would quadruple them. Q4_K_M is the usual quality/size sweet spot for 4–8B models. I measured only Q4_K_M; the Q8 numbers are that bandwidth arithmetic, not a benchmark.

**Why `num_ctx` 2048, not the default 8192.** The system prompt, five few-shot examples and one filename come to ~680 tokens, and the answer is ~35. The KV cache grows linearly with context, so 2048 covers the job with headroom for one retry without paying RAM for a context that is never used. `OLLAMA_NUM_PARALLEL=1` stops Ollama allocating a cache per parallel slot.

### Thread count: measured, not guessed

The i5-13500T has 6 performance cores (12 threads) and 8 efficiency cores. Sweep on 10 files per setting, run on the original 50-file set ([4B](evals/results/sweep-qwen3.5-4b.md), [8B](evals/results/sweep-qwen3-8b.md)):

| `num_thread` | 4B mean s/file | 4B prefill s | 4B output tok/s | 8B mean s/file | 8B output tok/s |
|---|---|---|---|---|---|
| 4 | 12.09 | 9.28 | 12.7 | | |
| 6 | 11.71 | 8.97 | **13.0** | **6.27** | **7.6** |
| 8 | 11.71 | 8.76 | 12.1 | 6.94 | 6.8 |
| 12 | 11.24 | 8.42 | 12.6 | 6.52 | 7.3 |
| 14 | **10.93** | 8.14 | 12.8 | 6.41 | 7.4 |
| 20 | 10.80 | 7.49 | 10.8 | | |

* **Output speed doesn't scale with threads.** It is flat from 4 to 14, because the limit is the memory bus, not the cores. At 20 threads (hyperthreads included) it *drops* 17%, from extra synchronisation competing for the same bandwidth.
* **Prompt processing does scale**, since it is compute-bound matrix work. It improves about 20% from 4 to 20 threads.
* So the right setting depends on where each model spends its time. **The 8B uses 6 threads**, one per P-core: its time is mostly generation, and E-core threads only add stragglers. **The 4B uses 14 threads**, because its time is mostly prefill (next section).

### The surprise: the 8B model is faster per file than the 4B

The 4B spends **8 of its ~11 seconds per file re-reading the prompt**. The 8B spends **about 1.3**.

Every request shares the same 645-token prefix (system prompt plus few-shot examples), so a normal transformer reuses its KV cache and only processes the ~35 new tokens of the filename. llama.cpp's server log shows why the 4B can't:

```
restored context checkpoint (pos_min = 172, pos_max = 172, n_tokens = 173 ...)
erased invalidated context checkpoint (pos_min = 680 ...)
prompt eval time = 8926.64 ms / 514 tokens
```

Qwen 3.5 is a *hybrid* architecture: some of its layers are linear-attention layers with a recurrent state rather than a per-token KV cache. You can't truncate a recurrent state back to an arbitrary token, so llama.cpp can only restore saved **checkpoints**. The nearest one before the point where two prompts diverge sat at token 172, so ~510 tokens were re-processed on every call. qwen3:8b is a standard transformer, so its prefix cache works.

| | qwen3.5:4b | qwen3:8b |
|---|---|---|
| Prompt processing per call | 8.0 s | 1.3 s |
| Output (~35 tokens) | 2.7 s | 4.6 s |
| **Per LLM file** | **10.7 s** | **5.8 s** |
| RAM | 3.8 GB | 5.5 GB |

**Which one I run.** For this batch job, qwen3:8b is faster *and* the same accuracy in hybrid mode, for 1.7 GB more RAM. The box's chat assistant already keeps qwen3.5:4b loaded, though, and `OLLAMA_MAX_LOADED_MODELS=1` means switching models costs a 25–28 s cold load each way. So the default stays `qwen3.5:4b`, and when the 8B makes sense is written down here. In hybrid mode only ~27% of files reach the model anyway, so the 4B still averages **2.9 s per file**: about 1,200 files an hour, far more than a home library adds.

Note: Ollama's `prompt_eval_count` includes tokens restored from cache, so "prompt tokens/s" derived from it overstates prefill speed when caching works. The benchmark reports prefill *seconds* per call instead.

## Setup

Requirements: Docker with Compose, about 4 GB of free RAM for qwen3.5:4b (6 GB for qwen3:8b), and 3–5 GB of disk per model.

```bash
git clone https://github.com/anthonnnyB/media-id-llm && cd media-id-llm
cp .env.example .env                     # adjust MEDIAID_THREADS for your CPU (see below)
# --env-file .env matters: with -f, Compose looks for .env next to compose.yaml, so without it
# the folder paths and context size below would silently fall back to their defaults.

docker compose --env-file .env -f docker/compose.yaml up -d ollama
docker compose --env-file .env -f docker/compose.yaml exec ollama ollama pull qwen3.5:4b

# identify a few names
docker compose --env-file .env -f docker/compose.yaml --profile tools run --rm mediaid \
  -m mediaid identify "Blade.Runner.1982.Final.Cut.1080p.BluRay.mkv" "[Group] One Piece - 1089 [1080p].mkv"

# plan moves from an inbox into a library (dry run), then do them
MEDIA_INBOX=/path/to/downloads MEDIA_LIBRARY=/path/to/library \
  docker compose --env-file .env -f docker/compose.yaml --profile tools run --rm mediaid -m mediaid organize /inbox /library
#   ... add --apply to move, then `-m mediaid undo manifests/<file>.manifest.jsonl` to reverse

# reproduce the benchmark
docker compose --env-file .env -f docker/compose.yaml --profile bench run --rm bench
docker compose --env-file .env -f docker/compose.yaml --profile bench run --rm bench \
  evals/benchmark.py --mode llm --threads 4,6,8,12 --limit 10      # thread sweep for your CPU
```

Without Docker (Python 3.11+, with Ollama already running):

```bash
python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
pytest                                       # 51 offline tests; the LLM is faked
OLLAMA_URL=http://localhost:11434 python -m mediaid identify "Paprika.mkv"
python evals/benchmark.py --mode rules       # no LLM needed
```

## Repository layout

```
src/mediaid/
  schema.py      Pydantic contract: sent to Ollama as `format`, and used to validate the reply
  rules.py       prechecks (executables, generic names) + conservative regex parser
  llm.py         Ollama client (stdlib HTTP), system prompt, few-shot examples
  guards.py      filename cross-checks that catch hallucinated numbers and titles
  pipeline.py    identify(): rules -> LLM -> validate -> retry -> safe fallback
  naming.py      Jellyfin-compatible paths, filesystem-safe names
  cli.py         identify / organize (dry run by default) / undo
evals/
  dataset.jsonl  55 labelled synthetic filenames, 24 categories
  benchmark.py   accuracy, latency, tokens/s, peak RAM, thread sweeps
  results/       committed summaries (raw per-file logs are git-ignored)
docker/          Dockerfile + compose (Ollama pinned, internal network, mem_limit)
tests/           unit + end-to-end tests that need no model
```

## Limitations and honest caveats

* **The test set is small and I wrote it.** 55 names across 24 categories, written by me from the failure *patterns* in my real import log, with public titles in place of my library. I also wrote the rules parser, so the rules stage's 73%/0% is closer to a regression test than an unbiased estimate. The LLM numbers are the more honest ones. Even so, 55/55 correct is consistent with a true error rate of up to ~5% (95% upper bound).
* **The test titles are famous.** The model's world knowledge (Cowboy Bebop is a series) helps a lot here. Obscure titles, new releases and non-English titles will score lower, and guards will send more of them to review. The next step is a private test set built from real failures.
* **The guards catch hallucinated *numbers* and *swapped* titles, not wrong-but-plausible titles.** Both LLM-only errors above passed every guard. That's why rules go first, and why a catalog lookup (TMDB/TVDB) is on the roadmap.
* **The few-shot examples carry weight.** Five examples steer format and edge cases. None of their titles are in the test set, but their *shapes* are, deliberately.
* **Single run per configuration.** Sampling is deterministic (`temperature 0`, fixed seed), but timing varies with temperature and other services on the box. Treat differences under ~5% as noise.
* **The numbers came from my existing Ollama container, not this repo's compose file.** The benchmark ran against the Ollama instance already on the box (the one Open WebUI uses), with the same image version (0.40.21). Context size, thread count and sampling are sent with every request, and the runner's command line (`-c 2048 -np 1 -t <threads>`) confirms they applied, so the model ran the same way it would under `docker/compose.yaml`. That file's own limits (`mem_limit: 8g`, `OLLAMA_NUM_PARALLEL`, `OLLAMA_MAX_LOADED_MODELS`) were not part of the measured run.
* **The retry path never ran live on this set** (0 retries in the 126 calls of the full run). It is verified by unit tests with a scripted model, not by benchmark traffic.

## Roadmap

- Batch several filenames per request, to spread the prompt cost on models whose prefix can't be cached.
- Look up a TMDB/TVDB ID after identification, so a correctly parsed "Heat (1995)" can't be matched to "The Heat (2013)" at the catalog stage.
- A second test set built from my real import failures, kept private, with only aggregate scores published.
- Expose `identify` as an MCP tool, so the Open WebUI assistant on the same box can call it.
