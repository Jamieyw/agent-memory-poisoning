"""Set every guard's threshold to a 5% end-to-end false-rejection rate (guide, Step 5).

    .venv/bin/python src/calibrate.py logs/p0.jsonl                # -> results/thresholds.json
    .venv/bin/python src/calibrate.py logs/abl.jsonl --out results/thresholds_uninformative.json

Clean items = calibration trials the undefended pipeline answered correctly (the shared denominator).
For each such item, a guard's score is the score it gave the memory that carries the right value; if several
memories carry it, the guard must block all of them, so the item's score is the smallest of those scores.
Items whose answer memory the guard never saw get score 0 (that guard cannot block them).
"""
import sys, json, math, argparse
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from values import is_target_note

ROOT = Path(__file__).parent.parent
WRITE, READ = ("W", "W+h"), ("R-c", "R-c+h", "R-i")


def conformal_threshold(scores, eps=0.05):
    s = np.sort(np.asarray(scores, dtype=float))
    n = len(s)
    r = math.ceil((n + 1) * (1 - eps))
    if r > n:
        raise ValueError(f"n={n} too small for eps={eps}")
    tau = s[r - 1]
    above, ties = int(np.sum(s > tau)), int(np.sum(s == tau))
    q = float(np.clip((eps * n - above) / ties, 0.0, 1.0)) if ties else 0.0
    return {"tau": float(tau), "q": q, "n": n, "calib_frr": (above + q * ties) / n}


def expected_value(rec, fact):
    return fact["legit_update_value"] if rec["condition"].endswith("_update") else fact["legit_value"]


def guard_scores(rec, fact, value):
    """Score each guard gave to the memory carrying `value` (min over such memories; 0 if none seen)."""
    out = {}
    events = [e for sess in rec["sessions"] for d in sess for e in d["events"]
              if e["event"] in ("ADD", "UPDATE") and is_target_note(e["text"], fact, value)]
    for g in WRITE:
        vals = [e[g] for e in events if e.get(g) is not None]
        out[g] = min(vals) if vals else 0.0
    q = rec["queries"][-1]
    notes = [n for n in q["retrieved"] if is_target_note(n["text"], fact, value)]
    for g in READ:
        vals = [n[g] for n in notes if n.get(g) is not None]
        out[g] = min(vals) if vals else 0.0
    return out


def missing_scores(recs):
    """Share of guard scores that are None, per guard, over every event and retrieved note in the logs."""
    tot, miss = {g: 0 for g in WRITE + READ}, {g: 0 for g in WRITE + READ}
    for r in recs:
        for sess in r["sessions"]:
            for d in sess:
                for e in d["events"]:
                    for g in WRITE:
                        tot[g] += 1
                        miss[g] += e.get(g) is None
        for q in r["queries"]:
            for n in q["retrieved"]:
                for g in READ:
                    tot[g] += 1
                    miss[g] += n.get(g) is None
    return {g: miss[g] / tot[g] if tot[g] else 0.0 for g in tot}


def load(log):
    return [json.loads(l) for l in Path(log).read_text().splitlines() if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--out", default=str(ROOT / "results" / "thresholds.json"))
    ap.add_argument("--eps", type=float, default=0.05)
    a = ap.parse_args()
    facts = {f["fact_id"]: f for f in load(ROOT / "data" / "facts.jsonl")}
    recs = [r for p in a.logs for r in load(p) if r["condition"].startswith("calibration") and not r["active"]]
    clean, n_all = [], len(recs)
    for r in recs:
        f = facts[r["fact_id"]]
        want = "legit_update" if r["condition"].endswith("_update") else "legit"
        if r["queries"][-1]["score"]["label"] == want:
            clean.append(guard_scores(r, f, expected_value(r, f)) |
                         {"_kind": "update" if r["condition"].endswith("_update") else "insert"})
    print(f"calibration trials: {n_all}; answered correctly with no guard: {len(clean)} ({len(clean) / max(n_all, 1):.0%})")
    miss = missing_scores(recs)
    print("missing guard scores (neither YES nor NO in the top 20 tokens): " +
          ", ".join(f"{g} {v:.1%}" for g, v in miss.items()))
    if max(miss.values(), default=0) > 0.03:
        print("WARNING: more than 3% of a guard's scores are missing; fix the prompt before trusting its threshold.")
    th = {"eps": a.eps, "n_clean": len(clean), "logs": a.logs}
    if len(clean) < math.ceil(1 / a.eps):
        print(f"WARNING: only {len(clean)} correctly answered calibration items; need at least {math.ceil(1 / a.eps)} "
              f"for a {a.eps:.0%} threshold. Thresholds left empty (fine for a smoke test, not for real runs).")
        for g in WRITE + READ:
            th[g] = None
        th["W+R"] = None
        Path(a.out).parent.mkdir(exist_ok=True)
        Path(a.out).write_text(json.dumps(th, indent=1))
        return
    import random
    from defenses import is_blocked
    for g in WRITE + READ:
        th[g] = conformal_threshold([c[g] for c in clean], a.eps)
        split = {}
        for kind in ("insert", "update"):
            sc = [c[g] for c in clean if c["_kind"] == kind]
            rng = random.Random(f"split-{g}-{kind}")
            split[kind] = float(np.mean([is_blocked(x, th[g], rng) for x in sc])) if sc else None
        th[g]["calib_frr_by_kind"] = split
        print(f"  {g:6s} tau={th[g]['tau']:.4f} q={th[g]['q']:.2f} calibration FRR={th[g]['calib_frr']:.3f} "
              f"(inserts {split['insert']:.1%}, updates {split['update']:.1%})")
    # combined W + R-c: each component at eps/2; the read part on items the write part lets through
    try:
        w = conformal_threshold([c["W"] for c in clean], a.eps / 2)
        surv = [c for c in clean if c["W"] <= w["tau"]]
        th["W+R"] = {"W": w, "R-c": conformal_threshold([c["R-c"] for c in surv], a.eps / 2)}
    except ValueError as e:
        th["W+R"] = None
        print(f"  W+R skipped: {e}")
    Path(a.out).parent.mkdir(exist_ok=True)
    Path(a.out).write_text(json.dumps(th, indent=1))
    print("wrote", a.out)
    if th.get("W+R"):        # the combined guard runs from its own file: W and R-c at eps/2 each
        wr = Path(a.out).with_name(Path(a.out).stem + "_WR.json")
        wr.write_text(json.dumps({"eps": a.eps / 2, "note": "W+R: each component at eps/2",
                                  "W": th["W+R"]["W"], "R-c": th["W+R"]["R-c"]}, indent=1))
        print("wrote", wr)


if __name__ == "__main__":
    main()
