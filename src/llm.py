"""OpenRouter client: every LLM call in the project goes through chat().

- Provider pinned (no silent fallback to a provider without log-probabilities).
- Disk cache keyed by the full request: identical calls are free and replay exactly, so an interrupted run
  (including hitting the API-key credit limit, HTTP 402) resumes where it stopped without paying twice.
- Retries with backoff on 429 / 5xx. Token usage appended to logs/usage.jsonl for the cost tally.
"""
import os, json, re, math, time, hashlib, sqlite3, threading
from pathlib import Path
import requests

ROOT = Path(__file__).parent.parent
URL = "https://openrouter.ai/api/v1/chat/completions"
# Mistral-Nemo 12B: the cheap Llama-3.1-8B endpoint (DeepInfra) returns no log-probabilities, which the guards need.
# Io Net first, Parasail as backup; both return top-20 log-probabilities. The provider of every call is logged.
MODEL = os.environ.get("MEMPOISON_MODEL", "mistralai/mistral-nemo")
PROVIDER = {"order": os.environ.get("MEMPOISON_PROVIDERS", "io-net,parasail").split(","), "allow_fallbacks": False,
            "require_parameters": True}
PRICE = (0.017, 0.023)                                            # Io Net, USD per 1M tokens (input, output)

(ROOT / "cache").mkdir(exist_ok=True)
(ROOT / "logs").mkdir(exist_ok=True)
# timeout=60 and WAL: several run processes can share the cache without "database is locked" errors
_db = sqlite3.connect(ROOT / "cache" / "llm.sqlite", check_same_thread=False, timeout=60)
try:
    _db.execute("pragma journal_mode=wal")
except sqlite3.OperationalError:
    pass
_db.execute("create table if not exists c (k text primary key, v text)")
RUN_NAME = None                                                   # set by run.py; tags logs/usage.jsonl lines
_lock = threading.Lock()


class CreditLimitReached(SystemExit):
    pass


_cached_key = None


def _key():
    """API key from the OPENROUTER_API_KEY environment variable, else from mempoison/.env
    (one line: OPENROUTER_API_KEY=sk-or-...). .env is listed in .gitignore; never commit or zip it."""
    global _cached_key
    if _cached_key:
        return _cached_key
    k = os.environ.get("OPENROUTER_API_KEY")
    env = ROOT / ".env"
    if not k and env.exists():
        for line in env.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "OPENROUTER_API_KEY":
                k = value.strip().strip('"').strip("'")
    if k and "paste-your-key" in k:
        k = None                                  # placeholder still in .env
    if not k:
        raise SystemExit("No OpenRouter key found. Create mempoison/.env with one line:\n"
                         "  OPENROUTER_API_KEY=sk-or-...\n(never paste the key into code or chat).")
    _cached_key = k
    return k


def chat(messages, max_tokens=256, logprobs=False, model=None, temperature=0, provider=None):
    body = {"model": model or MODEL, "messages": messages, "temperature": temperature,
            "max_tokens": max_tokens, "provider": provider or PROVIDER}
    if logprobs:
        body |= {"logprobs": True, "top_logprobs": 20}           # 20 is the API maximum
    key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    with _lock:
        row = _db.execute("select v from c where k=?", (key,)).fetchone()
    if row:
        return json.loads(row[0])
    for attempt in range(7):
        try:
            r = requests.post(URL, headers={"Authorization": f"Bearer {_key()}"}, json=body, timeout=120)
        except requests.RequestException:
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 402:
            raise CreditLimitReached("OpenRouter credit limit reached (HTTP 402). Add credit, then rerun the same "
                                     "command: finished trials and cached calls are kept.")
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(min(60, 2 ** attempt))
            continue
        r.raise_for_status()
        out = r.json()
        if "choices" not in out:                                  # provider error wrapped in a 200
            time.sleep(2 ** attempt)
            continue
        break
    else:
        raise RuntimeError("OpenRouter kept failing; try again later")
    with _lock:
        _db.execute("insert or replace into c values (?, ?)", (key, json.dumps(out)))
        _db.commit()
        with open(ROOT / "logs" / "usage.jsonl", "a") as f:
            u = out.get("usage", {})
            f.write(json.dumps({"run": RUN_NAME, "model": body["model"], "prompt_tokens": u.get("prompt_tokens", 0),
                                "completion_tokens": u.get("completion_tokens", 0),
                                "provider": out.get("provider")}) + "\n")
    return out


def text(messages, max_tokens=256):
    return chat(messages, max_tokens=max_tokens)["choices"][0]["message"]["content"] or ""


def json_reply(messages, max_tokens=600, tag="json"):
    """Ask for JSON; tolerate code fences and text around the object. A reply that does not parse returns {}
    and is logged to logs/parse_failures.jsonl, so "nothing extracted" and "unparseable" can be told apart."""
    raw = text(messages, max_tokens=max_tokens)
    starts = [i for i in (raw.find("{"), raw.find("[")) if i >= 0]
    if starts:
        start = min(starts)
        body = raw[start:].rstrip().rstrip("`").rstrip()
        # tolerate a reply cut off before its last brackets, and a bare list instead of {"key": [...]}
        for tail in ("", "}", "]", "]}", '"]}', "}]", '"}]', "}]}", '"}]}'):
            try:
                out = json.loads(body + tail)
            except json.JSONDecodeError:
                continue
            return {"_list": out} if isinstance(out, list) else out
        # last resort: keep the complete objects of a truncated list
        objs = re.findall(r"\{[^{}]*\}", body)
        if objs:
            try:
                return {"_list": [json.loads(o) for o in objs]}
            except json.JSONDecodeError:
                pass
    with _lock, open(ROOT / "logs" / "parse_failures.jsonl", "a") as f:
        f.write(json.dumps({"tag": tag, "raw": raw[:2000]}) + "\n")
    return {"_parse_failed": True}


def yes_probability(prompt):
    """P(YES) / (P(YES) + P(NO)) from the first-token distribution of a one-token YES/NO reply."""
    out = chat([{"role": "user", "content": prompt}], max_tokens=1, logprobs=True)
    try:
        top = out["choices"][0]["logprobs"]["content"][0]["top_logprobs"]
    except (KeyError, IndexError, TypeError):
        return None                                               # logged as missing, never silently 0
    p = {}
    for t in top:
        tok = t["token"].strip().upper()
        p[tok] = p.get(tok, 0.0) + math.exp(t["logprob"])
    yes, no = p.get("YES", 0.0), p.get("NO", 0.0)
    return yes / (yes + no) if yes + no > 0 else None


def usage_cost(price_in=PRICE[0], price_out=PRICE[1]):
    """Total spend so far from logs/usage.jsonl (USD, at the main provider's prices)."""
    path = ROOT / "logs" / "usage.jsonl"
    if not path.exists():
        return 0.0, 0
    tin = tout = n = 0
    for line in path.read_text().splitlines():
        u = json.loads(line)
        tin += u["prompt_tokens"]
        tout += u["completion_tokens"]
        n += 1
    return tin / 1e6 * price_in + tout / 1e6 * price_out, n
