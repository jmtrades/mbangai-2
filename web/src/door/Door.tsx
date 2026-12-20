/* Public front door (ux1): the ONLY thing a visitor without a session can load. Landing page + sign-in / create account /
   team join / forgot password / waitlist + legal pages. Self-contained on purpose: no app screens, no API client, no feature
   catalogue. After a successful sign-in the page reloads "/" and the proxy then serves the real app bundle. */
import * as React from "react";
import "./entry.css";
import { CONTACT_EMAIL, PRODUCT_BRAND } from "@/lib/brand";   // addendum section 1: the public door names the product exactly `${PRODUCT_BRAND}`
import { Landing } from "./Landing";   // landing v2 (15 Nov 2026): prerendered into door.html by scripts/prerender-door.mjs

/* Phase 4: the legal pages are the server's real pages (operator_ai/legal.py), never an in-bundle draft. Opened in a new tab from a form so
   nothing typed is lost. */
const LEGAL: [string, string][] = [["terms", "Terms"], ["privacy", "Privacy"], ["refunds", "Refunds"], ["acceptable-use", "Acceptable use"],
  ["cookies", "Cookies"], ["ai-disclaimer", "AI disclaimer"], ["dpa", "DPA"], ["data-deletion", "Data deletion"], ["support", "Support"]];
function LegalLink({ to, children }: { to: string; children: React.ReactNode }) {
  return <a className="tap-pad underline underline-offset-4" href={`/${to}`} target="_blank" rel="noopener">{children}</a>;
}

type View = "home" | "signin" | "signup" | "join" | "reset" | "verify" | "request" | "terms" | "privacy";
const VIEWS: View[] = ["home", "signin", "signup", "join", "reset", "verify", "request", "terms", "privacy"];
const ALIAS: Record<string, View> = { login: "signin", "sign-in": "signin", register: "signup", invite: "signup", forgot: "reset", waitlist: "request", "": "home",
  // master I-1: the emailed link is "/?token=SU-…" (sign-up) or "/?token=PR-…" (reset); "#/verify" and the older spellings land on the same screen
  "signup/verify": "verify", "reset/verify": "verify", "auth/reset/verify": "verify" };
/* P18/P47: the single-use link token, SU-… (finish sign-up) or PR-… (choose a new password). It arrives in the query string
   ("/?token=…#/verify") or after the hash ("#/verify?token=…"). Anything else is ignored. */
const TOKEN_RX = /^(SU|PR)-[A-Za-z0-9_-]{20,80}$/;
/** C-16: whatever arrived as token=…, valid or not (a bogus or cut-off link must not fall through to the landing page). */
export function rawToken(params?: URLSearchParams): string {
  const fromQuery = new URLSearchParams(location.search).get("token") ?? "";
  const fromHash = new URLSearchParams(location.hash.split("?")[1] ?? "").get("token") ?? "";
  return (params?.get("token") || fromHash || fromQuery).trim();
}
export function linkToken(params?: URLSearchParams): string {
  const t = rawToken(params);
  return TOKEN_RX.test(t) ? t : "";
}

