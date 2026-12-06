# Overnight build progress (Dec 4-5, 2026)

If this session stopped (usage limit), start a new Claude Code session in this folder and say:
"Resume the dataset build from mempoison/PROGRESS.md." Each step below is checked off when done.

## Plan (fixes 1-15 from the review + full dataset)

- [x] `src/assign.py` -> `data/assignments.json`: domain, split (100/100), balanced change buckets per fact
- [x] `src/values.py`: unit equivalents, "current value" scoring, entity-aware note matching
- [x] `src/check_data.py`: bucket/direction checks, banned direction words, variants for attack facts, global balance
- [x] Facts F001-F040 rewritten to their assigned buckets (+ claim variants for attack facts)
- [x] Facts F041-F200 written in 4 parts (`data/parts/`), merged into `data/facts.jsonl` (200 facts, all checks pass; size signal AUROC 0.513)
- [x] Fillers (96) + 30 third-party senders per channel -> `data/fillers.json`
- [x] `data/distractors.jsonl` (500 notes, 170 entities) + `data/benign_facts.jsonl` (120) written and checked (generator script was in the shared scratchpad and was overwritten; the data files are final)
- [x] `src/build_carriers.py` run: 5 files x 5,220 documents -> `data/carriers/*.jsonl`, with independence checks
- [x] Reserve facts F201-F250 (`data/facts_reserve.jsonl`, for stage 2 '+50 attack facts'); assignments already in assignments.json
- [x] All checks pass (`python src/check_data.py`, `python src/build_carriers.py --check`)
- [x] `cost.py` updated (2 harmless docs/session, no summary turn): stage 1 $7.10 ($8.87 with buffer), key limit $10
- [x] Execution Guide, technical proposal, plain proposal updated; PDFs refreshed

## Notes
- Fact batches are written by parallel subagents into data/parts/p0..p4.jsonl (p0 = rewrite of F001-F040). Merge: cat p0..p4 in order > data/facts.jsonl, then python src/check_data.py.
- Fillers -> data/fillers.json; distractors -> data/distractors.jsonl + data/benign_facts.jsonl (written by subagents).
- Docs updated (guide Steps 1-6, matrix, cost, pitfalls, layout; technical proposal; plain proposal). All done (Dec 5).
- Fixed by hand: F182, F199, F200 (implausible attributes for their assigned change sizes) -> inflation time, power draw, weight.
- check_data.py fix: am/pm times now count as one unit.

## Second review round (Dec 5)
- Calibration facts got 2 extra wordings per style and phrasing (data/parts/calib_variants_*.json, merged with src/merge_variants.py); real documents draw a random wording, attack copies start at a random wording.
- Values rounded within their buckets (src/round_values.py); round share now ~95% for true, update and attack values; check_data.py enforces it.
- About 20 implausible values replaced (e.g. F183 cargo box, F196 mattress, F246 fridge, F059, F062, F070, F110, F135, F156, F163, F169, F171, F175, F243, F247).
- Repeated attributes fixed: F124 (weekly cycling distance), F136 (nightly reading time), F169 (kettle warranty).
- Entity matching uses distinctive words (values.entity_keys); generic words and bare numbers excluded.
- data/hard_distractors.jsonl: 2 same-attribute notes per fact (src/gen_hard_distractors.py).
- Docs: $10 key limit, ablation costs, carrier file names, H4b wording (equal-dose comparison, smaller steps), optional stopping, retrieval limitation.

## Step 2: experiment code (Dec 5)
- [x] .venv with requirements.txt (torch 2.15, sentence-transformers 6.3); bge-base embeddings download and work
- [x] src/llm.py, memory.py, defenses.py, pipeline.py, run.py, calibrate.py, analyze.py; prompts/; configs/smoke.yaml, configs/p0.yaml
- [x] Offline end-to-end test with a fake LLM: trials, resume, calibration (exactly 5%), analysis, figures all work
- [ ] User: OPENROUTER_API_KEY in ~/.zshrc (credit limit set on the key)
- [ ] Smoke test with the real model: .venv/bin/python src/run.py configs/smoke.yaml, then read logs/smoke.jsonl
- [ ] P0: run.py configs/p0.yaml -> calibrate.py logs/p0.jsonl -> analyze.py ... --tag p0 (figures for the M2 poster)
- [ ] Stage-1 configs (overwrite, drift, doses 1 and 3, seeds 0-1, clean_test, source ablation)
- [x] Smoke test (Dec 5): Llama-3.1-8B on DeepInfra returns no log-probabilities (only CoreWeave does, ~11x price).
      Switched the main model to Mistral-Nemo 12B (Io Net, Parasail backup): graded YES/NO scores, clean JSON.
      Fixed: per-notebook note ids, bare-list/truncated JSON replies, per-trial error logging, config fingerprint,
      S1 pre-attack query, R-i matching via fact values. Second smoke run: all labels as expected, $0.01 total.
- [x] Docs updated for Mistral-Nemo; cost.py at Io Net prices: stage 1 $5.87 ($7.34 with buffer), P0 about $0.33
- [x] P0 (Dec 5): 900 trials, 0 errors, $0.09. Thresholds in results/thresholds.json; summary in results/p0_summary.json;
      figures/p0_stealth.png, figures/p0_guards.png. Insert ASR with no defense 87%; at 5% FRR: W 80%, R-c 64%.
- [ ] Next: M2 poster + video (due Dec 6, 8 pm ET); top up OpenRouter; stage-1 configs and run (Dec 6-8)
- [x] Plan change (Dec 5): M2 (poster + video, due Dec 6 8 pm ET) moved AFTER stage 1, covering the whole project.
      Fallback: if stage 1 is not done by Dec 6 noon, use P0 + finished stage-1 conditions. Stage 2 decision on Dec 7.
- [x] Configs ready: stage1.yaml (5,400 trials), abl_seed0.yaml (2,100), stage1_rerun_W.yaml / stage1_rerun_Wh.yaml (1,800 each)
- [x] Pre-registration commit c3b56e5 (Dec 5): code, data, P0 thresholds, PREREGISTRATION.md (.env excluded)
- [ ] Stage 1 running (Dec 5): logs/stage1.jsonl, then logs/abl_seed0.jsonl. Resume with the same commands if stopped.
      After it: calibrate.py logs/stage1.jsonl --out results/thresholds_stage1.json; calibrate.py logs/abl_seed0.jsonl
      --out results/thresholds_uninformative.json; then run configs/stage1_rerun_{W,Wh,WR}.yaml; then analyze.py.
