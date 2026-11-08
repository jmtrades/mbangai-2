/* Package 39: the member's own browser beside the chat. Live view, state badge, the sign-in notification, Take control, Hand back
   and Cancel. The student's lease token lives in sessionStorage for this tab only (a reload reconnects to the same session and gets
   a fresh lease). Browser routes are called WITHOUT an Idempotency-Key on purpose: typed text must never be fingerprinted or stored. */
import * as React from "react";
import { Globe, Hand, Loader2, MousePointerClick, Square, Undo2, X } from "lucide-react";
import { cn } from "@/lib/utils";

const B = "/api/browser";
type Needs = { kinds: string[]; host: string; since: number } | null;
export type BrowserSession = {
  id: string; state: string; reason: string; controller: "agent" | "student" | null; goal: string; start_host: string; step: number; steps: number;
  needs_you: Needs; lease_expires: number | null; terminal: boolean; result: { url: string; title: string } | null;
};
const VIEW_W = 1280, VIEW_H = 800;

const LABEL: Record<string, { text: string; tone: string }> = {
  running: { text: "Assistant working", tone: "text-ok bg-[color-mix(in_oklab,var(--ok)_12%,transparent)]" },
  resumed: { text: "Assistant resuming", tone: "text-ok bg-[color-mix(in_oklab,var(--ok)_12%,transparent)]" },
  login_required: { text: "Needs you", tone: "text-warn bg-[color-mix(in_oklab,var(--warn)_13%,transparent)]" },
  student_control: { text: "You're in control", tone: "text-signal bg-signal-soft" },
  handback: { text: "Checking before resuming", tone: "text-muted-foreground bg-muted" },
  paused: { text: "Paused", tone: "text-warn bg-[color-mix(in_oklab,var(--warn)_13%,transparent)]" },
  completed: { text: "Done", tone: "text-ok bg-[color-mix(in_oklab,var(--ok)_12%,transparent)]" },
  canceled: { text: "Cancelled", tone: "text-muted-foreground bg-muted" },
  expired: { text: "Expired", tone: "text-muted-foreground bg-muted" },
  failed: { text: "Stopped", tone: "text-bad bg-[color-mix(in_oklab,var(--bad)_11%,transparent)]" },
};
const WHY: Record<string, string> = {
  student_disconnected: "Your control window went quiet, so the browser paused. The assistant did not take over. Take control to finish, or hand back.",
  approval_expired: "Your approval for this task ran out. Renew it, then hand back.",
  approval_revoked: "You withdrew approval, so the task stopped.",
  connection_changed: "The connected account changed while you were signing in, so the task stopped instead of running on a different account.",
  connection_revoked: "The connected account was disconnected, so the task stopped.",
  task_changed: "The task changed after you approved it, so it stopped.",
  handoff_timeout: "Nobody signed in for a while, so the browser closed.",
  session_expired: "This browser session reached its time limit and closed.",
};
const NEED: Record<string, string> = { password: "a password", otp: "a one-time code", captcha: "a CAPTCHA check", two_factor: "a 2-step verification" };

