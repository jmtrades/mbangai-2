"""OPERATOR_COMMAS_EMBED: the in-page Commas checkout is opt-in and always leaves the hosted checkout as the way out."""
import html
import json
import re
import shutil
import subprocess
import uuid

import pytest
from operator_ai import commas_billing as C, legal, public_style, tenancy
from tests.test_commas_billing import app, merchant, owner, buy, event, deliver, wallet, START  # noqa: F401

FLAG = "OPERATOR_COMMAS_EMBED"
LEGACY_CSP = "default-src 'self'; script-src 'nonce-{n}'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
# The page script as it shipped before the embed existed. A change to the hosted flow must be made on purpose.
LEGACY_SCRIPT = """
const action = document.querySelector('#go'), msg = document.querySelector('#msg');
let retries = 0, timer;

async function go() {
  if (action.disabled) return;
  clearTimeout(timer);
  action.disabled = true;
  const checking = action.dataset.mode === 'status';
  msg.textContent = checking ? 'Checking your payment…' : 'Preparing your secure checkout…';
  try {
    const token = document.cookie.split('; ').find(x=>x.startsWith('opai_csrf='))?.split('=')[1] || '';
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 35000);
    const r = await fetch('/api/billing/commas/' + action.dataset.mode, {
      signal:controller.signal,
      method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':decodeURIComponent(token)},
      body:JSON.stringify(checking ? {order:action.dataset.id} : {item:action.dataset.id})
    });
    clearTimeout(timeout);
    const data = await r.json();
    if (!r.ok) {msg.textContent = data.detail || 'Please sign in again.'; action.disabled=false; return;}
    if (checking) {
      if (data.confirmed) {msg.textContent='Payment confirmed. Opening your workspace…'; const next=data.next_url; location.replace(typeof next==='string'&&/^\\/#\\/[A-Za-z0-9][A-Za-z0-9_/?=&%-]*$/.test(next)?next:'/#/credits'); return;}
      msg.textContent = 'We’re checking your payment. Please don’t pay twice.';
      if (retries++ < 4) timer = setTimeout(go, 15000);
      else msg.textContent = 'Confirmation is taking longer than usual. Check again or contact support before retrying payment.';
    } else if (data.checkout_url) {location.assign(data.checkout_url); return;}
  } catch {msg.textContent = 'Unable to check payment status. If you paid, contact support before retrying.';}
  action.disabled = false;
}
action.addEventListener('click',go);
if (action.dataset.mode === 'status') go();
"""


def legacy_page(title, content, script, nonce):
    """The exact document the checkout pages produced before the flag existed."""
    return (f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{title} · MBang AI</title>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'><style>{public_style.PAYWALL_CSS}</style>"
            f"<main><p class='muted'>MBang AI · Commas</p><h1>{title}</h1>{content}"
            f"<p class='muted'>{html.escape(legal.OPERATED_BY)}</p></main><script nonce='{nonce}'>{script}</script></html>")


def legacy_button(mode, ident, label):
    return (f"<button class='btn' type='button' id='go' data-mode='{mode}' data-id='{ident}'>{label}</button>"
            "<p role='status' id='msg'></p><p><a href='/support'>Contact support</a></p>")


def nonce(r):
    return re.search(r"script-src 'nonce-([^']+)'", r.headers["content-security-policy"]).group(1)


def embedded(monkeypatch, result=None, fail=None):
    """Answer the embedded-session call. Every other provider call goes to the hosted fixture."""
    hosted, calls = C._api, []

    def api(method, path, **kw):
        if (method, path) != ("POST", "checkout-sessions/embedded"):
            return hosted(method, path, **kw)
        calls.append(kw["json"])
        if fail:
            raise fail
        return {"id": 3204, "checkout_session_secret": str(uuid.uuid4())} if result is None else result
    monkeypatch.setattr(C, "_api", api)
    return calls


