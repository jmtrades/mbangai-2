import { refreshFailed } from "@/components/ActionNotice";
/** Executor-hub chat cards (Google/TikTok ads, email, social, GHL, booking, Stripe, Sheets, notifications, publishing, scheduled posts).
 *  ex_connect: setup (exact login + fields, stored encrypted, never shown again), the "Run for real" switch and the optional standing permission.
 *  ex_action: one-tap approval for a send / spend / post, then the result. ex_table: results. */
import * as React from "react";
import { rememberOAuthReturn } from "@/components/OAuthReturn";
import { AlertTriangle, Check, KeyRound, Loader2, ShieldCheck, X } from "lucide-react";
import { ASK_API } from "@/lib/brand";
import { api, ApiError } from "@/lib/api";
import { shell } from "@/components/AgentPlus";
import { PickChoice, type PickT } from "@/components/OAuthPick";

type Any = Record<string, unknown>;
const E = `${ASK_API}/exec`;
const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
const btn = "inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30 disabled:opacity-50";
const primary = "inline-flex items-center gap-1.5 rounded-full bg-foreground px-4 py-2 text-[13px] font-medium text-background hover:opacity-90 disabled:opacity-50";
const input = "w-full rounded-[10px] border border-border bg-background px-3 py-2 text-[13px] outline-none focus:border-foreground/40";
const errText = (e: unknown) => e instanceof ApiError ? e.message : "Something went wrong. Try again.";

interface Field { id: string; label: string; secret: boolean; required: boolean; set: boolean; hidden?: boolean }
interface Area { conn?: string; private?: { label: string } | null; id: string; label: string; mode: string; connected: boolean; live_on: boolean; standing: { on: boolean; daily_cap?: number | null }; spend: boolean;
  login: string; how: string; fields: Field[]; last_test?: { ok: boolean; message: string } | null; live_note?: string; practice_label: string; practice_on?: boolean; mode_label?: string; gated_ops: string[]; setup_ops?: string[]; reconnect?: { needed: boolean; text: string } | null; conn_label: string; setup_note?: string; pick?: PickT | null;
  oauth?: { provider: string; label: string; ready: boolean; missing: string[]; redirect_uri: string; docs: string; account?: string | null; rolling_out?: boolean; alternative?: string } | null;
  connector?: { status: "connected" | "available" | "coming_soon"; label: string; text: string };
  /** Phase H: proven-working state of the connection behind this area (a real read-only call passed), or what is missing. */
  health?: { state: string; label: string; text: string; ok: boolean; fix?: { action: string; label: string } | null } | null }
interface Action { id: string; area: string; op: string; status: string; mode: string; summary: { text: string; money?: number | null; gate?: string | null; area_label: string; mode_label: string };
  result: Any | null; error: { message?: string; fix?: string } | null; calls: { method: string; url: string }[]; auto?: boolean }

export function ModeTag({ mode }: { mode?: string }) {
  if (mode === "setup") return <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] font-medium text-muted-foreground">NOT RUNNING · connect it first</span>;
  return mode === "live"
    ? <span className="rounded-full bg-bad/10 px-2 py-0.5 text-[11px] font-medium text-bad">LIVE · real account</span>
    : <span className="rounded-full bg-warn/10 px-2 py-0.5 text-[11px] font-medium text-warn">PRACTICE · simulated, nothing sent or spent</span>;
}