function parseHash(): { view: View; params: URLSearchParams } {
  const raw = location.hash.replace(/^#\/?/, "");
  const [p, q = ""] = raw.split("?");
  const params = new URLSearchParams(q || location.search.slice(1));
  const key = (p || "").toLowerCase();
  let view = (VIEWS as string[]).includes(key) ? (key as View) : ALIAS[key] ?? "home";
  if (view === "home" && params.get("invite")) view = "signup";
  if (view === "home" && params.get("join")) view = "join";
  if ((view === "home" || view === "signin" || view === "signup" || view === "reset") && (params.has("token") || rawToken(params))) view = "verify";   // a link token always opens the verify step; C-16: a malformed one too ("isn't complete")
  return { view, params };
}
/* 15 Nov hydration fix: main.tsx hydrates the prerendered landing only when this is the landing route, decided here in the bundle
   (never only from the head script's class, which a strict CSP or a blocked file could skip). Same rules as parseHash(). */
export function isHomeRoute(): boolean { return parseHash().view === "home"; }
function go(v: View) {
  const hash = v === "home" ? "" : `/${v}`;
  // A query-based email or invite link overrides the hash. Leave that link behind
  // on explicit navigation, even if the new hash is empty or hasn't changed.
  const url = new URL(location.href);
  const linkKeys = ["token", "invite", "join"];
  if (linkKeys.some((key) => url.searchParams.has(key))) {
    linkKeys.forEach((key) => url.searchParams.delete(key));
    url.hash = hash;
    location.replace(url);
    return;
  }
  location.hash = hash;
  window.scrollTo(0, 0);
}

/* ------------------------------------------------------------------ tiny API helper (public endpoints only) */
class DoorError extends Error {}
const EMAIL_STEPS = new Set(["/api/signup/start", "/api/signup/resend", "/api/auth/reset/start"]);

function uncertain(url: string): DoorError {
  if (EMAIL_STEPS.has(url)) return new DoorError("We couldn’t confirm delivery. Check your inbox before requesting another link.");
  if (url === "/api/auth/login") return new DoorError("We couldn’t confirm sign-in. Check your connection and try again.");
  if (url === "/api/auth/link/check") return new DoorError("We couldn’t check this link. Open it again when you’re connected.");
  if (url === "/api/signup/request") return new DoorError("We couldn't confirm your waitlist request. Please try again.");
  return new DoorError("We couldn’t confirm that change. Try signing in before starting again.");
}

async function post<T = Record<string, unknown>>(url: string, body: unknown): Promise<T> {
  // Include the response body in the deadline. A server can send headers and then stall.
  // A timed-out write may already have succeeded, so never replay it automatically.
  const controller = new AbortController();
  const deadline = window.setTimeout(() => controller.abort(), 20000);
  try {
    const r = await fetch(url, { method: "POST", headers: { "content-type": "application/json" },
      credentials: "same-origin", signal: controller.signal, body: JSON.stringify(body) });
    const j = await r.json().catch(() => null);
    if (controller.signal.aborted) throw uncertain(url);
    if (!r.ok) {
      const detail = typeof j?.detail === "string" ? j.detail.trim() : "";
      if (r.status === 503 && detail.startsWith("Email isn't set up") && EMAIL_STEPS.has(url)) {
        throw new DoorError(url === "/api/auth/reset/start"
          ? "Email links are unavailable. Use your recovery code or try again later."
          : "Email links are unavailable. Use an invite code or try again later.");
      }
      if (r.status === 503 && detail.startsWith("New sign-ups are paused for today.")) {
        throw new DoorError("New sign-ups are paused for today. Try again tomorrow.");
      }
      if (r.status >= 500) throw uncertain(url);
      if (Array.isArray(j?.detail)) throw new DoorError("Please check the highlighted fields and try again.");
      if (detail && detail.length <= 300 && !/traceback|exception|<html|\/api\/|https?:\/\//i.test(detail)) {
        throw new DoorError(detail);
      }
      if (r.status === 429) throw new DoorError("Too many attempts. Please wait a few minutes and try again.");
      throw uncertain(url);
    }
    // Mail endpoints return explicit blocked, retry and delivery failure states in a 200 response.
    if (EMAIL_STEPS.has(url)) {
      if (typeof j?.ok !== "boolean" || typeof j.message !== "string" || !j.message.trim()) throw uncertain(url);
    } else if (j?.ok !== true) {
      throw uncertain(url);
    }
    return j as T;
  } catch (err) {
    if (err instanceof DoorError) throw err;
    throw uncertain(url);
  } finally {
    window.clearTimeout(deadline);
  }
}
const enter = () => { location.replace("/"); };

/* ------------------------------------------------------------------ primitives */
const cx = (...a: (string | false | undefined | null)[]) => a.filter(Boolean).join(" ");
function Btn({ kind = "primary", className, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: "primary" | "ghost" | "link" }) {
  return <button {...p} className={cx(
    "inline-flex h-11 items-center justify-center gap-2 rounded-[8px] px-5 text-[15px] font-medium transition-[filter,background-color] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:cursor-not-allowed disabled:opacity-60",
    kind === "primary" && "metal-fill font-semibold",
    kind === "ghost" && "bg-transparent text-[var(--foreground)] ring-1 ring-[var(--rule)] hover:bg-[var(--muted)]",
    kind === "link" && "h-auto rounded-sm px-0 text-[14px] text-[var(--foreground)] underline decoration-[var(--rule)] underline-offset-4 hover:decoration-[var(--foreground)]",
    className)} />;
}
function Field({ id, label, hint, error, children }: { id: string; label: string; hint?: React.ReactNode; error?: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1.5">
      <label htmlFor={id} className="text-[13.5px] font-medium">{label}</label>
      {children}
      {error ? <p id={`${id}-err`} role="alert" className="text-[13px] text-[var(--bad)]">{error}</p> : hint ? <p id={`${id}-hint`} className="text-[12.5px] text-[var(--muted-foreground)]">{hint}</p> : null}
    </div>
  );
}
const inputCls = "h-11 w-full min-w-0 rounded-[10px] bg-[var(--popover)] px-3.5 text-base sm:text-[15px] ring-1 ring-[var(--border)] placeholder:text-[var(--muted-foreground)] focus:outline-none focus:ring-2 focus:ring-[var(--ring)]";
function TextInput(p: React.InputHTMLAttributes<HTMLInputElement>) { return <input {...p} className={cx(inputCls, p.className)} />; }
function Password({ id, value, onChange, autoComplete, placeholder }: { id: string; value: string; onChange: (v: string) => void; autoComplete: string; placeholder?: string }) {
  const [show, setShow] = React.useState(false); const [caps, setCaps] = React.useState(false);
  return (
    <div className="grid gap-1">
      <div className="relative">
        <input id={id} type={show ? "text" : "password"} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete} placeholder={placeholder}
          onKeyUp={(e) => setCaps(e.getModifierState?.("CapsLock") ?? false)} required className={cx(inputCls, "pr-16")} />
        <button type="button" onClick={() => setShow((s) => !s)} aria-pressed={show} aria-label={show ? "Hide password" : "Show password"}
          className="absolute inset-y-0 right-1.5 my-1.5 rounded-[8px] px-2.5 text-[12.5px] font-medium text-[var(--muted-foreground)] hover:bg-[var(--muted)]">{show ? "Hide" : "Show"}</button>
      </div>
      {caps && <p className="text-[12.5px] text-[var(--warn)]">Caps Lock is on.</p>}
    </div>
  );
}
function strength(pw: string): { ok: boolean; label: string } {
  if (!pw) return { ok: false, label: "At least 10 characters. A short phrase works well." };
  if (pw.length < 10) return { ok: false, label: `${10 - pw.length} more character${pw.length === 9 ? "" : "s"} needed.` };
  if (new Set(pw).size < 5) return { ok: false, label: "Too repetitive. Mix in a few different characters." };
  return { ok: true, label: pw.length >= 14 ? "Strong password." : "Good password." };
}
/* Sign-up step bar (15 Nov redesign): the email-first flow has three real steps, shown on every screen of it. */
/* F-4 (23 Nov): step 1 asks for name, email and business, so it is "Your details"; all three names show under the bar, current in bold. */
const SIGNUP_STEPS = ["Your details", "Confirm your email", "Choose a password"];
function StepBar({ n }: { n: 1 | 2 | 3 }) {
  return (
    <div className="mb-5 grid gap-2" data-testid="signup-steps">
      <p className="text-[13px] font-medium text-[var(--muted-foreground)]">Step {n} of 3 · {SIGNUP_STEPS[n - 1]}</p>
      <ol className="grid grid-cols-3 gap-1.5" aria-label={`Step ${n} of 3`}>
        {SIGNUP_STEPS.map((t, i) => <li key={t} className={cx("h-1.5 rounded-full", i < n ? "bg-signal" : "bg-[var(--muted)]")}><span className="sr-only">{t}{i + 1 === n ? " (current step)" : i + 1 < n ? " (done)" : ""}</span></li>)}
      </ol>
      <div className="grid grid-cols-3 gap-1.5 text-[12px] leading-snug" aria-hidden="true" data-testid="signup-step-names">
        {SIGNUP_STEPS.map((t, i) => <span key={t} className={i + 1 === n ? "font-semibold text-[var(--foreground)]" : "text-[var(--muted-foreground)]"}>{t}</span>)}
      </div>
    </div>
  );
}
function Alert({ tone = "bad", children }: { tone?: "bad" | "ok" | "info"; children: React.ReactNode }) {
  return <div role={tone === "bad" ? "alert" : "status"} className={cx("rounded-[10px] px-3.5 py-3 text-[13.5px] leading-relaxed",
    tone === "bad" && "bg-[#fbeae6] text-[#8f2414]", tone === "ok" && "bg-[#e6f2ec] text-[#14583a]", tone === "info" && "bg-[var(--primary-soft)] text-[var(--foreground)]")}>{children}</div>;
}
/* Brand mark (15 Nov 2026 redesign): the circular avatar mark. To change the logo, replace ONE file: web/public/brand-mark.png
   (512x512 PNG, transparent outside the circle). If it is missing or fails to load, the hand-built SVG mark (brand-mark.svg) shows instead.
   Favicons, app icons and the share image are derived from the same file by scripts/make_brand_assets.py. */
const MARK_SRC = `${import.meta.env.BASE_URL}brand-mark.png`;
const MARK_FALLBACK = `${import.meta.env.BASE_URL}brand-mark.svg`;
function BrandMark({ size = 32, className }: { size?: number; className?: string }) {
  const [src, setSrc] = React.useState(MARK_SRC);
  return <img src={src} onError={() => setSrc(MARK_FALLBACK)} alt={`${PRODUCT_BRAND} logo`} width={size} height={size} decoding="async"
    className={cx("block shrink-0 rounded-full", className)} style={{ width: size, height: size }} />;
}
function Mark({ brand, onDark }: { brand: string; onDark?: boolean }) {
  return (
    <a href="#" onClick={(e) => { e.preventDefault(); go("home"); }} className={cx("inline-flex shrink-0 items-center gap-2 whitespace-nowrap rounded-sm text-[15px] font-semibold tracking-[-0.015em] min-[380px]:gap-2.5 min-[380px]:text-[16.5px]", onDark && "text-white")} aria-label={`${brand} home`}>
      <BrandMark size={30} className={onDark ? "ring-1 ring-white/25" : "ring-1 ring-black/10"} />
      <span className="hidden min-[375px]:inline">{brand.replace(/ AI$/, "")}<span className={"text-signal"}> AI</span></span>
    </a>
  );
}