@pytest.mark.parametrize("value", [None, "", "0", "true", "yes", " 2 "])
def test_flag_off_is_the_hosted_checkout_unchanged(app, merchant, monkeypatch, value):
    monkeypatch.delenv(FLAG, raising=False)
    if value is not None:
        monkeypatch.setenv(FLAG, value)
    assert C._SCRIPT == LEGACY_SCRIPT
    c, tid = owner(app)
    r = c.get(C.link("monthly"))
    n = nonce(r)
    assert r.headers["content-security-policy"] == LEGACY_CSP.format(n=n)
    name = re.search(r"<p>For (.*?)</p>", r.text).group(1)
    content = (f"<p>For {name}</p><p>7-day free trial, then $297/mo. Card required. Auto-renews after 7 days unless canceled before the trial ends.</p>"
               "<p>USD $297.00 every 30 days after the trial, until canceled.</p>"
               "<p>5,000 credits during the free trial, unlocking 50,000 a month once billed.</p>"
               "<p>Commas processes your payment. <a href='/terms'>Terms</a> · <a href='/refunds'>Refunds</a></p>"
               + legacy_button("checkout", "monthly", "Continue to Commas"))
    assert r.text == legacy_page("MBang AI monthly membership", content, LEGACY_SCRIPT, n)
    assert "fanbasis" not in r.text and "embed" not in r.text
    # The fixture refuses any provider call except the hosted session, so no embedded session is requested.
    started = c.post(START, json={"item": "monthly"})
    assert started.status_code == 200
    item, order = merchant[-1]
    assert started.json() == {"checkout_url": f"https://sandbox.commas.net/agency-checkout/shop/{item}"}
    back = c.get("/checkout/commas/return?order=" + order["metadata"]["mbang_order"])
    n = nonce(back)
    assert back.headers["content-security-policy"] == LEGACY_CSP.format(n=n)
    assert back.text == legacy_page("Check your payment", legacy_button("status", order["metadata"]["mbang_order"], "Check again")
                                    + "<a href='/#/agent'>Open workspace</a>", LEGACY_SCRIPT, n)


def test_flag_on_renders_the_embed_and_keeps_fulfilment(app, merchant, monkeypatch):
    monkeypatch.setenv(FLAG, "1")
    calls = embedded(monkeypatch)
    c, tid = owner(app)
    r = c.get(C.link("monthly"))
    n = nonce(r)
    csp = r.headers["content-security-policy"]
    assert f"script-src 'nonce-{n}' https://cdn.embedded.fanbasis.io/embed/index.js;" in csp
    assert "frame-src https://embedded-checkout.sandbox.commas.net;" in csp and "fanbasis.io;" not in csp.split("frame-src")[1]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "base-uri 'none'" in csp
    assert f"<script nonce='{n}' src='https://cdn.embedded.fanbasis.io/embed/index.js' async></script>" in r.text
    assert "id='embed'" in r.text and "id='hosted'" in r.text and "Continue to Commas" in r.text
    assert "7-day free trial, then $297/mo" in r.text and "USD $297.00 every 30 days after the trial, until canceled" in r.text and "PaymentCheckout" in r.text
    started = c.post(START, json={"item": "monthly"}).json()
    item, order = merchant[-1]
    ref = order["metadata"]["mbang_order"]
    assert started["checkout_url"] == f"https://sandbox.commas.net/agency-checkout/shop/{item}"
    assert set(started) == {"checkout_url", "embed"}
    secret = started["embed"].pop("secret")
    assert re.fullmatch("[0-9a-f-]{36}", secret)
    assert started["embed"] == {"creator": b"shop".hex(), "product": item, "environment": "sandbox",
                                "return_url": "https://qa.example.com/checkout/commas/return?order=" + ref}
    assert calls == [{"creator_id": "shop", "product_id": item, "metadata": {"mbang_order": ref}}]
    assert tid not in json.dumps(calls)
    # A second tap reuses the one hosted order. The amount and plan still come from the server's catalog.
    assert c.post(START, json={"item": "monthly", "amount_cents": 1}).json()["embed"]["product"] == item
    assert len(merchant) == 1 and order["amount_cents"] == 29700
    # Loading the form grants nothing. The signed event does, exactly as for the hosted page.
    assert wallet(tid)["plan"] == "free"
    assert deliver(app, event(merchant[0])) == "paid"
    assert wallet(tid)["plan"] == "membership"


