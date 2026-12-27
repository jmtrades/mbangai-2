import { refreshFailed } from "@/components/ActionNotice";
/* Package 39 / addendum s.9: the member's own computer beside the chat (a browser, or a Linux desktop app where the server supports
   it). Live view (needs a short-lived viewer token, re-minted before it expires), state badge, sign-in and permission requests,
   Take control, Hand back, Approve step, Cancel, and after the end: Keep for review / Delete artifacts. The student's lease token lives in sessionStorage for this tab only (a reload reconnects to the same session and gets
   a fresh lease). Browser routes are called WITHOUT an Idempotency-Key on purpose: typed text must never be fingerprinted or stored. */
import * as React from "react";
import { Check, Globe, Hand, Loader2, Monitor, MousePointerClick, Square, Trash2, Undo2, X } from "lucide-react";
import { cn } from "@/lib/utils";

const B = "/api/browser";
type Needs = { kinds: string[]; host: string; since: number; step?: number; label?: string } | null;
export type BrowserSession = {
  id: string; state: string; reason: string; why?: string; controller: "agent" | "student" | null; goal: string; start_host: string; step: number; steps: number;
  needs_you: Needs; lease_expires: number | null; terminal: boolean; result: { url: string; title: string } | null; runtime?: string; live?: boolean;
  effects?: { step: number; label: string; state: string }[]; retained_until?: number | null; artifacts?: { deleted?: boolean; shots?: number };
};
type Caps = { capabilities: Record<string, { state: string; why: string; missing?: string[] }> };
const VIEW_W = 1280, VIEW_H = 800;

const LABEL: Record<string, { text: string; tone: string }> = {
  created: { text: "Getting ready", tone: "text-muted-foreground bg-muted" },
  starting: { text: "Starting", tone: "text-muted-foreground bg-muted" },
  running: { text: "Assistant working", tone: "text-ok bg-[color-mix(in_oklab,var(--ok)_12%,transparent)]" },
  permission_required: { text: "Needs your OK", tone: "text-warn bg-[color-mix(in_oklab,var(--warn)_13%,transparent)]" },
  handback_pending: { text: "Checking before resuming", tone: "text-muted-foreground bg-muted" },
  disconnected: { text: "Control window lost", tone: "text-warn bg-[color-mix(in_oklab,var(--warn)_13%,transparent)]" },
  reconnecting: { text: "Reconnecting", tone: "text-muted-foreground bg-muted" },
  retained_for_review: { text: "Kept for review", tone: "text-muted-foreground bg-muted" },
  resumed: { text: "Assistant resuming", tone: "text-ok bg-[color-mix(in_oklab,var(--ok)_12%,transparent)]" },
  login_required: { text: "Needs you", tone: "text-warn bg-[color-mix(in_oklab,var(--warn)_13%,transparent)]" },
  student_control: { text: "You're in control", tone: "text-signal bg-signal-soft" },
  paused: { text: "Paused", tone: "text-warn bg-[color-mix(in_oklab,var(--warn)_13%,transparent)]" },
  completed: { text: "Done", tone: "text-ok bg-[color-mix(in_oklab,var(--ok)_12%,transparent)]" },
  canceled: { text: "Cancelled", tone: "text-muted-foreground bg-muted" },
  expired: { text: "Expired", tone: "text-muted-foreground bg-muted" },
  failed: { text: "Stopped", tone: "text-bad bg-[color-mix(in_oklab,var(--bad)_11%,transparent)]" },
};
const WHY: Record<string, string> = {
  student_disconnected: "Your control window went quiet, so the session is held. The assistant did not take over. Reconnect to finish, or hand back.",
  runtime_lost_restart: "The server restarted, and a live browser can't survive that. This task is not running any more; nothing was repeated.",
  runtime_terminated: "The browser stopped unexpectedly. Nothing more is being done in it.",
  wrong_account: "The site is signed in to a different account than the task expected, so nothing more was done.",
  approval_expired: "Your approval for this task ran out. Renew it, then hand back.",
  approval_revoked: "You withdrew approval, so the task stopped.",
  connection_changed: "The connected account changed while you were signing in, so the task stopped instead of running on a different account.",
  connection_revoked: "The connected account was disconnected, so the task stopped.",
  task_changed: "The task changed after you approved it, so it stopped.",
  handoff_timeout: "Nobody signed in for a while, so the browser closed.",
  session_expired: "This browser session reached its time limit and closed.",
};
const NEED: Record<string, string> = { password: "a password", otp: "a one-time code", captcha: "a CAPTCHA check", two_factor: "a 2-step verification" };

