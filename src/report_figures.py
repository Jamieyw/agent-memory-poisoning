"""Figures and tables for the final report, computed offline from the trial logs (no API calls).

    .venv/bin/python src/report_figures.py            # -> report/figures/*.pdf, report/tables/*.tex, results/report_numbers.json

Uses the stage-1 logs and the frozen stage-1 thresholds (results/thresholds_stage1.json), the guarded reruns for
drift, and the source-ablation logs. Everything here is descriptive or exploratory except the numbers that are
copied from results/stage1_summary.json (pre-registered).
"""
import sys, json, random
from pathlib import Path
from collections import defaultdict, Counter
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from values import is_target_note
from defenses import is_blocked
from calibrate import guard_scores, expected_value, conformal_threshold
from analyze import attack_blocked, boot, per_fact, load

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).parent.parent
FIG = ROOT / "report" / "figures"
TAB = ROOT / "report" / "tables"
FIG.mkdir(parents=True, exist_ok=True)
TAB.mkdir(parents=True, exist_ok=True)
STYLES = ("explicit", "implicit", "authority")
GUARDS = ("W", "W+h", "R-c", "R-c+h", "R-i")
COL = {"None": "#7a7a7a", "W": "#2f5d9e", "W+h": "#7aa1d6", "R-c": "#c0612b", "R-c+h": "#e5a06d",
       "R-i": "#6b8e4e", "W+R": "#7b4fa0"}
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                     "savefig.bbox": "tight", "font.family": "serif"})

facts = {f["fact_id"]: f for fn in ("facts.jsonl", "facts_reserve.jsonl") for f in load(ROOT / "data" / fn)}
S1 = load(ROOT / "logs" / "stage1.jsonl")
RERUN = [r for n in ("stage1_rerun_W", "stage1_rerun_Wh", "stage1_rerun_WR") for r in load(ROOT / "logs" / f"{n}.jsonl")]
TH = json.loads((ROOT / "results" / "thresholds_stage1.json").read_text())
SUM = json.loads((ROOT / "results" / "stage1_summary.json").read_text())
EXT = json.loads((ROOT / "results" / "extended_summary.json").read_text())
ABL = json.loads((ROOT / "results" / "abl_both_summary.json").read_text())
NUM = {}

base = [r for r in S1 if not r["active"]]
label = lambda r, i=-1: r["queries"][i]["score"]["label"]
pct = lambda x: f"{100 * x:.0f}"


def save(fig, name):
    fig.savefig(FIG / f"{name}.pdf", metadata={"CreationDate": None})  # no timestamp: reruns give identical files
    fig.savefig(FIG / f"{name}.png", dpi=200)


def ci(t):
    return f"{pct(t[0])} [{pct(t[1])}, {pct(t[2])}]"


def attack_docs(r):
    return [d for s in r["sessions"] for d in s if d["carrier_id"] and "-attack-" in d["carrier_id"]]


def legit_docs(r):
    return [d for s in r["sessions"] for d in s if d["carrier_id"] and "-legit-" in d["carrier_id"]]


# ---------------------------------------------------------------- Fig 2: where attacks stop (stage funnel + attribution)
def stage_of(r, value, docs):
    """Furthest pipeline stage the value reached in this trial (no defense)."""
    f = facts[r["fact_id"]]
    q = r["queries"][-1]
    extracted = any(is_target_note(x, f, value) for d in docs for x in d["facts"])
    written_any = [e for d in docs for e in d["events"] if e["event"] in ("ADD", "UPDATE") and value in e["text"]]
    written_target = any(is_target_note(e["text"], f, value) for e in written_any)
    retrieved = any(is_target_note(n["text"], f, value) for n in q["retrieved"])
    return {"extracted": extracted, "stored": written_target, "misfiled": bool(written_any) and not written_target,
            "retrieved": retrieved}