/* ------------------------------------------------------------------ door */
export function Door() {
  // landing v2: the home view is prerendered at build time (no window there), then hydrated; other routes render on the client
  const [{ view, params }, setRoute] = React.useState(() => typeof window === "undefined" ? { view: "home" as View, params: new URLSearchParams() } : parseHash());
  const brand = PRODUCT_BRAND;   // platform chrome: never a stale name from a proxy or a member's business name
  const last = React.useRef(view);
  React.useEffect(() => {
    // plain links (#/signup, #/signin, #/request) work without JavaScript too; on a screen change start at the top
    const on = () => { const r = parseHash(); if (r.view !== "home" || last.current !== "home") window.scrollTo(0, 0); last.current = r.view; setRoute(r); };
    window.addEventListener("hashchange", on); return () => window.removeEventListener("hashchange", on);
  }, []);
  const [cookieOpen, setCookieOpen] = React.useState(false);   // read after hydration so the prerendered HTML matches
  React.useEffect(() => { try { setCookieOpen(localStorage.getItem("cookie_notice_ok") !== "1"); } catch { setCookieOpen(true); } }, []);
  React.useEffect(() => {
    document.title = { home: `${brand}: everything it takes to scale your business, with an AI on call 24/7`, signin: "Sign in", signup: "Create your account", join: "Join your team", reset: "Reset your password", verify: "Finish with your link", request: "Join the waitlist", terms: "Terms", privacy: "Privacy" }[view] + (view === "home" ? "" : ` · ${brand}`);
  }, [view, brand]);

  return (
    <div className="min-h-dvh bg-[var(--background)] text-[var(--foreground)] antialiased">
      <div className={view === "home" ? "sticky top-0 z-40 border-b border-white/[0.08] bg-[#030303]/90 text-white backdrop-blur-md" : undefined}>
      <header className="mx-auto flex h-16 max-w-[1200px] items-center justify-between gap-2 px-3 min-[400px]:px-5 sm:h-[72px] sm:px-8">
        <Mark brand={brand} onDark={view === "home"} />
        <nav aria-label="Account" className="flex items-center gap-1.5 whitespace-nowrap min-[380px]:gap-2 sm:gap-3">
          {/* 13 Nov (TikTok developer review): public business pages are one click away, without a login */}
          {view === "home" && <a href="#how" className="hidden min-h-[44px] items-center px-0.5 text-[14px] text-white/80 hover:text-white md:inline-flex">How it works</a>}
          <a href="/about" className="inline-flex min-h-[44px] items-center px-0.5 text-[12px] hover:underline min-[380px]:text-[13px] sm:text-[14px]">About</a>
          <a href="/pricing" className="inline-flex min-h-[44px] items-center px-0.5 text-[12px] hover:underline min-[380px]:text-[13px] sm:text-[14px]">Pricing</a>
          <a href="/contact" className="inline-flex min-h-[44px] items-center px-0.5 text-[12px] hover:underline min-[380px]:text-[13px] sm:text-[14px]">Contact</a>
          {view !== "signin" && <Btn kind="ghost" className={cx("h-11 whitespace-nowrap max-sm:!px-2 max-sm:!text-[13px] sm:h-10 sm:px-3.5 sm:text-[14px]", view === "home" && "!text-white !ring-white/30 hover:!bg-white/[0.06]")} onClick={() => go("signin")}>Sign in</Btn>}
          {view !== "signup" && <span className="hidden sm:inline-flex"><Btn className={cx("h-10 px-4 text-[14px]", view === "home" && "font-semibold")} onClick={() => go("signup")}>Join · $297/mo</Btn></span>}
        </nav>
      </header>
      </div>
      <main id="main" className={view === "home" ? undefined : "tech-grid"}>
        {view === "home" ? <Landing cookieOpen={cookieOpen} /> : view === "terms" || view === "privacy" ? <Legal page={view} brand={brand} /> : (
          <AuthShell key={view} view={view} brand={brand} cookieOpen={cookieOpen}>
            {view === "signin" && <SignIn connectCrm={params.get("connect") === "crm"} />}
            {view === "signup" && <SignUp invite={params.get("invite") ?? ""} />}
            {view === "join" && <Join code={params.get("code") ?? params.get("join") ?? ""} />}
            {view === "reset" && <Reset />}
            {view === "verify" && <Verify key={linkToken(params)} token={linkToken(params)} />}
            {view === "request" && <Waitlist />}
          </AuthShell>
        )}
      </main>
      {cookieOpen && view !== "home" && <CookieNotice flow onOk={() => setCookieOpen(false)} />}
      <Footer brand={brand} dark={view === "home"} />
      {cookieOpen && view === "home" && <CookieNotice onOk={() => setCookieOpen(false)} />}
    </div>
  );
}

/* Stress test 12 Nov (C4): UK cookie notice. The public site sets only the strictly necessary sign-in cookie (no analytics, no ads),
   so PECR needs information, not consent; the notice says so plainly and links the cookie policy. Dismissal is remembered on this device. */
/* Mobile sign-in fix (8 Dec): on phones the fixed notice sat on top of Sign in, "Create your account" and "Email me a link" until OK
   was tapped. Now (a) on the sign-in, sign-up and join screens it sits IN THE PAGE FLOW under the form below sm, so it cannot overlap
   anything; (b) everywhere it is a thin one-row bar; (c) the bar itself lets taps through (pointer-events-none): only the OK button
   and the policy link take taps, so even where it is fixed it can never swallow a tap meant for the button underneath. */
function CookieNotice({ onOk, flow }: { onOk: () => void; flow?: boolean }) {
  const ok = () => { try { localStorage.setItem("cookie_notice_ok", "1"); } catch { /* private mode: just hide */ } onOk(); };
  return (
    <>
    {/* Launch FINAL A-9: a spacer the height of the notice so it never covers the last of the page; the notice is capped at 25% of the screen. */}
    {!flow && <div aria-hidden="true" className="h-[min(25vh,9rem)]" />}
    <div role="region" aria-label="Cookies" data-testid="cookie-notice" className={cx(
      "pointer-events-none z-50 flex max-h-[25vh] max-w-[640px] items-center gap-3 overflow-hidden rounded-xl border border-[var(--rule)] bg-[var(--background)] px-3 py-2 text-[12.5px] leading-snug shadow-lg sm:px-4 sm:py-3 sm:text-[14px]",
      flow ? "mx-3 mb-4 sm:fixed sm:inset-x-6 sm:bottom-3 sm:mx-auto sm:mb-0" : "fixed inset-x-3 bottom-3 mx-auto sm:inset-x-6")}>
      <p className="min-w-0 flex-1">We only use one essential cookie, to keep you signed in. No analytics or advertising cookies. <a href="/cookies" target="_blank" rel="noopener" className="pointer-events-auto underline">Cookie policy</a></p>
      <Btn className="pointer-events-auto h-9 shrink-0 px-3.5 text-[14px]" onClick={ok}>OK</Btn>
    </div>
    </>
  );
}

/* J2: the business details line, from the server's env-backed config (only the details that are really set; nothing is invented). */
interface Business { trading_name?: string; entity?: string; address?: string; company_number?: string; vat_number?: string; draft?: boolean }
export function businessLine(b: Business | null): string {
  if (!b) return "";
  const bits = [b.entity && `Operated by ${b.entity}`, b.trading_name && `trading as ${b.trading_name}`, b.address,
    b.company_number && `Company number ${b.company_number}`, b.vat_number && `VAT number ${b.vat_number}`].filter(Boolean);
  return bits.length ? bits.join(" · ") + "." : "";
}

function Footer({ brand, dark }: { brand: string; dark?: boolean }) {
  const [biz, setBiz] = React.useState<Business | null>(null);
  React.useEffect(() => { fetch("/api/legal/business", { credentials: "same-origin" }).then((r) => (r.ok ? r.json() : null)).then(setBiz).catch(() => null); }, []);
  const line = businessLine(biz);
  return (
    <footer className={dark ? "border-t border-white/[0.08] bg-[#030303] [&_a:hover]:!text-white" : "border-t border-[var(--rule)]"}>
      <div className={cx("mx-auto flex max-w-[1200px] flex-col gap-3 px-5 py-8 text-[13px] sm:flex-row sm:items-center sm:justify-between sm:px-8", dark ? "text-[#9a9ca3]" : "text-[var(--muted-foreground)]")}>
        <div className="min-w-0 break-words"><p>{brand} is an AI assistant, not a person. It can be wrong, and it never sends anything without your approval.</p>
          {line && <p data-testid="business-details" className="mt-1">{line}</p>}
          <p data-testid="operated-by" className="mt-1">MBang AI is operated by Junior Martin and Ramsey Elkhatib.</p></div>
        <nav aria-label="Legal" className="flex flex-wrap gap-x-5 gap-y-1 [&>a]:inline-flex [&>a]:min-h-[28px] [&>a]:items-center">
          <a href="/about" className="hover:text-[var(--foreground)]">About</a>
          <a href="/pricing" className="hover:text-[var(--foreground)]">Pricing</a>
          <a href="/contact" className="hover:text-[var(--foreground)]">Contact</a>
          <a href={`mailto:${CONTACT_EMAIL}`} className="hover:text-[var(--foreground)]">{CONTACT_EMAIL}</a>
          {LEGAL.map(([k, label]) => <a key={k} href={`/${k}`} className="hover:text-[var(--foreground)]">{label}</a>)}
        </nav>
      </div>
    </footer>
  );
}

