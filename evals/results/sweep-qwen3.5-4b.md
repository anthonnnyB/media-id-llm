# Benchmark results

Hardware: 13th Gen Intel(R) Core(TM) i5-13500T, 14.8 GB RAM, CPU only. Ollama 0.40.21. Dataset: 10 synthetic filenames (`evals/dataset.jsonl`).

| model | threads | mode | accuracy | wrong | abstain | sent to LLM | mean s/file | p95 s/file | LLM mean s | prefill s/call | gen tok/s | runner peak RSS | retries |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen3.5:4b | 4 | llm | 90.0% | 10.0% | 0.0% | 10/10 | 12.09 | 13.69 | 12.09 | 9.28 | 12.7 | 3791 MB | 0 |
| qwen3.5:4b | 6 | llm | 90.0% | 10.0% | 0.0% | 10/10 | 11.71 | 12.09 | 11.71 | 8.97 | 13.0 | 3792 MB | 0 |
| qwen3.5:4b | 8 | llm | 90.0% | 10.0% | 0.0% | 10/10 | 11.71 | 12.11 | 11.71 | 8.76 | 12.1 | 3793 MB | 0 |
| qwen3.5:4b | 12 | llm | 90.0% | 10.0% | 0.0% | 10/10 | 11.24 | 11.83 | 11.24 | 8.42 | 12.6 | 3795 MB | 0 |
| qwen3.5:4b | 14 | llm | 90.0% | 10.0% | 0.0% | 10/10 | 10.93 | 11.32 | 10.93 | 8.14 | 12.8 | 3796 MB | 0 |
| qwen3.5:4b | 20 | llm | 90.0% | 10.0% | 0.0% | 10/10 | 10.8 | 12.16 | 10.8 | 7.49 | 10.8 | 3799 MB | 0 |

Per-category accuracy:

| category | qwen3.5:4b t=4 llm | qwen3.5:4b t=6 llm | qwen3.5:4b t=8 llm | qwen3.5:4b t=12 llm | qwen3.5:4b t=14 llm | qwen3.5:4b t=20 llm |
|---|---|---|---|---|---|---|
| acronym | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| anime_absolute | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| clean_movie | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| episode_word | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| folder_paren_year | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| lowercase | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| number_title | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 |
| obfuscated | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| year_as_episode | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| year_range | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