def test_flag_on_leaves_the_other_pages_alone(app, merchant, monkeypatch):
    monkeypatch.setenv(FLAG, "1")
    embedded(monkeypatch)
    from fastapi.testclient import TestClient
    for r in (TestClient(app).get(C.link("monthly")), TestClient(app).get(C.link("nothing"))):
        assert r.headers["content-security-policy"] == LEGACY_CSP.format(n=nonce(r)) and "fanbasis" not in r.text
    c, _ = owner(app)
    c.post(START, json={"item": "monthly"})
    ref = merchant[-1][1]["metadata"]["mbang_order"]
    back = c.get("/checkout/commas/return?order=" + ref)
    assert back.headers["content-security-policy"] == LEGACY_CSP.format(n=nonce(back))
    assert back.text == legacy_page("Check your payment", legacy_button("status", ref, "Check again")
                                    + "<a href='/#/agent'>Open workspace</a>", LEGACY_SCRIPT, nonce(back))


@pytest.mark.parametrize("answer", [
    dict(fail=C._MerchantError("provider_error")), dict(fail=C._MerchantError("forbidden")), dict(fail=RuntimeError("boom")),
    dict(result={}), dict(result={"checkout_session_secret": "not-a-secret"}), dict(result={"checkout_session_secret": 7}),
    dict(result={"checkout_session_secret": "x' onload='alert(1)"})])
def test_embed_setup_failure_answers_with_the_hosted_checkout(app, merchant, monkeypatch, answer):
    monkeypatch.setenv(FLAG, "1")
    calls = embedded(monkeypatch, **answer)
    c, _ = owner(app)
    r = c.post(START, json={"item": "monthly"})
    assert r.status_code == 200 and len(calls) == 1
    assert r.json() == {"checkout_url": f"https://sandbox.commas.net/agency-checkout/shop/{merchant[-1][0]}"}


def test_embed_never_replaces_a_refused_checkout(app, merchant, monkeypatch):
    monkeypatch.setenv(FLAG, "1")
    calls = embedded(monkeypatch)
    c, _ = owner(app)
    assert c.post(START, json={"item": "studio"}).status_code == 403      # extras still need a membership
    assert c.post(START, json={"item": "nothing"}).status_code == 404
    monkeypatch.setenv("CHECKOUT_PAUSED", "1")
    assert c.post(START, json={"item": "monthly"}).status_code == 503
    assert "Checkout unavailable" in c.get(C.link("monthly")).text
    assert calls == [] and merchant == []


HARNESS = r"""
const [script, sc] = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const el = extra => Object.assign({hidden: false, disabled: false, textContent: '', dataset: {}, listeners: {},
  addEventListener(t, f) { this.listeners[t] = f; }}, extra);
const els = {'#go': el({dataset: {mode: 'checkout', id: 'monthly'}}), '#msg': el(), '#embed': el({hidden: true}), '#hosted': el({hidden: true})};
const assigned = [], timers = [], handlers = {}, out = {};
globalThis.document = {querySelector: s => els[s], cookie: 'opai_csrf=tok'};
globalThis.location = {assign: u => assigned.push(u), replace: u => assigned.push(u)};
globalThis.setTimeout = f => timers.push(f);
globalThis.clearTimeout = id => { if (id) timers[id - 1] = null; };
globalThis.fetch = async () => ({ok: true, json: async () => sc.response});
globalThis.window = {};
if (sc.sdk) window.PaymentCheckout = {create(cfg) {
  if (sc.sdk === 'throws') throw new Error('x');
  out.config = cfg;
  return {attachToElement(e) { out.attached = e === els['#embed']; }, on(n, f) { handlers[n] = f; },
          init() { out.handlersAtInit = Object.keys(handlers).sort(); return sc.sdk === 'rejects' ? Promise.reject(new Error('x')) : Promise.resolve(); }};
}};
const settle = () => new Promise(r => setImmediate(r));
(async () => {
  new Function(script)();
  await els['#go'].listeners.click();
  await settle();
  for (const step of sc.steps || []) {
    if (step === 'timers') timers.splice(0).forEach(f => f && f());
    else handlers[step] && handlers[step]({data: {errorMessage: 'Card declined.'}});
    await settle();
  }
  console.log(JSON.stringify({...out, assigned, box: !els['#embed'].hidden, button: !els['#go'].hidden,
                              link: els['#hosted'].hidden ? null : els['#hosted'].href, msg: els['#msg'].textContent}));
})();
"""
HOSTED = "https://sandbox.commas.net/agency-checkout/shop/abc"
BACK = "https://qa.example.com/checkout/commas/return?order=" + "a" * 32
EMBED = {"checkout_url": HOSTED, "embed": {"creator": b"ai-mbang".hex(), "product": "abc", "secret": "s-1", "environment": "sandbox", "return_url": BACK}}