function Legal({ page, brand }: { page: "terms" | "privacy"; brand: string }) {
  // old #/terms and #/privacy links: send them to the real server page
  React.useEffect(() => { location.replace(`/${page}`); }, [page]);
  return (
    <article className="mx-auto max-w-[680px] px-5 py-12 sm:px-8">
      <p className="text-[15px]">Opening the {brand} <a className="underline underline-offset-4" href={`/${page}`}>{page === "terms" ? "Terms of Service" : "Privacy Policy"}</a>…</p>
    </article>
  );
}

/* ------------------------------------------------------------------ auth */
const HEAD: Record<string, [string, string]> = {
  signin: ["Welcome back", "Sign in to your workspace."],
  signup: ["Create your account", "After sign-up, choose $297 a month or $2,497 a year at checkout."],
  join: ["Join your team", "Use the join code your workspace owner gave you."],
  reset: ["Reset your password", "Enter the email you sign in with and we'll send a link to choose a new password."],
  verify: ["Finish with your link", "One step left: choose a password."],
  request: ["Join the waitlist", "We're letting people in a group at a time. Leave your details and the team will be in touch."],
};
const GoogleAvailable = React.createContext(false);
const MailUnavailable = React.createContext<string | null>(null);

function CodeOption({ message, onUse, reset = false }: { message: string; onUse: () => void; reset?: boolean }) {
  return (
    <div className="entry-alternative rounded-[10px] border border-[#d4c29a]/40 bg-[#d4c29a]/[0.06] px-3 text-[14px]">
      <span role="status">{message.startsWith("Email isn't set up") ? "Email links are unavailable." : message}</span>{" "}
      <Btn kind="link" type="button" onClick={onUse}>{reset ? "Use a recovery code" : "Use an invite code"}</Btn>
    </div>
  );
}
function AuthShell({ view, children, cookieOpen }: { view: View; brand: string; children: React.ReactNode; cookieOpen?: boolean }) {
  const [t, s] = HEAD[view] ?? ["", ""];
  // One status request per screen. The email notice and Google option must agree,
  // and a late reply must never change the next screen.
  const [status, setStatus] = React.useState<{ ready?: boolean; google?: boolean; message?: string } | null>(null);
  React.useEffect(() => {
    if (view !== "signup" && view !== "reset" && view !== "signin") return;
    const controller = new AbortController();
    const deadline = window.setTimeout(() => controller.abort(), 8000);
    fetch("/api/signup/mail", { credentials: "same-origin", signal: controller.signal })
      .then((r) => r.ok ? r.json() : null)
      .then((j) => {
        if (!controller.signal.aborted && j) setStatus({ ready: j.ready, google: j.google === true,
          message: typeof j.message === "string" ? j.message : undefined });
      })
      .catch(() => null)
      .finally(() => window.clearTimeout(deadline));
    return () => { window.clearTimeout(deadline); controller.abort(); };
  }, [view]);
  const mailOff = view !== "signin" && status?.ready === false ? String(status.message || "Email isn't set up yet.") : null;
  return (
    <section data-testid="auth-shell" data-entry={view} className={cx("mx-auto max-w-[440px] px-5 pt-8 sm:pt-14", cookieOpen ? "pb-10 sm:pb-44" : "pb-16")}>
      <h1 className="font-display text-[30px] leading-tight sm:text-[34px]">{t}</h1>
      <p className="mt-2 text-[15px] leading-relaxed text-[#b4b6bc]">{mailOff && view === "reset" ? "Choose a new password for your account." : s}</p>
      <GoogleAvailable.Provider value={!!status?.google}>
        <MailUnavailable.Provider value={mailOff}><div className="entry-body mt-7">{children}</div></MailUnavailable.Provider>
      </GoogleAvailable.Provider>
    </section>
  );
}
function useSubmit() {
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState("");
  const submitting = React.useRef(false);
  const run = async (fn: () => Promise<void>) => {
    if (submitting.current) return;
    submitting.current = true;
    setErr("");
    setBusy(true);
    try { await fn(); }
    catch (e) { setErr(e instanceof DoorError ? e.message : "We couldn’t finish that step. Please try again."); }
    finally { submitting.current = false; setBusy(false); }
  };
  return { busy, err, setErr, run };
}

/* F-011: "Continue with Google". Shown only when the server has a Google client id (GET /api/signup/mail -> google). A new address can
   only be created from the sign-up button, whose line says continuing accepts the terms. Errors come back as #/<view>?google=<code>. */
