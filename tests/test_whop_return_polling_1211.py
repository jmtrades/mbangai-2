"""Whop return page (/checkout/whop/return): the "Confirming" state polls /api/credits; succeeded / failed / canceled are unchanged.
Offline. The inline script is executed with node against a fake DOM, fake fetch and a virtual clock (skipped when node is absent)."""
import json, re, shutil, subprocess, textwrap

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from operator_ai import whop_billing as W

OLD_CSP = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
TIMEOUT_MSG = "Still confirming. Check your email for the Whop receipt, then open Credits. If it's not there in 5 minutes, email hello@mbangai.com."
NODE = shutil.which("node")


@pytest.fixture()
def client():
    a = FastAPI(); a.include_router(W.router)
    return TestClient(a)


def _script(html_text):
    m = re.search(r"<script nonce='([^']+)'>(.*?)</script>", html_text, re.S)
    assert m, "no nonce script on the page"
    assert "innerHTML" not in m.group(2)
    return m.group(1), m.group(2)


def _run(js, steps, started=1000, pack=False):
    """steps: list of ('status', code, json) responses served in order (the last one repeats); returns (final innerHTML, fetch count, elapsed ms)."""
    harness = textwrap.dedent("""
        const steps=%s; let vt=0, n=0, q=[], html='INITIAL', loc=null;
        globalThis.location={replace:(h)=>{loc=h;}};
        globalThis.Date={now:()=>vt};
        globalThis.setTimeout=(f,ms)=>{q.push({f,at:vt+ms});return q.length;};
        class Element {
          constructor(tag){this.tag=tag; this.style={}; this.children=[];}
          set innerHTML(v){throw new Error('unsafe HTML write');}
          set textContent(v){this.replaceChildren(String(v));}
          append(...nodes){this.children.push(...nodes);}
          replaceChildren(...nodes){this.children=nodes;}
          toString(){
            const children=this.children.map(x=>typeof x==='string'?x.replaceAll('&','&amp;').replaceAll('<','&lt;'):String(x)).join('');
            const href=this.href?' href="'+this.href+'"':'';
            return '<'+this.tag+href+'>'+children+'</'+this.tag+'>';
          }
        }
        const root=new Element('main');
        globalThis.document={getElementById:id=>id==='pay-state'?root:null, createElement:tag=>new Element(tag)};
        globalThis.fetch=(u,o)=>{ if(u!=='/api/credits'||o.credentials!=='same-origin') throw new Error('bad fetch '+u);
          const s=steps[Math.min(n++,steps.length-1)];
          return Promise.resolve({status:s[0],ok:s[0]>=200&&s[0]<300,json:()=>Promise.resolve(s[1])});};
        (async()=>{ eval(%s);
          for(let i=0;i<200;i++){ for(let k=0;k<20;k++) await new Promise(r=>setImmediate(r));
            if(!q.length) break; q.sort((a,b)=>a.at-b.at); const t=q.shift(); vt=Math.max(vt,t.at); if(vt>70000) break; t.f(); }
          if(root.children.length) html=String(root);
          console.log(JSON.stringify({html,n,vt,loc})); })();
    """) % (json.dumps(steps), json.dumps(js))
    out = subprocess.run([NODE, "-e", harness], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


needs_node = pytest.mark.skipif(not NODE, reason="node not installed")


def test_confirming_membership_page_has_nonce_csp_and_hooks(client):
    r = client.get("/checkout/whop/return?plan=monthly")
    nonce, js = _script(r.text)
    csp = r.headers["content-security-policy"]
    assert csp.startswith("default-src 'none';")                       # default-src not loosened
    assert f"script-src 'nonce-{nonce}'" in csp and "connect-src 'self'" in csp
    assert "unsafe-inline" not in csp.split("script-src")[1].split(";")[0] and "unsafe-eval" not in csp
    assert "style-src 'unsafe-inline'" in csp and "frame-ancestors 'none'" in csp
    assert "id='pay-state'" in r.text and "Confirming your payment" in r.text and "/api/credits" in js and "same-origin" in js
    assert "PACK=false" in js
    n2, _ = _script(client.get("/checkout/whop/return").text)
    assert n2 != nonce                                                  # fresh nonce per request


def test_confirming_pack_page_flags_pack(client):
    r = client.get("/checkout/whop/return?pack=1&ws=x")
    _, js = _script(r.text)
    assert "PACK=true" in js and "Confirming your payment" in r.text and r.headers["content-security-policy"].startswith("default-src 'none';")


@pytest.mark.parametrize("q,body,csp_exact", [
    ("status=failed", "No money was taken", True), ("status=canceled", "No money was taken", True),
    ("status=cancelled", "No money was taken", True), ("status=Cancelled", "No money was taken", True),
    ("pack=1&status=failed", "No money was taken", True), ("pack=1&status=canceled", "No money was taken", True),
    ("pack=1&status=cancelled", "No money was taken", True)])
def test_failed_canceled_unchanged(client, q, body, csp_exact):
    r = client.get("/checkout/whop/return?" + q)
    assert body in r.text and "<script" not in r.text and "pay-state" not in r.text and "/api/credits" not in r.text
    assert r.headers["content-security-policy"] == OLD_CSP


def test_failed_retry_link_and_exact_texts(client):
    assert "<a href='/checkout/whop?plan=yearly'>Try again</a>" in client.get("/checkout/whop/return?status=failed&plan=yearly").text
    assert "<a href='/checkout/whop?plan=yearly'>Try again</a>" in client.get("/checkout/whop/return?status=cancelled&plan=yearly").text
    assert "Confirming your payment" not in client.get("/checkout/whop/return?status=cancelled").text


def test_head_matches_get_status_with_empty_body_and_keeps_csp(client):
    """Link checkers use HEAD. The body is empty; a confirming page still sends a nonce CSP, and the following GET's nonce still matches its script."""
    for q in ("", "?status=succeeded", "?status=failed", "?status=canceled", "?status=cancelled", "?pack=1", "?pack=1&status=cancelled"):
        g = client.get("/checkout/whop/return" + q)
        h = client.head("/checkout/whop/return" + q)
        assert h.status_code == g.status_code == 200, (q, h.status_code, g.status_code)
        assert h.content == b"", q
        gcsp, hcsp = g.headers["content-security-policy"], h.headers["content-security-policy"]
        assert hcsp.startswith("default-src 'none';") and "unsafe-eval" not in hcsp, q
        if "<script" in g.text:
            nonce, _ = _script(g.text)
            assert f"script-src 'nonce-{nonce}'" in gcsp and "unsafe-inline" not in gcsp.split("script-src")[1].split(";")[0]
            assert hcsp.startswith("default-src 'none';") and "script-src 'nonce-" in hcsp and "connect-src 'self'" in hcsp
        else:
            assert hcsp == gcsp == OLD_CSP, q


# 11 Dec 2026 (Junior t1135u): status=succeeded no longer stops on a static "Open Credits" page; it polls, then auto-continues.
@pytest.mark.parametrize("q,first,pack", [("status=succeeded&plan=monthly", "Unlocking your workspace", False),
                                          ("pack=1&status=succeeded", "Adding your credits", True)])
def test_succeeded_polls_with_nonce_csp(client, q, first, pack):
    r = client.get("/checkout/whop/return?" + q)
    nonce, js = _script(r.text)
    assert "Payment received" in r.text and first in r.text and "Open Credits" not in r.text
    assert ("PACK=true" if pack else "PACK=false") in js and "/api/credits" in js
    csp = r.headers["content-security-policy"]
    assert csp.startswith("default-src 'none';") and f"script-src 'nonce-{nonce}'" in csp and "connect-src 'self'" in csp


@needs_node
def test_succeeded_membership_auto_redirects_to_agent(client):
    _, js = _script(client.get("/checkout/whop/return?status=succeeded&plan=monthly").text)
    out = _run(js, [(200, {"charged": True, "plan": "free"}), (200, {"charged": True, "plan": "membership"})])
    assert "Thanks, you're in" in out["html"] and out["loc"] == "/#/agent" and out["n"] == 2   # /#/agent opens onboarding


@needs_node
def test_succeeded_pack_auto_redirects_to_credits(client):
    _, js = _script(client.get("/checkout/whop/return?pack=1&status=succeeded").text)
    out = _run(js, [(200, {"charged": True, "topup_left": 0, "history": []}), (200, {"charged": True, "topup_left": 1000, "history": []})])
    assert "credits have been added" in out["html"] and out["loc"] == "/#/credits"


@needs_node
def test_membership_confirming_to_active(client):
    _, js = _script(client.get("/checkout/whop/return").text)
    out = _run(js, [(200, {"charged": True, "plan": "free"}), (200, {"charged": True, "plan": "free"}), (200, {"charged": True, "plan": "membership"})])
    assert "Thanks, you're in" in out["html"] and "href=\"/#/agent\"" in out["html"] and out["n"] == 3 and out["loc"] == "/#/agent"


@needs_node
def test_pack_confirming_to_active_on_balance_increase(client):
    _, js = _script(client.get("/checkout/whop/return?pack=1").text)
    out = _run(js, [(200, {"charged": True, "topup_left": 100, "history": []}), (200, {"charged": True, "topup_left": 100, "history": []}),
                    (200, {"charged": True, "topup_left": 1100, "history": []})])
    assert "Thanks, you're in" in out["html"] and "credits have been added" in out["html"] and "/#/credits" in out["html"] and out["loc"] == "/#/credits"


@needs_node
def test_pack_confirming_when_webhook_landed_before_first_poll(client):
    r = client.get("/checkout/whop/return?pack=1"); _, js = _script(r.text)
    started = int(re.search(r"STARTED=(\d+)", js).group(1))
    row = {"ts": started + 2, "amount": 1000, "detail": "Whop credit pack plan_x"}
    out = _run(js, [(200, {"charged": True, "topup_left": 1100, "history": [row]})])
    assert "Thanks, you're in" in out["html"] and out["n"] == 1
    old = {"ts": started - 5000, "amount": 1000, "detail": "Whop credit pack plan_x"}   # an old purchase is not today's
    assert "Still confirming." in _run(js, [(200, {"charged": True, "topup_left": 1100, "history": [old]})])["html"]


@needs_node
@pytest.mark.parametrize("pack", ["", "?pack=1"])
def test_confirming_to_401_signin(client, pack):
    _, js = _script(client.get("/checkout/whop/return" + pack).text)
    out = _run(js, [(401, {"detail": "no"})])
    assert "Payment received. Create your account" in out["html"] and 'href="/#/signup"' in out["html"] and 'href="/#/signin"' in out["html"]
    assert out["n"] == 1 and out["loc"] is None   # stops polling, no redirect


@needs_node
@pytest.mark.parametrize("pack", ["", "?pack=1"])
def test_confirming_to_timeout_after_60s(client, pack):
    _, js = _script(client.get("/checkout/whop/return" + pack).text)
    out = _run(js, [(200, {"charged": True, "plan": "free", "topup_left": 0, "history": []})])
    assert TIMEOUT_MSG in out["html"].replace("&#39;", "'") and 55000 <= out["vt"] <= 63000 and 18 <= out["n"] <= 22
    out = _run(js, [(500, {})])   # server errors keep polling, then the same timeout message
    assert TIMEOUT_MSG in out["html"]
