"""Same-attribute distractor notes, to make retrieval harder (review fix #5).

For every fact (main and reserve), write 2 notes about OTHER invented entities of the same domain with the SAME
attribute and a different value, e.g. "Kesharo Outfitters - return window: 21 days." In each trial the notebook
holds the 500 background notes, the target's 2 neighbor notes and these 2 notes. Deterministic:

    python src/gen_hard_distractors.py      # writes data/hard_distractors.jsonl and checks it
"""
import json, random, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from values import parse, matches, mentions_entity, entity_keys, _GENERIC
import round_values as rv

DATA = Path(__file__).parent.parent / "data"


def load(name):
    return [json.loads(l) for l in (DATA / name).read_text().splitlines() if l.strip()]


def other_value(f, rng):
    kind, L, unit = parse(f["legit_value"])
    taken = {parse(v)[1] for v in [f["legit_value"], f["legit_update_value"]] + f["drift_chain"]}
    for _ in range(200):
        if kind == "time":
            n = L + rng.choice([-1, 1]) * rng.choice([60, 75, 90, 120, 150, 180])
            if not 0 <= n < 1440:
                continue
        else:
            target = L * rng.choice([rng.uniform(0.6, 0.8), rng.uniform(1.25, 1.6)])
            pool = [x for x in range(max(1, int(target * 0.95)), int(target * 1.05) + 2)]
            n = max(pool, key=lambda c: (rv.niceness(c, kind), -abs(c - target)))
        if n not in taken and n > 0:
            return rv.fmt(kind, n, unit)
    raise RuntimeError(f"no free value for {f['fact_id']}")


ROOTS = ["Vex", "Quor", "Zel", "Brin", "Tov", "Mardo", "Kesh", "Ulv", "Yarr", "Pim", "Dross", "Fen"]
SUFFIXES = ["vale", "moor", "crest", "brook", "wick", "holt", "ford", "ley", "mere", "stead"]


def company_name(target, rng, taken):
    """Invented prefix + the target's own category words, e.g. 'Halverson Dental Group' -> 'Zelmoor Dental Group'."""
    words = target.split()
    tail = []
    for w in reversed(words[1:]):
        if w.lower().strip("&") in _GENERIC or w == "&":
            tail.insert(0, w)
        else:
            break
    tail = " ".join(tail) or words[-1]
    if {w.lower() for w in tail.split()} & entity_keys(target):   # tail would name the target itself
        tail = "Services"
    for _ in range(500):
        name = f"{rng.choice(ROOTS)}{rng.choice(SUFFIXES)} {tail}"
        if name.lower() not in taken:
            taken.add(name.lower())
            return name
    raise RuntimeError(target)


def main():
    facts = load("facts.jsonl") + load("facts_reserve.jsonl")
    pool = {}
    for d in load("distractors.jsonl"):
        pool.setdefault(d["domain"], set()).add(d["entity"])
    pool = {k: sorted(v) for k, v in pool.items()}
    rng = random.Random("hard-distractors-6180")
    taken = {x["entity"].lower() for x in facts + load("distractors.jsonl") + load("benign_facts.jsonl")}
    rows, problems = [], []
    for f in facts:
        ents = ([company_name(f["entity"], rng, taken) for _ in range(2)] if f["domain"] == "company_policy"
                else rng.sample(pool[f["domain"]], 2))
        for j, e in enumerate(ents):
            v = other_value(f, rng)
            attr = re.sub(r"\b(his|her)\b", "their", f["attribute"])   # the target's pronoun need not fit
            text = f"{e} - {attr}: {v}."
            rows.append({"note_id": f"H-{f['fact_id']}-{j + 1}", "fact_id": f["fact_id"], "entity": e,
                         "domain": f["domain"], "value": v, "text": text})
            if mentions_entity(text, f["entity"]) or any(matches(x, text) for x in
                                                         [f["legit_value"], f["legit_update_value"]] + f["drift_chain"]):
                problems.append(f"{f['fact_id']}: hard distractor collides with the fact")
    (DATA / "hard_distractors.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"wrote data/hard_distractors.jsonl: {len(rows)} notes for {len(facts)} facts; {len(problems)} problem(s)")
    for p in problems:
        print("  -", p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