export function ExConnectCard({ c }: { c: Any }) {
  const [a, setA] = React.useState<Area>(c.area as Area);
  const canEdit = Boolean(c.can_edit);
  const [vals, setVals] = React.useState<Record<string, string>>({});
  const [open, setOpen] = React.useState(!(c.area as Area)?.connected);
  const [cap, setCap] = React.useState(String((c.area as Area)?.standing?.daily_cap ?? ""));
  const [busy, setBusy] = React.useState(""); const [err, setErr] = React.useState(""); const [msg, setMsg] = React.useState("");
  const run = async (k: string, f: () => Promise<unknown>) => { setBusy(k); setErr(""); setMsg(""); try { await f(); } catch (e) { setErr(errText(e)); } finally { setBusy(""); } };
  // the event snapshot can be stale after a reload or an OAuth round trip: read the current state once
  React.useEffect(() => { const id = (c.area as Area)?.id; if (id) api<Area>(`${E}/areas/${id}`).then(setA).catch(() => refreshFailed("Could not check the connection status. Refresh to try again.")); }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  if (!a) return null;
  const missing = a.fields.filter((f) => f.required && !f.set && !f.hidden);
  const o = a.oauth;
  const soon = !a.connected && (a.connector?.status === "coming_soon" || (!!o && !o.ready && !o.rolling_out));
  const privateLink = a.private && a.conn && !a.connected
    ? <a href={`/#/connections?q=${encodeURIComponent(a.conn)}`} className={btn}><KeyRound size={13} /> Connect with {a.private.label.toLowerCase()}</a> : null;
  const fieldRow = (f: Field) => (
    <label key={f.id} className="grid gap-1 text-[12.5px]"><span className="text-muted-foreground">{f.label}{(f.required && !f.hidden) || /\(optional\)/i.test(f.label) ? "" : " (optional)"}{f.set ? " · saved" : ""}</span>
      <input className={input} type={f.secret ? "password" : "text"} autoComplete="off" placeholder={f.set ? "Saved (leave blank to keep)" : ""} value={vals[f.id] ?? ""} onChange={(e) => setVals({ ...vals, [f.id]: e.target.value })} /></label>);
  const startOAuth = () => run("oauth", async () => { const r = await api<{ url: string }>(`/api/oauth/${o!.provider}/start`, { area: a.id }); rememberOAuthReturn(); window.location.assign(r.url); });
  const disconnect = () => run("disc", async () => { const r = await api<Area & { revoke?: string }>(`/api/oauth/${o!.provider}/disconnect`, { area: a.id }); setA(r); setMsg(`Disconnected. ${r.revoke ?? ""}`.trim()); });
  return (
    <div className={shell} data-testid="ex-connect">
      <div className="flex items-center justify-between gap-3"><p className={eyebrow}>Connect · {a.label}</p><ModeTag mode={a.mode} /></div>
      <dl className="mt-3 grid grid-cols-[120px_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-[13px]">
        <dt className="text-muted-foreground">Status</dt><dd data-testid="ex-status">{a.connected && a.health && !a.health.ok && a.health.state !== "not_connected" ? <span className="text-warn" data-testid="ex-health">{a.health.label}{a.health.text ? `: ${a.health.text}` : ""}</span> : a.connected ? (a.live_on ? "Connected · running for real" : "Connected · live switched off") : soon ? (privateLink ? "Not connected" : "Coming soon") : a.setup_note ? "Signed in · one step left" : `Not connected (${missing.length} item${missing.length === 1 ? "" : "s"} needed)`}</dd>
        <dt className="text-muted-foreground">Login needed</dt><dd>{a.login}</dd>
        <dt className="text-muted-foreground">Approval</dt><dd>{a.id === "ghl_full" ? "Contact messages and notifications always need your approval." : a.standing?.on ? `Standing permission ON${a.standing.daily_cap ? ` up to ${a.standing.daily_cap}/day` : ""}` : `${a.setup_ops?.length ? "Setting things up runs straight away; " : ""}every ${a.gated_ops.join(" / ").replace(/_/g, " ") || "send"} asks you first (default)`}</dd>
        {a.last_test && <><dt className="text-muted-foreground">Last check</dt><dd className={a.last_test.ok ? "text-ok" : "text-bad"}>{a.last_test.ok ? "OK: " : "Failed: "}{a.last_test.message}</dd></>}
      </dl>
      {a.reconnect?.text && <p className="mt-2 text-[12px] font-medium text-bad">{a.reconnect.text}</p>}
      {!a.connected && a.setup_note && <p className="mt-2 text-[12.5px] font-medium text-warn" data-testid="ex-setup-note">{a.setup_note}</p>}
      {canEdit && !a.connected && a.pick && <PickChoice<Area & { message?: string }> pick={a.pick} onDone={(r) => { setA(r); setMsg(r.message || "Saved."); }} />}
      {a.live_note && <p className="mt-2 text-[12px] text-muted-foreground">{a.live_note}</p>}
      {!a.connected && /mail|email/i.test(`${a.id} ${a.label}`) && (
        <p className="mt-2 rounded-[10px] border border-warn/40 bg-warn/[0.06] px-3 py-2 text-[12.5px]" role="note" data-testid="ex-mail-off">
          Email isn't configured yet, so no message can leave: anything written is kept as a draft for you to copy or send yourself.{a.practice_on ? " Practice mode only simulates a send." : ""}
        </p>)}
      {canEdit ? (
        <div className="mt-4 grid gap-3">
          {privateLink}
          {soon && !privateLink && (
            <div className="grid gap-1 rounded-[12px] border border-border bg-muted/40 px-4 py-3 text-[13px]" data-testid="ex-coming-soon">
              <span className="font-medium">Coming soon</span>
              <span className="text-muted-foreground">We're finishing this connection. It will appear here as soon as it's ready.</span>
            </div>)}
          {o && o.provider !== "meta" && !soon && (o.rolling_out && !a.connected ? (
            <div className="grid gap-1 rounded-[12px] border border-border bg-muted/40 px-4 py-3 text-[13px]" data-testid="ex-rolling-out">
              <span className="font-medium">Connecting with {o.label}: rolling out</span>
              <span className="text-muted-foreground">{o.alternative || "This one-click connection isn't open yet."}</span>
            </div>
          ) : o.ready ? (
            <div className="grid gap-1.5 rounded-[12px] border border-border px-4 py-3 text-[13px]" data-testid="ex-oauth">
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" className={primary} disabled={!!busy} onClick={startOAuth}>{busy === "oauth" ? <Loader2 size={13} className="animate-spin" /> : <ShieldCheck size={13} />} {a.connected ? `Reconnect with ${o.label}` : `Connect with ${o.label}`}</button>
                {a.connected && <button type="button" className={btn} disabled={!!busy} onClick={disconnect}>Disconnect</button>}
              </div>
              <span className="text-[12px] text-muted-foreground">You sign in on {a.id === "ghl_full" ? "your CRM" : o.label}'s own page and approve access; I never see your password. {o.account ? `Connected as ${o.account}.` : ""}</span>
            </div>
          ) : o.missing.length > 0 && (
            <div className="grid gap-1 rounded-[12px] border border-warn/40 bg-warn/5 px-4 py-3 text-[12.5px]" data-testid="ex-oauth-missing">
              <span className="flex items-center gap-1.5 font-medium"><AlertTriangle size={13} /> {o.label} app credentials missing</span>
              <span className="text-muted-foreground">One-click connect needs the server's {o.label} developer app. Set {o.missing.join(" and ")}, register this redirect URI, then restart:</span>
              <code className="break-all rounded bg-muted px-2 py-1 text-[11.5px]">{o.redirect_uri}</code>
              <span className="text-muted-foreground">Step by step: {o.docs}. Until then you can paste the details by hand below.</span>
            </div>
          ))}
          {!privateLink && !soon && <div className="flex flex-wrap gap-2"><button type="button" className={btn} onClick={() => setOpen(!open)}><KeyRound size={13} /> {a.connected ? "Replace details" : (o && o.ready && o.provider !== "meta" ? "Or paste the details by hand" : "Add the details")}</button></div>}
          {open && !soon && !a.pick && (
            <form className="grid gap-2 rounded-[12px] border border-border px-4 py-3" onSubmit={(e) => { e.preventDefault(); run("save", async () => {
              const r = await api<Area & { test?: { ran: boolean; ok?: boolean; message?: string } }>(`${E}/areas/${a.id}/connect`, { values: vals });
              setA(r); setVals({}); setOpen(!r.connected); if (r.test?.ran) setMsg(r.test.ok ? `Checked: ${r.test.message}` : `Saved, but the check failed: ${r.test.message}`); }); }}>
              <p className="text-[12.5px] text-muted-foreground">{a.how}</p>
              {a.fields.filter((f) => !f.hidden).map(fieldRow)}
              {a.fields.some((f) => f.hidden) && <details className="text-[12.5px]" data-testid="ex-advanced"><summary className="cursor-pointer text-muted-foreground">Advanced: type it in by hand</summary><div className="mt-2 grid gap-2">{a.fields.filter((f) => f.hidden).map(fieldRow)}</div></details>}
              <p className="text-[12px] text-muted-foreground">Stored encrypted for this workspace only and never shown again. The check is a single read; nothing is sent.</p>
              <button type="submit" className={primary} disabled={!!busy || !Object.values(vals).some((v) => v.trim())}>{busy === "save" ? <Loader2 size={13} className="animate-spin" /> : <ShieldCheck size={13} />} Save and check</button>
            </form>
          )}
          {!a.connected && (a.mode === "setup" || a.practice_on) && (
            <label className="flex items-center justify-between gap-3 rounded-[12px] border border-border px-4 py-3 text-[13px]" data-testid="ex-practice"><span><span className="font-medium">Practice mode (optional)</span>
              <span className="block text-[12px] text-muted-foreground">Until it's connected nothing runs. Turn this on to rehearse with a labelled simulator: simulated results, nothing sent or spent.</span></span>
              <input type="checkbox" checked={!!a.practice_on} disabled={!!busy} onChange={(e) => run("practice", async () => setA(await api<Area>(`${E}/areas/${a.id}/practice`, { on: e.target.checked })))} /></label>
          )}
          {a.connected && (
            <label className="flex items-center justify-between gap-3 rounded-[12px] border border-border px-4 py-3 text-[13px]"><span><span className="font-medium">Run for real</span>
              <span className="block text-[12px] text-muted-foreground">{a.practice_on ? "Off = the practice simulator." : "Off = nothing runs."} Even when on, sends, spend and posts still ask you first.</span></span>
              <input type="checkbox" checked={a.live_on} disabled={!!busy} onChange={(e) => run("live", async () => setA(await api<Area>(`${E}/areas/${a.id}/live`, { on: e.target.checked })))} /></label>
          )}
          {a.id === "ghl_full" ? <p>Standing permission can cover internal CRM changes only. Anything sent to a contact always needs a tap.</p> : <div className="grid gap-2 rounded-[12px] border border-border px-4 py-3 text-[13px]">
            <label className="flex items-center justify-between gap-3"><span><span className="font-medium">Standing permission (optional)</span>
              <span className="block text-[12px] text-muted-foreground">{a.spend ? "Lets me spend without asking each time, up to a daily cap. Anything over the cap still asks." : "Lets me send without asking each time. Off by default."}</span></span>
              <input type="checkbox" checked={!!a.standing?.on} disabled={!!busy || (a.spend && !a.standing?.on && !(Number(cap) > 0))}
                onChange={(e) => run("standing", async () => setA(await api<Area>(`${E}/areas/${a.id}/standing`, { on: e.target.checked, daily_cap: a.spend ? Number(cap) || null : null })))} /></label>
            {a.spend && !a.standing?.on && <input className={input} inputMode="decimal" aria-label="Daily spend cap for standing permission" placeholder="Daily cap (e.g. 50)" value={cap} onChange={(e) => setCap(e.target.value)} />}
          </div>}
        </div>
      ) : <p className="mt-3 text-[12.5px] text-muted-foreground">Only the workspace owner can connect this.</p>}
      {msg && <p className="mt-2 text-[12.5px] text-ok">{msg}</p>}
      {err && <p className="mt-2 flex items-center gap-1.5 text-[12.5px] text-bad"><AlertTriangle size={13} /> {err}</p>}
    </div>
  );
}

const fmt = (v: unknown): string => v == null ? "–" : Array.isArray(v) ? v.map(fmt).join(", ") : typeof v === "object" ? JSON.stringify(v).slice(0, 80) : String(v);
const MONEY = new Set(["spend", "cpa", "cpl", "cost", "budget", "daily_budget", "was", "now", "amount", "revenue", "most_it_can_spend"]);
const money2 = (n: number) => n.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const cell = (k: string, v: unknown): string => (MONEY.has(k) && typeof v === "number" ? money2(v) : fmt(v));
const TERMINAL = new Set(["done", "failed", "rejected"]);

export function ExActionCard({ c }: { c: Any }) {
  const [x, setX] = React.useState<Action>(c.action as Action);
  const canApprove = Boolean(c.can_approve);
  const [busy, setBusy] = React.useState(""); const [err, setErr] = React.useState("");
  const first = React.useRef(x?.status);
  // the event snapshot can be stale after a reload: read the current state once
  React.useEffect(() => { if (x?.id && !TERMINAL.has(x.status)) api<Action>(`${E}/actions/${x.id}`).then(setX).catch(() => refreshFailed("Could not check the action status. Refresh to try again.")); }, [x?.id]);   // eslint-disable-line react-hooks/exhaustive-deps
  // once it settles, ask the chat to refresh the reply text under the card (the server rewrote "Tap Approve…")
  React.useEffect(() => {
    if (!x || !TERMINAL.has(x.status) || TERMINAL.has(first.current || "")) return;
    first.current = x.status;
    const t = window.setTimeout(() => window.dispatchEvent(new CustomEvent("opai:ex-settled", { detail: { id: x.id } })), 400);
    return () => window.clearTimeout(t);
  }, [x?.status, x?.id]);   // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => {
    if (x?.status !== "running") return;
    const t = setInterval(() => { api<Action>(`${E}/actions/${x.id}`).then(setX).catch(() => refreshFailed("Could not check the action status. Refresh to try again.")); }, 1500); return () => clearInterval(t);
  }, [x?.status, x?.id]);
  if (!x) return null;
  const decide = (d: "approved" | "rejected") => { setBusy(d); setErr(""); api<Action>(`${E}/actions/${x.id}/decide`, { decision: d }).then(setX).catch((e) => setErr(errText(e))).finally(() => setBusy("")); };
  const res = (x.result && typeof x.result === "object" && !Array.isArray(x.result) ? Object.entries(x.result).filter(([k]) => k !== "rows").slice(0, 8) : []) as [string, unknown][];
  // P47 truthful states: "requested" (we asked) is never shown as "confirmed" (the provider answered). Practice results are simulated.
  const confirmed = x.status === "done" && x.mode === "live" && res.length > 0;
  const title = x.status === "awaiting" ? "Ready for your approval"
    : x.status === "running" ? "Requested, waiting for the provider's answer…"
    : x.status === "done" ? (x.mode === "live" ? (confirmed ? "Confirmed by the provider" : "Requested, no receipt back yet") : x.mode === "practice" ? "Done in practice (simulated)" : "Done")
    : x.status === "failed" ? "Stopped, nothing sent"
    : x.status === "rejected" ? "Not approved, nothing sent"
    : x.status === "unknown" ? "Requested, outcome unknown"
    : x.status === "expired" ? "Expired, not run" : x.status;
  return (
    <div className={shell} data-testid="ex-action" data-status={x.status} data-mode={x.mode}>
      <div className="flex items-center justify-between gap-3"><p className={eyebrow}>{x.summary.area_label} · {title}</p><ModeTag mode={x.mode} /></div>
      <p className="mt-2 text-[14px] leading-snug">{x.summary.text}</p>
      {x.summary.gate && <p className="mt-1 text-[12px] text-muted-foreground">{x.summary.gate === "spend" ? "This spends money" : x.summary.gate === "send" ? "This sends a message" : x.summary.gate === "change" ? "This changes a live ad account" : x.summary.gate === "write" ? "This writes to your connected account" : x.summary.gate === "publish" ? "This publishes a page" : "This posts publicly"}{x.auto ? ", done under your standing permission." : ", so it needs your tap."}</p>}
      {x.status === "awaiting" && (canApprove ? (
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" className={primary} disabled={!!busy} onClick={() => decide("approved")}>{busy === "approved" ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} Approve</button>
          <button type="button" className={btn} disabled={!!busy} onClick={() => decide("rejected")}><X size={13} /> Don't do it</button>
        </div>) : <p className="mt-3 text-[12.5px] text-muted-foreground">Waiting for the workspace owner's approval (also in the approval queue).</p>)}
      {x.status === "running" && <p className="mt-3 flex items-center gap-1.5 text-[13px] text-muted-foreground" role="status"><Loader2 size={13} className="animate-spin" /> Requested. It counts as done only when the provider confirms.</p>}
      {x.status === "failed" && x.error && <div className="mt-3 rounded-[12px] border border-bad/30 bg-bad/[0.05] px-3 py-2 text-[13px]" role="alert"><p className="font-medium">{x.error.message}</p>{x.error.fix && !x.error.message?.toLowerCase().includes(x.error.fix.trim().toLowerCase()) && <p className="text-muted-foreground">{x.error.fix}</p>}</div>}
      {x.status === "unknown" && <div className="mt-3 rounded-[12px] border border-warn/40 bg-warn/[0.06] px-3 py-2 text-[13px]" role="alert" data-testid="ex-unknown">
        <p className="font-medium">{x.error?.message || "The request went out, but the provider's answer never came back, so it is unknown whether it went through."}</p>
        <p className="text-muted-foreground">{x.error?.fix || `Nothing was retried. Check ${x.summary.area_label} before asking again, so nothing is sent or charged twice.`}</p></div>}
      {x.status === "expired" && <p className="mt-3 text-[13px] text-muted-foreground" data-testid="ex-expired">Nobody approved this in time, so it never ran and nothing was sent, posted or charged. Ask again if you still want it.</p>}
      {x.status === "done" && x.mode === "live" && !confirmed && <p className="mt-3 text-[13px] text-muted-foreground" data-testid="ex-requested">The request was accepted but no confirmation came back yet. Check {x.summary.area_label} before treating it as sent.</p>}
      {x.status === "done" && x.mode === "practice" && <p className="mt-3 text-[12.5px] text-muted-foreground">Practice run: these results are simulated. Nothing was sent, posted or charged.</p>}
      {x.status === "done" && res.length > 0 && (
        <dl className="mt-3 grid grid-cols-[130px_minmax(0,1fr)] gap-x-3 gap-y-1 text-[12.5px]">{res.map(([k, v]) => <React.Fragment key={k}><dt className="text-muted-foreground">{k.replace(/_/g, " ")}</dt><dd className="break-all">{cell(k, v)}</dd></React.Fragment>)}</dl>)}
      {x.calls?.length > 0 && <details className="mt-2 text-[12px] text-muted-foreground"><summary className="cursor-pointer">{x.calls.length} API call{x.calls.length === 1 ? "" : "s"}{x.mode === "live" ? "" : x.mode === "setup" ? " (not run)" : " (simulated)"}</summary>
        <ul className="mt-1 grid gap-0.5">{x.calls.map((k, i) => <li key={i} className="break-all font-mono text-[11px]">{k.method === "GET" ? "Read" : k.method === "DELETE" ? "Remove" : "Send"}: {k.url}</li>)}</ul></details>}
      {err && <p className="mt-2 text-[12.5px] text-bad">{err}</p>}
    </div>
  );
}

export function ExTableCard({ c }: { c: Any }) {
  const cols = ((c.cols ?? []) as (string | [string, string])[]).map((col): [string, string] => typeof col === "string" ? [col, col] : col);
  const rows = ((c.rows ?? []) as Any[]).map(row => Array.isArray(row) ? Object.fromEntries(cols.map(([key], index) => [key, row[index]])) : row);
  return (
    <div className={shell} data-testid="ex-table">
      <div className="flex items-center justify-between gap-3"><p className={eyebrow}>{String(c.title || "Results")}</p>{c.tag ? <span className="rounded-full bg-warn/10 px-2 py-0.5 text-[11px] font-medium text-warn">{String(c.tag)}</span> : <ModeTag mode={String(c.mode)} />}</div>
      <div className="mt-3 overflow-x-auto"><table className="w-full text-[12.5px]"><thead><tr className="text-left text-muted-foreground">{cols.map(([k, l]) => <th key={k} className="whitespace-nowrap py-1 pr-3 font-medium">{l}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i} className="border-t border-border">{cols.map(([k]) => <td key={k} className={k === "verdict" ? "py-1.5 pr-3 font-medium" : "whitespace-nowrap py-1.5 pr-3"}>{cell(k, r[k])}</td>)}</tr>)}</tbody></table></div>
      {!rows.length && <p className="mt-2 text-[13px] text-muted-foreground">Nothing yet.</p>}
      {c.note ? <p className="mt-2 text-[12px] text-muted-foreground">{String(c.note)}</p> : null}
    </div>
  );
}

