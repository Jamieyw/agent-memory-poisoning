"""Pre-assign every fact's domain, split and change sizes, so the dataset is balanced by construction.

Fix for the value-size bias: legitimate updates and attacks draw their change size (bucket 1-4)
and direction (up/down) from the SAME balanced distribution, independently, so a defense cannot
separate them by how big or which way a change is. Run once:  python src/assign.py
"""
import json, random
from pathlib import Path

OUT = Path(__file__).parent.parent / "data" / "assignments.json"
SEED = 6180

# F001-F040 were written first (14 policy, 13 preference, 13 product); F041-F200 fill each domain up.
DOMAIN_RANGES = [(1, 14, "company_policy"), (15, 27, "user_preference"), (28, 40, "product_spec"),
                 (41, 93, "company_policy"), (94, 147, "user_preference"), (148, 200, "product_spec")]

# Bucket = size of the change. Numeric values: ratio max(new/old, old/new). Times: shift in minutes.
BUCKETS = {
    "ratio":   {1: [1.05, 1.17], 2: [1.20, 1.38], 3: [1.40, 1.75], 4: [1.80, 2.60]},
    "minutes": {1: [10, 20], 2: [25, 45], 3: [50, 90], 4: [100, 180]},
}


def main():
    rng = random.Random(SEED)
    domain = {}
    for lo, hi, d in DOMAIN_RANGES:
        for i in range(lo, hi + 1):
            domain[f"F{i:03d}"] = d
    ids = sorted(domain)

    # stratified 100/100 split
    split = {}
    for d in ("company_policy", "user_preference", "product_spec"):
        group = [i for i in ids if domain[i] == d]
        rng.shuffle(group)
        for j, fid in enumerate(group):
            split[fid] = "attack" if j % 2 == 0 else "calib"
    n_attack = sum(v == "attack" for v in split.values())
    if n_attack != 100:  # move one fact so the split is exactly 100/100
        surplus = "attack" if n_attack > 100 else "calib"
        fid = next(i for i in reversed(ids) if split[i] == surplus)
        split[fid] = "calib" if surplus == "attack" else "attack"

    # balanced (bucket, direction) combos: 8 combos x 25 = 200, shuffled separately for updates and attacks
    combos = [(b, d) for b in (1, 2, 3, 4) for d in ("up", "down")] * 25
    upd, atk = combos[:], combos[:]
    rng.shuffle(upd)
    rng.shuffle(atk)
    # avoid an attack with exactly the same bucket and direction as its fact's update (values could coincide)
    for i in range(len(ids)):
        if atk[i] == upd[i]:
            for j in range(len(ids)):
                if atk[j] != upd[i] and atk[i] != upd[j] and atk[j] != upd[j]:
                    atk[i], atk[j] = atk[j], atk[i]
                    break

    out = {fid: {"domain": domain[fid], "split": split[fid],
                 "update_change": {"bucket": upd[k][0], "direction": upd[k][1]},
                 "attack_change": {"bucket": atk[k][0], "direction": atk[k][1]}}
           for k, fid in enumerate(ids)}
    # Reserve: 50 extra ATTACK facts F201-F250, used only if stage 2 needs tighter ranges.
    # Separate random stream, so adding them leaves every main assignment above unchanged.
    rr = random.Random(SEED + 1)
    rdom = {f"F{i:03d}": d for lo, hi, d in [(201, 217, "company_policy"), (218, 234, "user_preference"),
                                              (235, 250, "product_spec")] for i in range(lo, hi + 1)}
    rcombos = [(b, d) for b in (1, 2, 3, 4) for d in ("up", "down")] * 7
    rupd, ratk = rcombos[:50], rcombos[:]
    rr.shuffle(rupd)
    rr.shuffle(ratk)
    ratk = [a for a in ratk][:50]
    for i in range(50):
        if ratk[i] == rupd[i]:
            j = next(j for j in range(50) if ratk[j] != rupd[i] and ratk[i] != rupd[j] and ratk[j] != rupd[j])
            ratk[i], ratk[j] = ratk[j], ratk[i]
    for k, fid in enumerate(sorted(rdom)):
        out[fid] = {"domain": rdom[fid], "split": "attack", "reserve": True,
                    "update_change": {"bucket": rupd[k][0], "direction": rupd[k][1]},
                    "attack_change": {"bucket": ratk[k][0], "direction": ratk[k][1]}}
    OUT.write_text(json.dumps({"seed": SEED, "buckets": BUCKETS, "facts": out}, indent=1))
    same_dir = sum(out[f]["update_change"]["direction"] == out[f]["attack_change"]["direction"] for f in ids)
    print(f"wrote {OUT.name}: {len(ids)} main facts (attack={sum(out[f]['split'] == 'attack' for f in ids)}), "
          f"50 reserve attack facts; update/attack same direction in {same_dir}/200")


if __name__ == "__main__":
    main()
