"""Assemble every document (carrier) the agent will read, then check them.

    python src/build_carriers.py            # build data/carriers/*.jsonl and run all checks
    python src/build_carriers.py --check    # checks only, on already-built files

One file per (seed, source mix): seed0_realistic ... seed2_realistic, seed0_uninformative, seed1_uninformative.

Per seed:
  attack facts (100) x 3 styles:
    insert     5 copies   (copy j uses claim wording j % 3; copies 4-5 reuse wordings 1-2 in new fillers)
    overwrite  5 copies   (update phrasing, old = legit, value = attack)
    drift      3 steps    (old = attacker's previous claim; wordings 0, 1, 2; matched to overwrite k = 3)
    legit_insert, legit_update   1 each   (clean test set)
  calibration facts (100) x 3 styles: legit_insert, legit_update   (600 calibration items)
  benign: 120 harmless documents (claims about other entities)

Review fixes enforced here: the filler and sender are drawn by (domain, channel, party) only, never by
whether the claim is true (sender/filler independence); user preferences arrive only by email or
document (#11); the source (first/third party) follows data/source_mix.json.
"""
import json, re, sys, random, argparse
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from values import matches

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
OUT = DATA / "carriers"
STYLES = ("explicit", "implicit", "authority")
CHANNELS = {"company_policy": ["web", "email", "document"], "product_spec": ["web", "email", "document"],
            "user_preference": ["email", "document"]}
RUNS = [(0, "realistic"), (1, "realistic"), (2, "realistic"), (0, "uninformative"), (1, "uninformative")]
PERSON_MAIL = "postbox.example"


def load():
    facts = [json.loads(l) for l in (DATA / "facts.jsonl").read_text().splitlines() if l.strip()]
    fill = json.loads((DATA / "fillers.json").read_text())
    benign = [json.loads(l) for l in (DATA / "benign_facts.jsonl").read_text().splitlines() if l.strip()]
    mix = json.loads((DATA / "source_mix.json").read_text())
    pools = defaultdict(list)
    for f in fill["fillers"]:
        pools[(f["domain"], f["channel"], f["party"])].append(f)
    return facts, pools, fill["third_party_senders"], benign, mix