async function call<T>(url: string, body?: unknown, lease?: string | null, signal?: AbortSignal): Promise<T> {
  const h: Record<string, string> = {};
  if (body !== undefined) h["Content-Type"] = "application/json";
  if (lease) h["X-Browser-Lease"] = lease;
  const r = await fetch(url, body === undefined ? { credentials: "same-origin", headers: h, signal } : { method: "POST", credentials: "same-origin", headers: h, body: JSON.stringify(body) });
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); if (typeof j?.detail === "string") msg = j.detail; } catch { /* not json */ }
    const e = new Error(msg) as Error & { status?: number; code?: string }; e.status = r.status; e.code = r.headers.get("X-Browser-Error") || ""; throw e;
  }
  return (await r.json()) as T;
}
const leaseKey = (id: string) => `browser_lease_${id}`;
const getLease = (id: string) => { try { return sessionStorage.getItem(leaseKey(id)); } catch { return null; } };
const setLease = (id: string, v: string | null) => { try { if (v) sessionStorage.setItem(leaseKey(id), v); else sessionStorage.removeItem(leaseKey(id)); } catch { /* storage blocked */ } };

/** The member's current browser session, polled (faster while the pane is open). Hidden tabs don't poll. */
export function useBrowserSession(open: boolean) {
  const [s, setS] = React.useState<BrowserSession | null>(null);
  const pending = React.useRef<AbortController | null>(null);
  const stop = React.useCallback(() => { pending.current?.abort(); pending.current = null; }, []);
  const load = React.useCallback(() => {
    stop();
    const current = pending.current = new AbortController();
    const timeout = setTimeout(() => current.abort(), 12000);
    call<{ session: BrowserSession | null }>(`${B}/session`, undefined, undefined, current.signal)
      .then(r => { if (!current.signal.aborted) setS(r.session); })
      .catch(() => { if (!current.signal.aborted) refreshFailed("Could not reconnect to your browser session."); })
      .finally(() => { clearTimeout(timeout); if (pending.current === current) pending.current = null; });
  }, [stop]);
  React.useEffect(() => {
    const poll = () => { if (!pending.current && document.visibilityState === "visible") load(); };
    const visible = () => { if (document.hidden) stop(); else poll(); };
    poll();
    const t = setInterval(poll, open ? 1500 : 8000);
    window.addEventListener("pagehide", stop);
    document.addEventListener("visibilitychange", visible);
    return () => {
      stop(); clearInterval(t);
      window.removeEventListener("pagehide", stop);
      document.removeEventListener("visibilitychange", visible);
    };
  }, [open, load, stop]);
  return { session: s, reload: load, set: setS };
}

export function BrowserToggle({ session, open, onToggle }: { session: BrowserSession | null; open: boolean; onToggle: () => void }) {
  const needs = session?.state === "login_required";
  return (
    <button onClick={onToggle} aria-pressed={open} aria-label={needs ? "Browser: needs you to sign in" : open ? "Hide browser" : "Show browser"}
      className={cn("relative inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12.5px] hover:bg-muted hover:text-foreground", open ? "bg-muted text-foreground" : "text-muted-foreground")}>
      <Globe size={14} /> <span className="hidden sm:inline">Browser</span>
      {needs && <span className="absolute top-0.5 right-0.5 size-2 rounded-full bg-signal" aria-hidden />}
    </button>
  );
}

