"""Public business pages (13 Nov 2026, TikTok developer review): what MBang AI is, pricing, about and contact, readable without a
login and without JavaScript, so a reviewer or a search engine sees real business information. Same look as the legal pages.

Prices come from the approved price book (price_book.current()); nothing is invented. Paid plans are shown as "opening soon" until the
Stripe catalogue is bootstrapped (plan_prices filled), so no page promises a checkout that isn't there yet."""
import html
from fastapi import APIRouter
from . import legal

router = APIRouter()
PAGES = {"pricing": "Pricing", "about": "About MBang AI", "contact": "Contact"}


def _money(p, cur):
    sym = {"usd": "$", "gbp": "£"}.get(cur, "")
    return f"{sym}{p:,.0f}" if p is not None else ""


CUR = "gbp"   # F-004: a UK product, priced in pounds everywhere (the same currency the Credits page shows and checkout charges)


def _plans_live(book):
    return bool(book.get("plan_prices"))


def _pb_sentence():
    from . import price_book
    return html.escape(price_book.PRICE_SENTENCE)

def _free_tools_line(book):
    """MASTER_f630 LB-12: the always-free tools, from the price book."""
    ft = (book or {}).get("free_tools") or {}
    return html.escape("Always free (0 credits): " + ", ".join(v.get("label") or k for k, v in ft.items()) + ".") if ft else ""

def _site_nav():
    return ("<p class='muted'><a href='/'>Home</a> · <a href='/about'>About</a> · <a href='/pricing'>Pricing</a> · "
            "<a href='/contact'>Contact</a> · <a href='/#/signup'>Create your account</a> · <a href='/#/signin'>Sign in</a></p>")


def _email():
    return html.escape(legal.details()["OPERATOR_SUPPORT_EMAIL"])


@router.get("/pricing", include_in_schema=False)
def pricing():
    from . import price_book
    b = price_book.current(); e = html.escape
    free = b.get("free", {}); live = _plans_live(b)
    rows = []
    for pid in ("starter", "growth", "scale", "agency"):
        p = b["plans"].get(pid)
        if not p: continue
        pr = p.get("prices", {})
        f = b.get("plan_features", {}).get(pid, {})
        seats = f.get("seats"); doms = f.get("custom_domains")
        rows.append(f"<tr><td><b>{e(p['label'])}</b></td><td>{_money(pr.get(CUR, {}).get('m'), CUR)} a month</td><td>{p['monthly_credits']:,} credits a month</td>"
                    f"<td>{seats} seat{'s' if seats != 1 else ''}, {doms} custom domain{'s' if doms != 1 else ''}</td></tr>")
    packs = []
    for k, pk in sorted(b.get("packs", {}).items(), key=lambda kv: kv[1]["credits"]):
        if CUR not in pk.get("prices", {}): continue
        packs.append(f"<li>{pk['credits']:,} credits: {_money(pk['prices'][CUR], CUR)}"
                     + ("" if pk.get("free_ok") else " (needs a paid plan)") + "</li>")
    status = ("<p>Paid plans are open: choose one under Credits after you sign in.</p>" if live else
              "<p><b>Paid plans are opening soon.</b> Today you can start on the free plan; no card is needed and nothing is charged. "
              "The prices below are the published list prices we will charge when paid plans open.</p>")
    body = f"""{_site_nav()}
<p>MBang AI uses credits. {_pb_sentence()}</p>
<p>{_free_tools_line(b)}</p>
{status}
<h2>Free</h2>
<p>{free.get('monthly_credits', 0):,} credits a month, one seat, one live page on mbangai.com. No card needed.
<a href='/#/signup'>Create your account</a>.</p>
<h2>Plans</h2>
<div class='tw'><table><thead><tr><th>Plan</th><th>Price</th><th>Credits</th><th>Includes</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<p class='muted'>Prices are in pounds sterling and exclude VAT where it applies. Annual billing is ten times the monthly price. <span id='rollover-paid'>{e(price_book.rollover_text(True))}</span> <span id='rollover-free'>{e(price_book.rollover_text(False))}</span></p>
<h2>Credit packs</h2>
<ul>{''.join(packs)}</ul>
<p>Questions about pricing: <a href='mailto:{_email()}'>{_email()}</a>. Refund terms: <a href='/refunds'>Refunds and Credits</a>.</p>"""
    return legal._page("Pricing", body, "pricing", "MBang AI pricing: start free with 500 credits a month, then Starter, Growth, Scale and Agency plans and credit packs.")


@router.get("/about", include_in_schema=False)
def about():
    body = f"""{_site_nav()}
<p><b>MBang AI is an AI assistant for coaching businesses.</b> Coaches, consultants and course creators tell it about their offer once. It then
drafts their ads, landing pages, webinars, follow-up emails and weekly reports in their own voice, and answers coaching questions from their own
course material with sources.</p>
<h2>How it works</h2>
<ul><li><b>Tell it once.</b> A short guided set-up: your offer, who it is for, your price, results you can prove, and how you sound.</li>
<li><b>It does the work.</b> Plans, ad copy, landing pages, webinar outlines and follow-up messages, written from your own details.</li>
<li><b>You stay in charge.</b> Every email, message, post or ad change waits for your approval. Nothing is sent or spent on its own.</li></ul>
<h2>What we connect to</h2>
<p>Members can connect their own accounts (for example their email, calendar, ad accounts, messaging and their own website hosting) so MBang AI can prepare
drafts, publish pages and report results inside those accounts, only after the member approves each action. Members can disconnect at any time,
and the stored token is deleted straight away.</p>
<h2>Our principles</h2>
<ul><li>Private by default: each member has a separate workspace.</li>
<li>Clearly an AI, never presented as a person.</li>
<li>No income claims and no invented testimonials.</li></ul>
<h2>Contact</h2>
<p>Email <a href='mailto:{_email()}'>{_email()}</a>. See also <a href='/contact'>Contact</a>, <a href='/privacy'>Privacy</a> and <a href='/terms'>Terms</a>.</p>"""
    return legal._page("About MBang AI", body, "about", "What MBang AI is: an AI assistant that drafts ads, pages, webinars and follow-ups for coaching businesses, with your approval.")


@router.get("/contact", include_in_schema=False)
def contact():
    body = f"""{_site_nav()}
<p>Email: <a href='mailto:{_email()}'>{_email()}</a></p>
<p>We reply within two working days. For help with the app, tell us the login you use and what happened.</p>
<p>Business details: {legal._contact()}</p>
<ul><li><a href='/support'>Support</a></li><li><a href='/privacy'>Privacy Policy</a></li><li><a href='/terms'>Terms of Service</a></li>
<li><a href='/data-deletion'>Data deletion</a></li></ul>"""
    return legal._page("Contact", body, "contact", "Contact MBang AI by email at hello@mbangai.com. We reply within two working days.")
