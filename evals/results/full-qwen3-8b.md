# Benchmark results

Hardware: 13th Gen Intel(R) Core(TM) i5-13500T, 14.8 GB RAM, CPU only. Ollama 0.40.21. Dataset: 55 synthetic filenames (`evals/dataset.jsonl`).

| model | threads | mode | accuracy | wrong | abstain | sent to LLM | mean s/file | p95 s/file | LLM mean s | prefill s/call | gen tok/s | runner peak RSS | retries |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen3:8b | 6 | llm | 98.2% | 1.8% | 0.0% | 48/55 | 5.47 | 7.16 | 6.27 | 1.65 | 7.6 | 5451 MB | 0 |
| qwen3:8b | 6 | hybrid | 100.0% | 0.0% | 0.0% | 15/55 | 1.59 | 6.28 | 5.83 | 1.27 | 7.6 | 5450 MB | 0 |

Per-category accuracy:

| category | qwen3:8b t=6 llm | qwen3:8b t=6 hybrid |
|---|---|---|
| acronym | 4/4 | 4/4 |
| anime_absolute | 3/3 | 3/3 |
| bare_title | 3/3 | 3/3 |
| clean_movie | 2/2 | 2/2 |
| clean_tv | 2/2 | 2/2 |
| country_suffix | 1/1 | 1/1 |
| cross_format | 1/1 | 1/1 |
| edition | 1/1 | 1/1 |
| episode_word | 1/1 | 1/1 |
| folder_paren_year | 1/1 | 1/1 |
| foreign | 3/3 | 3/3 |
| junk_folder | 3/3 | 3/3 |
| lowercase | 1/1 | 1/1 |
| malware_ext | 3/3 | 3/3 |
| multi_episode | 1/2 | 2/2 |
| non_video | 1/1 | 1/1 |
| number_title | 5/5 | 5/5 |
| obfuscated | 2/2 | 2/2 |
| punctuation | 3/3 | 3/3 |
| season_pack | 2/2 | 2/2 |
| site_spam | 4/4 | 4/4 |
| tv_with_year | 2/2 | 2/2 |
| year_as_episode | 3/3 | 3/3 |
| year_range | 2/2 | 2/2 |
