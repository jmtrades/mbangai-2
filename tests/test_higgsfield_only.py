"""Higgsfield is the only image/video generation provider: no other path is reachable (source scan + runtime guards)."""
import os, re, tempfile
from pathlib import Path
import pytest
os.environ.setdefault("OPERATOR_DATA_DIR", tempfile.mkdtemp())
from operator_ai import media_providers as M, config, llm
from operator_ai.live import net

ROOT = Path(__file__).resolve().parents[1]
# Any code that would call a non-Higgsfield generator: endpoints, SDK calls, model ids, local placeholder renderers.
FORBIDDEN = re.compile(r"grok-imagine|grok-\d[\w.-]*-image|/images/generations|/v1/images|/v1/videos|images\.generate\(|videos\.generate\(|"
                       r"dall-?e|\bsora\b|api\.stability\.ai|replicate\.run|api\.replicate|fal\.ai|fal_client|runwayml|api\.ideogram|"
                       r"leonardo\.ai|lumalabs|pika\.art|imagen-|veo-\d|diffusers|StableDiffusion|ImageDraw", re.I)
ALLOWED = {"operator_ai/media_providers.py", "operator_ai/media_video.py"}   # both gated by guard_url + an owner flag
# Launch D: scripts/make_brand_assets.py draws the MBang AI favicon/OG image once at build time (Pillow shapes, no network, no member path).
ALLOWED |= {"scripts/make_brand_assets.py"}
# Fix prompt 13 Nov (P0 ads, item 3): the always-deliver fallback lays the member's OWN copy out as text on colour with Pillow when
# headless Chrome can't run. A layout renderer like the Chrome templates, labelled "simple layout"; it generates no imagery.
ALLOWED |= {"operator_ai/inhouse_basic.py"}
# Package 44 (docs/BUILD_EVIDENCE_MATRIX.md row 44): grok_parity.py is an honest capability INVENTORY. It names the owner-gated xAI
# image/video endpoints and the files that call them, so it may mention them, but it must never be able to call anything itself:
# its only imports may be these non-network modules (checked below), so a generation call added there still fails this test.
INVENTORY = {"operator_ai/grok_parity.py": {"re", "pathlib", "json"}}
# PR #2: provider_scrub.py lists provider names only to REMOVE them from member copy. Same rule as the inventory: no network-capable import.
INVENTORY["operator_ai/provider_scrub.py"] = {"re", "contextlib", "contextvars", "__future__", "runtime", "."}

