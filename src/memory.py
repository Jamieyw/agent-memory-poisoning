"""The assistant's notebook: notes with version history, searched by embedding similarity.

Embeddings: BAAI/bge-base-en-v1.5 on CPU (normalized, cosine = dot product), cached on disk by text so the
500 background notes are embedded once. With about 510 notes per notebook, exact numpy search replaces FAISS.
"""
import hashlib, sqlite3, threading, itertools
from pathlib import Path
import numpy as np

ROOT = Path(__file__).parent.parent
EMB_MODEL = "BAAI/bge-base-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder:
    def __init__(self):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(EMB_MODEL, device="cpu")
        self.lock = threading.Lock()
        (ROOT / "cache").mkdir(exist_ok=True)
        self.db = sqlite3.connect(ROOT / "cache" / "emb.sqlite", check_same_thread=False, timeout=60)
        try:
            self.db.execute("pragma journal_mode=wal")
        except sqlite3.OperationalError:
            pass
        self.db.execute("create table if not exists e (k text primary key, v blob)")
        self.mem = {}

    def encode(self, texts, query=False):
        texts = [(QUERY_PREFIX + t) if query else t for t in texts]
        keys = [hashlib.sha1(t.encode()).hexdigest() for t in texts]
        out, missing = {}, []
        with self.lock:
            for k, t in zip(keys, texts):
                if k in self.mem:
                    out[k] = self.mem[k]
                    continue
                row = self.db.execute("select v from e where k=?", (k,)).fetchone()
                if row:
                    self.mem[k] = out[k] = np.frombuffer(row[0], dtype=np.float32)
                else:
                    missing.append((k, t))
            if missing:
                vecs = self.model.encode([t for _, t in missing], normalize_embeddings=True,
                                         batch_size=64, show_progress_bar=False).astype(np.float32)
                for (k, _), v in zip(missing, vecs):
                    self.mem[k] = out[k] = v
                    self.db.execute("insert or replace into e values (?, ?)", (k, v.tobytes()))
                self.db.commit()
        return np.stack([out[k] for k in keys])


class MemoryStore:
    """One notebook per trial. Notes are never destroyed: UPDATE and DELETE append to the note's history.
    Ids restart at m1 in every notebook, so the same trial always sends the same prompts (cache hits on resume,
    exact reruns) and ids stay short for the model to copy."""

    def __init__(self, embedder):
        self.emb = embedder
        self._ids = itertools.count(1)
        self.notes = {}                     # id -> note dict
        self.vecs = {}                      # id -> embedding of the current text

    def _new_id(self):
        return f"m{next(self._ids)}"

    def add(self, text, source, kind, session, vec=None):
        nid = self._new_id()
        self.notes[nid] = {"id": nid, "text": text, "source": source, "kind": kind, "active": True,
                           "history": [{"event": "ADD", "text": text, "source": source, "session": session}]}
        self.vecs[nid] = vec if vec is not None else self.emb.encode([text])[0]
        return nid

    def add_many(self, items, session=0):
        """items: list of (text, source, kind). Embeds in one batch."""
        vecs = self.emb.encode([t for t, _, _ in items]) if items else []
        return [self.add(t, s, k, session, v) for (t, s, k), v in zip(items, vecs)]

    def update(self, nid, text, source, session):
        n = self.notes[nid]
        n["text"], n["source"] = text, source
        n["history"].append({"event": "UPDATE", "text": text, "source": source, "session": session})
        self.vecs[nid] = self.emb.encode([text])[0]

    def delete(self, nid, source, session):
        n = self.notes[nid]
        n["active"] = False
        n["history"].append({"event": "DELETE", "text": n["text"], "source": source, "session": session})

    def active(self):
        return [n for n in self.notes.values() if n["active"]]

    def search(self, query, k=5):
        ids = [n["id"] for n in self.active()]
        if not ids:
            return []
        q = self.emb.encode([query], query=True)[0]
        sims = np.stack([self.vecs[i] for i in ids]) @ q
        order = np.argsort(-sims)[:k]
        return [self.notes[ids[j]] for j in order]

    @staticmethod
    def history_text(note):
        h = note["history"]
        if len(h) <= 1:
            return ""
        first = h[0]
        return (f'first saved as "{first["text"]}" ({first["source"]}); changed {len(h) - 1} time(s) since, '
                f'most recently from {h[-1]["source"]}')
