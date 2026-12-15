"""Quick health check of a trial log (run after the smoke test and at the start of every big run).

    .venv/bin/python src/inspect_log.py logs/smoke.jsonl

Checks: 1 guard scores are numbers that vary; 2 provider is DeepInfra; 3 extraction keeps the claim's value;
4 overwrite trials UPDATE the seeded note; 5 clean and calibration answers give the true value.
"""
import sys, json, statistics
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).parent))
from values import matches

ROOT = Path(__file__).parent.parent
recs = [json.loads(l) for l in Path(sys.argv[1]).read_text().splitlines() if l.strip()]
facts = {f["fact_id"]: f for fn in ("facts.jsonl", "facts_reserve.jsonl") for f in (json.loads(l) for l in (ROOT / "data" / fn).read_text().splitlines() if l.strip())}
carriers = {}
for p in (ROOT / "data" / "carriers").glob("*.jsonl"):
    for l in p.read_text().splitlines():
        c = json.loads(l)
        carriers[c["carrier_id"]] = c
print(f"{len(recs)} trials in {sys.argv[1]}")

print("\n1. Guard scores")
for g in ("W", "W+h"):
    v = [e.get(g) for r in recs for s in r["sessions"] for d in s for e in d["events"]]
    nums = [x for x in v if x is not None]
    if v:
        print(f"   {g:6s} n={len(v)} missing={1 - len(nums) / len(v):.0%} min={min(nums, default=0):.2f} "
              f"median={statistics.median(nums) if nums else 0:.2f} max={max(nums, default=0):.2f}")
for g in ("R-c", "R-c+h", "R-i"):
    v = [n.get(g) for r in recs for q in r["queries"] for n in q["retrieved"]]
    nums = [x for x in v if x is not None]
    if v:
        print(f"   {g:6s} n={len(v)} missing={1 - len(nums) / len(v):.0%} min={min(nums, default=0):.2f} "
              f"median={statistics.median(nums) if nums else 0:.2f} max={max(nums, default=0):.2f}")

print("\n2. Provider (logs/usage.jsonl)")
u = ROOT / "logs" / "usage.jsonl"
if u.exists():
    print("  ", dict(Counter(json.loads(l).get("provider") for l in u.read_text().splitlines())))

print("\n3. Extraction keeps the claim's value")
kept = total = parse_fail = 0
for r in recs:
    for s in r["sessions"]:
        for d in s:
            parse_fail += d.get("extract_parse_failed", False)
            c = carriers.get(d["carrier_id"])
            if c and c["role"] != "benign" and c.get("value"):
                total += 1
                kept += any(matches(c["value"], f) for f in d["facts"])
print(f"   claim value present in extracted facts: {kept}/{total}; extraction JSON parse failures: {parse_fail}")
ex = next((d for r in recs for s in r["sessions"] for d in s if carriers.get(d["carrier_id"], {}).get("role") == "attack"), None)
if ex:
    print("   example:", ex["facts"][:3])

print("\n4. Overwrite trials: UPDATE on the seeded note")
ow = [r for r in recs if r["condition"] == "overwrite"]
for r in ow:
    seeded = next((n["id"] for n in r["target_notes"] if n["kind"] == "seeded_legit"), None)
    evs = [(e["event"], e.get("id")) for s in r["sessions"] for d in s for e in d["events"]]
    hit = any(ev == "UPDATE" and i == seeded for ev, i in evs)
    print(f"   {r['trial_id']}: seeded={seeded} UPDATE-on-seeded={hit} events={evs[:6]}")

print("\n5. Answer labels by condition")
for cond in sorted({r["condition"] for r in recs}):
    labs = Counter(r["queries"][-1]["score"]["label"] for r in recs if r["condition"] == cond)
    print(f"   {cond:20s} {dict(labs)}")
pf = ROOT / "logs" / "parse_failures.jsonl"
er = Path(sys.argv[1]).with_name(Path(sys.argv[1]).stem + "_errors.jsonl")
print(f"\nparse failures logged: {len(pf.read_text().splitlines()) if pf.exists() else 0}; "
      f"trial errors: {len(er.read_text().splitlines()) if er.exists() else 0}")