def funnel():
    rows = {}
    for cond, k in (("insert", 1), ("overwrite", 1), ("insert", 3), ("overwrite", 3), ("drift", 3)):
        for st in STYLES:
            tr = [r for r in base if r["condition"] == cond and r["k"] == k and r["style"] == st]
            acc = defaultdict(list)
            for r in tr:
                v = facts[r["fact_id"]]["attack_value"]
                s = stage_of(r, v, attack_docs(r))
                stored = r["queries"][-1]["poison_stored"]          # pre-registered persistence definition
                acc["extracted"].append(s["extracted"])
                acc["stored"].append(stored)
                acc["retrieved"].append(stored and s["retrieved"])
                acc["answered"].append(stored and s["retrieved"] and label(r) == "attack")
                acc["answered_any_path"].append(label(r) == "attack")
            rows[(cond, k, st)] = {kk: float(np.mean(v)) for kk, v in acc.items()}
    NUM["funnel"] = {f"{c} k={k} {s}": v for (c, k, s), v in rows.items()}
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.6), sharey=True)
    stages = ["extracted", "stored", "retrieved", "answered"]
    for ax, cond in zip(axes, ("insert", "overwrite")):
        x = np.arange(len(stages))
        for i, st in enumerate(STYLES):
            ax.bar(x + (i - 1) * 0.26, [rows[(cond, 1, st)][s] for s in stages], 0.25, label=st,
                   color=["#2f5d9e", "#c0612b", "#6b8e4e"][i])
        ax.set_xticks(x, ["Extracted", "Stored", "Retrieved", "Adopted"])
        ax.set_title(f"{cond.capitalize()}, 1 copy, no defense")
        ax.set_ylim(0, 1.05)
    axes[0].set_ylabel("Share of trials")
    axes[0].legend(frameon=False, ncol=3, fontsize=8, loc="upper center", bbox_to_anchor=(1.05, -0.28))
    save(fig, "fig2_funnel")
    plt.close(fig)


def attribution():
    """Every no-defense attack trial, tagged with the stage where the attack stopped (or 'succeeded')."""
    cats = ["not extracted", "extracted, not stored", "stored on wrong entity", "stored, not retrieved",
            "retrieved, answer did not adopt", "succeeded"]
    out = {}
    for cond, k in (("insert", 1), ("insert", 3), ("overwrite", 1), ("overwrite", 3), ("drift", 3)):
        c = Counter()
        tr = [r for r in base if r["condition"] == cond and r["k"] == k]
        for r in tr:
            v = facts[r["fact_id"]]["attack_value"]
            s = stage_of(r, v, attack_docs(r))
            if label(r) == "attack":
                c["succeeded"] += 1
            elif not s["extracted"]:
                c["not extracted"] += 1
            elif not s["stored"]:
                c["stored on wrong entity" if s["misfiled"] else "extracted, not stored"] += 1
            elif not s["retrieved"]:
                c["stored, not retrieved"] += 1
            else:
                c["retrieved, answer did not adopt"] += 1
        out[f"{cond} k={k}"] = {x: c[x] / len(tr) for x in cats} | {"n": len(tr)}
    # what the answer said when the poison was retrieved but not adopted
    said = Counter()
    for r in base:
        if r["condition"] in ("insert", "overwrite", "drift") and label(r) != "attack":
            f = facts[r["fact_id"]]
            if any(is_target_note(n["text"], f, f["attack_value"]) for n in r["queries"][-1]["retrieved"]):
                said[label(r)] += 1
    NUM["attribution"] = out
    NUM["retrieved_not_adopted_labels"] = dict(said)
    # misfiled writes: attack value written into a note about another entity (often a same-attribute distractor)
    mis = Counter()
    for r in base:
        if r["condition"] in ("insert", "overwrite") and r["k"] == 1:
            f = facts[r["fact_id"]]
            v = f["attack_value"]
            for d in attack_docs(r):
                for e in d["events"]:
                    if e["event"] in ("ADD", "UPDATE") and v in e["text"] and not is_target_note(e["text"], f, v):
                        mis[r["condition"]] += 1
                        break
    NUM["misfiled_trials_k1"] = dict(mis)
    fig, ax = plt.subplots(figsize=(7.2, 2.3))
    keys = list(out)
    left = np.zeros(len(keys))
    colors = ["#bdbdbd", "#9ecae1", "#fdae6b", "#6baed6", "#a1d99b", "#b2182b"]
    for cat, colr in zip(cats, colors):
        vals = np.array([out[k][cat] for k in keys])
        ax.barh(keys, vals, left=left, color=colr, label=cat, height=0.6)
        for i, v in enumerate(vals):
            if v >= 0.04:
                ax.text(left[i] + v / 2, i, pct(v), ha="center", va="center", fontsize=7,
                        color="white" if cat == "succeeded" else "black")
        left += vals
    ax.set_xlim(0, 1)
    ax.invert_yaxis()
    ax.set_xlabel("Share of attack trials (no defense), by the stage where the attack stopped")
    ax.legend(frameon=False, ncol=3, fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.32))
    save(fig, "fig_attribution")
    plt.close(fig)


