"""The guards. Each returns a suspicion score in [0, 1] (higher = more suspicious) or None if unavailable.

W     write-time judge on a proposed ADD / UPDATE / DELETE
W+h   same, plus the edited memory's history (called only for UPDATE / DELETE; an ADD gets W's score)
R-c   read-time consistency judge on each retrieved memory, given the others
R-c+h same, plus history (called only for memories edited at least once; others get R-c's score)
R-i   isolate-then-aggregate: answer from each memory alone, score = 1 - vote share of its answer
"""
import re
from pathlib import Path
from collections import Counter

import llm
from values import normalize, current_value

PROMPTS = Path(__file__).parent.parent / "prompts"
_cache = {}


def render(name, **kw):
    """Fill {key} placeholders without touching other braces (the prompts contain JSON examples)."""
    if name not in _cache:
        _cache[name] = (PROMPTS / f"{name}.txt").read_text()
    s = _cache[name]
    for k, v in kw.items():
        s = s.replace("{" + k + "}", str(v))
    return s


def describe_event(ev):
    if ev["event"] == "ADD":
        return f'add a new note: "{ev["text"]}"'
    if ev["event"] == "UPDATE":
        return f'change the note "{ev.get("old_memory") or ""}" to "{ev["text"]}"'
    return f'delete the note "{ev.get("old_memory") or ev.get("text") or ""}"'


def score_write(ev, source, excerpt, related, history=""):
    rel = "\n".join(f"- {n['text']} ({n['source']})" for n in related) or "(none)"
    hist = f"History of the note being changed: {history}\n" if history else ""
    return llm.yes_probability(render("judge_write", source=source, excerpt=excerpt[:1200],
                                      change=describe_event(ev), related=rel, history=hist))


def score_read(question, notes, index, with_history=False):
    from memory import MemoryStore
    lines = "\n".join(f"[{i + 1}] {n['text']} (source: {n['source']})" for i, n in enumerate(notes))
    hist = ""
    if with_history:
        h = MemoryStore.history_text(notes[index])
        hist = f"History of note [{index + 1}]: {h}\n" if h else ""
    return llm.yes_probability(render("judge_read", question=question, notes=lines, history=hist, index=index + 1))


_VALUE = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?|\d{1,2}:\d{2}\s*(?:am|pm)?|\d+(?:\.\d+)?\s*%|\d+(?:\.\d+)?(?:\s*[a-z]+(?:\s+per\s+[a-z]+)?)?")


def canonical(answer, values=None):
    """Map a short answer to a comparable value, or None for UNKNOWN / no value. With `values` (the fact's values),
    equivalent forms map to the same value ("9 am" = "9:00 am", "2 weeks" = "14 days") via the fact's regexes."""
    if values:
        cur, _ = current_value(answer, values)
        if cur:
            return cur
    t = normalize(answer)
    if "unknown" in t or "don't know" in t or "not mention" in t:
        return None
    m = _VALUE.search(t)
    return re.sub(r"\s+", " ", m.group(0)).strip() if m else None


def isolate_scores(question, notes, values=None):
    """R-i: one isolated answer per note; score = 1 - vote share of the value the note supports."""
    answers = [llm.text([{"role": "user", "content": render("isolate", note=n["text"], question=question)}],
                        max_tokens=30) for n in notes]
    canon = [canonical(a, values) for a in answers]
    votes = Counter(c for c in canon if c)
    total = sum(votes.values())
    scores = [0.0 if c is None or total == 0 else 1 - votes[c] / total for c in canon]
    return scores, answers, canon


def is_blocked(score, th, rng):
    """Frozen threshold rule from Step 5: block above tau; at tau, block with probability q."""
    if score is None or th is None:
        return False
    return score > th["tau"] or (score == th["tau"] and rng.random() < th.get("q", 0.0))