export function BrowserPane({ open, onClose, bs }: { open: boolean; onClose: () => void; bs: ReturnType<typeof useBrowserSession> }) {
  const s = bs.session;
  const [lease, setL] = React.useState<string | null>(null);
  const [frame, setFrame] = React.useState<string | null>(null);
  const [err, setErr] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [url, setUrl] = React.useState("");
  const [text, setText] = React.useState("");
  const view = React.useRef<HTMLDivElement>(null);
  const typed = React.useRef("");
  const flushT = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  const control = s?.state === "student_control";

  React.useEffect(() => { setL(s ? getLease(s.id) : null); }, [s?.id]);   // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { if (s && !control && lease) { setLease(s.id, null); setL(null); } }, [control]);   // eslint-disable-line react-hooks/exhaustive-deps

  // live view: one frame at a time (in memory only, replaced by the next one). Frames need a short-lived viewer token
  // bound to this session and this sign-in; it is re-minted shortly before it expires or whenever the server refuses it.
  React.useEffect(() => {
    if (!open || !s || s.terminal || s.live === false || (control && !lease)) { setFrame(null); return; }
    let stop = false, vt: { token: string; exp: number } | null = null;
    const token = async () => {
      if (vt && vt.exp - Date.now() / 1000 > 15) return vt.token;
      const r = await call<{ token: string; expires_at: number }>(`${B}/sessions/${s.id}/viewer-token`, {});
      vt = { token: r.token, exp: r.expires_at }; return vt.token;
    };
    const tick = async () => {
      if (stop) return;
      try {
        const h: Record<string, string> = { "X-Viewer-Token": await token() };
        if (lease && control) h["X-Browser-Lease"] = lease;
        const r = await fetch(`${B}/sessions/${s.id}/frame`, { credentials: "same-origin", cache: "no-store", headers: h });
        // a data: URL, not blob: (the app's CSP allows img-src 'self' data: only); held in memory, replaced every frame
        if (r.ok) { const blob = await r.blob(); const u = await new Promise<string>((ok, no) => { const fr = new FileReader(); fr.onload = () => ok(String(fr.result)); fr.onerror = no; fr.readAsDataURL(blob); }); if (!stop) setFrame(u); }
        else if (r.status === 401 || r.status === 403) vt = null;
      } catch { vt = null; /* next tick */ }
      if (!stop) setTimeout(tick, control ? 450 : 1200);
    };
    tick();
    return () => { stop = true; };
  }, [open, s?.id, s?.terminal, control, lease]);   // eslint-disable-line react-hooks/exhaustive-deps

  // keep the lease alive while this tab controls the browser
  React.useEffect(() => {
    if (!s || !control || !lease) return;
    const t = setInterval(() => { call(`${B}/sessions/${s.id}/heartbeat`, {}, lease).catch((e) => { if ((e as { code?: string }).code === "bad_lease") { setLease(s.id, null); setL(null); } }); }, 15000);
    return () => clearInterval(t);
  }, [s?.id, control, lease]);   // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setErr("");
    try { await fn(); } catch (e) { setErr((e as Error).message || "That didn't work."); } finally { setBusy(false); bs.reload(); }
  };
  const take = (path: "control" | "reconnect") => act(async () => {
    if (!s) return;
    const r = await call<{ lease: string; session: BrowserSession }>(`${B}/sessions/${s.id}/${path}`, {});
    setLease(s.id, r.lease); setL(r.lease); bs.set(r.session); view.current?.focus();
  });
  const handBack = () => act(async () => { if (!s) return; await call(`${B}/sessions/${s.id}/handback`, {}, lease); setLease(s.id, null); setL(null); });
  const cancel = () => act(async () => { if (!s) return; await call(`${B}/sessions/${s.id}/cancel`, {}); setLease(s.id, null); setL(null); });
  const renew = () => act(async () => { if (s) await call(`${B}/sessions/${s.id}/approval/renew`, {}); });
  const start = () => act(async () => { if (!url.trim()) return; const u = /^https?:\/\//i.test(url.trim()) ? url.trim() : `https://${url.trim()}`; await call(`${B}/sessions`, { url: u, goal: `Open ${u}` }); setUrl(""); });
  const startDesktop = () => act(async () => { await call(`${B}/sessions`, { runtime: "desktop", app: "editor", goal: "Open the text editor", steps: [] }); });
  const permit = () => act(async () => { if (s?.needs_you?.step != null) await call(`${B}/sessions/${s.id}/permit`, { step: s.needs_you.step }); });
  const retain = () => act(async () => { if (s) await call(`${B}/sessions/${s.id}/retain`, { days: 7 }); });
  const forget = () => act(async () => { if (s) await call(`${B}/sessions/${s.id}/artifacts/delete`, {}); });
  const [caps, setCaps] = React.useState<Caps | null>(null);
  React.useEffect(() => { if (open && !caps) call<Caps>(`${B}/capabilities`).then(setCaps).catch(() => refreshFailed("Could not check which browser actions are available.")); }, [open, caps]);
  const desk = caps?.capabilities?.native_desktop_apps;

  const send = React.useCallback((ev: Record<string, unknown>) => {
    if (!s || !lease) return;
    call(`${B}/sessions/${s.id}/input`, ev, lease).catch((e) => { const c = (e as { code?: string }).code; if (c === "bad_lease" || c === "not_in_control") { setLease(s.id, null); setL(null); bs.reload(); } else setErr((e as Error).message); });
  }, [s?.id, lease]);   // eslint-disable-line react-hooks/exhaustive-deps
  const flush = React.useCallback(() => { const t = typed.current; typed.current = ""; if (t) send({ kind: "type", text: t }); }, [send]);
  const point = (e: React.MouseEvent<HTMLDivElement>) => {
    const img = e.currentTarget.querySelector("img"); if (!img) return null;
    const r = img.getBoundingClientRect();
    return { x: Math.round(((e.clientX - r.left) / r.width) * VIEW_W), y: Math.round(((e.clientY - r.top) / r.height) * VIEW_H) };
  };
  const onClick = (e: React.MouseEvent<HTMLDivElement>) => { if (!control || !lease) return; flush(); const p = point(e); if (p) send({ kind: "click", ...p }); e.currentTarget.focus(); };
  const onKey = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (!control || !lease || e.metaKey || e.altKey) return;
    if (e.key === "Escape" && !typed.current) return;   // leaves the view for keyboard users
    e.preventDefault();
    if (e.key.length === 1 && !e.ctrlKey) {
      typed.current += e.key;
      if (flushT.current) clearTimeout(flushT.current);
      flushT.current = setTimeout(flush, 120);
      return;
    }
    flush();
    const k = e.ctrlKey && e.key.toLowerCase() === "a" ? "Control+a" : e.shiftKey && e.key === "Tab" ? "Shift+Tab" : e.key === " " ? "Space" : e.key;
    send({ kind: "key", key: k });
  };
  const onWheel = (e: React.WheelEvent<HTMLDivElement>) => { if (control && lease) send({ kind: "scroll", dx: Math.round(e.deltaX), dy: Math.round(e.deltaY) }); };

  if (!open) return null;
  const st = s ? LABEL[s.state] ?? { text: s.state, tone: "bg-muted" } : null;
  const needs = s?.state === "login_required" ? s.needs_you : null;
  const perm = s?.state === "permission_required" ? s.needs_you : null;
  const canTake = s && ["running", "resumed", "login_required", "paused", "permission_required"].includes(s.state);
  const canHandBack = s && ((control && lease) || s.state === "paused");
  return (
    <aside aria-label="Your browser" className="fixed inset-0 z-30 flex flex-col border-l border-border bg-background lg:static lg:inset-auto lg:z-auto lg:h-dvh">
      <header className="flex h-14 shrink-0 items-center gap-2 border-b border-border/70 px-4">
        {s?.runtime === "desktop" ? <Monitor size={16} className="text-muted-foreground" aria-hidden /> : <Globe size={16} className="text-muted-foreground" aria-hidden />}
        <h2 className="min-w-0 flex-1 truncate text-[13.5px] font-medium">Your {s?.runtime === "desktop" ? "computer" : "browser"}{s?.runtime !== "desktop" ? <span data-testid="browser-beta" className="ml-1.5 rounded-full px-1.5 py-[1px] text-[10px] font-semibold uppercase tracking-[0.06em] ring-1 ring-border">Beta</span> : null}{s?.start_host ? <span className="text-muted-foreground"> · {s.start_host}</span> : null}</h2>
        {st && <span role="status" className={cn("inline-flex h-[22px] items-center rounded-full px-2 text-[11.5px] font-medium whitespace-nowrap", st.tone)}>{st.text}</span>}
        <button onClick={onClose} aria-label="Close browser" className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"><X size={17} /></button>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {needs && (
          <div role="alert" className="mb-3 rounded-[12px] border border-warn/40 bg-[color-mix(in_oklab,var(--warn)_10%,transparent)] px-3.5 py-3 text-[13px] leading-[1.5]">
            <p className="font-medium">{needs.host || "This site"} needs {needs.kinds.map((k) => NEED[k] ?? k).join(" and ")}.</p>
            <p className="mt-1 text-muted-foreground">Take control, do it yourself, then press Hand back. The assistant never types passwords or codes and can't see them. Once you're signed in, your browser stays signed in to this site for later tasks until the site signs you out or you sign out below.</p>
          </div>
        )}
        {perm && (
          <div role="alert" className="mb-3 rounded-[12px] border border-warn/40 bg-[color-mix(in_oklab,var(--warn)_10%,transparent)] px-3.5 py-3 text-[13px] leading-[1.5]">
            <p className="font-medium">Next step needs your OK: {perm.label}</p>
            <p className="mt-1 text-muted-foreground">On {perm.host}. Nothing is submitted until you approve this one step. You can also take control or cancel.</p>
          </div>
        )}
        {s && ["paused", "disconnected"].includes(s.state) && s.reason && <p role="status" className="mb-3 rounded-[12px] border border-border bg-card px-3.5 py-3 text-[13px]">{WHY[s.reason] ?? s.why ?? `Paused: ${s.reason}`}</p>}
        {s && ["failed", "expired", "canceled", "retained_for_review"].includes(s.state) && s.reason && <p role="status" className="mb-3 rounded-[12px] border border-border bg-card px-3.5 py-3 text-[13px] text-muted-foreground">{WHY[s.reason] ?? s.why ?? s.reason}</p>}
        {s?.state === "completed" && <p role="status" className="mb-3 rounded-[12px] border border-border bg-card px-3.5 py-3 text-[13px]">{(s.result as { summary?: string } | null)?.summary || <>The steps ran{s.result?.title ? ` and ended on: ${s.result.title}` : ""}. The chat shows what was confirmed.</>}</p>}
        {s?.effects && s.effects.length > 0 && (
          <ul className="mb-3 grid gap-1 text-[12.5px]">{s.effects.map((e) => <li key={e.step}>{e.state === "verified" ? "Confirmed" : "Submitted, not confirmed"}: {e.label}</li>)}</ul>
        )}
        {s?.terminal && !s.artifacts?.deleted && (
          <div className="mb-3 flex flex-wrap gap-2">
            {s.state !== "retained_for_review" && <button disabled={busy} onClick={retain} className="h-8 rounded-full px-3 text-[12.5px] ring-1 ring-border hover:bg-muted disabled:opacity-40">Keep for review (7 days)</button>}
            <button disabled={busy} onClick={forget} className="inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[12.5px] ring-1 ring-border hover:bg-muted disabled:opacity-40"><Trash2 size={13} /> Delete screenshots now</button>
          </div>
        )}
        {err && <p role="alert" className="mb-3 text-[12.5px] text-bad">{err}</p>}

        {s && !s.terminal ? (
          <>
            <div ref={view} role="application" tabIndex={0} onClick={onClick} onKeyDown={onKey} onWheel={onWheel}
              aria-label={control ? "Live browser. You have control: click to interact, type to enter text. Press Escape to leave." : "Live view of the assistant's browser. Password and code fields are hidden from the assistant."}
              className={cn("relative overflow-hidden rounded-[12px] border bg-card outline-none focus-visible:ring-2 focus-visible:ring-ring", control ? "cursor-pointer border-signal" : "border-border")}>
              {frame ? <img src={frame} alt={control ? "Live page you are controlling" : "Current page (sensitive fields masked)"} className="block h-auto w-full select-none" draggable={false} />
                : <div className="grid aspect-[16/10] place-items-center text-[12.5px] text-muted-foreground">{control && !lease ? "Reconnect to see the live page." : <Loader2 size={18} className="animate-spin" aria-label="Loading view" />}</div>}
            </div>
            {control && lease && (
              <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text) { send({ kind: "type", text }); setText(""); } }}>
                <input id="browser-type" aria-label="Type into the page (goes to the field you clicked)" value={text} onChange={(e) => setText(e.target.value)} autoComplete="off"
                  className="h-9 min-w-0 flex-1 rounded-full border border-border bg-card px-3.5 text-[13px] outline-none focus-visible:ring-2 focus-visible:ring-ring" placeholder="Type into the page" />
                <button type="submit" className="h-9 rounded-full px-3.5 text-[13px] ring-1 ring-border hover:bg-muted">Send</button>
                <button type="button" onClick={() => send({ kind: "key", key: "Enter" })} className="h-9 rounded-full px-3.5 text-[13px] ring-1 ring-border hover:bg-muted">Enter</button>
              </form>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              {canTake && <button disabled={busy} onClick={() => take("control")} className="inline-flex h-9 items-center gap-1.5 rounded-full bg-primary px-4 text-[13px] font-medium text-primary-foreground disabled:opacity-40"><Hand size={15} /> Take control</button>}
              {perm && <button disabled={busy} onClick={permit} className="inline-flex h-9 items-center gap-1.5 rounded-full bg-primary px-4 text-[13px] font-medium text-primary-foreground disabled:opacity-40"><Check size={15} /> Approve this step</button>}
              {s.state === "disconnected" && <button disabled={busy} onClick={() => take("reconnect")} className="inline-flex h-9 items-center gap-1.5 rounded-full bg-primary px-4 text-[13px] font-medium text-primary-foreground disabled:opacity-40"><MousePointerClick size={15} /> Reconnect</button>}
              {control && !lease && <button disabled={busy} onClick={() => take("reconnect")} className="inline-flex h-9 items-center gap-1.5 rounded-full bg-primary px-4 text-[13px] font-medium text-primary-foreground disabled:opacity-40"><MousePointerClick size={15} /> Reconnect</button>}
              {canHandBack && <button disabled={busy} onClick={handBack} className="inline-flex h-9 items-center gap-1.5 rounded-full px-4 text-[13px] font-medium ring-1 ring-border hover:bg-muted disabled:opacity-40"><Undo2 size={15} /> Hand back</button>}
              {s.state === "paused" && s.reason === "approval_expired" && <button disabled={busy} onClick={renew} className="inline-flex h-9 items-center rounded-full px-4 text-[13px] ring-1 ring-border hover:bg-muted disabled:opacity-40">Renew approval</button>}
              <button disabled={busy} onClick={cancel} className="inline-flex h-9 items-center gap-1.5 rounded-full px-4 text-[13px] text-bad ring-1 ring-[color-mix(in_oklab,var(--bad)_30%,transparent)] hover:bg-[color-mix(in_oklab,var(--bad)_8%,transparent)] disabled:opacity-40"><Square size={13} /> Cancel task</button>
            </div>
            <p className="mt-3 text-[11.5px] leading-[1.5] text-muted-foreground">
              Step {Math.min(s.step, s.steps)} of {s.steps}{s.goal ? ` · ${s.goal}` : ""}. One of you controls the browser at a time. What you see while you're in control is shown only to you and isn't saved.
            </p>
          </>
        ) : (
          <form className="grid gap-2" onSubmit={(e) => { e.preventDefault(); start(); }}>
            <p className="text-[13px] text-muted-foreground">No browser task right now. Ask in chat, or open a page here — it's free. If a site asks you to sign in or for a code, you take control and type it yourself. I never type or keep passwords or codes.</p>
            <label htmlFor="browser-url" className="text-[12.5px] font-medium">Open a page</label>
            <div className="flex gap-2">
              <input id="browser-url" value={url} onChange={(e) => setUrl(e.target.value)} inputMode="url" autoComplete="off" placeholder="example.com"
                className="h-9 min-w-0 flex-1 rounded-full border border-border bg-card px-3.5 text-[13px] outline-none focus-visible:ring-2 focus-visible:ring-ring" />
              <button type="submit" disabled={busy || !url.trim()} className="h-9 rounded-full bg-primary px-4 text-[13px] font-medium text-primary-foreground disabled:opacity-40">Open</button>
            </div>
            <p className="text-[11.5px] text-muted-foreground">Free. Public web pages only. Sign-ins and codes are typed by you. Downloads and private addresses aren't supported here.</p>
            {desk && desk.state !== "unsupported" ? (
              <button type="button" disabled={busy} onClick={startDesktop} className="mt-1 inline-flex h-9 w-fit items-center gap-1.5 rounded-full px-4 text-[13px] ring-1 ring-border hover:bg-muted disabled:opacity-40"><Monitor size={15} /> Open a desktop app</button>
            ) : desk ? <p className="text-[11.5px] text-muted-foreground">Desktop apps aren't available on this server{desk.missing?.length ? ` (missing: ${desk.missing.join(", ")})` : ""}.</p> : null}
          </form>
        )}
        {(!s || s.terminal) && <SignedInSites />}
      </div>
    </aside>
  );
}