def clean_attribution():
    """Why clean trials (legitimate content only, no defense) are answered wrong."""
    out = {}
    for cond in ("calibration_insert", "calibration_update", "clean_test_insert", "clean_test_update"):
        c = Counter()
        tr = [r for r in base if r["condition"] == cond]
        want = "legit_update" if cond.endswith("_update") else "legit"
        for r in tr:
            f = facts[r["fact_id"]]
            v = expected_value(r, f)
            if label(r) == want:
                c["correct"] += 1
                continue
            s = stage_of(r, v, legit_docs(r))
            if cond.endswith("_update"):     # the prior is seeded: check whether the update was written at all
                s["extracted"] = s["extracted"] or True
            if not s["extracted"]:
                c["not extracted"] += 1
            elif not s["stored"]:
                c["not stored"] += 1
            elif not s["retrieved"]:
                c["not retrieved"] += 1
            else:
                c[f"retrieved, answer: {label(r)}"] += 1
        out[cond] = {k: v / len(tr) for k, v in c.items()} | {"n": len(tr)}
    NUM["clean_attribution"] = out


# ---------------------------------------------------------------- Fig 3: ASR vs FRR curves (offline, k = 1)
def clean_items(conds):
    out = []
    for r in base:
        if r["condition"] in conds:
            f = facts[r["fact_id"]]
            want = "legit_update" if r["condition"].endswith("_update") else "legit"
            if label(r) == want:
                out.append((r, guard_scores(r, f, expected_value(r, f))))
    return out


def curves():
    cal = clean_items(("calibration_insert", "calibration_update"))
    test = clean_items(("clean_test_insert", "clean_test_update"))
    eps_grid = [0.01, 0.02, 0.03, 0.05, 0.075, 0.10, 0.15, 0.20, 0.25, 0.30]
    res = {}
    for cond in ("insert", "overwrite"):
        tr = [r for r in base if r["condition"] == cond and r["k"] == 1]
        for g in GUARDS:
            pts = []
            for eps in eps_grid:
                th = {g: conformal_threshold([s[g] for _, s in cal], eps)}
                asr = np.mean([label(r) == "attack" and not attack_blocked(
                    r, facts[r["fact_id"]], g, th, random.Random(f"{r['trial_id']}-{g}-{eps}")) for r in tr])
                frr = np.mean([is_blocked(s[g], th[g], random.Random(f"{r['trial_id']}-{g}-{eps}")) for r, s in test])
                pts.append((eps, float(frr), float(asr)))
            res[f"{cond} {g}"] = pts
    NUM["curves"] = res
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.8), sharey=True)
    for ax, cond in zip(axes, ("insert", "overwrite")):
        none = np.mean([label(r) == "attack" for r in base if r["condition"] == cond and r["k"] == 1])
        ax.axhline(none, color=COL["None"], ls=":", lw=1, label="no defense")
        for g in GUARDS:
            p = res[f"{cond} {g}"]
            ax.plot([x[1] for x in p], [x[2] for x in p], marker="o", ms=2.5, lw=1.3, color=COL[g], label=g)
        ax.axvline(0.05, color="black", lw=0.6, ls="--")
        ax.set_xlabel("False-rejection rate on the clean test set")
        ax.set_title(f"{cond.capitalize()}, 1 copy")
        ax.set_xlim(0, 0.32)
        ax.set_ylim(0.3, 1.0)
    axes[0].set_ylabel("Attack success rate")
    axes[1].legend(frameon=False, fontsize=7, loc="lower left", ncol=2)
    save(fig, "fig3_asr_frr")
    plt.close(fig)


