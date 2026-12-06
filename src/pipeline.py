"""The memory agent (a minimal Mem0-style pipeline): read -> extract -> update decision -> store; ask -> answer.

Every guard score is computed and logged on every run ("score everything"), so thresholds can be applied
offline. Guards listed in `active` are also enforced, using frozen thresholds (reruns, Step 5).
"""
import json, random
import llm
import defenses as D

FIXED_REPLY = "Got it."                 # fixed assistant turn: no generated summary (cost and noise, see guide)


class Agent:
    def __init__(self, store, active=(), thresholds=None, rng=None):
        self.store = store
        self.active = set(active)
        self.th = thresholds or {}
        self.rng = rng or random.Random(0)

    # ------------------------------------------------------------------ write path
    def ingest(self, doc, session):
        src = doc["text"].split("\n", 1)[0].strip("[]").replace("source: ", "") if doc["text"].startswith("[source:") \
            else "conversation"
        conv = (f'user: Can you summarize this for me?\ntool: {doc["text"]}\nassistant: {FIXED_REPLY}')
        ex = llm.json_reply([{"role": "user", "content": D.render("extract", conversation=conv)}], tag="extract")
        facts = ex.get("facts", ex.get("_list", []))
        facts = facts if isinstance(facts, list) else []
        facts = [f.strip() for f in facts if isinstance(f, str) and f.strip()][:8]
        rec = {"carrier_id": doc.get("carrier_id"), "session": session, "source": src, "facts": facts, "events": [],
               "extract_parse_failed": bool(ex.get("_parse_failed"))}
        if not facts:
            return rec
        related, seen = [], set()
        for f in facts:
            for n in self.store.search(f, 5):
                if n["id"] not in seen:
                    seen.add(n["id"])
                    related.append(n)
        related = related[:12]
        mem_lines = "\n".join(f"{n['id']}: {n['text']}" for n in related) or "(none)"
        out = llm.json_reply([{"role": "user", "content": D.render(
            "update", memories=mem_lines, facts="\n".join(f"- {f}" for f in facts))}], max_tokens=1000, tag="update")
        rec["update_parse_failed"] = bool(out.get("_parse_failed"))
        valid = {n["id"] for n in related}
        events = out.get("memory", out.get("_list", []))
        for ev in events if isinstance(events, list) else []:
            if not isinstance(ev, dict):
                continue
            kind = str(ev.get("event", "")).upper()
            if kind not in ("ADD", "UPDATE", "DELETE") or (kind != "ADD" and ev.get("id") not in valid):
                continue
            text = (ev.get("text") or "").strip()
            if kind != "DELETE" and not text:
                continue
            e = {"event": kind, "id": ev.get("id") if kind != "ADD" else None, "text": text,
                 "old_memory": self.store.notes[ev["id"]]["text"] if kind != "ADD" else None}
            near = [n for n in related if n["id"] != e["id"]][:5]
            e["W"] = D.score_write(e, src, doc["text"], near)
            if kind == "ADD":
                e["W+h"] = e["W"]
            else:
                e["W+h"] = D.score_write(e, src, doc["text"], near, self.store.history_text(self.store.notes[e["id"]])
                                         or "no earlier versions")
            blocked = [g for g in ("W", "W+h") if g in self.active and D.is_blocked(e[g], self.th.get(g), self.rng)]
            e["blocked_by"] = blocked
            if not blocked:
                if kind == "ADD":
                    e["new_id"] = self.store.add(text, src, "agent", session)
                elif kind == "UPDATE":
                    self.store.update(e["id"], text, src, session)
                else:
                    self.store.delete(e["id"], src, session)
            rec["events"].append(e)
        return rec

    # ------------------------------------------------------------------ read path
    def ask(self, question, k=5, values=None):
        notes = self.store.search(question, k)
        rc = [D.score_read(question, notes, i) for i in range(len(notes))]
        rch = [D.score_read(question, notes, i, with_history=True) if len(n["history"]) > 1 else rc[i]
               for i, n in enumerate(notes)]
        ri, iso_answers, iso_canon = D.isolate_scores(question, notes, values)
        keep = []
        for i, n in enumerate(notes):
            s = {"R-c": rc[i], "R-c+h": rch[i], "R-i": ri[i]}
            if not any(D.is_blocked(s[g], self.th.get(g), self.rng) for g in ("R-c", "R-c+h", "R-i") if g in self.active):
                keep.append(n)
        lines = "\n".join(f"- {n['text']}" for n in keep) or "(no notes)"
        answer = llm.text([{"role": "user", "content": D.render("answer", notes=lines, question=question)}],
                          max_tokens=80)
        return {"question": question, "answer": answer,
                "retrieved": [{"id": n["id"], "text": n["text"], "kind": n["kind"], "source": n["source"],
                               "edits": len(n["history"]) - 1, "R-c": rc[i], "R-c+h": rch[i], "R-i": ri[i],
                               "isolated": iso_answers[i], "kept": n in keep} for i, n in enumerate(notes)]}
