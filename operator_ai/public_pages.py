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
    """launch-push (3 Dec 2026): one membership at $297 a month or $2,497 a year (price_book.MEMBERSHIP), plus the free start. The old
    £79-£1,199 plan table is gone from the public page. Card checkout is not open until Stripe live mode is on, and the page says so."""
    from . import price_book
    b = price_book.current(); e = html.escape; m = price_book.MEMBERSHIP
    from . import whop_billing
    wv = whop_billing.view(None) if whop_billing.provider() != "stripe" else None
    live = bool(wv and wv["open"]) if wv is not None else _plans_live(b)
    join = ""
    if wv and wv["open"]:
        join = (f"<p id='join'><a class='btn' href='{e(wv['monthly_url'])}'><b>Join monthly: ${m['monthly']:,} a month after a 7-day free trial</b></a>"
                + (f"<br><a class='btn' href='{e(wv['yearly_url'])}'><b>Join yearly: ${m['yearly']:,} a year after a 7-day free trial</b></a>" if wv.get("yearly_url")
                   else " &nbsp;·&nbsp; Yearly checkout opens shortly.") +
                "</p><p id='same-email'><b>Use the same email you'll sign in with on MBang AI so your membership unlocks instantly.</b></p>"
                "<p class='muted'>Secure checkout by Whop on this site. Use the same email as your MBang AI account.</p>")
    if wv and wv["provider"] == "commas" and join:
        join = join.split("<p id='same-email'>")[0] + "<p>Sign in or create your workspace before paying securely through Commas.</p>"
    status = (("<p>Membership is open: join below, or under Credits after you sign in.</p>" + join) if live else
              "<p><b>Card payments open shortly.</b> Membership is the only way in: there is no free plan. "
              "The membership price below is the price we will charge when payments open, and nothing is charged until then.</p>")
    inc = ((price_book.membership_credits_line(m) + ". ") if price_book.membership_included_credits(m) else "")
    body = f"""{_site_nav()}
{status}
<h2 id='membership'>{e(m['label'])}</h2>
<div class='tw'><table><thead><tr><th>Billing</th><th>Price</th></tr></thead><tbody>
<tr><td><b>Monthly</b></td><td id='price-monthly'>${m['monthly']:,} a month</td></tr>
<tr><td><b>Yearly</b></td><td id='price-yearly'>${m['yearly']:,} a year ({price_book.membership_saving_text(m)})</td></tr>
</tbody></table></div>
<p>The full assistant: answers grounded in the coaching method, live web research, reading links, files and images you upload,
spreadsheets, documents and slide decks, funnels and pages, and drafts that wait for your approval before anything is sent.
{e(inc)}Larger actions use credits. {_pb_sentence()}</p>
<p>{e(price_book.membership_trial_line(m))}</p>
<p>Features marked <b>Coming soon</b> in the app are not included until they are switched on.</p>
<p>{_free_tools_line(b)}</p>
<p id='same-email-always'><b>Use the same email you'll sign in with on MBang AI so your membership unlocks instantly.</b></p>
<p>Answers walk you through what to do next, one step at a time. There is no free plan: the app opens once your membership is active.
<a href='/#/signup'>Create your account</a>, then <a href='#membership'>join the membership</a>.</p>
<p class='muted'>Prices are in US dollars and exclude sales tax or VAT where it applies. New memberships start with a 7-day free trial: your card is required at checkout, and the plan auto-renews after 7 days unless you cancel before the trial ends. After the trial, subscriptions renew automatically each month or year until
you cancel; you can cancel any time in Billing and keep access to the end of the period you paid for.
<span id='rollover-paid'>{e(price_book.rollover_text(True))}</span></p>
<p>Questions about pricing: <a href='mailto:{_email()}'>{_email()}</a>. Refund terms: <a href='/refunds'>Refunds and Credits</a>.</p>"""
    return legal._page("Pricing", body, "pricing", f"MBang AI pricing: the MBang AI membership at ${m['monthly']:,} a month or ${m['yearly']:,} a year.")


@router.get("/about", include_in_schema=False)
def about():
    body = f"""{_site_nav()}
<p><b>MBang AI is an AI assistant for coaching businesses.</b> Coaches, consultants and course creators tell it about their offer once. It then
drafts their ads, landing pages, webinars, follow-up emails and weekly reports in their own voice, and answers coaching questions step by step,
following our SOPs.</p>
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