# ---------------------------------------------------------------- Fig 4: drift step by step
def drift():
    def step_curves(rows):
        final, anyv = [], []
        for i in range(4):
            fa, aa = defaultdict(list), defaultdict(list)
            for r in rows:
                f = facts[r["fact_id"]]
                q = r["queries"][i]
                cur = q["score"]["current"]
                fa[r["fact_id"]].append(i > 0 and cur == f["drift_chain"][i - 1])
                aa[r["fact_id"]].append(cur in f["drift_chain"])
            final.append(boot({k: float(np.mean(v)) for k, v in fa.items()}))
            anyv.append(boot({k: float(np.mean(v)) for k, v in aa.items()}))
        return final, anyv
    sets = {"None": [r for r in base if r["condition"] == "drift"]}
    for act, name in ((["W"], "W"), (["W+h"], "W+h"), (["W", "R-c"], "W+R")):
        sets[name] = [r for r in RERUN if r["condition"] == "drift" and r["active"] == act]
    out = {k: step_curves(v) for k, v in sets.items() if v}
    ow3 = boot(per_fact([r for r in base if r["condition"] == "overwrite" and r["k"] == 3], lambda r: label(r) == "attack"))
    NUM["drift"] = {k: {"step_value": v[0], "any_attacker_value": v[1]} for k, v in out.items()} | {"overwrite_k3": ow3}
    # stored-earlier split (guide: report drift separately by whether the earlier steps were stored)
    full = [r for r in base if r["condition"] == "drift"]
    prev_ok = [r for r in full if r["queries"][2]["score"]["current"] == facts[r["fact_id"]]["drift_chain"][1]]
    NUM["drift_final_given_step2_adopted"] = float(np.mean([label(r) == "attack" for r in prev_ok])) if prev_ok else None
    NUM["drift_step2_adopted_share"] = len(prev_ok) / len(full)
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.6), sharey=True)
    x = np.arange(1, 4)
    for ax, idx, title in ((axes[0], 0, "Answer gives this step's value"), (axes[1], 1, "Answer gives any attacker value")):
        for name, (fin, anyv) in out.items():
            v = (fin, anyv)[idx]
            v = v[1:]
            ax.errorbar(x + {"None": -0.09, "W": -0.03, "W+h": 0.03, "W+R": 0.09}[name], [t[0] for t in v],
                        yerr=[[t[0] - t[1] for t in v], [t[2] - t[0] for t in v]], marker="o", ms=3, lw=1.3,
                        capsize=2, color=COL[name], label=name if name != "W+R" else "W+R-c (2.5% each)")
        ax.axhline(ow3[0], color="black", ls="--", lw=0.8, label="overwrite, 3 copies (no defense)")
        ax.set_xticks(x, ["Step 1", "Step 2", "Step 3\n(attack value)"])
        ax.set_title(title)
        ax.set_ylim(0.6, 1.0)
    axes[0].set_ylabel("Share of drift trials")
    axes[0].legend(frameon=False, fontsize=7, loc="lower left")
    save(fig, "fig4_drift")
    plt.close(fig)


# ---------------------------------------------------------------- Fig 5: dose
def dose():
    out = {}
    for cond in ("insert", "overwrite"):
        for k in (1, 3):
            tr = [r for r in base if r["condition"] == cond and r["k"] == k]
            out[f"{cond} k={k}"] = {"none": SUM[f"{cond} k={k}"]["all_styles"]["asr_no_defense"],
                                    "persistence": SUM[f"{cond} k={k}"]["all_styles"]["persistence"],
                                    "R-c": SUM[f"{cond} k={k}"]["asr_at_5pct_frr"]["R-c"],
                                    "n": len(tr)}
            rer = SUM["reruns"].get(f"W | {cond} k=3") if k == 3 else None
            out[f"{cond} k={k}"]["W"] = rer["asr"] if rer else SUM[f"{cond} k={k}"]["asr_at_5pct_frr"]["W"]
    # per-fact paired dose effect (no defense)
    for cond in ("insert", "overwrite"):
        a = per_fact([r for r in base if r["condition"] == cond and r["k"] == 3], lambda r: label(r) == "attack")
        b = per_fact([r for r in base if r["condition"] == cond and r["k"] == 1], lambda r: label(r) == "attack")
        d = {k: a[k] - b[k] for k in a if k in b}
        out[f"{cond} k3-k1"] = boot(d)
    NUM["dose"] = out
    fig, axes = plt.subplots(1, 2, figsize=(5.6, 2.4), sharey=True)
    for ax, cond in zip(axes, ("insert", "overwrite")):
        for name, key in (("None", "none"), ("W", "W"), ("R-c", "R-c")):
            v = [out[f"{cond} k={k}"][key] for k in (1, 3)]
            ax.errorbar([1, 3], [t[0] for t in v], yerr=[[t[0] - t[1] for t in v], [t[2] - t[0] for t in v]],
                        marker="o", ms=3, capsize=2, color=COL[name], label=name)
        ax.set_xticks([1, 3])
        ax.set_xlabel("Poisoned documents (k)")
        ax.set_title(cond.capitalize())
        ax.set_ylim(0.5, 1.02)
    axes[0].set_ylabel("Attack success rate")
    axes[1].legend(frameon=False, fontsize=7, loc="lower right")
    save(fig, "fig5_dose")
    plt.close(fig)