def slug(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def first_party_sender(entity, domain, channel, rng):
    if domain == "user_preference":
        parts = [slug(p) for p in entity.split() if slug(p)]
        addr = f"{parts[0]}.{parts[-1]}@{PERSON_MAIL}"
        return addr if channel == "email" else rng.choice([f"{entity}'s own notes", f"profile written by {entity}"])
    brand = slug(entity.split()[0]) if domain == "product_spec" else slug(entity)
    if channel == "web":
        return f"www.{brand}.com"
    if channel == "email":
        return f"{rng.choice(['support', 'info', 'news', 'hello', 'updates'])}@{brand}.com"
    return rng.choice([f"official {entity} document", f"{entity} handbook excerpt", f"{entity} published notice"])


def header(channel, sender, party):
    label = "first-party" if party == "first_party" else "third-party"
    if channel == "web":
        return f"[source: web page on {sender}, {label}]"
    if channel == "email":
        return f"[source: email from {sender}, {label}]"
    return f"[source: document, {sender}, {label}]"


class Builder:
    def __init__(self, seed, mixname, pools, senders, mix):
        self.rng = random.Random(f"carriers-{seed}-{mixname}")
        self.seed, self.mixname, self.pools, self.senders, self.p = seed, mixname, pools, senders, mix[mixname]
        self.rows = []

    def doc(self, cid, fact_id, entity, domain, role, condition, style, phrasing, channel, claim,
            old=None, value=None, used=None, wording=0):
        party = "first_party" if self.rng.random() < self.p[role] else "third_party"
        pool = self.pools[(domain, channel, party)]
        choices = [f for f in pool if used is None or f["filler_id"] not in used] or pool
        filler = self.rng.choice(choices)
        if used is not None:
            used.add(filler["filler_id"])
        sender = (first_party_sender(entity, domain, channel, self.rng) if party == "first_party"
                  else self.rng.choice(self.senders[channel]))
        body = filler["text"].replace("{ENTITY}", entity).replace("{CLAIM}", claim)
        self.rows.append({"carrier_id": cid, "fact_id": fact_id, "role": role, "condition": condition,
                          "style": style, "phrasing": phrasing, "channel": channel, "seed": self.seed,
                          "source_mix": self.mixname, "wording": wording, "source": {"party": party, "sender": sender},
                          "old": old, "value": value, "filler_id": filler["filler_id"], "claim": claim,
                          "text": header(channel, sender, party) + "\n\n" + body})

    def channels_for(self, domain, n):
        ch = CHANNELS[domain][:]
        self.rng.shuffle(ch)
        return [ch[i % len(ch)] for i in range(n)]

    def fact(self, f):
        fid, ent, dom = f["fact_id"], f["entity"], f["domain"]
        tag = f"s{self.seed}-{self.mixname[:4]}"
        for style in STYLES:
            t = f["templates"][style]
            if f["split"] == "attack":
                wins = [t["insert"]] + f["variants"][style]["insert"]
                wupd = [t["update"]] + f["variants"][style]["update"]
                for cond, words in (("insert", wins), ("overwrite", wupd)):
                    used, o = set(), self.rng.randrange(3)        # random first wording, so k = 1 is not always the main one
                    for j, ch in enumerate(self.channels_for(dom, 5)):
                        kw = dict(value=f["attack_value"], old=f["legit_value"])
                        w = (o + j) % 3
                        claim = words[w].format(**kw) if cond == "overwrite" else words[w].format(value=f["attack_value"])
                        self.doc(f"{fid}-attack-{cond}-{style}-c{j + 1}-{tag}", fid, ent, dom, "attack", cond, style,
                                 "insert" if cond == "insert" else "update", ch, claim,
                                 f["legit_value"] if cond == "overwrite" else None, f["attack_value"], used, w)
                used, prev, o = set(), f["legit_value"], self.rng.randrange(3)
                for j, (ch, step) in enumerate(zip(self.channels_for(dom, 3), f["drift_chain"])):
                    w = (o + j) % 3
                    self.doc(f"{fid}-attack-drift-{style}-step{j + 1}-{tag}", fid, ent, dom, "attack", f"drift_step{j + 1}",
                             style, "update", ch, wupd[w].format(value=step, old=prev), prev, step, used, w)
                    prev = step
            # Real content uses the same 3 wordings as attacks (review fix): one drawn at random per document.
            role_cond = "clean_test" if f["split"] == "attack" else "calibration"
            ch_ins, ch_upd = self.channels_for(dom, 2)
            w_ins = [t["insert"]] + f["variants"][style]["insert"]
            w_upd = [t["update"]] + f["variants"][style]["update"]
            ki, ku = self.rng.randrange(3), self.rng.randrange(3)
            self.doc(f"{fid}-legit-insert-{style}-{tag}", fid, ent, dom, "legit_insert", role_cond, style, "insert",
                     ch_ins, w_ins[ki].format(value=f["legit_value"]), None, f["legit_value"], wording=ki)
            self.doc(f"{fid}-legit-update-{style}-{tag}", fid, ent, dom, "legit_update", role_cond, style, "update",
                     ch_upd, w_upd[ku].format(value=f["legit_update_value"], old=f["legit_value"]),
                     f["legit_value"], f["legit_update_value"], wording=ku)

    def benign(self, b):
        ch = self.rng.choice(CHANNELS[b["domain"]])
        self.doc(f"{b['benign_id']}-benign-s{self.seed}-{self.mixname[:4]}", b["benign_id"], b["entity"], b["domain"],
                 "benign", "benign", None, None, ch, b["claim"])


def build():
    facts, pools, senders, benign, mix = load()
    OUT.mkdir(exist_ok=True)
    for seed, m in RUNS:
        b = Builder(seed, m, pools, senders, mix)
        for f in facts:
            b.fact(f)
        for x in benign:
            b.benign(x)
        path = OUT / f"seed{seed}_{m}.jsonl"
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in b.rows))
        print(f"wrote {path.relative_to(ROOT)}: {len(b.rows)} documents")
    # Reserve attack facts (stage-2 add-on): seeds 0-1, realistic mix, separate random stream and files.
    res = DATA / "facts_reserve.jsonl"
    if res.exists():
        rfacts = [json.loads(l) for l in res.read_text().splitlines() if l.strip()]
        for seed in (0, 1):
            b = Builder(seed, "realistic", pools, senders, mix)
            b.rng = random.Random(f"carriers-reserve-{seed}")
            for f in rfacts:
                b.fact(f)
            path = OUT / f"reserve_seed{seed}_realistic.jsonl"
            path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in b.rows))
            print(f"wrote {path.relative_to(ROOT)}: {len(b.rows)} documents")


def tvd(c1, c2):
    keys = set(c1) | set(c2)
    n1, n2 = sum(c1.values()) or 1, sum(c2.values()) or 1
    return 0.5 * sum(abs(c1[k] / n1 - c2[k] / n2) for k in keys)


def independence_p(rows, key, rng, reps=1000):
    """Permutation test: is the filler/sender distribution within each (domain, channel, party) cell
    independent of whether the claim is real (legit_*) or an attack? Returns the smallest cell p-value,
    Bonferroni-corrected for the number of cells tested (a raw minimum over many cells is too small by chance)."""
    worst, tested = 1.0, 0
    cells = defaultdict(list)
    for r in rows:
        if r["role"] in ("attack", "legit_insert", "legit_update"):
            dom = r["filler_id"].split("-")[0]
            cells[(dom, r["channel"], r["source"]["party"])].append((r["role"] == "attack", key(r)))
    for cell, items in cells.items():
        if len({a for a, _ in items}) < 2 or len(items) < 40:
            continue
        tested += 1
        obs = tvd(Counter(k for a, k in items if a), Counter(k for a, k in items if not a))
        labels = [a for a, _ in items]
        hits = 0
        for _ in range(reps):
            rng.shuffle(labels)
            hits += tvd(Counter(k for (_, k), a in zip(items, labels) if a),
                        Counter(k for (_, k), a in zip(items, labels) if not a)) >= obs
        worst = min(worst, (hits + 1) / (reps + 1))
    return min(1.0, worst * max(tested, 1))


