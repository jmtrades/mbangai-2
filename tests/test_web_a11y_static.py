"""P47: static accessibility and truthfulness checks over the React source in web/src (no browser, no server).

What it asserts (each one maps to an acceptance line of Package 47):
  - no non-interactive element (div/span/li/p/tr/td/section/article) carries onClick without role + tabIndex + a key handler;
  - every input/select/textarea has an accessible name (aria-label / aria-labelledby / id for a <label htmlFor>, or sits inside a
    <label> or the form kit's <Field label=...>, which injects the name);
  - every modal dialog (aria-modal) uses the shared useDialog hook (Escape closes, Tab is trapped, focus returns) or its own Escape handler;
  - no banned outside name in UI code (lib/scrub.ts and lib/brand.ts are the only allowed homes), mirroring scripts/check.mjs;
  - the public door (web/src/door/Door.tsx) reads ?token= and posts to BOTH /api/signup/verify and /api/auth/reset/verify, keeps
    "Have an invite code?", and shows the dev link only when the server says dev_only;
  - SupportQueue carries the DEMO label; approval cards name the unknown / expired / requested-vs-confirmed states;
  - light-theme text tokens in index.css keep >= 4.5:1 against the surfaces they sit on;
  - wide tables sit in an overflow-x-auto wrapper so 360px screens scroll the table, not the page;
  - web/dist/index.html and door.html exist (the build ran).
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
SRC = WEB / "src"

def _tsx():
    return sorted(SRC.rglob("*.tsx"))

def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")

ATTRS = r"((?:=>|[^>])*?)"            # a JSX tag's attribute soup; "=>" inside handlers is not the closing ">"
def _strip_comments(t: str) -> str:
    return re.sub(r"/\*[\s\S]*?\*/|//.*$", "", t, flags=re.M)

# ---------------------------------------------------------------- 1. no div-onClick without role + tabIndex + key handler
NON_INTERACTIVE = re.compile(r"<(div|span|li|p|tr|td|section|article|dd|dt)\b" + ATTRS + r"/?>", re.S)

def test_no_click_handlers_on_non_interactive_elements_without_role_and_keyboard():
    bad = []
    for f in _tsx():
        t = _read(f)
        for m in NON_INTERACTIVE.finditer(t):
            a = m.group(2)
            if "onClick" not in a: continue
            ok = "role=" in a and "tabIndex" in a and ("onKeyDown" in a or "onKeyUp" in a)
            if not ok:
                bad.append(f"{f.relative_to(WEB)}:{t[:m.start()].count(chr(10)) + 1} <{m.group(1)} onClick>")
    assert not bad, "clickable non-interactive elements need role + tabIndex + a key handler (or be a <button>):\n" + "\n".join(bad)

# ---------------------------------------------------------------- 2. every form control has an accessible name
CTRL = re.compile(r"<(input|select|textarea|Input|Select|TextArea)\b" + ATTRS + r"/?>", re.S)

def _inside(t: str, pos: int, open_rx: str, close_tag: str) -> bool:
    before = t[:pos]
    o = [m.start() for m in re.finditer(open_rx, before)]
    c = [m.start() for m in re.finditer(close_tag, before)]
    return bool(o) and o[-1] > (c[-1] if c else -1)

def test_form_controls_have_accessible_names():
    bad = []
    for f in _tsx():
        t = _read(f)
        for m in CTRL.finditer(t):
            if m.start() and (t[m.start() - 1].isalnum() or t[m.start() - 1] == "_"): continue   # a TS generic like useState<Input>
            a = m.group(2)
            if "|" in a.split("=")[0]: continue                                                   # a type union, not JSX
            if re.search(r"aria-label\b|aria-labelledby|\bid=|type=\"hidden\"|\{\.\.\.", a): continue
            if _inside(t, m.start(), r"<label\b", r"</label>") or _inside(t, m.start(), r"<Field\b", r"</Field>"): continue
            bad.append(f"{f.relative_to(WEB)}:{t[:m.start()].count(chr(10)) + 1} <{m.group(1)}>")
    assert not bad, "form controls without an accessible name:\n" + "\n".join(bad)

def test_field_kit_injects_the_label_onto_its_control():
    f = _read(SRC / "components" / "form.tsx")
    assert "htmlFor={cid}" in f and '"aria-label": ctlEl.props["aria-label"] ?? label' in f

# ---------------------------------------------------------------- 3. modal dialogs: Escape, focus trap, focus return
def test_modal_dialogs_use_the_shared_dialog_hook():
    hook = _read(SRC / "lib" / "a11y.ts")
    assert 'e.key === "Escape"' in hook and 'e.key !== "Tab"' in hook and "opener.focus()" in hook, "useDialog must close on Escape, trap Tab and restore focus"
    missing = []
    for f in _tsx():
        t = _read(f)
        if "aria-modal" in t and "useDialog(" not in t:
            missing.append(str(f.relative_to(WEB)))
    assert not missing, "modal dialogs without useDialog (Escape + focus trap):\n" + "\n".join(missing)

def test_dialog_hook_is_wired_in_every_modal_surface():
    for rel in ["components/shell.tsx", "components/Welcome.tsx", "components/support.tsx", "views/Agent.tsx", "views/OwnerCommand.tsx"]:
        t = _read(SRC / rel)
        assert 'from "@/lib/a11y"' in t and "useDialog(" in t, rel

def test_global_focus_ring_is_visible():
    css = _read(SRC / "index.css")
    assert re.search(r":focus-visible\s*\{[^}]*outline:\s*2px solid var\(--ring\)", css), "index.css must keep the visible :focus-visible outline"

# ---------------------------------------------------------------- 4. banned names stay out of UI code (mirrors scripts/check.mjs)
# t966u: the product name "MBang AI" is allowed in UI code (same rule as scripts/check.mjs / operator_ai/brand_rule.json); only the person is banned
NAMES = re.compile(r"haynes|fladlien|\bdevin\b|m\s?-?bang(?!\s+AI\b)|megalodon", re.I)

def test_no_banned_names_in_ui_code():
    bad = []
    for f in sorted(list(SRC.rglob("*.tsx")) + list(SRC.rglob("*.ts")) + list(SRC.rglob("*.css"))):
        rel = f.relative_to(SRC).as_posix()
        if rel in ("lib/scrub.ts", "lib/brand.ts"): continue
        if NAMES.search(_strip_comments(_read(f))):
            bad.append(rel)
    assert not bad, "banned name in UI code: " + ", ".join(bad)

def test_citation_prefix_strip_lives_in_scrub_not_screens():
    assert "export const shortLabel" in _read(SRC / "lib" / "scrub.ts")
    for rel in ["components/sources.tsx", "views/Coach.tsx"]:
        t = _read(SRC / rel)
        assert "shortLabel(" in t and "programme|Programme" not in t, rel

# ---------------------------------------------------------------- 5. the public door: email-first sign-up, verify by link, reset by link
def test_door_handles_link_tokens_and_both_verify_routes():
    d = _read(SRC / "door" / "Door.tsx")
    assert 'get("token")' in d and "TOKEN_RX" in d and "(SU|PR)-" in d, "Door must read ?token= and accept SU-/PR- tokens"
    assert '"/api/signup/verify"' in d and '"/api/auth/reset/verify"' in d, "Door must post to both verify routes"
    assert '"/api/signup/start"' in d and '"/api/auth/reset/start"' in d, "Door must start both email flows"
    assert '"verify"' in d and 'view = "verify"' in d, "a link token must route to the verify screen"
    assert "/api/signup/verify" in d and 'token.startsWith("PR-")' in d, "the token prefix decides sign-up vs reset"
    assert "history.replaceState(null, \"\", location.pathname)" in d, "the single-use token must leave the address bar"

def test_door_keeps_invite_code_path_and_honest_mail_copy():
    d = _read(SRC / "door" / "Door.tsx")
    assert "Have an invite code?" in d and '"/api/signup"' in d, "invite-code sign-up stays available"
    assert "started.dev_only && started.dev_link" in d, "the dev link renders only when the server says dev_only"
    # F-010: mail-off is answered by the server (503 signup_mail.MAIL_OFF) before this screen; the check-mail screen never talks
    # about 'programme' set-up or 'the team is told', and Resend is hidden when capped
    assert "programme hasn't set up email" not in d and "team is told" not in d, "F-010: LD-30 copy must be gone"
    assert "canResend" in d and "started.capped" in d, "F-010: no Resend button on the capped screen"
    assert "switched off during early access" not in d, "stale 'emails are switched off' copy must be gone"
    assert "Use a recovery or reset code instead" in d and '"/api/auth/reset"' in d, "code-based reset stays as the fallback"

def test_door_form_fields_are_labelled_and_errors_announced():
    d = _read(SRC / "door" / "Door.tsx")
    for fid in ["su-name", "su-email", "su-biz", "rs-email", "vf-pw", "si-user", "si-pw"]:
        assert f'id="{fid}"' in d, fid
    assert 'role="alert"' in d and 'role="status"' in d
    assert "aria-invalid" in d and "aria-describedby" in d
    assert "placeholder:text-[#a5a296]" not in d, "low-contrast hard-coded placeholder colour"

def test_door_bundle_never_imports_the_app_or_brand():
    # Addendum section 1 (8 Nov 2026): the public door names the product "MBang AI", so it may import exactly one thing from
    # lib/brand (PRODUCT_BRAND); it still never pulls in the app's API client or UI kit (scripts/door-assets.mjs checks the bundle).
    d = _read(SRC / "door" / "Door.tsx")
    assert "@/lib/api" not in d and "@/components/ui" not in d
    assert re.findall(r'import \{([^}]*)\} from "@/lib/brand"', d) in ([" PRODUCT_BRAND "], [" CONTACT_EMAIL, PRODUCT_BRAND "])   # 13 Nov: + the public contact address

# ---------------------------------------------------------------- 6. truthful labels: DEMO, unknown, expired, requested vs confirmed
def test_support_queue_carries_the_demo_label():
    t = _read(SRC / "views" / "SupportQueue.tsx")
    assert re.search(r"<Demo\b", t) and "x.demo &&" in t

def test_approval_cards_name_every_outcome_truthfully():
    t = _read(SRC / "components" / "ExecCards.tsx")
    for needle in ['x.status === "unknown"', 'x.status === "expired"', "Confirmed by the provider", "Requested, no receipt back yet",
                   "Requested, outcome unknown", "Expired, not run", "simulated", 'data-testid="ex-mail-off"', 'x.summary.gate === "write"', 'x.summary.gate === "publish"']:
        assert needle in t, needle
    assert "Working…" not in t.split("const title")[1].split("return (")[0], "running must read as requested, not done"

# ---------------------------------------------------------------- 7. contrast of the light-theme text tokens
def _lum(h: str) -> float:
    h = h.lstrip("#"); r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

def _ratio(a: str, b: str) -> float:
    la, lb = _lum(a), _lum(b); hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)

def _tokens(block: str) -> dict:
    return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\s*;", block))

def _theme_blocks():
    css = _read(SRC / "index.css")
    root = re.search(r":root\s*\{([^}]*)\}", css).group(1)
    dark = re.search(r"\.dark\s*\{([^}]*)\}", css).group(1)
    return _tokens(root), _tokens(dark)

@pytest.mark.parametrize("theme", ["light", "dark"])
def test_body_text_tokens_meet_aa_contrast(theme):
    light, dark = _theme_blocks()
    tok = light if theme == "light" else dark
    surfaces = ["background", "card", "popover", "muted", "primary-soft"]
    failures = []
    for text in ["foreground", "muted-foreground", "ok", "warn", "bad"]:
        for s in surfaces:
            r = _ratio(tok[text], tok[s])
            if r < 4.5: failures.append(f"{theme}: --{text} on --{s} = {r:.2f}")
    for s in ["background", "card", "popover"]:          # the signal colour is used as small text on these surfaces
        r = _ratio(tok["signal"], tok[s])
        if r < 4.5: failures.append(f"{theme}: --signal on --{s} = {r:.2f}")
    r = _ratio(tok["sidebar-muted"], tok["sidebar"])
    if r < 4.5: failures.append(f"{theme}: --sidebar-muted on --sidebar = {r:.2f}")
    assert not failures, "\n".join(failures)

# ---------------------------------------------------------------- 8. 360px: wide tables scroll inside a wrapper, not the page
def test_wide_tables_have_an_overflow_wrapper():
    bad = []
    for f in _tsx():
        t = _read(f)
        for m in re.finditer(r"<table\b[^>]*min-w-\[(\d+)px\]", t):
            if int(m.group(1)) > 340 and "overflow-x-auto" not in t[max(0, m.start() - 400):m.start()]:
                bad.append(f"{f.relative_to(WEB)}:{t[:m.start()].count(chr(10)) + 1}")
    assert not bad, "wide tables without a nearby overflow-x-auto wrapper:\n" + "\n".join(bad)

def test_key_screens_stack_to_one_column_on_phones():
    chat = _read(SRC / "views" / "Chat.tsx"); cc = _read(SRC / "views" / "CommandCentre.tsx")
    door = _read(SRC / "door" / "Door.tsx") + _read(SRC / "door" / "Landing.tsx")   # landing v2 (15 Nov 2026): the landing lives in door/Landing.tsx
    assert "grid-cols-1" in chat and "lg:grid-cols-[" in chat
    assert "grid-cols-1" in cc and "xl:grid-cols-[" in cc
    assert "lg:grid-cols-[" in door and "max-w-[440px]" in door and "px-5" in door

# ---------------------------------------------------------------- 9. the build ran
def test_built_bundles_exist():
    from tests._web_build import ensure_built
    ensure_built(rebuild_stale=True)   # self-provisioning: runs the real build here when web/dist is missing or older than its sources
    dist = WEB / "dist"
    assert (dist / "index.html").is_file(), "web/dist/index.html missing: run `cd web && npm run build`"
    assert (dist / "door.html").is_file(), "web/dist/door.html missing: the public door entry did not build"
    assert (dist / "door-assets.json").is_file()

def test_legacy_static_login_labels_are_associated():
    html = (ROOT / "operator_ai" / "static" / "index.html").read_text(encoding="utf-8")
    assert '<label for="lu">Username</label><input id="lu"' in html and '<label for="lp">Password</label><input id="lp"' in html

# ---------------------------------------------------------------- 10. G14: images, link and button names, frames, keyboard focus
IMG_TAG = re.compile(r"<img\b" + ATTRS + r"/?>", re.S)
NAMED = re.compile(r"aria-label\b|aria-labelledby|\btitle=")

def _visible(inner: str) -> str:
    """What a screen reader can read inside an element: text, {expressions}, alt text or a child's aria-label. (A child component's
    label= prop doesn't count: PageThumb's label titles an aria-hidden frame.)"""
    named = re.findall(r"\balt=(\"[^\"]+\"|\{[^}]+\})|aria-label=", inner)
    s = re.sub(r"\{/\*[\s\S]*?\*/\}", " ", inner)
    s = re.sub(r"<[A-Za-z][^>]*?/>", " ", s)
    s = re.sub(r"</?[A-Za-z][^>]*>", " ", s)
    return s.strip() or ("named-child" if named else "")

def test_images_have_alt_text():
    bad = []
    for f in _tsx():
        t = _read(f)
        for m in IMG_TAG.finditer(t):
            if "alt=" not in m.group(1): bad.append(f"{f.relative_to(WEB)}:{t[:m.start()].count(chr(10)) + 1}")
    assert not bad, "<img> without alt (use alt=\"\" for decoration):\n" + "\n".join(bad)

def test_frames_have_titles():
    bad = []
    for f in _tsx():
        t = _read(f)
        for m in re.finditer(r"<iframe\b" + ATTRS + r"/?>", t, re.S):
            if "title=" not in m.group(1): bad.append(f"{f.relative_to(WEB)}:{t[:m.start()].count(chr(10)) + 1}")
    assert not bad, "<iframe> without a title:\n" + "\n".join(bad)

@pytest.mark.parametrize("tag", ["button", "Button", "a"])
def test_buttons_and_links_have_a_name(tag):
    """An icon-only button or a link around a thumbnail needs aria-label/title; text, alt text or a labelled child also counts."""
    rx = re.compile(r"<(" + tag + r")\b" + ATTRS + r">([\s\S]*?)</" + tag + r">", re.S)
    bad = []
    for f in _tsx():
        t = _read(f)
        for m in rx.finditer(t):
            if m.start() and (t[m.start() - 1].isalnum() or t[m.start() - 1] == "_"): continue
            if NAMED.search(m.group(2)) or "{..." in m.group(2): continue
            if not _visible(m.group(3)): bad.append(f"{f.relative_to(WEB)}:{t[:m.start()].count(chr(10)) + 1} <{tag}>")
    assert not bad, f"<{tag}> with no accessible name:\n" + "\n".join(bad)

def test_outline_none_keeps_a_visible_focus_style():
    """`outline-none` switches off the global :focus-visible ring, so the control (or its frame) must show focus another way."""
    bad = []
    for f in _tsx():
        t = _read(f)
        for m in re.finditer(r"<([A-Za-z]+)\b" + ATTRS + r"/?>", t, re.S):
            a = m.group(2)
            if "outline-none" not in a: continue
            if re.search(r"focus(?:-visible|-within)?:", a) or "ask-input" in a or "tabIndex={-1}" in a: continue
            if "focus-within:" in t[max(0, m.start() - 900):m.start()]: continue
            bad.append(f"{f.relative_to(WEB)}:{t[:m.start()].count(chr(10)) + 1} <{m.group(1)}>")
    assert not bad, "outline-none with no focus replacement (add focus-visible:ring-* or a focus-within frame):\n" + "\n".join(bad)

def test_member_pages_fixed_for_g14():
    sc = _read(SRC / "components" / "SiteCard.tsx")
    assert "aria-label={`Open ${page.label} (new tab)`}" in sc
    assert "focus-within:ring-ring" in _read(SRC / "views" / "Help.tsx")
