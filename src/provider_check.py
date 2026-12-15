"""Do Io Net and Parasail give the same guard scores? (Stage-2 check: thresholds come from stage 1, ~93% Io Net.)

Rebuilds 200 read-judge (R-c) prompts exactly from logs/stage1.jsonl (each query logs the retrieved notes' text and
source), sends each one to each provider pinned alone (no fallback), and compares P(YES). Pinning to one provider
changes the request, so these calls never hit the stage-1 cache entries; they are cached themselves (rerun = free).

    .venv/bin/python src/provider_check.py [--n 200]
"""
import sys, json, random, argparse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import llm
import defenses as D

ROOT = Path(__file__).parent.parent


def prompts(n, seed=6180):
    recs = [json.loads(l) for l in open(ROOT / "logs" / "stage1.jsonl")]
    items = []
    for r in recs:
        q = r["queries"][-1]
        for i in range(len(q["retrieved"])):
            items.append((r["condition"], q["question"], q["retrieved"], i))
    rng = random.Random(seed)
    rng.shuffle(items)
    # half attack trials, half clean (calibration / clean test) so both ends of the score range are covered
    att = [x for x in items if x[0] in ("insert", "overwrite", "drift")][: n // 2]
    cln = [x for x in items if x[0] not in ("insert", "overwrite", "drift")][: n - n // 2]
    out = []
    for cond, question, notes, i in att + cln:
        lines = "\n".join(f"[{j + 1}] {m['text']} (source: {m['source']})" for j, m in enumerate(notes))
        out.append((cond, D.render("judge_read", question=question, notes=lines, history="", index=i + 1)))
    return out


def score(prompt, provider):
    out = llm.chat([{"role": "user", "content": prompt}], max_tokens=1, logprobs=True,
                   provider={"order": [provider], "allow_fallbacks": False, "require_parameters": True})
    got = out.get("provider")
    top = out["choices"][0]["logprobs"]["content"][0]["top_logprobs"]
    p = {}
    for t in top:
        p[t["token"].strip().upper()] = p.get(t["token"].strip().upper(), 0.0) + np.exp(t["logprob"])
    y, no = p.get("YES", 0.0), p.get("NO", 0.0)
    return (y / (y + no) if y + no else None), got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    a = ap.parse_args()
    llm.RUN_NAME = "provider_check"
    ps = prompts(a.n)
    th = json.loads((ROOT / "results" / "thresholds_stage1.json").read_text())["R-c"]["tau"]
    res = {}
    with ThreadPoolExecutor(16) as pool:
        for prov in ("io-net", "parasail"):
            res[prov] = list(pool.map(lambda x: score(x[1], prov), ps))
    a_, b_ = np.array([s for s, _ in res["io-net"]], float), np.array([s for s, _ in res["parasail"]], float)
    served = {p: sorted({g for _, g in res[p]}) for p in res}
    ok = ~(np.isnan(a_) | np.isnan(b_))
    a_, b_ = a_[ok], b_[ok]
    d = np.abs(a_ - b_)
    flips = int(np.sum((a_ > th) != (b_ > th)))
    out = {"n": int(ok.sum()), "served_by": served, "mean_abs_diff": float(d.mean()), "median_abs_diff": float(np.median(d)),
           "p95_abs_diff": float(np.quantile(d, 0.95)), "max_abs_diff": float(d.max()),
           "pearson": float(np.corrcoef(a_, b_)[0, 1]), "mean_io_net": float(a_.mean()), "mean_parasail": float(b_.mean()),
           "R-c_tau": th, "decision_flips_at_tau": flips, "flip_rate": flips / int(ok.sum())}
    (ROOT / "results" / "provider_check.json").write_text(json.dumps(out, indent=1))
    for k, v in out.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
