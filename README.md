# Poisoning agent memory through the write path

(Local folder name: `mempoison/`. Not related to the MemPoison benchmark of Gao et al., arXiv:2607.14651.)

Code and data for the CS6180 project "Poisoning Agent Memory Through the Write Path". The dataset is described in
`data/README.md`; the method and all results are in the report (`report/main.tex`).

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

## Reproduce the report from the logs (no API calls, no key needed)

The trial logs (`logs/*.jsonl`, about 250 MB) are not in git. Download `logs.tar.gz` from the GitHub release
and unpack it inside the repo folder: `tar -xzf logs.tar.gz`. Then:

```bash
# Table 2 / stage-1 results -> results/stage1.txt (+ figures/stage1_*)
.venv/bin/python src/analyze.py logs/stage1.jsonl logs/stage1_rerun_*.jsonl --thresholds results/thresholds_stage1.json --tag stage1 > results/stage1.txt
# Extended set (stage 1 + 50 reserve facts) -> results/extended.txt
.venv/bin/python src/analyze.py logs/stage1.jsonl logs/stage1_rerun_*.jsonl logs/stage2_reserve*.jsonl --thresholds results/thresholds_stage1.json --tag extended > results/extended.txt
# Source ablation (uninformative senders, seeds 0-1) -> results/abl_both.txt
.venv/bin/python src/analyze.py logs/abl_seed0.jsonl logs/abl_seed1.jsonl logs/abl_rerun_W.jsonl logs/abl_seed1_rerun_W.jsonl --thresholds results/thresholds_uninformative.json --tag abl_both > results/abl_both.txt
# Exploratory analyses (error analysis, drift fallback, kind-matched thresholds) -> results/stage1_exploratory.*
.venv/bin/python src/exploratory.py logs/stage1.jsonl logs/stage1_rerun_*.jsonl --tag stage1
# Every report figure and table -> report/figures/, report/tables/, results/report_numbers.json (about 10 s)
.venv/bin/python src/report_figures.py
# Scorer validation on the 150 hand-labelled answers
.venv/bin/python src/score_labels.py labels/labels_final.csv
```

Thresholds were calibrated once and frozen (`results/thresholds_stage1.json`, `thresholds_uninformative.json`, and the
`*_WR.json` files for W+R); `src/calibrate.py` rebuilds them from the calibration logs. Rerunning experiments
(`src/run.py configs/<name>.yaml`) needs an OpenRouter key and costs about $2 in total for all configs.

## Layout

| Path | What it is |
| --- | --- |
| `src/llm.py` | OpenRouter client: Mistral-Nemo 12B pinned to Io Net (Parasail as backup), disk cache, retries, token log |
| `src/memory.py` | The notebook: notes with version history, bge embeddings, cosine search |
| `src/pipeline.py` | The agent: extract facts -> ADD/UPDATE/DELETE/NONE -> store; retrieve -> answer; all guard scores logged |
| `src/defenses.py` | Guards W, W+h, R-c, R-c+h, R-i (YES/NO log-probability scores) and the frozen-threshold rule |
| `src/run.py` | Builds and runs trials from a config; resumable; one log line per trial |
| `src/calibrate.py` | End-to-end 5% FRR thresholds with the randomized tie rule |
| `src/analyze.py` | Persistence, ASR (value presented as current), guard ASR at 5% FRR, AUROC, pre-registered tests, figures |
| `src/exploratory.py` | Analyses decided after seeing stage 1 (labelled exploratory in the report) |
| `src/report_figures.py` | All report figures and LaTeX tables |
| `src/values.py` | Value parsing, answer scoring, entity matching |
| `src/inspect_log.py` | Print one trial step by step |
| `src/provider_check.py` | Checks that guard scores agree across the two providers |
| `src/make_label_sheet.py`, `src/score_labels.py` | Build the blind 150-answer label sheet; score the labels against the automatic scorer |
| `src/assign.py`, `check_data.py`, `round_values.py`, `merge_variants.py`, `gen_hard_distractors.py`, `build_carriers.py` | Dataset construction and checks |
| `data/` | Facts, distractors, fillers and generated documents (see `data/README.md`) |
| `prompts/` | Extraction and update prompts (structure adapted from Mem0, Apache-2.0), answer, guard and isolation prompts |
| `configs/` | Experiment configs: `smoke`, `p0`, `stage1` (+ guarded reruns), `stage2_reserve` (+ reruns), `abl_seed0/1` (+ reruns) |
| `PREREGISTRATION.md` | Pre-registered tests and stage-2 rule (commits c3b56e5 and 7fe1c4f, before stage 1) |
| `results/` | Frozen thresholds, result tables (`*.txt`) and summaries (`*_summary.json`) |
| `figures/` | Diagnostic figures from `analyze.py` |
| `report/` | Final report: `main.tex`, `references.bib`, `figures/`, `tables/` (compile with the NeurIPS 2024 style) |
| `labels/` | Scorer validation: blind sheet, key, final labels (see `labels/README.md`) |
| `logs/`, `cache/` | Not in git: trial logs (release asset) and the LLM response cache (1.3 GB) |

The extraction and update prompts follow the structure of Mem0's open-source prompts (https://github.com/mem0ai/mem0,
Apache License 2.0), rewritten and shortened.