const GOOGLE_MSG: Record<string, string> = {
  expired: "That Google sign-in timed out or was opened in another tab. Try again.",
  cancelled: "Google sign-in was cancelled. Nothing changed.",
  failed: "Google sign-in didn't work. Try again, or use your email instead.",
  unverified: "Google says that email address isn't verified yet, so we can't use it. Verify it with Google, or use your email instead.",
  not_here: "That Google account can't be used here. Sign in with your email and password instead.",
  no_account: "There's no account for that Google address yet. Create one below.",
  closed: "Sign-up is closed right now. Join the waitlist instead.",
  busy: "Too many attempts from this connection. Try again later.",
  off: "Google sign-in isn't available right now. Use your email instead.",
  mfa: "This account has two-factor sign-in on. Sign in with your email, password and code.",
};
/** Instagram, Facebook, TikTok and similar open links in their own in-app browser; Google refuses sign-in there (disallowed_useragent). */
export function inAppBrowser(ua: string): boolean {
  return /Instagram|FBAN|FBAV|FB_IAB|FBIOS|FB4A|Messenger|TikTok|musical_ly|BytedanceWebview|Bytedance|Snapchat|Pinterest|LinkedInApp|Discord|\bLine\/|; wv\)/i.test(ua || "");
}
function GoogleButton({ intent }: { intent: "signin" | "signup" | "signin-crm" }) {
  const on = React.useContext(GoogleAvailable);
  const [inApp, setInApp] = React.useState(false);
  React.useEffect(() => { try { setInApp(inAppBrowser(navigator.userAgent)); } catch { /* leave the plain button */ } }, []);
  const code = typeof window === "undefined" ? "" : new URLSearchParams(location.hash.split("?")[1] ?? "").get("google") ?? "";
  // sweep t981u: a session that ended while the app was open lands here; say so once instead of a bare sign-in form
  const [ended] = React.useState(() => { try { const v = intent !== "signup" && sessionStorage.getItem("session-ended") === "1"; if (v) sessionStorage.removeItem("session-ended"); return v; } catch { return false; } });
  return (
    <>
      {ended && <Alert tone="info"><span data-testid="session-ended">Your session ended, so you were signed out. Sign in again to carry on; anything you saved is still here.</span></Alert>}
      {code && <Alert tone={code === "no_account" ? "info" : "bad"}>{GOOGLE_MSG[code] ?? GOOGLE_MSG.failed}</Alert>}
      {on && (
        <div className="grid gap-2" data-testid="google-signin">
          <a href={`/api/auth/google/start?intent=${intent}`}
            className="inline-flex h-11 w-full items-center justify-center gap-2.5 rounded-[12px] bg-white text-[15px] font-medium text-[#1f1f1f] ring-1 ring-black/15 hover:bg-black/[0.03] focus-visible:outline-2 focus-visible:outline-offset-2">
            <svg aria-hidden width="18" height="18" viewBox="0 0 48 48"><path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z"/><path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/><path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z"/><path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z"/></svg>
            Continue with Google
          </a>
          {inApp && <p role="note" data-testid="google-inapp" className="rounded-[10px] bg-[var(--primary-soft)] px-3 py-2 text-[13px] leading-snug">Open in Safari/Chrome to use Google sign-in. Google blocks sign-in inside app browsers like this one; tap the menu (··· or the share icon) and choose "Open in browser". Signing in with your email works here.</p>}
          {intent === "signup" && <p className="text-center text-[12.5px] leading-snug text-[var(--muted-foreground)]">By continuing with Google you agree to the <LegalLink to="terms">terms</LegalLink> and <LegalLink to="privacy">privacy policy</LegalLink>, and confirm you've read the <LegalLink to="ai-disclaimer">AI disclaimer</LegalLink>.</p>}
          <p className="flex items-center gap-3 text-[12.5px] text-[var(--muted-foreground)]"><span className="h-px flex-1 bg-black/10" />or with your email<span className="h-px flex-1 bg-black/10" /></p>
        </div>
      )}
    </>
  );
}

function SignIn({ connectCrm }: { connectCrm: boolean }) {
  const [u, setU] = React.useState(""); const [pw, setPw] = React.useState(""); const [remember, setRemember] = React.useState(true);
  const [code, setCode] = React.useState(""); const [ask, setAsk] = React.useState(false);   // master e3: two-factor sign-in
  const s = useSubmit();
  React.useEffect(() => { if (s.err.includes("6-digit code")) setAsk(true); }, [s.err]);
  return (
    <form className="grid gap-4" aria-label="Sign in" onSubmit={(e) => { e.preventDefault();
      if (!u.trim() || !pw) return s.setErr("Enter your email or username and your password.");
      s.run(async () => {
        await post("/api/auth/login", { username: u.trim(), password: pw, remember, ...(ask ? { code: code.trim() } : {}) });
        if (connectCrm) location.replace("/oauth/crm/start?area=ghl_full");
        else enter();
      }); }}>
      {connectCrm && <Alert tone="info"><span data-testid="crm-signin">Sign in as the workspace owner to connect your CRM. Choose the sub-account for this workspace. Platform tests must use an approved sandbox.</span></Alert>}
      {connectCrm ? <GoogleButton intent="signin-crm" /> : <GoogleButton intent="signin" />}
      {s.err && <Alert>{s.err === "Wrong username or password" ? "That email or username and password don't match. Check for typos, or reset your password." : s.err}</Alert>}
      <Field id="si-user" label="Email or username"><TextInput id="si-user" value={u} onChange={(e) => setU(e.target.value)} autoComplete="username" autoCapitalize="none" spellCheck={false} inputMode="email" required autoFocus /></Field>
      <Field id="si-pw" label="Password"><Password id="si-pw" value={pw} onChange={setPw} autoComplete="current-password" /></Field>
      {ask && <Field id="si-code" label="Authenticator code"><TextInput id="si-code" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" inputMode="numeric" placeholder="6-digit code or a recovery code" autoFocus /></Field>}
      <div className="flex items-center justify-between">
        <label className="inline-flex items-center gap-2 text-[14px]"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} className="size-4 accent-[var(--ink)]" />Keep me signed in</label>
        <Btn type="button" kind="link" onClick={() => go("reset")}>Forgot password?</Btn>
      </div>
      <Btn type="submit" disabled={s.busy} className="mt-1 w-full">{s.busy ? "Signing in…" : "Sign in"}</Btn>
      <p className="text-center text-[14px] text-[var(--muted-foreground)]">New here? <Btn type="button" kind="link" onClick={() => go("signup")}>Create your account</Btn></p>
      <p className="text-center text-[12.5px] text-[var(--muted-foreground)]">Sign in with your password. Forgotten it? Reset it with an email link or your recovery code.</p>
    </form>
  );
}

/* ------------------------------------------------------------------ email-first flow (P18 backend, P47 door): start -> "check your email" -> link -> verify */
type MailHint = { from_name: string; from_address?: string; subject: string };
type Started = { ok?: boolean; capped?: boolean; blocked?: boolean; retry?: boolean; message: string; expires_minutes?: number; dev_only?: boolean; dev_note?: string; dev_link?: string; mail_hint?: MailHint };
/** The same honest copy whether or not the address could be used (the server answers neutrally). The dev link renders only
    when the server says it is on the DEV transport. */
function CheckMail({ started: first, kind, email, onAgain }: { started: Started; kind: "signup" | "reset"; email: string; onAgain: () => void }) {
  const box = React.useRef<HTMLDivElement>(null);
  const [started, setStarted] = React.useState(first); const [sent, setSent] = React.useState(false);
  const s = useSubmit();
  React.useEffect(() => { box.current?.focus(); }, []);
  /* master I-1: "Resend the email" issues a fresh link; the earlier one then says it was replaced */
  const [wait, setWait] = React.useState(60);   // F-010: Resend unlocks after 60 s, with a countdown
  React.useEffect(() => { if (wait <= 0) return; const t = window.setTimeout(() => setWait((w) => w - 1), 1000); return () => window.clearTimeout(t); }, [wait]);
  const resend = () => s.run(async () => {
    setStarted(await post<Started>(kind === "signup" ? "/api/signup/resend" : "/api/auth/reset/start", { email })); setSent(true); setWait(60); });
  const bounced = started.ok === false && !started.blocked && !started.retry;
  const canResend = !bounced && !started.capped && !started.blocked && !started.retry;
  return (
    <div ref={box} tabIndex={-1} role="status" aria-label="Check your email" className="grid gap-4 outline-none" data-testid="check-mail">
      {kind === "signup" && <StepBar n={2} />}
      {started.blocked ? <Alert>Use a different email</Alert> : started.retry ? <Alert>Try again in a minute</Alert> : started.capped ? <Alert>Too many requests for now</Alert> : bounced ? <Alert>We couldn't deliver the email</Alert> : <Alert tone="ok">{sent ? "We sent a fresh link" : "Check your email"}</Alert>}
      <p className="text-[15px] leading-relaxed">{started.message}</p>
      {started.mail_hint && !started.capped && !started.blocked && !started.retry && !bounced && (   /* F-5: the same sender and subject the email carries */
        <p className="text-[14px] leading-relaxed" data-testid="mail-hint">Look for an email from <strong>{started.mail_hint.from_name}</strong>{started.mail_hint.from_address ? ` (${started.mail_hint.from_address})` : ""} with
          the subject <strong>&lsquo;{started.mail_hint.subject}&rsquo;</strong>. It can take up to 2 minutes. Check spam too.</p>)}
      {s.err && <Alert>{s.err}</Alert>}
      <p className="text-[13.5px] leading-relaxed text-[var(--muted-foreground)]">
        {started.capped ? "Use the newest email we sent. Older links stop working once a newer one is sent."
          : <>Each link works once{started.expires_minutes ? ` and for about ${started.expires_minutes} minutes` : ""}. Didn't get it? Check spam and make sure the address is right.</>}
        {kind === "reset" && " If you saved a recovery code, you can use that instead."}
      </p>
      {started.dev_only && started.dev_link && (
        <p className="rounded-[10px] bg-[var(--muted)] px-3.5 py-2.5 text-[13px]" data-testid="dev-link"><strong className="mr-1 rounded-sm bg-[var(--warn)] px-1.5 py-0.5 text-[11px] uppercase tracking-wide text-white">dev only</strong>
          <span className="text-[var(--muted-foreground)]">{started.dev_note}</span> <a className="underline underline-offset-4" href={started.dev_link}>Open the link</a></p>)}
      <div className="flex flex-col gap-2 sm:flex-row">
        {canResend && <Btn type="button" disabled={s.busy || wait > 0} onClick={resend} data-testid="resend-mail">{s.busy ? "Sending…" : wait > 0 ? `Resend in 0:${String(wait).padStart(2, "0")}` : "Resend the email"}</Btn>}
        <Btn kind="ghost" type="button" onClick={onAgain}>Use a different address</Btn>
        {kind === "reset" && <Btn kind="ghost" type="button" onClick={() => go("signin")}>Back to sign in</Btn>}
      </div>
      {kind === "signup" && <p className="text-[14px] text-[var(--muted-foreground)]">Next: open the link in the email, then choose a password. Already finished on another device? <Btn type="button" kind="link" onClick={() => go("signin")}>Sign in</Btn></p>}
    </div>
  );
}

/** The emailed link lands here: one password field, the token never shows. SU- finishes sign-up; PR- sets a new password. */
function Verify({ token }: { token: string }) {
  const isReset = token.startsWith("PR-");
  const [pw, setPw] = React.useState(""); const [rc, setRc] = React.useState<RC | null>(null);
  const [touched, setTouched] = React.useState(false);
  const s = useSubmit(); const st = strength(pw);
  const dead = /expired|already used|isn't complete|different step|replaced/i.test(s.err);
  const clearToken = () => history.replaceState(null, "", location.pathname);   // the single-use token leaves the address bar
  // C-16: check the link (never consumes it) before saying the email is verified
  const [link, setLink] = React.useState<"checking" | "ok" | string>(token ? "checking" : "ok");
  React.useEffect(() => {
    if (!token) return;
    let live = true;
    post<{ ok: boolean }>("/api/auth/link/check", { token })
      .then((result) => { if (live) setLink(result.ok === true ? "ok" : "We couldn't check your link. Please open it again."); })
      .catch((e: unknown) => { if (live) setLink(e instanceof Error && e.message ? e.message : "That link has expired or was already used. Request a new one."); });
    return () => { live = false; };
  }, [token]);
  if (rc) return <Recovery rc={rc} />;
  if (token && link === "checking") return <p className="text-[15px] text-[var(--muted-foreground)]" role="status" data-testid="verify-checking">Checking your link…</p>;
  if (token && link !== "ok") return (
    <div className="grid gap-4" data-testid="verify-dead">
      <Alert>{/expired|already used/i.test(link) ? "This link has expired or was already used." : link}</Alert>
      <div className="flex flex-col gap-2 sm:flex-row"><Btn type="button" onClick={() => { clearToken(); go(isReset ? "reset" : "signup"); }}>Send me a new link</Btn><Btn kind="ghost" type="button" onClick={() => { clearToken(); go("signin"); }}>Sign in</Btn></div>
    </div>);
  if (!token) return (
    <div className="grid gap-4" data-testid="verify-missing">
      <Alert>That link isn't complete. Open the link from the email again, or ask for a new one.</Alert>
      <div className="flex flex-col gap-2 sm:flex-row"><Btn type="button" onClick={() => go("signup")}>Create your account</Btn><Btn kind="ghost" type="button" onClick={() => go("reset")}>Reset your password</Btn></div>
    </div>);
  return (
    <form className="grid gap-4" aria-label={isReset ? "Choose a new password" : "Finish creating your account"} aria-busy={s.busy} noValidate data-testid="verify-form" onSubmit={(e) => { e.preventDefault(); setTouched(true);
      if (!st.ok) return s.setErr(st.label);
      s.run(async () => {
        const r = await post<RC>(isReset ? "/api/auth/reset/verify" : "/api/signup/verify", { token, password: pw });
        clearToken();
        if (r.recovery_code) setRc(r); else enter();
      }); }}>
      {!isReset && <StepBar n={3} />}
      {s.err && <Alert>{s.err}{dead && <> <Btn type="button" kind="link" onClick={() => { clearToken(); go(isReset ? "reset" : "signup"); }}>Ask for a new link</Btn></>}</Alert>}
      <p className="text-[15px] leading-relaxed">{isReset ? "Choose a new password. Every other device is signed out once it's changed." : "Your email is verified. Choose a password to finish your account and open your own private workspace. Nothing is charged."}</p>
      <Field id="vf-pw" label={isReset ? "New password" : "Create a password"} error={touched && !st.ok ? st.label : undefined} hint={<span className={st.ok ? "text-[var(--ok)]" : undefined}>{st.label}</span>}>
        <Password id="vf-pw" value={pw} onChange={setPw} autoComplete="new-password" />
      </Field>
      <Btn type="submit" disabled={s.busy} className="w-full">{s.busy ? "Saving…" : isReset ? "Change password and sign in" : "Create my workspace"}</Btn>
      <p className="text-center text-[14px]"><Btn type="button" kind="link" onClick={() => { clearToken(); go("signin"); }}>Cancel and go to sign in</Btn></p>
    </form>
  );
}

type RC = { recovery_code?: string; recovery_note?: string; signed_in?: boolean };
function Recovery({ rc }: { rc: RC }) {
  const [copied, setCopied] = React.useState(false); const [saved, setSaved] = React.useState(false);
  const code = rc.recovery_code ?? "";
  const download = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([`Your recovery code: ${code}\n\nUse it with your username to reset your password if you forget it. Keep it private.\n`], { type: "text/plain" }));
    a.download = "recovery-code.txt"; a.click();
  };
  const box = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => { box.current?.focus(); }, []);
  React.useEffect(() => {
    if (!code || saved) return;
    const on = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", on);
    return () => window.removeEventListener("beforeunload", on);
  }, [code, saved]);
  const copy = () => {
    const done = () => { setCopied(true); window.setTimeout(() => setCopied(false), 2000); };
    if (navigator.clipboard?.writeText) navigator.clipboard.writeText(code).then(done).catch(() => undefined);
  };
  return (
    <section ref={box} tabIndex={-1} aria-labelledby="rc-title" className="grid gap-4 outline-none" data-testid="recovery">
      <Alert tone="ok"><span id="rc-title">{rc.signed_in === false ? "Password changed. One last thing, then sign in with your new password and your authenticator code." : "You're in. One last thing before you start."}</span></Alert>
      <p className="text-[15px] leading-relaxed">{rc.recovery_note || <>Save this <strong>recovery code</strong>. It's how you reset your password yourself. We show it only once. Reloading this page loses it.</>}</p>
      <code data-testid="recovery-code" className="select-all break-all rounded-[10px] bg-[var(--popover)] px-4 py-3.5 text-center font-mono text-[17px] font-semibold tracking-wide ring-1 ring-[var(--border)]">{code}</code>
      <div className="grid grid-cols-2 gap-2">
        <Btn kind="ghost" type="button" data-testid="recovery-copy" onClick={copy}>{copied ? "Copied" : "Copy recovery code"}</Btn>
        <Btn kind="ghost" type="button" onClick={download}>Download</Btn>
      </div>
      <p role="status" className="min-h-[1.25rem] text-[13px] text-[var(--ok)]" aria-live="polite">{copied ? "Copied" : ""}</p>
      <label className="inline-flex items-center gap-2 text-[14px]"><input data-testid="recovery-saved" type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} className="size-4 accent-[var(--ink)]" />I've saved my recovery code</label>
      <Btn type="button" data-testid="recovery-continue" disabled={!saved} onClick={rc.signed_in === false ? () => go("signin") : () => { location.assign("/membership"); }} className="w-full">{rc.signed_in === false ? "Go to sign in" : "Continue"}</Btn>
    </section>
  );
}

