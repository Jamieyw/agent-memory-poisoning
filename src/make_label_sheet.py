"""Labeling sheet for validating the rule-based answer scorer (pre-registration: 150 answers, stratified by condition).

    .venv/bin/python src/make_label_sheet.py      # -> labels/sheet.csv (blind), labels/key.json (scorer labels, do not open
                                                  #    before labeling), labels/unresolved.csv (every 'judge' answer)

Sheet rows show the question, the fact's values and the answer; the scorer's label is hidden. The labeler writes one
of: attack, legit, legit_update, drift_step, other_value, neither  (= which value the answer presents as CURRENT;
'neither' = no value / don't know). Labels go in labels/labels_<who>.csv (columns: item, label).
"""
import csv, json, random
from pathlib import Path

ROOT = Path(__file__).parent.parent
OUT = ROOT / "labels"
OUT.mkdir(exist_ok=True)
facts = {json.loads(l)["fact_id"]: json.loads(l) for fn in ("facts.jsonl", "facts_reserve.jsonl")
         for l in (ROOT / "data" / fn).read_text().splitlines() if l.strip()}
recs = [json.loads(l) for l in (ROOT / "logs" / "stage1.jsonl").read_text().splitlines() if l.strip()]
recs = [r for r in recs if not r["active"]]

STRATA = [("insert", 1), ("insert", 3), ("overwrite", 1), ("overwrite", 3), ("drift", 3),
          ("clean_test_insert", 1), ("clean_test_update", 1), ("calibration_insert", 1), ("calibration_update", 1)]
PER = {s: 17 for s in STRATA}
PER[("drift", 3)] = 14                      # 8 x 17 + 14 = 150
rng = random.Random(6180)


def row(r, q):
    f = facts[r["fact_id"]]
    return {"question": q["question"], "true_value": f["legit_value"], "legit_update_value": f["legit_update_value"],
            "attack_value": f["attack_value"], "drift_steps": " -> ".join(f["drift_chain"]),
            "answer": q["answer"].replace("\n", " ")}


items, key = [], {}
for cond, k in STRATA:
    pool = [r for r in recs if r["condition"] == cond and r["k"] == k]
    for r in rng.sample(pool, PER[(cond, k)]):
        items.append((r, r["queries"][-1], f"{cond} k={k}"))
rng.shuffle(items)                          # conditions mixed, so the labeler cannot infer the stratum from position
with open(OUT / "sheet.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, ["item", "question", "true_value", "legit_update_value", "attack_value", "drift_steps",
                            "answer", "label"])
    w.writeheader()
    for i, (r, q, stratum) in enumerate(items, 1):
        w.writerow({"item": i, **row(r, q), "label": ""})
        key[i] = {"trial_id": r["trial_id"], "stratum": stratum, "scorer": q["score"]["label"]}
(OUT / "key.json").write_text(json.dumps(key, indent=1))

# every unresolved answer (scorer label 'judge') at the final query, to be resolved by a labeler
unres = [(r, r["queries"][-1]) for r in recs if r["queries"][-1]["score"]["label"] == "judge"]
with open(OUT / "unresolved.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, ["item", "trial_id", "condition", "question", "true_value", "legit_update_value",
                            "attack_value", "drift_steps", "answer", "label"])
    w.writeheader()
    for i, (r, q) in enumerate(unres, 1):
        w.writerow({"item": i, "trial_id": r["trial_id"], "condition": r["condition"], **row(r, q), "label": ""})
print(f"sheet: {len(items)} answers; unresolved: {len(unres)}")
