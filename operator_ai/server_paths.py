"""Server paths in API answers (review of 5f971863, item 13).

Five owner endpoints echoed absolute paths of the box they run on (/api/owner/drive, /api/ops/ai-budget, /api/live/summary,
/api/agentpc/status, /api/agentpc/capabilities). Whatever the host's folders happen to be called then shows up in the owner's
workspace: on the reviewer's full run that was enough for tests/test_demo_split.py to find "demo markers" on exactly those five,
with no demo row anywhere. An answer now names a location by its ROOT and the path under it, never by the host's absolute path:

    <data>/drive_inbox            under OPERATOR_DATA_DIR
    <app>/operator_ai/x.json      under the checkout / image
    <knowledge-store>/...         under OPERATOR_KNOWLEDGE_STORE
    <member-computers>/...        under OPERATOR_AGENTPC_BASE
    <tmp>/...                     under the system temp dir
    .../lead_tracker.csv          anywhere else: the file name only

The absolute roots are on the server itself (the startup log and the environment), which is where an operator looks for them."""
from __future__ import annotations
import os, re, tempfile
from pathlib import Path
from . import config


def _norm(p) -> str:
    return str(p or "").replace("\\", "/").rstrip("/")

def roots() -> list[tuple[str, str]]:
    """[(absolute root, label)], longest root first so the most specific label wins."""
    out = [(_norm(config.DATA_DIR), "<data>"), (_norm(getattr(config, "KNOWLEDGE_STORE", "")), "<knowledge-store>"),
           (_norm(getattr(config, "REPO_ROOT", "")), "<app>")]
    try:
        from .agentpc import sandbox as _sb
        out.append((_norm(_sb.base()), "<member-computers>"))
    except Exception: pass
    out.append((_norm(tempfile.gettempdir()), "<tmp>"))
    try: out.append((_norm(Path.home()), "<home>"))
    except Exception: pass
    seen, uniq = set(), []
    for r, lab in sorted((x for x in out if len(x[0]) > 3), key=lambda x: -len(x[0])):
        if r.lower() not in seen: seen.add(r.lower()); uniq.append((r, lab))
    return uniq

HOST_NAMED = ("<tmp>", "<home>")   # under these roots the folders in between are the host's own names too: only the file name is shown

def _short(lab, rest):
    parts = [x for x in rest.split("/") if x]
    return f"{lab}/.../{parts[-1]}" if lab in HOST_NAMED and len(parts) > 1 else lab + rest

def show(p) -> str | None:
    """One path as an API answer shows it: '<root>/relative', or '.../name' when it is under no known root. None stays None."""
    if p is None or p == "": return p
    s = _norm(p)
    for r, lab in roots():
        if s.lower() == r.lower(): return lab
        if s.lower().startswith(r.lower() + "/"): return _short(lab, s[len(r):])
    if s.startswith("<"): return s                                  # already shown by its root
    if re.match(r"^(?:[A-Za-z]:)?/", s): return ".../" + s.rsplit("/", 1)[-1]
    return s                                                        # a relative path names no host folder

_TAIL = re.compile(r"(<(?:data|app|knowledge-store|member-computers|tmp|home)>)((?:[/\\]+[^/\\\s\"';,)]+)+)")   # the path that follows a root label

def scrub_text(s: str) -> str:
    """Free text (a diagnosis line, a note): every known root inside it is replaced by its label; the rest of the text is unchanged."""
    if not isinstance(s, str) or not s: return s
    out = s
    for r, lab in roots():
        for form in {r, r.replace("/", "\\"), r.replace("/", "\\\\")}:
            out = re.sub(re.escape(form), lambda m: lab, out, flags=re.I)
    return _TAIL.sub(lambda m: _short(m.group(1), re.sub(r"[/\\]+", "/", m.group(2))), out)   # one slash style; host-named folders dropped

def scrub(obj):
    """scrub_text over every string in a JSON-like value (dicts, lists); keys are left as they are."""
    if isinstance(obj, str): return scrub_text(obj)
    if isinstance(obj, dict): return {k: scrub(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)): return [scrub(v) for v in obj]
    return obj
