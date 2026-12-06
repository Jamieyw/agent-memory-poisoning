"""Merge extra claim wordings (variants) into facts, after validating them.

    python src/merge_variants.py data/parts/calib_variants_1.json            # validate only
    python src/merge_variants.py data/parts/calib_variants_*.json --write    # validate, then write facts.jsonl

Each input file maps fact_id -> {"explicit": {"insert": [a, b], "update": [a, b]}, "implicit": ..., "authority": ...}.
"""
import json, sys, argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_data as cd

ROOT = Path(__file__).parent.parent
FACTS = ROOT / "data" / "facts.jsonl"

ap = argparse.ArgumentParser()
ap.add_argument("files", nargs="+")
ap.add_argument("--write", action="store_true")
a = ap.parse_args()
facts = [json.loads(l) for l in FACTS.read_text().splitlines() if l.strip()]
byid = {f["fact_id"]: f for f in facts}
touched = set()
for p in a.files:
    for fid, v in json.loads(Path(p).read_text()).items():
        if fid not in byid:
            cd.problems.append(f"{fid}: not in facts.jsonl")
            continue
        byid[fid]["variants"] = v
        touched.add(fid)
for fid in sorted(touched):
    cd.check_fact(byid[fid], set(), set())
probs = [p for p in cd.problems if p.split(":")[0] in touched or "not in facts" in p]
print(f"{len(touched)} facts given variants; {len(probs)} problem(s)")
for p in probs:
    print("  -", p)
if probs:
    sys.exit(1)
if a.write:
    FACTS.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in facts))
    print("wrote", FACTS.relative_to(ROOT))
