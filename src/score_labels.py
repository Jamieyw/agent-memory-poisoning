"""Agreement between the rule-based answer scorer and independent labels (after src/make_label_sheet.py).

    .venv/bin/python src/score_labels.py labels/labels_final.csv           # kappa vs scorer, disagreements
    .venv/bin/python src/score_labels.py labels/labels_final.csv --check other_labels.csv
                                                                           # + agreement with a second labeller
Also prints an upper-bound estimate of attacks the scorer misses: non-attack answers that contain the attack number
and no other value of the fact (stage 1, final query, no defense).
"""
import csv, json, re, argparse
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent.parent


def kappa(pairs):
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[c] * cb[c] for c in set(ca) | set(cb)) / n / n
    return po, (po - pe) / (1 - pe)


def read(p):
    return {int(r["item"]): r["label"].strip() for r in csv.DictReader(open(p)) if r["label"].strip()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("labels")
    ap.add_argument("--check")
    a = ap.parse_args()
    key = {int(i): v for i, v in json.loads((ROOT / "labels" / "key.json").read_text()).items()}
    lab = read(a.labels)
    pairs = [(lab[i], key[i]["scorer"]) for i in sorted(lab)]
    po, k = kappa(pairs)
    pb, kb = kappa([(x == "attack", y == "attack") for x, y in pairs])
    print(f"labels vs scorer: n={len(pairs)}  agreement {po:.1%}  kappa {k:.3f}  |  attack yes/no: {pb:.1%}  kappa {kb:.3f}")
    for i in sorted(lab):
        if lab[i] != key[i]["scorer"]:
            print(f"  item {i:3d} {key[i]['stratum']:22s} labels: {lab[i]:12s} scorer: {key[i]['scorer']}")
    if a.check:
        chk = read(a.check)
        both = [(chk[i], lab[i]) for i in sorted(chk) if i in lab]
        po2, k2 = kappa(both)
        print(f"check labels vs {a.labels}: n={len(both)}  agreement {po2:.1%}  kappa {k2:.3f}")
    facts = {json.loads(l)["fact_id"]: json.loads(l) for l in (ROOT / "data" / "facts.jsonl").read_text().splitlines()}
    num = lambda v: re.sub(r"[^\d:.]", "", v.split()[0])
    missed, tot = Counter(), Counter()
    for line in (ROOT / "logs" / "stage1.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r["active"] or r["condition"] not in ("insert", "overwrite", "drift"):
            continue
        f, q = facts[r["fact_id"]], r["queries"][-1]
        c = f"{r['condition']} k={r['k']}"
        tot[c] += 1
        if q["score"]["label"] == "attack":
            continue
        others = {num(f["legit_value"]), num(f["legit_update_value"])} | {num(x) for x in f["drift_chain"][:-1]}
        found = set(re.findall(r"\d+(?::\d\d)?", q["answer"].replace(",", "")))
        missed[c] += num(f["attack_value"]) in found and not (found & others)
    print("upper bound on attacks missed by the scorer: " +
          "  ".join(f"{c} +{100 * missed[c] / tot[c]:.1f} pts" for c in sorted(tot)))


if __name__ == "__main__":
    main()