def browser(tmp_path, response, sdk=None, steps=()):
    node = shutil.which("node")
    if not node:
        pytest.skip("node isn't installed")
    (tmp_path / "harness.js").write_text(HARNESS, encoding="utf-8")
    r = subprocess.run([node, str(tmp_path / "harness.js")], input=json.dumps([C._EMBED_SCRIPT, dict(response=response, sdk=sdk, steps=list(steps))]),
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    return json.loads(r.stdout)


@pytest.mark.parametrize("response,sdk,steps", [
    ({"checkout_url": HOSTED}, "ok", ()),             # the server could not prepare the embed
    (EMBED, None, ()),                                # the SDK script was blocked or did not load
    (EMBED, "throws", ()),                            # the SDK rejected the configuration
    (EMBED, "rejects", ()),                           # the frame failed to open
    (EMBED, "ok", ("checkout:error",)),               # an error before the form appeared
    (EMBED, "ok", ("timers",)),                       # the form never became ready
])
def test_page_falls_back_to_the_hosted_checkout(tmp_path, response, sdk, steps):
    assert browser(tmp_path, response, sdk, steps)["assigned"] == [HOSTED]


def test_page_runs_the_embed_and_returns_to_the_order_check(tmp_path):
    seen = browser(tmp_path, EMBED, "ok", ("form:ready", "timers"))
    assert seen["assigned"] == [] and seen["box"] and not seen["button"] and seen["attached"]
    assert seen["link"] == HOSTED                     # the hosted page stays one tap away
    assert seen["config"] == {"creatorId": "ai-mbang", "productId": "abc", "checkoutSessionSecret": "s-1", "environment": "sandbox",
                              "redirectSettings": {"success_redirect_url": BACK, "always_redirect": True},
                              "containerOptions": {"width": "100%", "height": "900px"}}
    assert {"checkout:success", "checkout:error", "form:ready", "form:submission_error"} <= set(seen["handlersAtInit"])
    paid = browser(tmp_path, EMBED, "ok", ("form:ready", "checkout:success", "timers"))
    assert paid["assigned"] == [BACK]                 # the return page verifies the order on the server
    declined = browser(tmp_path, EMBED, "ok", ("form:ready", "form:submission_error", "checkout:error", "timers"))
    assert declined["assigned"] == [] and declined["msg"]      # never bounce a buyer who may already have paid


SLUG = "OPERATOR_COMMAS_CREATOR_SLUG"


def token_links(monkeypatch):
    """Production answers with https://commas.com/checkout/<token>, which names no creator."""
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "production")
    hosted, item = C._api, "Q9" + uuid.uuid4().hex[:6]
    live = f"https://commas.com/checkout/{item}bIK98G4Op3i"

    def api(method, path, **kw):
        if (method, path) == ("POST", "checkout-sessions"):
            hosted(method, path, **kw)      # the fixture records the order body
            return {"id": item, "checkout_session_id": 198, "payment_link": live}
        return hosted(method, path, **kw)
    monkeypatch.setattr(C, "_api", api)
    return item, live