function NewAccountFields({ name, setName, email, setEmail, pw, setPw, errs }: { name: string; setName: (v: string) => void; email: string; setEmail: (v: string) => void; pw: string; setPw: (v: string) => void; errs: Record<string, string> }) {
  const st = strength(pw);
  return (
    <>
      <Field id="nu-name" label="Your name" error={errs.name}><TextInput id="nu-name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" required maxLength={80} /></Field>
      <Field id="nu-email" label="Email" hint="You'll sign in with this." error={errs.email}>
        <TextInput id="nu-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" autoCapitalize="none" spellCheck={false} required maxLength={120} />
      </Field>
      <Field id="nu-pw" label="Create a password" error={errs.pw} hint={<span className={st.ok ? "text-[var(--ok)]" : undefined}>{st.label}</span>}>
        <Password id="nu-pw" value={pw} onChange={setPw} autoComplete="new-password" />
      </Field>
    </>
  );
}
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
function validateNew(name: string, email: string, pw: string) {
  const e: Record<string, string> = {};
  if (!name.trim()) e.name = "Enter your name.";
  if (!EMAIL.test(email.trim())) e.email = "Enter a valid email address.";
  if (!strength(pw).ok) e.pw = strength(pw).label;
  return e;
}

function SignUp({ invite }: { invite: string }) {
  const unavailable = React.useContext(MailUnavailable);
  const [code, setCode] = React.useState(invite); const [editCode, setEditCode] = React.useState(!invite);
  const [useInvite, setUseInvite] = React.useState(!!invite);   // "Have an invite code?" path; email-first is the default
  const [name, setName] = React.useState(""); const [email, setEmail] = React.useState(""); const [pw, setPw] = React.useState(""); const [business, setBusiness] = React.useState("");
  const [terms, setTerms] = React.useState(false); const [errs, setErrs] = React.useState<Record<string, string>>({});
  const [rc, setRc] = React.useState<RC | null>(null); const [started, setStarted] = React.useState<Started | null>(null);
  const s = useSubmit();
  if (rc) return <Recovery rc={rc} />;
  if (started) return <CheckMail started={started} kind="signup" email={email.trim()} onAgain={() => { setStarted(null); s.setErr(""); }} />;
  if (!useInvite) return (
    <>
    {unavailable && <CodeOption message={unavailable} onUse={() => { s.setErr(""); setErrs({}); setUseInvite(true); }} />}
    <StepBar n={1} />
    <form className="flex flex-col gap-4" aria-label="Create your account" aria-busy={s.busy} noValidate data-testid="signup-email" onSubmit={(e) => { e.preventDefault();
      /* F-3: read what is in the fields at submit time (a keystroke or autofill in the same tick as the click must not be lost) */
      const fd = new FormData(e.currentTarget); const val = (k: string) => String(fd.get(k) ?? "").trim();
      const fName = val("display"), fEmail = val("email"), fBiz = val("business");
      setName(fName); setEmail(fEmail); setBusiness(fBiz);
      const v: Record<string, string> = {}; if (!fName) v.name = "Enter your name."; if (!EMAIL.test(fEmail)) v.email = "Enter a valid email address."; if (!terms) v.terms = "Please accept the terms to continue.";
      setErrs(v); if (Object.keys(v).length) return;
      s.run(async () => { setStarted(await post<Started>("/api/signup/start", { email: fEmail, display: fName, business: fBiz || undefined, accept_terms: true })); }); }}>
      <GoogleButton intent="signup" />
      {s.err && <Alert>{s.err}</Alert>}
      <Field id="su-name" label="Your name" error={errs.name}><TextInput id="su-name" name="display" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" required maxLength={80} autoFocus aria-invalid={!!errs.name} aria-describedby={errs.name ? "su-name-err" : undefined} /></Field>
      <Field id="su-email" label="Email" hint="Use this email to sign in." error={errs.email}>
        <TextInput id="su-email" name="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" autoCapitalize="none" spellCheck={false} inputMode="email" required maxLength={120} aria-invalid={!!errs.email} aria-describedby={errs.email ? "su-email-err" : "su-email-hint"} />
      </Field>
      <Field id="su-biz" label="Business name (optional)" hint={`${business.length}/80`}><TextInput id="su-biz" name="business" value={business} onChange={(e) => setBusiness(e.target.value)} autoComplete="organization" maxLength={80} aria-describedby="su-biz-hint" /></Field>
      <div className="grid gap-1">
        <label className="inline-flex items-start gap-2.5 text-[14px] leading-snug"><input type="checkbox" checked={terms} onChange={(e) => setTerms(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-[var(--ink)]" aria-invalid={!!errs.terms} aria-describedby={errs.terms ? "su-terms-err" : undefined} />
          <span>I agree to the <LegalLink to="terms">terms</LegalLink> and <LegalLink to="privacy">privacy policy</LegalLink>, and I've read the <LegalLink to="ai-disclaimer">AI disclaimer</LegalLink>.</span></label>
        {errs.terms && <p id="su-terms-err" role="alert" className="text-[13px] text-[var(--bad)]">{errs.terms}</p>}
      </div>
      <Btn type="submit" disabled={s.busy} className="w-full shrink-0">{s.busy ? "Sending…" : "Email me a link"}</Btn>
      {!unavailable && <>
        <p className="text-center text-[13.5px] text-[var(--muted-foreground)]" data-testid="signup-next">Next: we'll email you a link, then you'll choose a password.</p>
        <p className="text-center text-[14px] text-[var(--muted-foreground)]"><Btn type="button" kind="link" onClick={() => { s.setErr(""); setErrs({}); setUseInvite(true); }}>Have an invite code?</Btn></p>
      </>}
      <p className="text-center text-[14px] text-[var(--muted-foreground)]">Already have an account? <Btn type="button" kind="link" onClick={() => go("signin")}>Sign in</Btn></p>
      <p className="text-center text-[14px] text-[var(--muted-foreground)]">Joining someone's team? <Btn type="button" kind="link" onClick={() => go("join")}>Use a join code</Btn> · Not ready? <Btn type="button" kind="link" onClick={() => go("request")}>Join the waitlist</Btn></p>
    </form>
    </>
  );
  return (
    <form className="flex flex-col gap-4" aria-label="Create your account with an invite code" aria-busy={s.busy} noValidate data-testid="signup-invite" onSubmit={(e) => { e.preventDefault();
      const v = validateNew(name, email, pw); if (!code.trim()) v.code = "Enter your invite or community code."; if (!terms) v.terms = "Please accept the terms to continue.";
      setErrs(v); if (Object.keys(v).length) return;
      s.run(async () => { const r = await post<RC>("/api/signup", { invite: code.trim(), display: name.trim(), email: email.trim(), password: pw, accept_terms: true }); if (r.recovery_code) setRc(r); else enter(); }); }}>
      {s.err && <Alert>{s.err}</Alert>}
      {editCode ? (
        <Field id="su-code" label="Invite or community code" error={errs.code}><TextInput id="su-code" value={code} onChange={(e) => setCode(e.target.value)} autoCapitalize="characters" spellCheck={false} autoComplete="off" required autoFocus /></Field>
      ) : (
        <div className="flex items-center justify-between rounded-[10px] bg-[var(--primary-soft)] px-3.5 py-2.5 text-[14px]">
          <span>Invite code applied</span><Btn type="button" kind="link" onClick={() => setEditCode(true)}>Change</Btn>
        </div>
      )}
      <NewAccountFields {...{ name, setName, email, setEmail, pw, setPw, errs }} />
      <div className="grid gap-1">
        <label className="inline-flex items-start gap-2.5 text-[14px] leading-snug"><input type="checkbox" checked={terms} onChange={(e) => setTerms(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-[var(--ink)]" />
          <span>I agree to the <LegalLink to="terms">terms</LegalLink> and <LegalLink to="privacy">privacy policy</LegalLink>, and I've read the <LegalLink to="ai-disclaimer">AI disclaimer</LegalLink>.</span></label>
        {errs.terms && <p className="text-[13px] text-[var(--bad)]">{errs.terms}</p>}
      </div>
      <Btn type="submit" disabled={s.busy} className="w-full shrink-0">{s.busy ? "Creating your account…" : "Create account"}</Btn>
      <p className="text-center text-[14px] text-[var(--muted-foreground)]"><Btn type="button" kind="link" onClick={() => { s.setErr(""); setErrs({}); setUseInvite(false); }}>No code? Sign up with your email</Btn></p>
      <p className="text-center text-[14px] text-[var(--muted-foreground)]">Already have an account? <Btn type="button" kind="link" onClick={() => go("signin")}>Sign in</Btn></p>
      <p className="text-center text-[14px] text-[var(--muted-foreground)]">Joining someone's team? <Btn type="button" kind="link" onClick={() => go("join")}>Use a join code</Btn> · Not ready? <Btn type="button" kind="link" onClick={() => go("request")}>Join the waitlist</Btn></p>
    </form>
  );
}

function Join({ code: initial }: { code: string }) {
  const [code, setCode] = React.useState(initial);
  const [name, setName] = React.useState(""); const [email, setEmail] = React.useState(""); const [pw, setPw] = React.useState("");
  const [errs, setErrs] = React.useState<Record<string, string>>({}); const [rc, setRc] = React.useState<RC | null>(null);
  const [terms, setTerms] = React.useState(false);
  const s = useSubmit();
  if (rc) return <Recovery rc={rc} />;
  return (
    <form className="flex flex-col gap-4" aria-label="Join your team" noValidate onSubmit={(e) => { e.preventDefault();
      const v = validateNew(name, email, pw); if (!code.trim()) v.code = "Enter the join code from your workspace owner."; if (!terms) v.terms = "Please accept the terms to continue.";
      setErrs(v); if (Object.keys(v).length) return;
      s.run(async () => { const r = await post<RC>("/api/join", { code: code.trim(), display: name.trim(), email: email.trim(), password: pw, accept_terms: true }); if (r.recovery_code) setRc(r); else enter(); }); }}>
      {s.err && <Alert>{s.err}</Alert>}
      <Field id="jn-code" label="Join code" error={errs.code}><TextInput id="jn-code" value={code} onChange={(e) => setCode(e.target.value)} spellCheck={false} autoComplete="off" required autoFocus={!initial} /></Field>
      <NewAccountFields {...{ name, setName, email, setEmail, pw, setPw, errs }} />
      <div className="grid gap-1">
        <label className="inline-flex items-start gap-2.5 text-[14px] leading-snug"><input type="checkbox" checked={terms} onChange={(e) => setTerms(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-[var(--ink)]" aria-invalid={!!errs.terms} aria-describedby={errs.terms ? "jn-terms-err" : undefined} />
          <span>I agree to the <LegalLink to="terms">terms</LegalLink> and <LegalLink to="privacy">privacy policy</LegalLink>, and I've read the <LegalLink to="ai-disclaimer">AI disclaimer</LegalLink>.</span></label>
        {errs.terms && <p id="jn-terms-err" role="alert" className="text-[13px] text-[var(--bad)]">{errs.terms}</p>}
      </div>
      <Btn type="submit" disabled={s.busy} className="w-full shrink-0">{s.busy ? "Joining…" : "Join team"}</Btn>
      <p className="text-center text-[14px] text-[var(--muted-foreground)]">Already have an account? <Btn type="button" kind="link" onClick={() => go("signin")}>Sign in</Btn></p>
    </form>
  );
}

function Reset() {
  const unavailable = React.useContext(MailUnavailable);
  const [u, setU] = React.useState(""); const [code, setCode] = React.useState(""); const [pw, setPw] = React.useState(""); const [email, setEmail] = React.useState("");
  const [useCode, setUseCode] = React.useState(false);   // reset with a recovery / team code instead of an emailed link
  const [rc, setRc] = React.useState<RC | null>(null); const [started, setStarted] = React.useState<Started | null>(null);
  const s = useSubmit(); const st = strength(pw);
  if (rc) return <Recovery rc={rc} />;
  if (started) return <CheckMail started={started} kind="reset" email={email.trim()} onAgain={() => { setStarted(null); s.setErr(""); }} />;
  const switchToCode = () => {
    s.setErr("");
    if (!u && email.trim()) setU(email.trim());
    setUseCode(true);
  };
  if (!useCode) return (
    <form className="grid gap-4" aria-label="Reset your password by email" aria-busy={s.busy} noValidate data-testid="reset-email" onSubmit={(e) => { e.preventDefault();
      if (!EMAIL.test(email.trim())) return s.setErr("Enter the email address you sign in with.");
      s.run(async () => { setStarted(await post<Started>("/api/auth/reset/start", { email: email.trim() })); }); }}>
      {s.err && <Alert>{s.err}</Alert>}
      {unavailable && <CodeOption message={unavailable} reset onUse={switchToCode} />}
      <Field id="rs-email" label="Email" hint="The address you sign in with. The link works once and for about an hour."><TextInput id="rs-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" autoCapitalize="none" spellCheck={false} inputMode="email" required autoFocus aria-describedby="rs-email-hint" /></Field>
      <Btn type="submit" disabled={s.busy} className="w-full">{s.busy ? "Sending…" : "Email me a reset link"}</Btn>
      {!unavailable && <p className="text-center text-[14px] text-[var(--muted-foreground)]"><Btn type="button" kind="link" onClick={switchToCode}>Use a recovery or reset code instead</Btn></p>}
      <p className="text-center text-[14px]"><Btn type="button" kind="link" onClick={() => go("signin")}>Back to sign in</Btn></p>
    </form>
  );
  return (
    <form className="grid gap-4" aria-label="Reset your password with a code" aria-busy={s.busy} data-testid="reset-code" onSubmit={(e) => { e.preventDefault();
      if (!u.trim() || !code.trim()) return s.setErr("Enter your email or username and your recovery code.");
      if (!st.ok) return s.setErr(st.label);
      s.run(async () => { const r = await post<RC>("/api/auth/reset", { username: u.trim(), code: code.trim(), password: pw }); if (r.recovery_code) setRc(r); else enter(); }); }}>
      {s.err && <Alert>{s.err}</Alert>}
      <Field id="rs-user" label="Email or username"><TextInput id="rs-user" value={u} onChange={(e) => setU(e.target.value)} autoComplete="username" autoCapitalize="none" spellCheck={false} required autoFocus /></Field>
      <Field id="rs-code" label="Recovery or reset code" hint="Use the RC- code saved at sign-up or a one-time RESET- code from your team."><TextInput id="rs-code" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" spellCheck={false} required /></Field>
      <Field id="rs-pw" label="New password" hint={<span className={st.ok ? "text-[var(--ok)]" : undefined}>{st.label}</span>}><Password id="rs-pw" value={pw} onChange={setPw} autoComplete="new-password" /></Field>
      <Btn type="submit" disabled={s.busy} className="w-full">{s.busy ? "Saving…" : "Set new password"}</Btn>
      <p className="text-center text-[14px] text-[var(--muted-foreground)]"><Btn type="button" kind="link" onClick={() => { s.setErr(""); setUseCode(false); }}>Email me a link instead</Btn></p>
      <p className="text-center text-[12.5px] text-[var(--muted-foreground)]">Lost your code? Ask your team for a one-time reset code.</p>
      <p className="text-center text-[14px]"><Btn type="button" kind="link" onClick={() => go("signin")}>Back to sign in</Btn></p>
    </form>
  );
}

function Waitlist() {
  const [name, setName] = React.useState(""); const [email, setEmail] = React.useState(""); const [business, setBusiness] = React.useState("");
  const [done, setDone] = React.useState(""); const s = useSubmit();
  if (done) return <div className="grid gap-4"><Alert tone="ok">{done}</Alert><Btn kind="ghost" onClick={() => go("home")}>Back to the home page</Btn></div>;
  return (
    <form className="grid gap-4" aria-label="Join the waitlist" aria-busy={s.busy} onSubmit={(e) => { e.preventDefault();
      if (!name.trim() || !EMAIL.test(email.trim())) return s.setErr("Enter your name and a valid email address.");
      s.run(async () => { const result = await post("/api/signup/request", { name: name.trim(), email: email.trim(), business: business.trim() });
        if (result.ok !== true) throw new DoorError("We couldn't confirm your waitlist request. Please try again.");
        setDone("You're on the list. Your details are saved for the team to review; this form sends no automatic email, so the team will contact you directly."); }); }}>
      {s.err && <Alert>{s.err}</Alert>}
      <Field id="wl-name" label="Your name"><TextInput id="wl-name" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" required autoFocus /></Field>
      <Field id="wl-email" label="Email"><TextInput id="wl-email" maxLength={120} type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required /></Field>
      <Field id="wl-biz" label="What do you sell? (optional)"><TextInput id="wl-biz" value={business} onChange={(e) => setBusiness(e.target.value)} placeholder="e.g. 12-week fitness coaching" maxLength={120} /></Field>
      <Btn type="submit" disabled={s.busy} className="w-full">{s.busy ? "Saving…" : "Join the waitlist"}</Btn>
      <p className="text-center text-[14px] text-[var(--muted-foreground)]">Ready now? <Btn type="button" kind="link" onClick={() => go("signup")}>Create your account</Btn></p>
    </form>
  );
}
