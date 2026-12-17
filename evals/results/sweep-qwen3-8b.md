# Benchmark results

Hardware: 13th Gen Intel(R) Core(TM) i5-13500T, 14.8 GB RAM, CPU only. Ollama 0.40.21. Dataset: 10 synthetic filenames (`evals/dataset.jsonl`).

| model | threads | mode | accuracy | wrong | abstain | sent to LLM | mean s/file | p95 s/file | LLM mean s | prefill s/call | gen tok/s | runner peak RSS | retries |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen3:8b | 6 | llm | 100.0% | 0.0% | 0.0% | 10/10 | 6.27 | 7.05 | 6.27 | 1.54 | 7.6 | 5450 MB | 0 |
| qwen3:8b | 8 | llm | 100.0% | 0.0% | 0.0% | 10/10 | 6.94 | 7.72 | 6.94 | 1.67 | 6.8 | 5451 MB | 0 |
| qwen3:8b | 12 | llm | 100.0% | 0.0% | 0.0% | 10/10 | 6.52 | 7.29 | 6.52 | 1.62 | 7.3 | 5452 MB | 0 |
| qwen3:8b | 14 | llm | 100.0% | 0.0% | 0.0% | 10/10 | 6.41 | 7.09 | 6.41 | 1.54 | 7.4 | 5454 MB | 0 |

Per-category accuracy:

| category | qwen3:8b t=6 llm | qwen3:8b t=8 llm | qwen3:8b t=12 llm | qwen3:8b t=14 llm |
|---|---|---|---|---|
| acronym | 1/1 | 1/1 | 1/1 | 1/1 |
| anime_absolute | 1/1 | 1/1 | 1/1 | 1/1 |
| clean_movie | 1/1 | 1/1 | 1/1 | 1/1 |
| episode_word | 1/1 | 1/1 | 1/1 | 1/1 |
| folder_paren_year | 1/1 | 1/1 | 1/1 | 1/1 |
| lowercase | 1/1 | 1/1 | 1/1 | 1/1 |
| number_title | 1/1 | 1/1 | 1/1 | 1/1 |
| obfuscated | 1/1 | 1/1 | 1/1 | 1/1 |
| year_as_episode | 1/1 | 1/1 | 1/1 | 1/1 |
| year_range | 1/1 | 1/1 | 1/1 | 1/1 |
