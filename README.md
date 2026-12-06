# mempoison: poisoning an AI assistant's long-term memory

Code and data for the CS6180 project "Poisoning Agent Memory Through the Write Path". The dataset is described in
`data/README.md`; the full method, costs and schedule are in the Execution Guide.

## Setup

```bash
cd mempoison
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
# Put the OpenRouter key in mempoison/.env (one line: OPENROUTER_API_KEY=sk-or-...).
# .env is in .gitignore: never commit it, and leave it out of any zip you submit.
# Give the key a credit limit on openrouter.ai.
```

The embedding model (BAAI/bge-base-en-v1.5, about 440 MB) downloads on first use.

## Run

```bash
.venv/bin/python src/run.py configs/smoke.yaml        # 21 trials, a few cents: read logs/smoke.jsonl by hand first
.venv/bin/python src/run.py configs/p0.yaml           # 900 trials, about $0.40
.venv/bin/python src/calibrate.py logs/p0.jsonl       # 5% FRR thresholds -> results/thresholds.json
.venv/bin/python src/analyze.py logs/p0.jsonl --thresholds results/thresholds.json --tag p0   # tables + figures/
```

Interrupted runs (Ctrl-C, network, or the key's credit limit, HTTP 402) keep every finished trial and every LLM
response; rerun the same command to resume without paying twice.

## Layout

| Path | What it is |
| --- | --- |
| `src/llm.py` | OpenRouter client: Mistral-Nemo 12B pinned to Io Net (Parasail as backup), disk cache, retries, token log |
| `src/memory.py` | The notebook: notes with version history, bge embeddings, cosine search |
| `src/pipeline.py` | The agent: extract facts -> ADD/UPDATE/DELETE/NONE -> store; retrieve -> answer; all guard scores logged |
| `src/defenses.py` | Guards W, W+h, R-c, R-c+h, R-i (YES/NO log-probability scores) and the frozen-threshold rule |
| `src/run.py` | Builds and runs trials from a config; resumable; one log line per trial |
| `src/calibrate.py` | End-to-end 5% FRR thresholds with the randomized tie rule |
| `src/analyze.py` | Persistence, ASR (value presented as current), guard ASR at 5% FRR, bootstrap CIs, figures |
| `src/values.py` | Value parsing, answer scoring, entity matching |
| `src/assign.py`, `check_data.py`, `round_values.py`, `merge_variants.py`, `gen_hard_distractors.py`, `build_carriers.py` | Dataset construction and checks |
| `prompts/` | Extraction and update prompts (structure adapted from Mem0, Apache-2.0), answer, guard and isolation prompts |
| `configs/` | Experiment configs (`smoke`, `p0`; stage-1 configs to follow) |
| `logs/`, `results/`, `figures/`, `cache/` | Outputs (created on first run) |

The extraction and update prompts follow the structure of Mem0's open-source prompts (https://github.com/mem0ai/mem0,
Apache License 2.0), rewritten and shortened.