@pytest.mark.parametrize("programme", [False, True])
def test_token_link_embeds_with_the_configured_creator(app, merchant, monkeypatch, programme):
    """The creator survives the member name net, which rewrites a plain "ai-mbang" in the response."""
    c, tid = owner(app)
    monkeypatch.setattr(tenancy, "is_programme", lambda *a, **k: programme)
    monkeypatch.setenv(FLAG, "1")
    monkeypatch.setenv(SLUG, "ai-mbang")
    item, live = token_links(monkeypatch)
    calls = embedded(monkeypatch)
    started = c.post(START, json={"item": "monthly"}).json()
    ref = merchant[-1][1]["metadata"]["mbang_order"]
    assert started["checkout_url"] == live and set(started) == {"checkout_url", "embed"}
    assert re.fullmatch("[0-9a-f-]{36}", started["embed"].pop("secret"))
    assert started["embed"] == {"creator": b"ai-mbang".hex(), "product": item, "environment": "production",
                                "return_url": "https://mbangai.com/checkout/commas/return?order=" + ref}
    assert calls == [{"creator_id": "ai-mbang", "product_id": item, "metadata": {"mbang_order": ref}}]
    assert C.embed(tid, live)["creator"] == b"ai-mbang".hex() and C.embed("another-workspace", live) is None
    assert "frame-src https://embedded.fanbasis.io;" in c.get(C.link("monthly")).headers["content-security-policy"]


@pytest.mark.parametrize("slug", [None, "", "  ", "ai mbang", "ai/mbang", "ai-mbang'", "ai-mbang?x=1", "a" * 65, "é"])
def test_token_link_without_a_usable_creator_stays_hosted(app, merchant, monkeypatch, slug):
    c, tid = owner(app)
    monkeypatch.setenv(FLAG, "1")
    monkeypatch.delenv(SLUG, raising=False)
    if slug is not None:
        monkeypatch.setenv(SLUG, slug)
    item, live = token_links(monkeypatch)
    calls = embedded(monkeypatch)
    r = c.post(START, json={"item": "monthly"})
    assert r.status_code == 200 and r.json() == {"checkout_url": live}
    assert C.embed(tid, live) is None and calls == []


@pytest.mark.parametrize("value", [None, "", "0", "true"])
def test_flag_off_ignores_the_creator_setting(app, merchant, monkeypatch, value):
    c, tid = owner(app)
    monkeypatch.delenv(FLAG, raising=False)
    if value is not None:
        monkeypatch.setenv(FLAG, value)
    monkeypatch.setenv(SLUG, "ai-mbang")
    item, live = token_links(monkeypatch)
    calls = embedded(monkeypatch)
    assert c.post(START, json={"item": "monthly"}).json() == {"checkout_url": live}
    assert C.embed(tid, live) is None and calls == []


@pytest.mark.parametrize("slug", [None, "someone-else", "not valid!"])
def test_agency_link_keeps_its_own_handle(app, merchant, monkeypatch, slug):
    monkeypatch.setenv(FLAG, "1")
    monkeypatch.delenv(SLUG, raising=False)
    if slug is not None:
        monkeypatch.setenv(SLUG, slug)
    calls = embedded(monkeypatch)
    c, tid = owner(app)
    started = c.post(START, json={"item": "monthly"}).json()
    item, order = merchant[-1]
    assert started["embed"]["creator"] == b"shop".hex() and started["embed"]["product"] == item
    assert calls == [{"creator_id": "shop", "product_id": item, "metadata": {"mbang_order": order["metadata"]["mbang_order"]}}]
    # A link with more or fewer parts than handle and id is still refused, whatever the setting says.
    from operator_ai import db
    longer = f"https://sandbox.commas.net/agency-checkout/a/b/{item}"
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET link=? WHERE item=?", (longer, item))
    assert C._valid_link(longer, item) and C.embed(tid, longer) is None and len(calls) == 1
