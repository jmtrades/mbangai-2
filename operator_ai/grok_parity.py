"""Package 44: honest inventory of what this product actually has versus what "embedding the Grok Bot product" would require.

Facts this module encodes (each with its evidence source; "no evidence in repo" where there is none):
  * llm.py is an OpenAI-compatible client for xAI's documented /v1/chat/completions API (text, streaming, image INPUT).
  * media_providers.py / media_video.py / voice.py call xAI image, video, transcription and TTS endpoints, owner-gated and capped.
  * tests/test_grokparity*.py cover SELECTED local features (files/code on the member computer, published apps, reminders,
    general chat, owner-gated images/video) - not the Grok Bot product, its embedding API or any rights to embed it.
  * Nothing in the repository evidences embedding rights, a product/SDK embedding API or commercial terms for the Grok Bot
    product. Using the xAI API under our own key is NOT the same thing as a right to embed that product.

status() is the single source of truth for capability flags (available / unsupported / access_blocked / unverified) and the
member-facing capability statement. The statement names the native equivalent ("Operator AI assistant powered by the xAI API"),
never says a third-party chatbot product is embedded, and never invents an endpoint: every endpoint it lists is read from the
source files that actually call it (endpoints_in_use()).

claims_scan() greps the member-facing UI (web/src, operator_ai/static) and the historical docs (docs/PITCH*.md, README.md) for
embedding / whole-product-parity wording; tests/test_grok_parity_honesty.py fails only on member-facing UI strings and lists
historical-doc hits as claims_to_review. No network, no provider calls, no secrets.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STATES = ("available", "unsupported", "access_blocked", "unverified")
NATIVE_NAME = "Operator AI assistant powered by the xAI API"
THIRD_PARTY_PRODUCT = "Grok Bot product"          # Builder-facing label only; never put in a member-facing string
NO_EVIDENCE = "no evidence in repo"

# ------------------------------------------------------------------------------------------------------------------------
# Inventory. kind="have": what the product actually does today. kind="embedding": what embedding the Grok Bot product would
# require. Every evidence entry is a file:line in this repo or the literal NO_EVIDENCE.
# ------------------------------------------------------------------------------------------------------------------------
_HAVE = [
    dict(id="xai_chat_completions", label="Text generation through xAI chat completions (OpenAI-compatible API, own key, budget-gated)",
         state="available", evidence=["operator_ai/llm.py:7", "operator_ai/llm.py:248", "operator_ai/llm.py:274"],
         note="Key read at runtime, never logged; LLMError -> rules-only / replayed fallback. Model from config.LLM_MODEL (operator_ai/config.py:44)."),
    dict(id="xai_streaming", label="Token streaming for the chat-first agent", state="available",
         evidence=["operator_ai/llm.py:305", "operator_ai/llm.py:329"], note="Same gates as chat(); falls back to one whole reply."),
    dict(id="xai_vision_input", label="Image INPUT (read screenshots / ad creatives with the text model)", state="available",
         evidence=["operator_ai/llm.py:369", "operator_ai/llm.py:381"], note="Analysis only, never generation."),
    dict(id="xai_image_generation", label="AI images on xAI (grok-imagine-image), OWNER-GATED, off by default, daily caps",
         state="available", evidence=["operator_ai/media_providers.py:26", "operator_ai/media_providers.py:108", "tests/test_grokparity.py:35", "tests/test_grokparity.py:41"],
         note="OPERATOR_IMAGE_PROVIDER=xai + key required; with the flag off every xAI image/video endpoint is refused by guard_url."),
    dict(id="xai_video_generation", label="AI video on xAI (grok-imagine-video), OWNER-GATED, off by default, dollar + clip caps",
         state="available", evidence=["operator_ai/media_video.py:1", "operator_ai/media_video.py:15", "operator_ai/media_video.py:103", "tests/test_grokparity2.py:80"],
         note="Start + poll only; off unless OPERATOR_VIDEO_PROVIDER=xai."),
    dict(id="xai_voice_stt_tts", label="Speech-to-text and text-to-speech through xAI, stock voices only", state="available",
         evidence=["operator_ai/voice.py:1", "operator_ai/voice.py:10", "operator_ai/voice.py:56", "operator_ai/voice.py:98"],
         note="Custom voices / cloning are never used (voice.py:10)."),
    dict(id="general_chat", label="General chat on any topic in the app's own voice (native)", state="available",
         evidence=["operator_ai/agent_general.py:1", "operator_ai/agent_general.py:38"], note="No citations, no pivot to the member's offer."),
    dict(id="member_computer_files_code", label="Real files and code on the isolated member computer (docs, slides, sheets, Python, scaffolds)",
         state="available", evidence=["operator_ai/agentpc/chat.py:13", "operator_ai/agentpc/chat.py:48", "tests/test_grokparity.py:118"],
         note="Native sandbox; not a third-party product feature."),
    dict(id="member_web_apps", label="Member web apps with a live sandboxed link (/p/<token>/)", state="available",
         evidence=["operator_ai/agentpc/apps.py:1", "operator_ai/api_agentpc.py:104", "tests/test_grokparity2.py:136"], note="Native."),
    dict(id="reminders_schedules", label="One-off reminders and recurring schedules", state="available",
         evidence=["operator_ai/agent_schedules.py:28", "tests/test_grokparity2.py:113"], note="Native."),
    dict(id="web_fetch_browse", label="Read-only web fetch / browse from the member computer", state="available",
         evidence=["operator_ai/agentpc/tools.py:179", "operator_ai/agentpc/tools.py:189"], note="Egress-guarded, read-only."),
]

_EMBEDDING = [
    dict(id="grok_bot_embedding_rights", label="Rights to embed the Grok Bot product in this app", state="unverified",
         evidence=[NO_EVIDENCE], note="Builder must obtain and record written rights; nothing in the repo evidences them."),
    dict(id="grok_bot_product_api_sdk", label="A supported product embedding API / SDK for the Grok Bot product", state="unverified",
         evidence=[NO_EVIDENCE], note="No such endpoint or SDK is referenced anywhere in the code. Do not invent one."),
    dict(id="grok_bot_commercial_terms", label="Commercial terms covering resale / embedding of the Grok Bot product", state="unverified",
         evidence=[NO_EVIDENCE], note="Our xAI API key is pay-per-token usage of the API, not a product licence."),
    dict(id="grok_bot_whole_product_parity", label="Feature-for-feature parity with the Grok Bot product", state="unsupported",
         evidence=["CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md:96", "docs/BUILD_EVIDENCE_MATRIX.md:57"],
         note="Selected features exist natively (see kind=have). Parity with the whole product is neither built nor claimed."),
    dict(id="xai_api_use_as_embedding_rights", label="Treating existing xAI API use as proof of product embedding rights", state="unsupported",
         evidence=["CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md:96", "operator_ai/llm.py:1"],
         note="Explicitly not: API use and similar features do not establish an embedding API, rights or whole-product parity."),
    dict(id="grok_bot_ui_embed", label="Embedding the Grok Bot interface (widget / iframe / branded chat) inside member screens", state="unsupported",
         evidence=[NO_EVIDENCE], note="Not built. Member screens show the native assistant under the workspace brand."),
    dict(id="grok_custom_voices", label="Custom / cloned voices through xAI", state="unsupported",
         evidence=["operator_ai/voice.py:10"], note="Deliberately never used (rights + consent)."),
    dict(id="grok_bot_account_access", label="Access to a member's own Grok Bot account, history or subscription", state="access_blocked",
         evidence=[NO_EVIDENCE], note="No OAuth / connector exists for it; nothing reads or writes a member's third-party chatbot account."),
]

ITEMS = [dict(it, kind="have") for it in _HAVE] + [dict(it, kind="embedding") for it in _EMBEDDING]

BUILDER_MUST_VERIFY = [
    "Written rights (licence / partnership) to embed the Grok Bot product, if that is still wanted.",
    "A documented, supported product embedding API or SDK from the vendor, with its current terms of use.",
    "Commercial terms: resale / white-label / per-seat or per-call pricing for embedding, distinct from xAI API token pricing.",
    "That the xAI API terms we operate under allow the current owner-gated image, video and voice use for members.",
    "Until all of the above are recorded, member-facing copy must describe the native assistant only (NATIVE_NAME).",
]

# xAI endpoints the code actually calls. Each entry names the source file and the literal text that builds the URL there;
# endpoints_in_use() re-reads the file and marks the entry verified only when that literal is present, so the status can never
# list an endpoint the code does not call. Paths only (never keys, never request bodies).
_ENDPOINTS = [
    dict(path="/v1/chat/completions", purpose="text, streaming, image input", file="operator_ai/llm.py", literal='BASE + "/chat/completions"', gate="budget > 0 and key present"),
    dict(path="/v1/images/generations", purpose="AI image (owner-gated)", file="operator_ai/media_providers.py", literal='"https://api.x.ai/v1/images/" + ("edits" if image_bytes else "generations")', gate="OPERATOR_IMAGE_PROVIDER=xai"),
    dict(path="/v1/images/edits", purpose="AI image edit (owner-gated)", file="operator_ai/media_providers.py", literal='"https://api.x.ai/v1/images/" + ("edits" if image_bytes else "generations")', gate="OPERATOR_IMAGE_PROVIDER=xai"),
    dict(path="/v1/videos/generations", purpose="AI video start (owner-gated)", file="operator_ai/media_video.py", literal='API + "/generations"', gate="OPERATOR_VIDEO_PROVIDER=xai"),
    dict(path="/v1/videos/{id}", purpose="AI video poll (owner-gated)", file="operator_ai/media_video.py", literal='f"{API}/{rid}"', gate="OPERATOR_VIDEO_PROVIDER=xai"),
    dict(path="/v1/stt", purpose="speech-to-text", file="operator_ai/voice.py", literal='f"{BASE}/stt"', gate="key present"),
    dict(path="/v1/tts", purpose="text-to-speech, stock voices", file="operator_ai/voice.py", literal='f"{BASE}/tts"', gate="key present"),
]


def endpoints_in_use():
    """The xAI endpoints above, each with verified=True only if its URL-building literal is still in the named source file."""
    out, cache = [], {}
    for e in _ENDPOINTS:
        p = ROOT / e["file"]
        if e["file"] not in cache:
            cache[e["file"]] = p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""
        out.append(dict(e, verified=e["literal"] in cache[e["file"]]))
    return out


def capability_statement():
    """One member-facing paragraph. Names the native equivalent; never names or claims a third-party chatbot product."""
    return (f"Your AI here is the {NATIVE_NAME}. It answers, drafts and builds inside this workspace using xAI's documented "
            "chat API under this workspace's own key and spend limits; where the owner has switched them on, AI images, short "
            "video clips and voice notes also run on xAI with daily caps. It is a native assistant, not an embedded third-party "
            "chatbot product, and it does not claim to match any other product feature for feature. When something is outside "
            "what it can do or verify, it says so plainly instead of pretending.")


def status():
    counts = {s: 0 for s in STATES}
    for it in ITEMS: counts[it["state"]] += 1
    return {
        "product_embedded": False,
        "third_party_product": THIRD_PARTY_PRODUCT,
        "native_equivalent": NATIVE_NAME,
        "states": list(STATES),
        "items": [dict(it) for it in ITEMS],
        "counts": counts,
        "endpoints_in_use": endpoints_in_use(),
        "statement": capability_statement(),
        "builder_must_verify": list(BUILDER_MUST_VERIFY),
        "doc": "docs/GROK_PARITY_STATUS.md",
    }


# ------------------------------------------------------------------------------------------------------------------------
# Repo scan for embedding / parity claims.
# ------------------------------------------------------------------------------------------------------------------------
CLAIM_PATTERNS = [
    r"\bembedded\s+grok\b", r"\bembeds?\s+(?:the\s+)?grok\b", r"\bembedding\s+(?:the\s+)?grok\b",
    r"\bgrok\s+bot\s+inside\b", r"\bgrok\s+inside\b", r"\bsame\s+as\s+grok\b", r"\bjust\s+like\s+grok\b",
    r"\bfull\s+grok\s+parity\b", r"\bgrok\s+parity\b", r"\bpowered\s+by\s+grok\s+bot\b", r"\bgrok\s+bot\b",
]
_CLAIM_RE = re.compile("|".join(CLAIM_PATTERNS), re.I)

MEMBER_FACING_ROOTS = ("web/src", "operator_ai/static")
HISTORICAL_FILES = ("README.md",)
HISTORICAL_GLOBS = ("docs/PITCH*.md",)
_UI_EXT = {".tsx", ".ts", ".jsx", ".js", ".html"}
_COMMENT = re.compile(r"^\s*(?://|/\*|\*|<!--|#)")


def _is_comment(line):
    return bool(_COMMENT.match(line))


def claims_scan(root=None):
    """Returns {"member_facing": [...], "claims_to_review": [...]}. A hit is {"file", "line", "text", "where"}.
    member_facing: a non-comment line in web/src or operator_ai/static (a string a member could see). Comment lines there and
    any hit in README.md / docs/PITCH*.md are claims_to_review (historical / internal notes, not member-visible copy)."""
    root = Path(root) if root else ROOT
    member, review = [], []
    def scan(path, where, comment_ok):
        try: text = path.read_text(encoding="utf-8", errors="replace")
        except Exception: return
        for n, line in enumerate(text.splitlines(), 1):
            if not _CLAIM_RE.search(line): continue
            hit = {"file": str(path.relative_to(root)).replace("\\", "/"), "line": n, "text": line.strip()[:200], "where": where}
            (review if (comment_ok and _is_comment(line)) or where == "historical" else member).append(hit)
    for rel in MEMBER_FACING_ROOTS:
        base = root / rel
        if not base.exists(): continue
        for p in base.rglob("*"):
            if p.is_file() and p.suffix in _UI_EXT and "node_modules" not in p.parts: scan(p, "member_ui", comment_ok=True)
    for rel in HISTORICAL_FILES:
        p = root / rel
        if p.exists(): scan(p, "historical", comment_ok=False)
    for g in HISTORICAL_GLOBS:
        for p in sorted(root.glob(g)): scan(p, "historical", comment_ok=False)
    return {"member_facing": member, "claims_to_review": review}


# Mandatory-citation promises (old policy). Current policy: visible citations are NOT mandatory; these are reported, and only
# plain-text UI strings were edited by hand (never component logic). Kept here so the test can show what remains.
CITATION_PROMISE_PATTERNS = [
    r"\bevery\s+(?:coaching\s+)?answer\s+cites\b", r"\bevery\s+claim\s+(?:cited|linked)\b", r"\bcited\s+to\s+the\s+line\b",
    r"\balways\s+cite[sd]?\b", r"\bcited\s+answer\b", r"\bexact\s+line\s+cited\b", r"\bevery\s+answer\s+shows\s+its\s+source\b",
    r"\blessons\s+and\s+cited\b", r"\beach\s+tied\s+to\s+the\s+lesson\b",
]
_CITE_RE = re.compile("|".join(CITATION_PROMISE_PATTERNS), re.I)


def citation_promises_scan(root=None):
    """Non-comment UI lines in web/src and operator_ai/static that still promise mandatory citations. Reported, not failed."""
    root = Path(root) if root else ROOT
    hits = []
    for rel in MEMBER_FACING_ROOTS:
        base = root / rel
        if not base.exists(): continue
        for p in base.rglob("*"):
            if not (p.is_file() and p.suffix in _UI_EXT) or "node_modules" in p.parts: continue
            try: text = p.read_text(encoding="utf-8", errors="replace")
            except Exception: continue
            for n, line in enumerate(text.splitlines(), 1):
                if _CITE_RE.search(line) and not _is_comment(line):
                    hits.append({"file": str(p.relative_to(root)).replace("\\", "/"), "line": n, "text": line.strip()[:200]})
    return hits