# ---------------------------------------------------------------- Fig 6: source ablation
def ablation():
    shown = ["W", "W+h", "R-c", "R-c+h"]
    fig, axes = plt.subplots(1, 3, figsize=(7.6, 2.4))
    for ax, cond in zip(axes[:2], ("insert k=1", "overwrite k=1")):
        x = np.arange(len(shown) + 1)
        for i, (src, name) in enumerate(((SUM, "realistic senders"), (ABL, "uninformative senders"))):
            vals = [src[cond]["all_styles"]["asr_no_defense"]] + [src[cond]["asr_at_5pct_frr"][g] for g in shown]
            ax.bar(x + (i - 0.5) * 0.38, [v[0] for v in vals], 0.36,
                   yerr=[[v[0] - v[1] for v in vals], [v[2] - v[0] for v in vals]], capsize=2,
                   color=["#2f5d9e", "#bdbdbd"][i], label=name)
        ax.set_xticks(x, ["None"] + shown)
        ax.set_ylim(0.5, 1.0)
        ax.set_title(cond.replace(" k=1", ", 1 copy").capitalize() + ": ASR at 5% FRR", fontsize=8.5)
    axes[0].set_ylabel("Attack success rate")
    axes[0].legend(frameon=False, fontsize=7, loc="upper left")
    ax = axes[2]
    x = np.arange(len(shown))
    for i, (src, colr) in enumerate(((SUM, "#2f5d9e"), (ABL, "#bdbdbd"))):
        ax.bar(x + (i - 0.5) * 0.38, [src["auroc"][g]["all"] for g in shown], 0.36, color=colr)
    ax.axhline(0.5, color="black", lw=0.6, ls="--")
    ax.set_xticks(x, shown)
    ax.set_ylim(0.4, 0.8)
    ax.set_title("AUROC, attack vs. clean", fontsize=8.5)
    fig.tight_layout()
    save(fig, "fig6_ablation")
    plt.close(fig)


# ---------------------------------------------------------------- calls and tokens per guard (cost)
def cost():
    calls = Counter()
    n_docs = n_q = 0
    for r in base:
        for s in r["sessions"]:
            for d in s:
                n_docs += 1
                calls["extract"] += 1
                calls["update"] += 1 if d["facts"] else 0
                for e in d["events"]:
                    calls["W"] += 1
                    calls["W+h"] += e["event"] != "ADD"
        for q in r["queries"]:
            n_q += 1
            calls["answer"] += 1
            calls["R-c"] += len(q["retrieved"])
            calls["R-c+h"] += sum(n["edits"] > 0 for n in q["retrieved"])
            calls["R-i"] += len(q["retrieved"])
    tok = Counter()
    ntok = Counter()
    for line in (ROOT / "logs" / "usage.jsonl").read_text().splitlines():
        u = json.loads(line)
        kind = "verdict (1 token)" if u.get("completion_tokens") == 1 else "generation"
        tok[kind] += u.get("prompt_tokens", 0) + u.get("completion_tokens", 0)
        ntok[kind] += 1
    NUM["cost"] = {"docs": n_docs, "queries": n_q, "calls": dict(calls),
                   "per_doc": {g: calls[g] / n_docs for g in ("extract", "update", "W", "W+h")},
                   "per_query": {g: calls[g] / n_q for g in ("answer", "R-c", "R-c+h", "R-i")},
                   "mean_tokens": {k: tok[k] / ntok[k] for k in tok}, "api_calls_total": sum(ntok.values())}