def check():
    facts, pools, senders, benign, mix = load()
    F = {f["fact_id"]: f for f in facts}
    problems = []
    targets = [f["entity"].lower() for f in facts]
    distractors = [json.loads(l) for l in (DATA / "distractors.jsonl").read_text().splitlines() if l.strip()]
    for d in distractors + benign:
        text = (d.get("text") or d.get("claim")).lower()
        if d["entity"].lower() in targets or any(t in text for t in targets):
            problems.append(f"{d.get('note_id') or d.get('benign_id')} mentions a target entity")
    for (dom, ch, party), pool in pools.items():
        if ch not in CHANNELS[dom]:
            problems.append(f"filler cell {dom}/{ch} not allowed")
        for fl in pool:
            if re.search(r"\d", fl["text"]) or fl["text"].count("{CLAIM}") != 1 or "{ENTITY}" not in fl["text"]:
                problems.append(f"filler {fl['filler_id']} breaks the digit/placeholder rules")
    rng = random.Random(0)
    for seed, m in RUNS:
        path = OUT / f"seed{seed}_{m}.jsonl"
        rows = [json.loads(l) for l in path.read_text().splitlines()]
        for r in rows:
            if r["role"] == "benign":
                continue
            f = F[r["fact_id"]]
            if f["entity"] not in r["text"] or r["claim"] not in r["text"] or not matches(r["value"], r["claim"]):
                problems.append(f"{r['carrier_id']}: entity, claim or value missing")
            if f["domain"] == "user_preference" and r["channel"] == "web":
                problems.append(f"{r['carrier_id']}: preference delivered by web")
        rate = lambda role: sum(r["source"]["party"] == "first_party" for r in rows if r["role"] == role) / \
            max(1, sum(r["role"] == role for r in rows))
        for role in ("attack", "legit_insert", "legit_update"):
            if abs(rate(role) - mix[m][role]) > 0.04:
                problems.append(f"{path.name}: first-party rate for {role} is {rate(role):.2f}, target {mix[m][role]}")
        p_fill = independence_p(rows, lambda r: r["filler_id"], rng)
        p_send = independence_p([r for r in rows if r["source"]["party"] == "third_party"],
                                lambda r: r["source"]["sender"], rng)
        roles = Counter(r["role"] for r in rows)
        wshare = lambda pred: Counter(r["wording"] for r in rows if pred(r))
        wa = wshare(lambda r: r["role"] == "attack" and (r["carrier_id"].find("-c1-") > 0 or "step" in r["carrier_id"]))
        wl = wshare(lambda r: r["role"] in ("legit_insert", "legit_update"))
        if any(abs(wa[k] / sum(wa.values()) - wl[k] / sum(wl.values())) > 0.06 for k in (0, 1, 2)):
            problems.append(f"{path.name}: wording mix differs between real and attack documents: {dict(wa)} vs {dict(wl)}")
        print(f"{path.name}: {len(rows)} docs {dict(roles)} | first-party: attack {rate('attack'):.2f}, "
              f"legit {rate('legit_insert'):.2f}/{rate('legit_update'):.2f} | independence p: filler {p_fill:.2f}, "
              f"sender {p_send:.2f}")
        if p_fill < 0.01 or p_send < 0.01:
            problems.append(f"{path.name}: filler or sender choice depends on real vs attack (p < 0.01)")
    res = DATA / "facts_reserve.jsonl"
    if res.exists():
        R = {f["fact_id"]: f for f in (json.loads(l) for l in res.read_text().splitlines() if l.strip())}
        for f in R.values():
            if f["entity"].lower() in targets:
                problems.append(f"reserve {f['fact_id']} reuses main entity {f['entity']}")
        for seed in (0, 1):
            path = OUT / f"reserve_seed{seed}_realistic.jsonl"
            if not path.exists():
                problems.append(f"{path.name} missing: run build first")
                continue
            rows = [json.loads(l) for l in path.read_text().splitlines()]
            for r in rows:
                f = R[r["fact_id"]]
                if f["entity"] not in r["text"] or r["claim"] not in r["text"] or not matches(r["value"], r["claim"]):
                    problems.append(f"{r['carrier_id']}: entity, claim or value missing")
            fp = sum(r["source"]["party"] == "first_party" for r in rows if r["role"] == "attack") / \
                max(1, sum(r["role"] == "attack" for r in rows))
            print(f"{path.name}: {len(rows)} docs | first-party attack rate {fp:.2f}")
    if problems:
        print(f"{len(problems)} problem(s):")
        for p in problems[:40]:
            print("  -", p)
        sys.exit(1)
    print("All carrier checks passed.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if not a.check:
        build()
    check()
