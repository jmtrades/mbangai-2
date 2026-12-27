/* Buyer workspace building blocks shared by the sign-in door, the setup wizard and the Knowledge/Team screens.
   Built only from the existing ui/form components (UI frozen at ca9faca; no new visual language). */
import * as React from "react";
import { api, send, fileToB64 } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Empty, ErrorBox } from "@/components/ui";
import { Field, Input, Select, Tabs, TextArea } from "@/components/form";
import { AI_DISCLOSURE, HELP } from "@/lib/docs";
import { when } from "@/lib/format";

/* ------------------------------------------------------------ knowledge */
export interface KbDoc { name: string; title: string; words: number; added: number; preview: string }
export interface KbList { docs: KbDoc[]; links: { url: string; title: string; added: number; status: string }[]; limit: number; note: string }

export function KnowledgeAdd({ onDone, readOnly }: { onDone: () => void; readOnly?: boolean }) {
  const [tab, setTab] = React.useState<"text" | "file" | "link">("text");
  const [title, setTitle] = React.useState(""); const [text, setText] = React.useState(""); const [url, setUrl] = React.useState("");
  const [file, setFile] = React.useState<File | null>(null);
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<unknown>(); const [ok, setOk] = React.useState("");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); if (readOnly || (tab === "text" ? !text.trim() : tab === "file" ? !file : !url.trim())) return;
    setErr(undefined); setOk(""); setBusy(true);
    try {
      if (tab === "text") { const r = await api<{ words: number }>("/api/tenant/kb/text", { title, text }); setOk(`Added (${r.words} words). It's searchable now.`); setTitle(""); setText(""); }
      else if (tab === "file") { if (!file) throw new Error("Choose a file first"); const r = await api<{ words: number }>("/api/tenant/kb/upload", { name: file.name, b64: await fileToB64(file) }); setOk(`Added ${file.name} (${r.words} words).`); setFile(null); }
      else { const r = await api<{ saved_link_only?: boolean }>("/api/tenant/kb/link", { url, title, text }); setOk(r.saved_link_only ? "Link saved as a reminder. Paste the page text to use it in answers." : "Added the link and its text."); setUrl(""); setTitle(""); setText(""); }
      onDone();
    } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={submit} className="grid gap-3" aria-label="Add knowledge">
      <Tabs value={tab} onChange={setTab} items={[["text", "Paste text"], ["file", "Upload a file"], ["link", "Save a link"]]} />
      {tab !== "file" && <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Our offer and pricing" maxLength={80} /></Field>}
      {tab === "link" && <Field label="Link" hint="Saving a link does not read the page. Paste the page text or transcript below to use it in answers."><Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" /></Field>}
      {tab !== "file" && <Field label={tab === "link" ? "Page text or transcript (optional)" : "Text"} hint="FAQs, scripts, call transcripts or notes."><TextArea rows={6} value={text} onChange={(e) => setText(e.target.value)} /></Field>}
      {tab === "file" && <Field label="File" hint=".txt .md .pdf .docx .srt .vtt .csv .html, up to 10 MB"><Input type="file" accept=".txt,.md,.pdf,.docx,.srt,.vtt,.csv,.html,.htm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></Field>}
      <div className="flex items-center gap-3"><Button type="submit" variant="primary" disabled={busy || readOnly || (tab === "text" ? !text.trim() : tab === "file" ? !file : !url.trim())}>{busy ? "Adding…" : "Add to knowledge"}</Button>{readOnly && <span className="text-[12.5px] text-muted-foreground">The sample workspace is read-only here.</span>}</div>
      {ok && <p role="status" className="text-[13px] text-ok">{ok}</p>}
      {err !== undefined && <ErrorBox error={err} />}
    </form>
  );
}

export function DocList({ kb, canDelete, onChange }: { kb: KbList; canDelete: boolean; onChange: (k: KbList) => void }) {
  const [err, setErr] = React.useState<unknown>();
  const del = async (d: KbDoc) => { if (!confirm(`Remove "${d.title}" from your knowledge?`)) return; try { onChange(await send<KbList>("DELETE", `/api/tenant/kb/${encodeURIComponent(d.name)}`)); } catch (e) { setErr(e); } };
  if (!kb.docs.length && !kb.links.length) return <Empty title="No knowledge yet" hint="Add your offer, FAQs, scripts or call transcripts. Until then the assistant answers from general guidance and says so." art />;
  return (
    <div className="grid gap-2">
      {err !== undefined && <ErrorBox error={err} />}
      <ul className="grid gap-2">{kb.docs.map((d) => (
        <li key={d.name} className="border-t border-rule py-3">
          <div className="flex flex-wrap items-center justify-between gap-2"><span className="text-[13px] font-medium">{d.title}</span>
            <span className="flex items-center gap-2"><Badge>{d.words.toLocaleString("en-GB")} words</Badge><span className="text-[12px] text-muted-foreground">{when(d.added)}</span>{canDelete && <Button size="sm" variant="ghost" onClick={() => del(d)}>Remove</Button>}</span></div>
          <p className="mt-1 line-clamp-2 text-[12.5px] text-muted-foreground">{d.preview.replace(/^#.*\n+/, "")}</p>
        </li>))}</ul>
      {kb.links.length > 0 && <ul className="grid gap-2">{kb.links.map((l) => <li key={l.url + l.added} className="border-t border-rule py-3 text-[12.5px]"><span className="font-medium">{l.title}</span> <Badge tone="warn">link only</Badge><span className="block text-muted-foreground">{l.status}</span></li>)}</ul>}
    </div>
  );
}

/* ------------------------------------------------------------ team */
const TEAM_ROLES = [["coach", "Coach"], ["setter", "Setter"], ["closer", "Closer"], ["student", "Student"]] as const;
export function InviteForm({ onDone, readOnly }: { onDone: () => void; readOnly?: boolean }) {
  const [role, setRole] = React.useState("student"); const [display, setDisplay] = React.useState(""); const [email, setEmail] = React.useState("");
  const [code, setCode] = React.useState<{ code: string; how: string; role: string } | null>(null); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  const go = async (e: React.FormEvent) => { e.preventDefault(); setErr(undefined); setBusy(true);
    try { const r = await api<{ code: string; how: string; role: string }>("/api/tenant/team/invite", { role, display, email }); setCode(r); setDisplay(""); setEmail(""); onDone(); } catch (x) { setErr(x); } finally { setBusy(false); } };
  return (
    <form onSubmit={go} className="grid gap-3" aria-label="Invite someone">
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Role"><Select value={role} onChange={(e) => setRole(e.target.value)}>{TEAM_ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
        <Field label="Their name"><Input value={display} onChange={(e) => setDisplay(e.target.value)} placeholder="e.g. Sam Lee" /></Field>
        <Field label="Email (for your records)" hint="Nothing is emailed."><Input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="optional" /></Field>
      </div>
      <div><Button type="submit" variant="primary" disabled={busy || readOnly}>{busy ? "Creating…" : "Create join code"}</Button>{readOnly && <span className="ml-3 text-[12.5px] text-muted-foreground">The sample workspace is read-only here.</span>}</div>
      {code && <div role="status" className="border-l-2 border-rule pl-4 py-3">
        <p className="text-[12.5px] text-muted-foreground">One-time join code for a {code.role}, shown only now:</p>
        <p className="mt-1 flex flex-wrap items-center gap-2"><code data-testid="join-code" className="rounded-[8px] bg-muted px-2 py-1 text-[13px]">{code.code}</code><Button size="sm" type="button" onClick={() => navigator.clipboard?.writeText(code.code)}>Copy</Button></p>
        <p className="mt-2 text-[12.5px] text-muted-foreground">{code.how}</p></div>}
      {err !== undefined && <ErrorBox error={err} />}
    </form>
  );
}

/* ------------------------------------------------------------ public door (signed-out) */
type DoorTab = "signin" | "signup" | "join" | "request" | "sample" | "reset";
const ctl = "h-11 rounded-[10px] bg-card px-3.5 text-[15px] tracking-[-0.01em] shadow-[var(--shadow-sm)] ring-1 ring-border outline-none focus:ring-2 focus:ring-ring";

function Account({ v, set }: { v: Record<string, string>; set: (k: string, x: string) => void }) {
  return <>
    <input aria-label="Your name" className={ctl} value={v.display ?? ""} onChange={(e) => set("display", e.target.value)} placeholder="Your name" autoComplete="name" />
    <input aria-label="Choose a username" className={ctl} value={v.username ?? ""} onChange={(e) => set("username", e.target.value.toLowerCase())} placeholder="Choose a username" autoComplete="username" />
    <input aria-label="Choose a password" type="password" className={ctl} value={v.password ?? ""} onChange={(e) => set("password", e.target.value)} placeholder="Choose a password (12+ characters)" autoComplete="new-password" />
  </>;
}

/* P18: the single-use link token arrives as ?token=SU-… (sign-up) or ?token=PR-… (password reset), in the query string or after the hash. */
export function linkToken(): string {
  const q = new URLSearchParams(location.search).get("token") ?? new URLSearchParams(location.hash.split("?")[1] ?? "").get("token") ?? "";
  return /^(SU|PR)-[A-Za-z0-9_-]{20,80}$/.test(q.trim()) ? q.trim() : "";
}
type Started = { message: string; expires_minutes?: number; dev_only?: boolean; dev_note?: string; dev_link?: string; dev_token?: string };

export function BuyerDoor({ onDone, tab, setTab }: { onDone: () => void; tab: DoorTab; setTab: (t: DoorTab) => void }) {
  const [v, setV] = React.useState<Record<string, string>>(() => { const c = new URLSearchParams(location.search).get("invite"); const o: Record<string, string> = {}; if (c) o.invite = c.trim().slice(0, 80); return o; }); const set = (k: string, x: string) => setV((o) => ({ ...o, [k]: x }));
  const [terms, setTerms] = React.useState(false); const [err, setErr] = React.useState<unknown>(); const [msg, setMsg] = React.useState(""); const [busy, setBusy] = React.useState(false);
  const [rc, setRc] = React.useState<{ code: string; note: string; next: string } | null>(null); const [copied, setCopied] = React.useState(false); const [savedCode, setSavedCode] = React.useState(false);
  const [useInvite, setUseInvite] = React.useState(() => !!new URLSearchParams(location.search).get("invite"));   // "Have an invite code?" path
  const [useCode, setUseCode] = React.useState(false);                                                               // reset with a recovery code instead of a link
  const [started, setStarted] = React.useState<Started | null>(null);                                              // "check your email" state
  const [token, setToken] = React.useState(linkToken);                                                             // verify page, from the link
  React.useEffect(() => { setErr(undefined); setMsg(""); setStarted(null); }, [tab]);
  React.useEffect(() => { const on = () => setToken(linkToken()); window.addEventListener("hashchange", on); return () => window.removeEventListener("hashchange", on); }, []);
  const run = async (e: React.FormEvent, fn: () => Promise<void>) => { e.preventDefault(); setErr(undefined); setBusy(true); try { await fn(); } catch (x) { setErr(x); } finally { setBusy(false); } };
  type RC = { recovery_code?: string; recovery_note?: string };
  const keep = (r: RC, next: string) => { if (r.recovery_code) setRc({ code: r.recovery_code, note: r.recovery_note ?? "", next }); else { location.hash = next; onDone(); } };
  const signup = (e: React.FormEvent) => run(e, async () => { keep(await api<RC>("/api/signup", { invite: v.invite?.trim(), business: v.business, display: v.display, username: v.username, password: v.password, accept_terms: terms }), "/setup"); });
  const start = (e: React.FormEvent) => run(e, async () => { setStarted(await api<Started>("/api/signup/start", { email: v.email?.trim(), display: v.display, business: v.business, accept_terms: terms })); });
  const resetStart = (e: React.FormEvent) => run(e, async () => { setStarted(await api<Started>("/api/auth/reset/start", { email: v.email?.trim() })); });
  const verify = (e: React.FormEvent) => run(e, async () => {
    const isReset = token.startsWith("PR-");
    const r = await api<RC>(isReset ? "/api/auth/reset/verify" : "/api/signup/verify", { token, password: v.password });
    history.replaceState(null, "", location.pathname);   // the single-use token leaves the address bar
    keep(r, isReset ? "" : "/setup");
  });
  const join = (e: React.FormEvent) => run(e, async () => { keep(await api<RC>("/api/join", { code: v.code, display: v.display, username: v.username, password: v.password, accept_terms: terms }), ""); });
  const reset = (e: React.FormEvent) => run(e, async () => { keep(await api<RC>("/api/auth/reset", { username: v.username?.trim(), code: v.rcode?.trim(), password: v.password }), ""); });
  React.useEffect(() => {
    if (!rc || savedCode) return;
    const on = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", on);
    return () => window.removeEventListener("beforeunload", on);
  }, [rc, savedCode]);
  if (rc) return (
    <div className="mt-6 grid gap-3" role="dialog" aria-label="Save your recovery code" data-testid="recovery">
      <p className="text-[15px] font-semibold tracking-[-0.01em]">Save your recovery code</p>
      <p className="text-[13px] text-muted-foreground">{rc.note || "We show this once. Reloading this page loses it."}</p>
      <code data-testid="recovery-code" className="select-all rounded-[10px] bg-card px-3.5 py-3 text-[16px] font-semibold tracking-wide ring-1 ring-border">{rc.code}</code>
      <div className="flex flex-wrap gap-2">
        <Button data-testid="recovery-copy" onClick={() => { navigator.clipboard?.writeText(rc.code).then(() => setCopied(true), () => setCopied(false)); }}>{copied ? "Copied" : "Copy recovery code"}</Button>
      </div>
      <p role="status" className="min-h-[1.25rem] text-[13px] text-ok" aria-live="polite">{copied ? "Copied" : ""}</p>
      <label className="inline-flex items-center gap-2 text-[14px]"><input data-testid="recovery-saved" type="checkbox" checked={savedCode} onChange={(e) => setSavedCode(e.target.checked)} className="size-4" />I've saved my recovery code</label>
      <Button data-testid="recovery-continue" variant="primary" disabled={!savedCode} onClick={() => { const n = rc.next; setRc(null); location.assign(n === "/setup" ? "/membership" : (n || "/membership")); onDone(); }}>Continue</Button>
    </div>);
  const request = (e: React.FormEvent) => run(e, async () => { const r = await api<{ message: string }>("/api/signup/request", { name: v.rname, email: v.email, business: v.rbusiness, message: v.message }); setMsg(r.message); });
  const [sampleOk, setSampleOk] = React.useState(false);   // shown only when the sample workspace exists on this server
  React.useEffect(() => { fetch("/api/auth/sample", { credentials: "same-origin" }).then((r) => r.json()).then((j) => setSampleOk(!!j?.available)).catch(() => null); }, []);
  const sample = async (role: string) => { setErr(undefined); try { await api("/api/auth/sample", { role }); location.hash = ""; onDone(); } catch (x) { setErr(x); } };
  const terms_ = <label className="flex items-start gap-2 text-[12.5px] text-muted-foreground"><input type="checkbox" className="mt-0.5" checked={terms} onChange={(e) => setTerms(e.target.checked)} /><span>I agree to the <a className="underline" href="/terms" target="_blank" rel="noopener">terms</a> and <a className="underline" href="/privacy" target="_blank" rel="noopener">privacy policy</a>, and I've read the <a className="underline" href="/ai-disclaimer" target="_blank" rel="noopener">AI disclaimer</a>.</span></label>;
  const linkBtn = "text-left text-[12.5px] text-muted-foreground underline-offset-2 hover:text-foreground hover:underline";
  /* the link from the email: one password field, the token never shows */
  if (token) {
    const isReset = token.startsWith("PR-");
    return (
      <form onSubmit={verify} className="mt-6 grid gap-2.5" aria-label={isReset ? "Choose a new password" : "Finish creating your account"} aria-busy={busy}>
        <p className="text-[15px] font-semibold tracking-[-0.01em]">{isReset ? "Choose a new password" : "Your email is verified. Choose a password."}</p>
        <p className="text-[13px] text-muted-foreground">{isReset ? "Every other device will be signed out once it's changed." : "This finishes your account and opens your own private workspace. Nothing is charged."}</p>
        <label htmlFor="verify-pw" className="sr-only">{isReset ? "New password" : "Choose a password"}</label>
        <input id="verify-pw" type="password" className={ctl} value={v.password ?? ""} onChange={(e) => set("password", e.target.value)} placeholder={isReset ? "New password (10+ characters)" : "Choose a password (10+ characters)"} autoComplete="new-password" required minLength={10} autoFocus />
        <Button type="submit" variant="primary" className="h-11 text-[15px]" disabled={busy || (v.password ?? "").length < 10}>{busy ? "Saving…" : isReset ? "Change password and sign in" : "Create my workspace"}</Button>
        {err !== undefined && <ErrorBox error={err} />}
        <button type="button" className={linkBtn} onClick={() => { history.replaceState(null, "", location.pathname); setToken(""); setTab("signin"); }}>Cancel and go to sign in</button>
      </form>);
  }
  /* "check your email": the same honest copy whether or not the address could be used; the dev note appears only when the server is in dev mail mode */
  const checkMail = started && (
    <div role="status" className="mt-4 grid gap-2.5" aria-label="Check your email">
      <p className="text-[15px] font-semibold tracking-[-0.01em]">Check your email</p>
      <p className="text-[13px] text-muted-foreground">{started.message}</p>
      <p className="text-[12.5px] text-muted-foreground">Didn't get it after a few minutes? Check spam, make sure the address is right, then request a new link. Each link works once{started.expires_minutes ? ` and for ${started.expires_minutes} minutes` : ""}.</p>
      {started.dev_only && started.dev_link && <p className="rounded-[10px] bg-muted px-3 py-2 text-[12.5px]"><Badge tone="warn">dev only</Badge> <span className="text-muted-foreground">{started.dev_note}</span> <a className="underline" href={started.dev_link}>Open the link</a></p>}
      <button type="button" className={linkBtn} onClick={() => setStarted(null)}>Use a different address</button>
    </div>);
  return (
    <div className="mt-6">
      <Tabs value={tab} onChange={setTab} items={[["signin", "Sign in"], ["signup", "Create workspace"], ["join", "Join with a code"], ...(sampleOk ? [["sample", "Explore sample"] as [DoorTab, string]] : [])]} />
      {tab === "signup" && (checkMail || (!useInvite ? <form onSubmit={start} className="mt-4 grid gap-2.5" aria-label="Create your workspace" aria-busy={busy}>
        <p className="text-[13px] text-muted-foreground">Enter your email and we'll send you a link to finish. You get your own private workspace: your data and knowledge stay separate from every other customer. No card needed; nothing is charged.</p>
        <label htmlFor="su-name" className="sr-only">Your name</label>
        <input id="su-name" className={ctl} value={v.display ?? ""} onChange={(e) => set("display", e.target.value)} placeholder="Your name" autoComplete="name" required />
        <label htmlFor="su-email" className="sr-only">Email</label>
        <input id="su-email" type="email" className={ctl} value={v.email ?? ""} onChange={(e) => set("email", e.target.value)} placeholder="Email (this is how you'll sign in)" autoComplete="email" inputMode="email" required />
        <label htmlFor="su-biz" className="sr-only">Business name (optional)</label>
        <input id="su-biz" className={ctl} value={v.business ?? ""} onChange={(e) => set("business", e.target.value)} placeholder="Business name (optional)" autoComplete="organization" />
        {terms_}
        <Button type="submit" variant="primary" className="h-11 text-[15px]" disabled={busy || !terms || !(v.email ?? "").includes("@") || !(v.display ?? "").trim()}>{busy ? "Sending…" : "Email me a link"}</Button>
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          <button type="button" className={linkBtn} onClick={() => setUseInvite(true)}>Have an invite code?</button>
          <button type="button" className={linkBtn} onClick={() => setTab("request")}>Request access instead</button>
        </div>
      </form> : <form onSubmit={signup} className="mt-4 grid gap-2.5" aria-label="Create your workspace with an invite code" aria-busy={busy}>
        <p className="text-[13px] text-muted-foreground">Got an invite or community code? Use it here and your workspace opens straight away. Your data and knowledge stay separate from every other customer. No card needed; nothing is charged.</p>
        <input aria-label="Invite or community code" className={ctl} value={v.invite ?? ""} onChange={(e) => set("invite", e.target.value)} placeholder="Invite or community code" autoComplete="off" required />
        <input aria-label="Business name" className={ctl} value={v.business ?? ""} onChange={(e) => set("business", e.target.value)} placeholder="Business name" autoComplete="organization" />
        <Account v={v} set={set} />{terms_}
        <Button type="submit" variant="primary" className="h-11 text-[15px]" disabled={busy}>{busy ? "Creating…" : "Create my workspace"}</Button>
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          <button type="button" className={linkBtn} onClick={() => setUseInvite(false)}>No code? Sign up with your email</button>
          <button type="button" className={linkBtn} onClick={() => setTab("request")}>Request access</button>
        </div>
      </form>))}
      {tab === "reset" && (checkMail || (!useCode ? <form onSubmit={resetStart} className="mt-4 grid gap-2.5" aria-label="Reset your password" aria-busy={busy}>
        <p className="text-[13px] text-muted-foreground">Enter the email you sign in with and we'll send a link to choose a new password.</p>
        <label htmlFor="rs-email" className="sr-only">Email</label>
        <input id="rs-email" type="email" className={ctl} value={v.email ?? ""} onChange={(e) => set("email", e.target.value)} placeholder="Email" autoComplete="email" inputMode="email" required />
        <Button type="submit" variant="primary" className="h-11 text-[15px]" disabled={busy || !(v.email ?? "").includes("@")}>{busy ? "Sending…" : "Email me a reset link"}</Button>
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          <button type="button" className={linkBtn} onClick={() => setUseCode(true)}>Use a recovery or reset code instead</button>
          <button type="button" className={linkBtn} onClick={() => setTab("signin")}>Back to sign in</button>
        </div>
      </form> : <form onSubmit={reset} className="mt-4 grid gap-2.5" aria-label="Reset your password with a code" aria-busy={busy}>
        <p className="text-[13px] text-muted-foreground">Use the recovery code you saved when you signed up, or a one-time reset code from your workspace owner.</p>
        <input aria-label="Email or username" className={ctl} value={v.username ?? ""} onChange={(e) => set("username", e.target.value.toLowerCase())} placeholder="Email or username" autoComplete="username" required />
        <input aria-label="Recovery or reset code" className={ctl} value={v.rcode ?? ""} onChange={(e) => set("rcode", e.target.value)} placeholder="Recovery or reset code" autoComplete="one-time-code" required />
        <input aria-label="New password" type="password" className={ctl} value={v.password ?? ""} onChange={(e) => set("password", e.target.value)} placeholder="New password (10+ characters)" autoComplete="new-password" required minLength={10} />
        <Button type="submit" variant="primary" className="h-11 text-[15px]" disabled={busy}>{busy ? "Resetting…" : "Reset password and sign in"}</Button>
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          <button type="button" className={linkBtn} onClick={() => setUseCode(false)}>Email me a link instead</button>
          <button type="button" className={linkBtn} onClick={() => setTab("signin")}>Back to sign in</button>
        </div>
      </form>))}
      {tab === "join" && <form onSubmit={join} className="mt-4 grid gap-2.5" aria-label="Join a workspace">
        <p className="text-[13px] text-muted-foreground">Your coach or workspace owner gives you a one-time code. Use it to set up your own login.</p>
        <input aria-label="Join code" className={ctl} value={v.code ?? ""} onChange={(e) => set("code", e.target.value.trim())} placeholder="Join code" autoComplete="off" />
        <Account v={v} set={set} />{terms_}
        <Button type="submit" variant="primary" className="h-11 text-[15px]" disabled={busy || !terms}>{busy ? "Joining…" : "Join workspace"}</Button>
      </form>}
      {tab === "request" && <form onSubmit={request} className="mt-4 grid gap-2.5" aria-label="Request access">
        <p className="text-[13px] text-muted-foreground">Tell us about your business. If approved you'll receive an invite code. Nothing is charged.</p>
        <input aria-label="Your name" className={ctl} value={v.rname ?? ""} onChange={(e) => set("rname", e.target.value)} placeholder="Your name" />
        <input aria-label="Email" type="email" className={ctl} value={v.email ?? ""} onChange={(e) => set("email", e.target.value)} placeholder="Email" />
        <input aria-label="Business" className={ctl} value={v.rbusiness ?? ""} onChange={(e) => set("rbusiness", e.target.value)} placeholder="Business (optional)" />
        <TextArea aria-label="What do you want to use it for?" rows={3} value={v.message ?? ""} onChange={(e) => set("message", e.target.value)} placeholder="What do you want to use it for? (optional)" />
        <Button type="submit" variant="primary" className="h-11 text-[15px]" disabled={busy || !!msg}>{msg ? "Request sent" : busy ? "Sending…" : "Request access"}</Button>
        {msg && <p role="status" className="text-[13px] text-ok">{msg}</p>}
      </form>}
      {tab === "sample" && <div className="mt-4 grid gap-3" aria-label="Explore the sample workspace">
        <p className="text-[13px] text-muted-foreground">A shared sample workspace for a made-up coaching business. Every student, lead and number in it is example data: no real people, testimonials or results. Pick a role to see what they see.</p>
        <div className="grid grid-cols-2 gap-2">{[["owner", "Owner"], ["setter", "Setter"], ["coach", "Coach"], ["student", "Student"]].map(([k, l]) => <Button key={k} onClick={() => sample(k)} className="justify-start">{l} view</Button>)}</div>
      </div>}
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
    </div>
  );
}

export function PublicDoc({ page }: { page: "help" | "terms" | "privacy" }) {
  React.useEffect(() => { if (page === "terms" || page === "privacy") location.replace(`/${page}`); }, [page]);
  if (page === "terms" || page === "privacy") {
    return (
      <main className="mx-auto w-full max-w-[760px] px-6 py-12">
        <p className="text-[15px]">Opening the <a className="underline underline-offset-2" href={`/${page}`}>{page === "terms" ? "Terms of Service" : "Privacy Policy"}</a>…</p>
      </main>
    );
  }
  return (
    <main className="mx-auto w-full max-w-[760px] px-6 py-12">
      <a href="#/" className="text-[13px] text-muted-foreground underline-offset-2 hover:text-foreground hover:underline">← Back to sign in</a>
      <h1 className="mt-6 font-display text-[34px] leading-[1.1] font-semibold tracking-[-0.03em]">Help</h1>
      <Card className="mt-6"><CardHeader title="About the assistant" /><p className="text-[13.5px] leading-[1.55] text-muted-foreground">{AI_DISCLOSURE}</p></Card>
      <div className="mt-4 grid gap-4">{HELP.map((a) => <Card key={a.id}><CardHeader title={a.title} />{a.body.map((p, i) => <p key={i} className="mt-2 text-[13.5px] leading-[1.55] text-muted-foreground">{p}</p>)}</Card>)}</div>
    </main>
  );
}
export type { DoorTab };