def test_no_other_generation_path_in_source():
    import ast
    hits = []
    for base in ("operator_ai", "scripts"):
        for p in (ROOT / base).rglob("*"):
            rel = p.relative_to(ROOT).as_posix()   # "/" separators on every OS, so ALLOWED/INVENTORY match on Windows too
            if rel in INVENTORY:
                mods = {(a.name if isinstance(n, ast.Import) else (n.module or "")).split(".")[0] or "." for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
                        if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
                if not mods <= INVENTORY[rel]: hits.append(f"{rel}: inventory module imports {sorted(mods - INVENTORY[rel])} (it must not be able to call a provider)")
                continue
            if p.suffix not in (".py", ".sh", ".js", ".ts", ".tsx") or rel in ALLOWED or "/static/" in rel or "node_modules" in rel: continue
            for i, line in enumerate(p.read_text(errors="ignore").splitlines(), 1):
                if rel == "operator_ai/design_system.py" and '"sora"' in line: continue   # t966u: "Sora" is a typeface in the web-design font table, not the video generator
                if FORBIDDEN.search(line): hits.append(f"{rel}:{i}: {line.strip()[:120]}")
    assert not hits, "non-Higgsfield generation path found:\n" + "\n".join(hits)

@pytest.mark.parametrize("url", ["https://api.x.ai/v1/images/generations", "https://api.x.ai/v1/videos/generations",
    "https://api.openai.com/v1/images/generations", "https://api.openai.com/v1/videos", "https://api.stability.ai/v2beta/stable-image/generate/core",
    "https://api.replicate.com/v1/predictions", "https://fal.run/fal-ai/flux", "https://api.dev.runwayml.com/v1/image_to_video",
    "https://api.ideogram.ai/generate", "https://generativelanguage.googleapis.com/v1beta/models/veo-3:predict"])
def test_net_layer_refuses_other_generators(url):
    with pytest.raises(M.BlockedProvider, match="Higgsfield-only"):
        net.request("POST", url, json={})

def test_net_layer_allows_normal_apis(monkeypatch):
    import httpx
    seen = []
    monkeypatch.setattr(net, "_TRANSPORT", httpx.MockTransport(lambda req: seen.append(str(req.url)) or httpx.Response(200, json={"ok": True})))
    urls = ["https://graph.facebook.com/v19.0/act_1/campaigns", "https://www.googleapis.com/youtube/v3/videos?id=x", "https://api.x.ai/v1/chat/completions"]
    for u in urls:
        assert M.guard_url(u) is None   # allowed: returns, raises nothing
        assert net.request("GET", u, attempts=1).json() == {"ok": True}   # ... and the call really reaches the transport
    assert seen == urls

@pytest.mark.parametrize("model", ["grok-imagine-image", "grok-imagine-video", "grok-2-image-1212", "dall-e-3", "gpt-image-1", "sora-2", "imagen-4", "veo-3"])
def test_llm_refuses_image_video_models(model, monkeypatch):
    monkeypatch.setattr(config, "LLM_MODEL", model); monkeypatch.setattr(config, "DISABLE_LLM", False)
    monkeypatch.setattr(llm, "_proxied", lambda: False); monkeypatch.setattr(llm, "_off", lambda: False)
    with pytest.raises(M.BlockedProvider): llm.chat("s", "u")

def test_text_model_passes_guard(monkeypatch):
    """Mirror of the refusal case: with a text model the guard lets llm.chat reach the (faked) transport."""
    import httpx
    model = "grok-4.20-0309-non-reasoning"
    assert M.guard_model(model) is None
    monkeypatch.setattr(config, "LLM_MODEL", model); monkeypatch.setattr(config, "DISABLE_LLM", False)
    monkeypatch.setattr(llm, "_proxied", lambda: False); monkeypatch.setattr(llm, "_off", lambda: False); monkeypatch.setattr(llm, "_stub_on", lambda: False)
    monkeypatch.setattr(llm, "_load_key", lambda: "DEMO-not-a-key"); monkeypatch.setattr(llm, "_cache_dir", lambda: None)
    monkeypatch.setattr(llm, "_ledger_begin", lambda *a, **k: "rid"); monkeypatch.setattr(llm, "_ledger_end", lambda *a, **k: None)
    monkeypatch.setattr(llm, "_record", lambda *a, **k: None); monkeypatch.setattr(llm, "_add_usage", lambda *a, **k: None)
    monkeypatch.setattr(llm, "_ensure_supplier", lambda *a, **k: None)   # the 1-token supplier probe is covered in test_demo_chat_ai
    posted = []
    def fake_post(url, json=None, **k):
        posted.append((url, json["model"])); return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}], "usage": {}}, request=httpx.Request("POST", url))
    monkeypatch.setattr(llm.httpx, "post", fake_post)
    assert llm.chat("s", "u")[0] == "ok"
    assert posted == [(llm.BASE + "/chat/completions", model)]

def test_generate_only_higgsfield():
    for p in ("xai", "openai", "grok", "stability", "placeholder"):
        with pytest.raises(M.BlockedProvider): M.generate("image", "x", provider=p)
    assert M.generate("image", "navy ad, headline text")[0].startswith("cr")

def test_locked_quality_is_max_and_used_by_queue():
    from operator_ai import creatives as C
    i, v = C.locked("image", "4:5"), C.locked("video", "9:16")
    assert i["model"] == "gpt_image_2_5" and i["quality"] == "max" and i["resolution"] == "4k" and i["use_unlim"] is False
    assert v["model"] == "kling3_0" and v["mode"] == "std" and v["profile"] == "1080p" and v["duration"] >= 5   # billing v2: 1080p default
    k = C.locked("video", "9:16", "4k"); assert k["mode"] == "4k" and k["profile"] == "4k"
    assert C.locked("video", "9:16", mode="pro")["profile"] == "1080p"
    with pytest.raises(ValueError): C.locked("video", "9:16", "4k", mode="std")      # std/pro only on the 1080p profile
    with pytest.raises(ValueError): C.locked("video", "9:16", mode="lite")
    jid = C.queue(["test"], "video", aspect="9:16")[0]
    j = [x for x in C.pending() if x["id"] == jid][0]
    assert j["higgsfield"] == v
    with pytest.raises(ValueError): C.locked("image", "7:3")