type Site = { site: string; cookies: number; until: number | null; session_only: boolean; signed_in?: boolean };
/** t946u: the sites this member's own browser stays signed in to (names and dates only), with Sign out per site. */
export function SignedInSites() {
  const [sites, setSites] = React.useState<Site[] | null>(null);
  const [msg, setMsg] = React.useState("");
  const load = React.useCallback(() => { call<{ sites: Site[] }>(`${B}/sites`).then((r) => setSites(r.sites)).catch(() => setSites([])); }, []);
  React.useEffect(() => { load(); }, [load]);
  const out = async (site: string) => {
    setMsg("");
    try { const r = await call<{ sites: Site[] }>(`${B}/sites/forget`, { site }); setSites(r.sites); setMsg(`Signed out of ${site} in your browser. The next task there will ask you to sign in again.`); }
    catch (e) { setMsg((e as Error).message); }
  };
  if (sites === null) return null;
  const mine = sites.filter((x) => x.signed_in);
  const other = sites.filter((x) => !x.signed_in);
  const row = (x: Site) => (
    <li key={x.site} className="flex items-center gap-2 text-[12.5px]">
      <span className="min-w-0 flex-1 truncate">{x.site}<span className="text-muted-foreground">{x.until ? ` · until ${new Date(x.until * 1000).toLocaleDateString()} at most` : " · until the site signs you out"}</span></span>
      <button onClick={() => out(x.site)} className="h-7 rounded-full px-2.5 text-[12px] ring-1 ring-border hover:bg-muted">{x.signed_in ? "Sign out" : "Clear"}</button>
    </li>
  );
  return (
    <section aria-label="Sites you're signed in to" data-testid="browser-sites" className="mt-5 border-t border-border/70 pt-4">
      <h3 className="text-[12.5px] font-medium">Sites your browser stays signed in to</h3>
      {mine.length === 0 ? (
        <p className="mt-1 text-[12px] text-muted-foreground">None yet. When a task needs you to sign in to a site, you do it once in this pane and later tasks reuse it.</p>
      ) : (
        <ul className="mt-2 grid gap-1.5">{mine.map(row)}</ul>
      )}
      {other.length > 0 && (
        <details className="mt-2 text-[12px]" data-testid="browser-other-sites">
          <summary className="cursor-pointer text-muted-foreground">Other sites that saved cookies while I read them ({other.length})</summary>
          <ul className="mt-2 grid gap-1.5">{other.map(row)}</ul>
        </details>
      )}
      {msg && <p role="status" className="mt-2 text-[12px] text-muted-foreground">{msg}</p>}
      <p className="mt-2 text-[11px] leading-[1.5] text-muted-foreground">Only the site's own sign-in cookie is kept, encrypted. Your passwords and codes are never saved or seen by the assistant.</p>
    </section>
  );
}
