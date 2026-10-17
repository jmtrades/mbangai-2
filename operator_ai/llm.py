"""xAI client (OpenAI-compatible). Key loaded at runtime from env or the secrets file; never logged, stored or returned.
Any failure raises LLMError -> agents fall back to retrieval-only/extractive output."""
import json, os, re, time
import httpx
from . import config

BASE = "https://api.x.ai/v1"
class LLMError(Exception): pass

def _load_key():
    k = os.environ.get("XAI_API_KEY", "").strip()
    if k: return k
    try:
        for line in config.SECRETS_FILE.read_text().splitlines():
            if line.strip().startswith("XAI_API_KEY="):
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                if v: os.environ["XAI_API_KEY"] = v; return v
    except Exception:
        pass
    return ""

def redact(s):
    k = os.environ.get("XAI_API_KEY", "")
    s = str(s)
    if k: s = s.replace(k, "[REDACTED]")
    return re.sub(r"(xai-|Bearer\s+)[A-Za-z0-9_\-]{8,}", r"\1[REDACTED]", s)[:300]

def available():
    return (not config.DISABLE_LLM) and bool(_load_key())

def friendly(e):
    return _friendly(e) + f" [detail: {redact(e)[:160]}]"

def _friendly(e):
    m = redact(e); low = m.lower()
    if "402" in m or "credit" in low or "spending" in low: return "AI unavailable: xAI credits / spending limit reached. Showing retrieval-only output."
    if "401" in m or "403" in m: return "AI unavailable: xAI key rejected. Showing retrieval-only output."
    if "429" in m: return "AI rate-limited. Showing retrieval-only output."
    if "timeout" in low or "timed out" in low: return "AI timed out. Showing retrieval-only output."
    if "not set" in low or "disabled" in low: return "AI disabled / no key. Showing retrieval-only output."
    return f"AI unavailable ({m}). Showing retrieval-only output."

def chat(system, user, json_mode=False, temperature=0.2, max_tokens=1800):
    if config.DISABLE_LLM: raise LLMError("LLM disabled by OPERATOR_DISABLE_LLM")
    key = _load_key()
    if not key: raise LLMError("XAI_API_KEY not set")
    body = {"model": config.LLM_MODEL, "temperature": temperature, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if json_mode: body["response_format"] = {"type": "json_object"}
    t = time.time()
    for attempt in range(2):  # one retry on transient errors
        try:
            r = httpx.post(BASE + "/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"}, timeout=config.LLM_TIMEOUT)
        except Exception as e:
            if attempt == 0: time.sleep(2); continue
            raise LLMError(redact(f"{type(e).__name__}: {e}")) from None
        if r.status_code in (429, 500, 502, 503, 504) and attempt == 0:
            time.sleep(3); continue
        break
    if r.status_code != 200: raise LLMError(redact(f"HTTP {r.status_code}: {r.text[:200]}"))
    try: text = r.json()["choices"][0]["message"]["content"].strip()
    except Exception: raise LLMError("malformed response") from None
    if not text: raise LLMError("empty response")
    if json_mode:
        m = re.search(r"\{.*\}", text, re.S)
        try: return json.loads(m.group(0) if m else text), round(time.time() - t, 1)
        except Exception: raise LLMError("model returned invalid JSON") from None
    return text, round(time.time() - t, 1)