async function call<T>(url: string, body?: unknown, lease?: string | null): Promise<T> {
  const h: Record<string, string> = {};
  if (body !== undefined) h["Content-Type"] = "application/json";
  if (lease) h["X-Browser-Lease"] = lease;
  const r = await fetch(url, body === undefined ? { credentials: "same-origin", headers: h } : { method: "POST", credentials: "same-origin", headers: h, body: JSON.stringify(body) });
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
  const load = React.useCallback(() => { call<{ session: BrowserSession | null }>(`${B}/session`).then((r) => setS(r.session)).catch(() => null); }, []);
  React.useEffect(() => {
    load();
    const t = setInterval(() => { if (document.visibilityState === "visible") load(); }, open ? 1500 : 8000);
    return () => clearInterval(t);
  }, [open, load]);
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

  // live view: one frame at a time (in memory only; the object URL is revoked when replaced)
  React.useEffect(() => {
    if (!open || !s || s.terminal || (control && !lease)) { setFrame(null); return; }
    let stop = false, prev: string | null = null;
    const tick = async () => {
      if (stop) return;
      try {
        const r = await fetch(`${B}/sessions/${s.id}/frame`, { credentials: "same-origin", cache: "no-store", headers: lease && control ? { "X-Browser-Lease": lease } : {} });
        if (r.ok) { const u = URL.createObjectURL(await r.blob()); setFrame(u); if (prev) URL.revokeObjectURL(prev); prev = u; }
      } catch { /* next tick */ }
      if (!stop) setTimeout(tick, control ? 450 : 1200);
    };
    tick();
    return () => { stop = true; if (prev) URL.revokeObjectURL(prev); };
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
  const canTake = s && ["running", "resumed", "login_required", "paused"].includes(s.state);
  const canHandBack = s && ((control && lease) || s.state === "paused");
  return (
    <aside aria-label="Your browser" className="fixed inset-0 z-30 flex flex-col border-l border-border bg-background lg:static lg:inset-auto lg:z-auto lg:h-dvh">
      <header className="flex h-14 shrink-0 items-center gap-2 border-b border-border/70 px-4">
        <Globe size={16} className="text-muted-foreground" aria-hidden />
        <h2 className="min-w-0 flex-1 truncate text-[13.5px] font-medium">Your browser{s?.start_host ? <span className="text-muted-foreground"> · {s.start_host}</span> : null}</h2>
        {st && <span role="status" className={cn("inline-flex h-[22px] items-center rounded-full px-2 text-[11.5px] font-medium whitespace-nowrap", st.tone)}>{st.text}</span>}
        <button onClick={onClose} aria-label="Close browser" className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"><X size={17} /></button>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {needs && (
          <div role="alert" className="mb-3 rounded-[12px] border border-warn/40 bg-[color-mix(in_oklab,var(--warn)_10%,transparent)] px-3.5 py-3 text-[13px] leading-[1.5]">
            <p className="font-medium">{needs.host || "This site"} needs {needs.kinds.map((k) => NEED[k] ?? k).join(" and ")}.</p>
            <p className="mt-1 text-muted-foreground">Take control, do it yourself, then press Hand back. The assistant never types passwords or codes and can't see them.</p>
          </div>
        )}
        {s?.state === "paused" && s.reason && <p role="status" className="mb-3 rounded-[12px] border border-border bg-card px-3.5 py-3 text-[13px]">{WHY[s.reason] ?? `Paused: ${s.reason}`}</p>}
        {s && ["failed", "expired", "canceled"].includes(s.state) && s.reason && <p role="status" className="mb-3 rounded-[12px] border border-border bg-card px-3.5 py-3 text-[13px] text-muted-foreground">{WHY[s.reason] ?? s.reason}</p>}
        {s?.state === "completed" && <p role="status" className="mb-3 rounded-[12px] border border-border bg-card px-3.5 py-3 text-[13px]">Finished{s.result?.title ? `: ${s.result.title}` : ""}.</p>}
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
            <p className="text-[13px] text-muted-foreground">No browser task right now. Ask in chat, or open a page here. If a site asks you to sign in, you'll get a notification to take over.</p>
            <label htmlFor="browser-url" className="text-[12.5px] font-medium">Open a page</label>
            <div className="flex gap-2">
              <input id="browser-url" value={url} onChange={(e) => setUrl(e.target.value)} inputMode="url" autoComplete="off" placeholder="example.com"
                className="h-9 min-w-0 flex-1 rounded-full border border-border bg-card px-3.5 text-[13px] outline-none focus-visible:ring-2 focus-visible:ring-ring" />
              <button type="submit" disabled={busy || !url.trim()} className="h-9 rounded-full bg-primary px-4 text-[13px] font-medium text-primary-foreground disabled:opacity-40">Open</button>
            </div>
            <p className="text-[11.5px] text-muted-foreground">Public web pages only. Downloads, desktop apps and private addresses aren't supported here.</p>
          </form>
        )}
      </div>
    </aside>
  );
}
