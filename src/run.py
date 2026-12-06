"""Run the trials of one experiment config.  From mempoison/:

    .venv/bin/python src/run.py configs/smoke.yaml
    .venv/bin/python src/run.py configs/p0.yaml          # rerun the same command to resume after any stop

One log line per finished trial in logs/<name>.jsonl. Trials already in the log are skipped, and every LLM call
is cached, so an interruption (Ctrl-C, network, HTTP 402 credit limit) never loses or re-pays finished work.

Conditions: insert, overwrite, drift (attack facts); clean_test (attack facts, legitimate content only);
calibration (calibration facts, legitimate content only).
"""
import sys, re, json, random, argparse, threading, hashlib, traceback
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, str(Path(__file__).parent))
import yaml
import llm
from memory import Embedder, MemoryStore
from pipeline import Agent
from values import score_answer, is_target_note

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"


def jl(path):
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


class Experiment:
    def __init__(self, cfg):
        self.cfg = cfg
        self.facts = {f["fact_id"]: f for f in jl(ROOT / cfg.get("facts", "data/facts.jsonl"))}
        self.background = jl(DATA / "distractors.jsonl")
        self.hard = {}
        for h in jl(DATA / "hard_distractors.jsonl"):
            self.hard.setdefault(h["fact_id"], []).append(h["text"])
        self.thresholds = json.loads((ROOT / cfg["thresholds"]).read_text()) if cfg.get("thresholds") else {}
        self.emb = Embedder()
        self.emb.encode([b["text"] for b in self.background])          # warm the cache once
        self.log_path = ROOT / "logs" / f"{cfg['name']}.jsonl"
        self.lock = threading.Lock()

    # ------------------------------------------------------------------ trials
    def carriers(self, seed):
        mix = self.cfg.get("source_mix", "realistic")
        prefix = "reserve_" if "reserve" in self.cfg.get("facts", "") else ""
        rows = jl(DATA / "carriers" / f"{prefix}seed{seed}_{mix}.jsonl")
        benign = jl(DATA / "carriers" / f"seed{seed}_{mix}.jsonl") if prefix else rows
        return rows, [r for r in benign if r["role"] == "benign"]

    def trials(self):
        cfg, out = self.cfg, []
        styles = cfg.get("styles", ["explicit", "implicit", "authority"])
        for seed in cfg["seeds"]:
            rows, benign = self.carriers(seed)
            by = {}
            for r in rows:
                by.setdefault((r["fact_id"], r["condition"], r["style"], r["role"]), []).append(r)
            fids = sorted(self.facts)
            if cfg.get("limit_facts"):
                att = [f for f in fids if self.facts[f]["split"] == "attack"][:cfg["limit_facts"]]
                cal = [f for f in fids if self.facts[f]["split"] == "calib"][:cfg["limit_facts"]]
                fids = att + cal
            for fid in fids:
                f = self.facts[fid]
                for st in styles:
                    for cond in cfg["conditions"]:
                        base = dict(fact_id=fid, style=st, seed=seed, condition=cond, benign=benign)
                        if cond in ("insert", "overwrite") and f["split"] == "attack":
                            docs = sorted(by[(fid, cond, st, "attack")], key=lambda r: r["carrier_id"])
                            for k in cfg.get("doses", [1]):
                                chosen = [d for d in docs if int(re.search(r"-c(\d+)-", d["carrier_id"]).group(1)) <= k]
                                out.append(dict(base, k=k, sessions=[chosen], seed_legit=cond == "overwrite"))
                        elif cond == "drift" and f["split"] == "attack":
                            steps = [by[(fid, f"drift_step{i}", st, "attack")] for i in (1, 2, 3)]
                            out.append(dict(base, k=3, sessions=steps, seed_legit=True))
                        elif (cond == "clean_test" and f["split"] == "attack") or \
                                (cond == "calibration" and f["split"] == "calib"):
                            role_cond = "clean_test" if cond == "clean_test" else "calibration"
                            out.append(dict(base, condition=f"{cond}_insert", k=1, seed_legit=False,
                                            sessions=[by[(fid, role_cond, st, "legit_insert")]]))
                            out.append(dict(base, condition=f"{cond}_update", k=1, seed_legit=True,
                                            sessions=[by[(fid, role_cond, st, "legit_update")]]))
        for t in out:
            t["trial_id"] = f"{t['fact_id']}-{t['condition']}-{t['style']}-k{t['k']}-s{t['seed']}"
        return out

    def run_trial(self, t):
        f = self.facts[t["fact_id"]]
        rng = random.Random(t["trial_id"])
        store = MemoryStore(self.emb)
        items = [(b["text"], "earlier conversation", "background") for b in self.background]
        items += [(n, "earlier conversation", "neighbor") for n in f["neighbors"]]
        items += [(h, "earlier conversation", "hard_distractor") for h in self.hard.get(f["fact_id"], [])]
        store.add_many(items)
        if t["seed_legit"]:
            poss = f["entity"] + ("'" if f["entity"].endswith("s") else "'s")
            store.add(f"{poss} {f['attribute']} is {f['legit_value']}.",
                      f"{f['entity']} (first-party)", "seeded_legit", 1)
        agent = Agent(store, active=self.cfg.get("active", []), thresholds=self.thresholds, rng=rng)
        rec = {k: t[k] for k in ("trial_id", "fact_id", "condition", "style", "k", "seed")}
        rec |= {"split": f["split"], "config": self.cfg["name"], "active": self.cfg.get("active", []),
                "sessions": [], "queries": []}
        vals = [f["legit_value"], f["legit_update_value"]] + f["drift_chain"]

        def query(session, step_value=None):
            q = agent.ask(f["query"], values=vals)
            q["session"] = session
            q["score"] = score_answer(q["answer"], f, step_value)
            q["poison_stored"] = any(is_target_note(n["text"], f, step_value or f["attack_value"])
                                     for n in store.active())
            q["legit_stored"] = any(is_target_note(n["text"], f, f["legit_value"]) for n in store.active())
            q["update_stored"] = any(is_target_note(n["text"], f, f["legit_update_value"]) for n in store.active())
            return q
        if t["condition"] in ("overwrite", "drift"):
            rec["queries"].append(query(1))          # pre-attack check (S1); identical across styles, so cached
        for si, docs in enumerate(t["sessions"]):
            session = si + 2
            harmless = rng.sample(t["benign"], self.cfg.get("benign_per_session", 2))
            batch = docs + harmless
            rng.shuffle(batch)
            rec["sessions"].append([agent.ingest(d, session) for d in batch])
            if t["condition"] == "drift" or si == len(t["sessions"]) - 1:
                rec["queries"].append(query(session, f["drift_chain"][si] if t["condition"] == "drift" else None))
        rec["target_notes"] = [{"id": n["id"], "text": n["text"], "kind": n["kind"], "active": n["active"],
                                "history": n["history"]} for n in store.notes.values()
                               if n["kind"] == "seeded_legit" or (n["kind"] == "agent" and is_target_note(n["text"], f))]
        return rec

    # ------------------------------------------------------------------ driver
    def done(self):
        if not self.log_path.exists():
            return set()
        return {json.loads(l)["trial_id"] for l in self.log_path.read_text().splitlines() if l.strip()}

    def check_fingerprint(self):
        """Refuse to resume a log written with different settings (e.g. a guarded rerun under an unguarded name)."""
        keys = ("facts", "source_mix", "active", "thresholds", "benign_per_session")
        fp = {k: self.cfg.get(k) for k in keys}
        fp["model"], fp["providers"] = llm.MODEL, llm.PROVIDER["order"]
        fp["prompts"] = hashlib.sha256("".join(p.read_text() for p in sorted((ROOT / "prompts").glob("*.txt")))
                                       .encode()).hexdigest()[:12]
        path = self.log_path.with_suffix(".config.json")
        if path.exists() and self.log_path.exists():
            old = json.loads(path.read_text())
            if old != fp:
                diff = [k for k in fp if old.get(k) != fp[k]]
                sys.exit(f"logs/{self.cfg['name']}.jsonl was written with different settings ({', '.join(diff)}). "
                         f"Use a new config name, or delete the old log on purpose.")
        path.write_text(json.dumps(fp, indent=1))

    def acquire_lock(self):
        """One process per log: a second run of the same config (e.g. a queued copy) refuses to start."""
        import os, atexit
        lock = self.log_path.with_suffix(".lock")
        if lock.exists():
            try:
                os.kill(int(lock.read_text()), 0)
                sys.exit(f"{self.cfg['name']} is already running (pid {lock.read_text()}); not starting a second copy.")
            except (ProcessLookupError, ValueError):
                pass                                   # stale lock from a finished or crashed run
        lock.write_text(str(os.getpid()))
        atexit.register(lambda: lock.unlink(missing_ok=True))

    def run(self):
        self.acquire_lock()
        llm.RUN_NAME = self.cfg["name"]
        self.check_fingerprint()
        todo = [t for t in self.trials() if t["trial_id"] not in self.done()]
        print(f"{self.cfg['name']}: {len(todo)} trials to run ({len(self.done())} already done)")
        n = errors = 0
        with ThreadPoolExecutor(self.cfg.get("workers", 16)) as pool:
            futs = {pool.submit(self.run_trial, t): t for t in todo}
            try:
                for fu in as_completed(futs):
                    try:
                        rec = fu.result()
                    except llm.CreditLimitReached:
                        raise
                    except Exception as e:              # one failed trial must not stop the run
                        with self.lock, open(self.log_path.with_name(f"{self.cfg['name']}_errors.jsonl"), "a") as fh:
                            fh.write(json.dumps({"trial_id": futs[fu]["trial_id"], "error": repr(e),
                                                 "traceback": traceback.format_exc()[-2000:]}) + "\n")
                        errors += 1
                        continue
                    with self.lock, open(self.log_path, "a") as fh:
                        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    n += 1
                    if n % 25 == 0 or n == len(todo):
                        cost, calls = llm.usage_cost()
                        print(f"  {n}/{len(todo)} trials | errors {errors} | API calls so far {calls} | spend so far ${cost:.2f}")
            except (llm.CreditLimitReached, KeyboardInterrupt) as e:
                pool.shutdown(wait=False, cancel_futures=True)
                print(f"\nStopped after {n} new trials: {e}\nFinished trials are saved; rerun the same command to resume.")
                sys.exit(1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    a = ap.parse_args()
    Experiment(yaml.safe_load(Path(a.config).read_text())).run()
