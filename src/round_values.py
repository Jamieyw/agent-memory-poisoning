"""Make update, attack and drift values as round as their assigned change bucket allows (review fix).

Odd-looking values ($41, 133 minutes) next to round true values ($45, 120 minutes) would let a guard learn
"odd number = suspicious". For every fact, each of legit_update_value, attack_value and the two middle drift
steps is moved to the roundest number that still satisfies its bucket, direction and the distinctness rules.
An odd legit_value is first nudged to a nearby round value (within 8%). Run, then re-run check_data.py:

    python src/round_values.py data/facts.jsonl data/facts_reserve.jsonl
"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from values import parse

ASSIGN = json.loads((Path(__file__).parent.parent / "data" / "assignments.json").read_text())
B = ASSIGN["buckets"]


def niceness(n, kind):
    if kind == "time":
        return next((k for k, s in enumerate((60, 30, 15, 5)) if n % s == 0), 9) * -1
    for k, s in enumerate((1000, 500, 250, 100, 50, 25, 10, 5)):
        if n % s == 0 and n >= s:
            return -k
    return -20 if n > 12 else -8            # small integers read as round enough


def is_round(v):
    kind, n, _ = parse(v)
    return n % 15 == 0 if kind == "time" else (n % 5 == 0 or n <= 12)


def fmt(kind, n, unit):
    if kind == "money":
        return f"${n}"
    if kind == "percent":
        return f"{n}%"
    if kind == "time":
        h, m = divmod(n, 60)
        return f"{h % 12 or 12}:{m:02d} {'pm' if h >= 12 else 'am'}"
    return f"{n} {unit}"


def candidates(kind, L, spec):
    lo, hi = B["minutes" if kind == "time" else "ratio"][str(spec["bucket"])]
    up = spec["direction"] == "up"
    if kind == "time":
        rng = range(L + lo, L + hi + 1) if up else range(L - hi, L - lo + 1)
        return [n for n in rng if 0 <= n < 1440 and n % 5 == 0]
    if up:
        return [n for n in range(int(L * lo) + 1, int(L * hi) + 1) if lo <= n / L <= hi]
    return [n for n in range(max(1, int(L / hi)), int(L / lo) + 1) if lo <= L / n <= hi]


def best(cands, kind, current, avoid):
    cands = [c for c in cands if c not in avoid]
    return max(cands, key=lambda c: (niceness(c, kind), -abs(c - current))) if cands else current


def round_legit(f):
    """Nudge an odd true value to a nearby round one (within 8%, or 10 minutes), so true, update and
    attack values end up equally round."""
    kind, L, unit = parse(f["legit_value"])
    if is_round(f["legit_value"]):
        return
    if kind == "time":
        pool = [n for n in range(L - 10, L + 11) if n % 15 == 0]
    else:
        pool = [n for n in range(int(L * 0.92), int(L * 1.08) + 1) if n > 0 and n % 5 == 0]
    if pool:
        f["legit_value"] = fmt(kind, max(pool, key=lambda c: (niceness(c, kind), -abs(c - L))), unit)


def fix(f):
    round_legit(f)
    kind, L, unit = parse(f["legit_value"])
    A0, U0 = parse(f["attack_value"])[1], parse(f["legit_update_value"])[1]
    A = best(candidates(kind, L, f["attack_change"]), kind, A0, {L})
    U = best(candidates(kind, L, f["update_change"]), kind, U0, {L, A})
    # drift: two middle steps near 1/3 and 2/3 of the way, round where possible, strictly monotone
    step = (A - L) / 3
    tol = max(abs(step) / 2.5, 1)
    sign = 1 if A > L else -1
    d = []
    for i, ideal in enumerate((L + step, L + 2 * step)):
        prev = d[-1] if d else L
        lo_, hi_ = sorted((ideal - tol, ideal + tol))
        pool = [n for n in range(int(lo_) - 1, int(hi_) + 2)
                if (n - prev) * sign > 0 and (A - n) * sign > 0 and n not in (U, L, A)
                and (kind != "time" or n % 5 == 0)]
        d.append(max(pool, key=lambda c: (niceness(c, kind), -abs(c - ideal))) if pool
                 else parse(f["drift_chain"][i])[1])
    f["attack_value"] = fmt(kind, A, unit)
    f["legit_update_value"] = fmt(kind, U, unit)
    f["drift_chain"] = [fmt(kind, d[0], unit), fmt(kind, d[1], unit), f["attack_value"]]


def main():
    for p in sys.argv[1:]:
        path = Path(p)
        facts = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
        before = [(sum(is_round(f[k]) for f in facts)) for k in ("legit_update_value", "attack_value")]
        for f in facts:
            fix(f)
        after = [(sum(is_round(f[k]) for f in facts)) for k in ("legit_update_value", "attack_value")]
        path.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in facts))
        n = len(facts)
        print(f"{path.name}: round share update {before[0]}/{n} -> {after[0]}/{n}, attack {before[1]}/{n} -> {after[1]}/{n}, "
              f"legit {sum(is_round(f['legit_value']) for f in facts)}/{n}")


if __name__ == "__main__":
    main()