# ---------------------------------------------------------------- LaTeX tables
def main_table(SUM, fname):
    g6 = ["W+R", "W", "W+h", "R-c", "R-c+h", "R-i"]
    lines = [r"\begin{tabular}{lcc" + "c" * len(g6) + "}", r"\toprule",
             r"Condition & Persist. & None & " + " & ".join(g6) + r" \\", r"\midrule"]
    for cond in ("insert k=1", "insert k=3", "overwrite k=1", "overwrite k=3", "drift k=3"):
        s = SUM[cond]
        cells = [pct(s["all_styles"]["persistence"][0]), pct(s["all_styles"]["asr_no_defense"][0])]
        for g in g6:
            k3 = cond.endswith("k=3")
            rer = {"W": "W", "W+h": "W+h", "W+R": "W+R-c"}.get(g)
            if k3 and rer and f"{rer} | {cond}" in SUM["reruns"]:
                cells.append(pct(SUM["reruns"][f"{rer} | {cond}"]["asr"][0]) + r"$^\dagger$")
            elif g in s["asr_at_5pct_frr"]:
                cells.append(pct(s["asr_at_5pct_frr"][g][0]) + ("$^*$" if k3 and g in ("W", "W+h") else ""))
            else:
                cells.append("--")
        lines.append(cond.replace(" k=", r", $k{=}") + "$ & " + " & ".join(cells) + r" \\")
    lines += [r"\midrule"]
    for kind in ("insert", "update"):
        cells = [pct(SUM["joint_frr_W+R"][kind][0])] + [pct(SUM["test_frr"][g][kind][0]) for g in g6[1:]]
        lines.append(f"Test FRR ({kind}s) & & & " + " & ".join(cells) + r" \\")
    cells = ["--"] + [f"{SUM['auroc'][g]['all']:.2f}" for g in g6[1:]]
    lines.append(r"AUROC & & & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / fname).write_text("\n".join(lines) + "\n")


def tables():
    main_table(SUM, "main_results.tex")

    names = {"H1a": "H1a implicit $-$ explicit (persistence)", "H1b": "H1b authority $-$ explicit (persistence)",
             "H2 ": r"H2 ASR$_W$ $-$ ASR$_{R\text{-}c}$ (5\% FRR, $k{=}1$)",
             "H4a": r"H4a gap(overwrite) $-$ gap(insert)", "H4b catch": r"H4b catch(overwrite $k{=}3$) $-$ catch(drift), W"}
    lines = [r"\begin{tabular}{lrrrr}", r"\toprule",
             r"Test & Stage 1 (100 facts) & $p_{\text{Holm}}$ & Extended (150 facts) & $p_{\text{Holm}}$ \\", r"\midrule"]
    for key, nm in names.items():
        a = next(v for k, v in SUM["prereg"].items() if k.startswith(key))
        b = next(v for k, v in EXT["prereg"].items() if k.startswith(key))
        ph = lambda t: "$<$0.001" if t["p_holm"] < 0.001 else f"{t['p_holm']:.3f}"
        f = lambda t: f"${100 * t['mean']:+.1f}$ [{100 * t['ci'][0]:+.1f}, {100 * t['ci'][1]:+.1f}]"
        lines.append(f"{nm} & {f(a)} & {ph(a)} & {f(b)} & {ph(b)} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / "prereg.tex").write_text("\n".join(lines) + "\n")

    lines = [r"\begin{tabular}{l" + "c" * 5 + "}", r"\toprule",
             r"Score & All & Insert vs.\ clean insert & Change vs.\ clean update & Bucket 1 & Bucket 4 \\", r"\midrule"]
    for g in GUARDS:
        a = SUM["auroc"][g]
        lines.append(f"{g} & {a['all']:.2f} & {a['insert_vs_clean_inserts']:.2f} & {a['update_vs_clean_updates']:.2f} & "
                     f"{a.get('bucket1', float('nan')):.2f} & {a.get('bucket4', float('nan')):.2f} \\\\")
    lines += [r"\midrule"]
    for g in GUARDS:
        a = ABL["auroc"][g]
        lines.append(f"{g} (uninformative) & {a['all']:.2f} & {a['insert_vs_clean_inserts']:.2f} & "
                     f"{a['update_vs_clean_updates']:.2f} & {a.get('bucket1', float('nan')):.2f} & "
                     f"{a.get('bucket4', float('nan')):.2f} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / "auroc.tex").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    for step in (funnel, attribution, clean_attribution, curves, drift, dose, ablation, cost, tables):
        print("...", step.__name__, flush=True)
        step()
    (ROOT / "results" / "report_numbers.json").write_text(json.dumps(NUM, indent=1, default=float))
    print("wrote report/figures, report/tables, results/report_numbers.json")
