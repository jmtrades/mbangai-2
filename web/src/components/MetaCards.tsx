import { refreshFailed } from "@/components/ActionNotice";
/** Run-ads-in-Meta chat cards: Connect Meta, campaign builder preview + one-tap spend approval, live status, performance table.
 *  Spend, pauses and budget changes only happen after the owner's tap (the standing cap is locked off for launch). */
import * as React from "react";
import { AlertTriangle, Check, Circle, ExternalLink, KeyRound, Loader2, Lock, Pause, RefreshCw, ShieldCheck, TrendingUp, X } from "lucide-react";
import { ASK_API } from "@/lib/brand";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { shell } from "@/components/AgentPlus";
import { CtaLink } from "@/components/CtaLink";

type Any = Record<string, unknown>;
const M = `${ASK_API}/meta`;
const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
const btn = "inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30 disabled:opacity-50";
const primary = "inline-flex items-center gap-1.5 rounded-full bg-foreground px-4 py-2 text-[13px] font-medium text-background hover:opacity-90 disabled:opacity-50";
const input = "w-full rounded-[10px] border border-border bg-background px-3 py-2 text-[13px] outline-none focus:border-foreground/40";

interface Status { mode: "practice" | "live"; connected: boolean; oauth_ready: boolean; login_for_business: boolean; token_source: string | null; ad_account_id: string | null; ad_account_name: string | null;
  page_id: string | null; page_name: string | null; pixel_id: string | null; pixel_name: string | null; live_enabled: boolean; live_blockers: string[]; auto_cap: number; auto_locked?: boolean; currency: string;
  target_cpr: number; setup_needed: string[]; practice_label: string; graph_version: string; can_edit?: boolean }
interface Summary { daily_txt?: string; max_total_txt?: string; end_txt?: string; days?: number; adsets?: number; per_adset_txt?: string; was_txt?: string; change_txt?: string; mode?: string }
interface Creative { kind: string; headline: string; text: string; cta: string; preview_url?: string | null }
interface Spec { name?: string; structure?: string; objective?: string; optimization_goal?: string; event?: string | null; result_label?: string; link?: string; countries?: string[]; age?: number[];
  placements?: string; advantage_audience?: boolean; creatives?: Creative[]; items?: { name: string; old: number; new: number; currency: string }[] }
interface Action { id: string; kind: "launch" | "scale" | "resume" | "pause"; status: string; mode: string; spec: Spec; summary: Summary; progress: { label: string; status: string; detail?: string }[];
  result: Any | null; error: { message?: string; fix?: string } | string | null; auto?: boolean; can_approve?: boolean }
interface Row { adset_id: string; name: string; preview_url?: string | null; status: string; daily_budget: number | null; spend: number; impressions: number; ctr: number; results: number;
  result_label: string; cpr: number | null; currency: string; verdict: string; why: string; kb?: string }
interface Perf { mode: string; rows: Row[]; totals?: { spend: number; results: number; daily: number; cpr: number | null }; target: number; currency?: string }

const money = (v: number | null | undefined, cur = "GBP") => v == null ? "–" : new Intl.NumberFormat("en-GB", { style: "currency", currency: cur || "GBP", maximumFractionDigits: v % 1 ? 2 : 0 }).format(v);
const errText = (e: unknown) => e instanceof ApiError ? e.message : "Something went wrong. Try again.";

function ModeBadge({ mode }: { mode?: string }) {
  return mode === "live"
    ? <span className="rounded-full bg-bad/10 px-2 py-0.5 text-[11px] font-medium text-bad">LIVE · real money</span>
    : <span className="rounded-full bg-warn/10 px-2 py-0.5 text-[11px] font-medium text-warn">Practice account · no real spend, sample numbers</span>;
}

/* ------------------------------------------------------------------ Connect Meta */
export function MetaConnectCard({ c }: { c: Any }) {
  const [s, setS] = React.useState<Status>(c.status as Status);
  const canEdit = Boolean(c.can_edit ?? s?.can_edit);
  const [tok, setTok] = React.useState(""); const [sec, setSec] = React.useState(""); const [showTok, setShowTok] = React.useState(false);
  const [assets, setAssets] = React.useState<{ accounts: { id: string; name: string; currency?: string; usable?: boolean }[]; pages: { id: string; name: string }[]; pixels: Record<string, { id: string; name: string }[]> } | null>(null);
  const [pick, setPick] = React.useState({ account: "", page: "", pixel: "" });
  const [cap, setCap] = React.useState(String(s?.auto_cap || ""));
  const [busy, setBusy] = React.useState(""); const [err, setErr] = React.useState("");
  React.useEffect(() => { api<Status>(`${M}/status`).then(setS).catch(() => refreshFailed("Could not check the connection status. Refresh to try again.")); }, []);
  const run = async (k: string, f: () => Promise<unknown>) => { setBusy(k); setErr(""); try { await f(); } catch (e) { setErr(errText(e)); } finally { setBusy(""); } };
  const loadAssets = () => run("assets", async () => {
    const a = await api<NonNullable<typeof assets>>(`${M}/assets`); setAssets(a);
    setPick({ account: s.ad_account_id || a.accounts[0]?.id || "", page: s.page_id || a.pages[0]?.id || "", pixel: s.pixel_id || "" });
  });
  if (!s) return null;
  const acct = assets?.accounts.find((a) => a.id === pick.account);
  return (
    <div className={shell} data-testid="meta-connect">
      <div className="flex items-center justify-between gap-3"><p className={eyebrow}>Connect Meta · Graph {s.graph_version}</p><ModeBadge mode={s.mode} /></div>
      {!s.oauth_ready && (
        <div className="mt-3 rounded-[12px] border border-warn/30 bg-warn/[0.06] px-4 py-3 text-[13px]">
          <p className="flex items-center gap-2 font-medium"><AlertTriangle size={14} className="text-warn" /> Facebook sign-in isn't set up on this server yet</p>
          <p className="mt-1 text-muted-foreground">To show a “Continue with Facebook” button, the server needs a Meta app: {s.setup_needed.join(", ")}. The app needs Advanced Access to ads_management, ads_read, business_management, pages_show_list, pages_read_engagement and pages_manage_ads (App Review + Business Verification). Until then you can paste a system-user token below, or keep practising in the simulated account.</p>
          <p className="mt-1 text-muted-foreground" data-testid="meta-redirect">Redirect URI: <code>https://mbangai.com/api/assistant/meta/oauth/callback</code>. Add this to Facebook Login for Business → Valid OAuth Redirect URIs. Data deletion callback: <code>https://mbangai.com/meta/data-deletion</code>.</p>
        </div>
      )}
      <dl className="mt-3 grid grid-cols-[120px_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-[13px]">
        <dt className="text-muted-foreground">Account</dt><dd>{s.connected ? `Connected (${s.token_source === "oauth" ? "Facebook sign-in" : "system-user token"})` : "Not connected"}</dd>
        <dt className="text-muted-foreground">Ad account</dt><dd>{s.ad_account_id ? `${s.ad_account_name || ""} ${s.ad_account_id}` : "–"}</dd>
        <dt className="text-muted-foreground">Facebook Page</dt><dd>{s.page_id ? (s.page_name || s.page_id) : "–"}</dd>
        <dt className="text-muted-foreground">Pixel</dt><dd>{s.pixel_id ? (s.pixel_name || s.pixel_id) : "None (optimises for landing page views)"}</dd>
        <dt className="text-muted-foreground">Auto-optimise</dt><dd>{s.auto_cap ? `On below ${money(s.auto_cap, s.currency)}/day total` : "Off: every spend increase asks you first"}</dd>
      </dl>
      {canEdit ? (
        <div className="mt-4 grid gap-3">
          <div className="flex flex-wrap gap-2">
            {s.oauth_ready && <button type="button" className={primary} disabled={!!busy} onClick={() => run("oauth", async () => { const r = await api<{ url: string }>(`${M}/oauth/start`, {}); window.location.href = r.url; })}>{busy === "oauth" ? <Loader2 size={13} className="animate-spin" /> : <ExternalLink size={13} />} Continue with Facebook</button>}
            <button type="button" className={btn} onClick={() => setShowTok(!showTok)}><KeyRound size={13} /> {s.connected ? "Replace token" : "Paste a system-user token"}</button>
            {s.connected && <button type="button" className={btn} disabled={!!busy} onClick={loadAssets}>{busy === "assets" ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />} Choose ad account, Page, pixel</button>}
            {!s.connected && <button type="button" className={btn} disabled={!!busy} onClick={loadAssets}>See the practice account</button>}
          </div>
          {showTok && (
            <form className="grid gap-2 rounded-[12px] border border-border px-4 py-3" onSubmit={(e) => { e.preventDefault(); run("tok", async () => { const r = await api<{ status: Status }>(`${M}/token`, { token: tok, app_secret: sec }); setS(r.status); setTok(""); setSec(""); setShowTok(false); }); }}>
              <p className="text-[12.5px] text-muted-foreground">Business Settings → Users → System users → Generate token (with ads_management, ads_read, business_management, pages_show_list, pages_manage_ads). It's checked with Meta, then stored encrypted for this workspace only and never shown again.</p>
              <input className={input} type="password" autoComplete="off" aria-label="System-user access token" placeholder="System-user access token" value={tok} onChange={(e) => setTok(e.target.value)} />
              <input className={input} type="password" autoComplete="off" aria-label="App secret of that Meta app" placeholder="App secret of that Meta app" value={sec} onChange={(e) => setSec(e.target.value)} />
              <button type="submit" className={primary} disabled={!!busy || tok.length < 20}>{busy === "tok" ? <Loader2 size={13} className="animate-spin" /> : <ShieldCheck size={13} />} Check and save</button>
            </form>
          )}
          {assets && (
            <div className="grid gap-2 rounded-[12px] border border-border px-4 py-3 text-[13px]">
              {assets.accounts.length ? <>
                <label className="grid gap-1"><span className="text-muted-foreground">Ad account</span>
                  <select className={input} value={pick.account} onChange={(e) => setPick({ ...pick, account: e.target.value, pixel: "" })}>{assets.accounts.map((a) => <option key={a.id} value={a.id} disabled={a.usable === false}>{a.name} · {a.id}{a.currency ? ` · ${a.currency}` : ""}{a.usable === false ? " · not active" : ""}</option>)}</select></label>
                <label className="grid gap-1"><span className="text-muted-foreground">Facebook Page the ads run as</span>
                  <select className={input} value={pick.page} onChange={(e) => setPick({ ...pick, page: e.target.value })}>{assets.pages.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
                <label className="grid gap-1"><span className="text-muted-foreground">Pixel (for lead optimisation)</span>
                  <select className={input} value={pick.pixel} onChange={(e) => setPick({ ...pick, pixel: e.target.value })}><option value="">No pixel</option>{(assets.pixels[pick.account] ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
                {s.connected && <button type="button" className={primary} disabled={!!busy || !pick.account} onClick={() => run("sel", async () => setS(await api<Status>(`${M}/select`, { account_id: pick.account, page_id: pick.page, pixel_id: pick.pixel, currency: acct?.currency,
                  names: { account: acct?.name, page: assets.pages.find((p) => p.id === pick.page)?.name, pixel: (assets.pixels[pick.account] ?? []).find((p) => p.id === pick.pixel)?.name } })))}>{busy === "sel" ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} Use these</button>}
                {!s.connected && <p className="text-[12px] text-muted-foreground">This is the simulated practice account. Connect your own to pick a real one.</p>}
              </> : <p className="text-muted-foreground">No ad accounts on this login. Add the system user to your ad account in Business Settings.</p>}
            </div>
          )}
          {s.connected && s.ad_account_id && (
            <div className="grid gap-2 rounded-[12px] border border-border px-4 py-3 text-[13px]">
              <label className="flex items-center justify-between gap-3"><span><span className="font-medium">Run in my real account</span><span className="block text-[12px] text-muted-foreground">Off = everything runs in the practice account. Even when on, each launch or budget increase still needs your tap.</span></span>
                <input type="checkbox" checked={s.live_enabled} disabled={!!busy} onChange={(e) => run("live", async () => setS(await api<Status>(`${M}/live`, { on: e.target.checked })))} /></label>
              {s.live_enabled && s.live_blockers.length > 0 && <p className="text-[12px] text-warn">Still practice because: {s.live_blockers.join("; ")}.</p>}
            </div>
          )}
          {s.auto_locked ? (
          <div className="grid gap-1 rounded-[12px] border border-border px-4 py-3 text-[13px]" data-testid="meta-auto-locked">
            <p className="flex items-center gap-1.5 font-medium"><Lock size={13} aria-hidden /> Auto-optimise: locked to approval</p>
            <p className="text-[12px] text-muted-foreground">Anything that touches your ad account (pausing, raising or lowering a budget, launching) waits for your tap. I line the changes up; you approve each one.</p>
          </div>
          ) : (
          <div className="grid gap-2 rounded-[12px] border border-border px-4 py-3 text-[13px]">
            <p className="font-medium">Standing permission to auto-optimise (optional)</p>
            <p className="text-[12px] text-muted-foreground">Below this total daily budget I may pause losers and raise winners by up to 20% a day without asking. Leave empty to keep it off (pausing is always allowed; raising spend always asks).</p>
            <div className="flex gap-2"><input className={input} inputMode="decimal" aria-label="Daily budget cap for standing permission" placeholder={`e.g. 100 (${s.currency}/day)`} value={cap} onChange={(e) => setCap(e.target.value.replace(/[^0-9.]/g, ""))} />
              <button type="button" className={btn} disabled={!!busy} onClick={() => run("cap", async () => setS(await api<Status>(`${M}/cap`, { amount: Number(cap) || 0 })))}>Save</button>
              {s.auto_cap > 0 && <button type="button" className={btn} disabled={!!busy} onClick={() => run("cap", async () => { setCap(""); setS(await api<Status>(`${M}/cap`, { amount: 0 })); })}>Turn off</button>}</div>
          </div>
          )}
          {s.connected && <button type="button" className="justify-self-start text-[12px] text-muted-foreground hover:text-bad" disabled={!!busy} onClick={() => run("dc", async () => setS(await api<Status>(`${M}/disconnect`, {})))}>Disconnect Meta</button>}
        </div>
      ) : <p className="mt-3 text-[12.5px] text-muted-foreground">Only the workspace owner can connect Meta or approve spend.</p>}
      {err && <p className="mt-2 text-[12.5px] text-bad">{err}</p>}
    </div>
  );
}

/* ------------------------------------------------------------------ builder preview + approval + live status */
const OBJ: Record<string, string> = { OUTCOME_LEADS: "Leads", OUTCOME_TRAFFIC: "Traffic" };
const GOAL: Record<string, string> = { OFFSITE_CONVERSIONS: "Conversions", LANDING_PAGE_VIEWS: "Landing page views" };
const CTA_TXT = (c: string) => c.toLowerCase().replace(/_/g, " ").replace(/^./, (x) => x.toUpperCase());

export function MetaActionCard({ c }: { c: Any }) {
  const [a, setA] = React.useState<Action>(c.action as Action);
  const [busy, setBusy] = React.useState(""); const [err, setErr] = React.useState("");
  const canApprove = Boolean(a?.can_approve ?? c.can_approve);
  const problems = (c.problems as string[] | undefined) ?? [];
  React.useEffect(() => {                         // the event is a snapshot: fetch the current state, then follow it while it runs
    if (!a?.id || problems.length) return;
    let stop = false; let t: number | undefined;
    const tick = async () => {
      try { const x = await api<Action>(`${M}/actions/${a.id}`); if (stop) return; setA(x); if (x.status === "running") t = window.setTimeout(tick, 1500); }
      catch { /* not allowed or gone: keep the snapshot */ }
    };
    tick(); return () => { stop = true; window.clearTimeout(t); };
  }, [a?.id, problems.length]);
  if (!a) return null;
  const s = a.spec ?? {}; const sm = a.summary ?? {};
  const decide = (d: "approve" | "reject") => async () => {
    setBusy(d); setErr("");
    try { const x = await api<Action>(`${M}/actions/${a.id}/${d}`, {}); setA(x);
      if (x.status === "running") { const poll = async () => { const y = await api<Action>(`${M}/actions/${a.id}`); setA(y); if (y.status === "running") window.setTimeout(poll, 1500); }; window.setTimeout(poll, 1200); } }
    catch (e) { setErr(errText(e)); } finally { setBusy(""); }
  };
  const scale = a.kind === "scale"; const pause = a.kind === "pause"; const simple = scale || pause;
  const title = problems.length ? "Campaign draft · needs a fix before it can run" : scale ? "Raise budget on winners" : pause ? "Pause ad sets" : a.kind === "resume" ? "Resume ad sets" : a.status === "done" ? "Campaign live" : a.status === "running" ? "Campaign builder · launching" : a.status === "failed" ? "Campaign builder · stopped" : a.status === "rejected" || a.status === "expired" ? "Campaign builder" : "Campaign builder · ready to launch";
  const st: Record<string, [string, string]> = { awaiting: ["Waiting for your OK", "text-warn"], running: ["Running in Meta…", "text-signal"], done: [simple ? "Done" : "Live", "text-ok"], failed: ["Stopped", "text-bad"], rejected: [pause ? "Cancelled. Nothing changed in Meta" : "Cancelled. Nothing was created or spent", "text-muted-foreground"], expired: ["Expired. Ask again to re-check numbers", "text-muted-foreground"] };
  const [stTxt, stCls] = st[a.status] ?? [a.status, "text-muted-foreground"];
  const errObj = typeof a.error === "string" ? { message: a.error } : a.error;
  return (
    <div className={shell} data-testid={`meta-action-${a.kind}`}>
      <div className="flex items-center justify-between gap-3"><p className={eyebrow}>{title}</p><ModeBadge mode={a.mode} /></div>
      {!simple && s.name && <p className="mt-1.5 text-[15px] font-semibold tracking-[-0.01em]">{s.name}</p>}
      {!simple && (
        <dl className="mt-2 grid grid-cols-[120px_minmax(0,1fr)] gap-x-3 gap-y-1 text-[12.5px]">
          <dt className="text-muted-foreground">Structure</dt><dd>{s.structure}</dd>
          <dt className="text-muted-foreground">Objective</dt><dd>{OBJ[s.objective ?? ""] ?? s.objective} · optimise for {GOAL[s.optimization_goal ?? ""] ?? s.optimization_goal}{s.event ? ` (pixel event ${s.event})` : ""}</dd>
          <dt className="text-muted-foreground">Audience</dt><dd>{(s.countries ?? []).join(", ")} · {s.age?.[0]}–{s.age?.[1]}{s.advantage_audience ? " · Advantage+ audience" : ""}</dd>
          <dt className="text-muted-foreground">Placements</dt><dd>{s.placements === "advantage" ? "Advantage+ placements (Facebook, Instagram, Messenger, Audience Network)" : s.placements}</dd>
          <dt className="text-muted-foreground">Sends people to</dt><dd className="truncate">{s.link || "–"}</dd>
        </dl>
      )}
      {!simple && (s.creatives ?? []).length > 0 && (
        <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-3">
          {(s.creatives ?? []).map((cr, i) => (
            <div key={i} className="overflow-hidden rounded-[12px] border border-border bg-background">
              <div className="grid aspect-square place-items-center bg-muted/40">{cr.preview_url ? (cr.kind === "video" && !/\.(jpe?g|png|webp)(\?|$)/i.test(cr.preview_url) ? <video src={cr.preview_url} muted playsInline preload="metadata" className="h-full w-full object-cover" /> : <img src={cr.preview_url} alt={cr.headline} className="h-full w-full object-cover" />) : <span className="text-[11px] text-muted-foreground">{cr.kind}</span>}</div>
              <div className="px-2.5 py-2"><p className="text-[10.5px] text-muted-foreground">Ad set {i + 1} · {sm.per_adset_txt}</p><p className="line-clamp-1 text-[12.5px] font-medium">{cr.headline}</p><p className="line-clamp-2 text-[11.5px] text-muted-foreground">{cr.text}</p>{s.link ? <a href={s.link} target="_blank" rel="noopener noreferrer" className="mt-1 inline-flex rounded-full bg-foreground px-2 py-0.5 text-[10.5px] font-medium text-background">{CTA_TXT(cr.cta)}</a> : <CtaLink label={CTA_TXT(cr.cta)} compact />}</div>
            </div>
          ))}
        </div>
      )}
      {simple && <p className="mt-2 text-[13px]">{sm.change_txt}</p>}
      {pause && a.status === "awaiting" && <p className="mt-1 text-[12px] text-muted-foreground">Pausing changes your ad account, so it waits for your tap. Nothing has changed yet.</p>}
      {problems.length > 0 ? (
        <ul className="mt-3 grid gap-1 rounded-[12px] border border-warn/30 bg-warn/[0.06] px-4 py-2.5 text-[12.5px]">{problems.map((p) => <li key={p} className="flex gap-2"><AlertTriangle size={13} className="mt-0.5 shrink-0 text-warn" />{p}</li>)}</ul>
      ) : pause ? null : (
        <div className="mt-3 grid grid-cols-3 gap-2 rounded-[12px] border border-border bg-background px-4 py-3" data-testid="meta-spend">
          <div><p className="text-[11px] text-muted-foreground">Daily budget</p><p className="text-[15px] font-semibold tabular-nums">{sm.daily_txt}</p>{scale && sm.was_txt && <p className="text-[11px] text-muted-foreground">was {sm.was_txt}</p>}</div>
          <div><p className="text-[11px] text-muted-foreground">Max total spend</p><p className="text-[15px] font-semibold tabular-nums">{sm.max_total_txt}</p><p className="text-[11px] text-muted-foreground">{sm.days} days</p></div>
          <div><p className="text-[11px] text-muted-foreground">Ends</p><p className="text-[15px] font-semibold">{sm.end_txt || "–"}</p></div>
        </div>
      )}
      {a.progress?.length > 0 && (
        <ul className="mt-3 grid gap-1 text-[12.5px]">{a.progress.map((p, i) => <li key={i} className="flex items-start gap-2">{p.status === "failed" ? <X size={13} className="mt-0.5 text-bad" /> : p.status === "running" ? <Loader2 size={13} className="mt-0.5 animate-spin" /> : <Check size={13} className="mt-0.5 text-ok" />}<span>{p.label}{p.detail ? <span className="text-muted-foreground"> · {p.detail}</span> : null}</span></li>)}</ul>
      )}
      {a.status === "done" && a.result && !simple && <p className="mt-2 text-[12.5px] text-muted-foreground">Campaign {String(a.result.campaign_id)} is live{a.mode === "practice" ? " in the practice account" : ""}. Ask “how are my ads doing?” any time; I'll judge each ad set once it has spent your target cost per result.</p>}
      {errObj?.message && <p className="mt-2 text-[12.5px] text-bad">{errObj.message}{errObj.fix ? <span className="text-muted-foreground"> {errObj.fix}</span> : null}</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <span className={cn("inline-flex items-center gap-1.5 text-[12.5px] font-medium", stCls)}>{a.status === "running" ? <Loader2 size={13} className="animate-spin" /> : <Circle size={8} className="fill-current" />} {problems.length ? "Not ready" : stTxt}{a.auto ? " (inside your standing cap)" : ""}</span>
        {a.status === "awaiting" && !problems.length && (canApprove ? <>
          <button type="button" className={primary} disabled={!!busy} onClick={decide("approve")} data-testid="meta-approve">{busy === "approve" ? <Loader2 size={13} className="animate-spin" /> : <ShieldCheck size={13} />} {pause ? "Approve pause" : scale ? `Approve ${sm.daily_txt}` : `Approve and launch · ${sm.daily_txt}`}</button>
          <button type="button" className={btn} disabled={!!busy} onClick={decide("reject")}>Cancel</button>
        </> : <span className="text-[12px] text-muted-foreground">The workspace owner approves spend.</span>)}
      </div>
      {a.status === "awaiting" && !problems.length && <p className="mt-2 text-[11.5px] text-muted-foreground">Nothing has been created or spent yet. Approving {scale ? "changes these budgets" : "uploads the creatives and creates the campaign, ad sets and ads, then sets them live"}; the max total is the most it can spend. You can pause any time.</p>}
      {err && <p className="mt-2 text-[12.5px] text-bad">{err}</p>}
    </div>
  );
}

/* ------------------------------------------------------------------ performance table */
const VERDICT: Record<string, string> = { winner: "bg-ok/10 text-ok", loser: "bg-bad/10 text-bad", keep: "bg-ok/10 text-ok", rotate: "bg-warn/10 text-warn", hold: "bg-muted text-muted-foreground", learning: "bg-muted text-muted-foreground", paused: "bg-muted text-muted-foreground" };

export function MetaPerfCard({ c }: { c: Any }) {
  const [p, setP] = React.useState<Perf>(c.perf as Perf);
  const [busy, setBusy] = React.useState(""); const [err, setErr] = React.useState(""); const [note, setNote] = React.useState(String(c.note ?? ""));
  const [scaleAct, setScaleAct] = React.useState<Action | null>(null);
  const owner = Boolean(c.can_approve);
  const run = async (k: string, f: () => Promise<void>) => { setBusy(k); setErr(""); try { await f(); } catch (e) { setErr(errText(e)); } finally { setBusy(""); } };
  const refresh = () => run("ref", async () => setP(await api<Perf>(`${M}/perf`)));
  if (!p) return null;
  const cur = p.currency || "GBP"; const rows = p.rows ?? [];
  const losers = rows.filter((r) => r.verdict === "loser").length; const winners = rows.filter((r) => r.verdict === "winner").length;
  return (
    <div className={shell} data-testid="meta-perf">
      <div className="flex items-center justify-between gap-3"><p className={eyebrow}>How your ads are doing</p><ModeBadge mode={p.mode} /></div>
      {p.totals && <p className="mt-1.5 text-[13px]"><span className="font-semibold tabular-nums">{money(p.totals.spend, cur)}</span> spent · <span className="font-semibold tabular-nums">{p.totals.results}</span> {((l) => (p.totals.results === 1 && l.endsWith("s") ? l.slice(0, -1) : l))(rows[0]?.result_label ?? "results")} · <span className="font-semibold tabular-nums">{money(p.totals.cpr, cur)}</span> each · target {money(p.target, cur)} · {money(p.totals.daily, cur)}/day running</p>}
      {rows.length ? (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[620px] text-[12.5px]">
            <thead><tr className="text-left text-[11px] text-muted-foreground"><th className="pb-1.5 font-medium">Ad set</th><th className="whitespace-nowrap pb-1.5 pl-3 text-right font-medium">Budget</th><th className="whitespace-nowrap pb-1.5 pl-3 text-right font-medium">Spend</th><th className="whitespace-nowrap pb-1.5 pl-3 text-right font-medium">Results</th><th className="whitespace-nowrap pb-1.5 pl-3 text-right font-medium">Cost each</th><th className="whitespace-nowrap pb-1.5 pl-3 text-right font-medium">CTR</th><th className="min-w-[170px] pb-1.5 pl-4 font-medium">Verdict</th>{owner && <th />}</tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.adset_id} className="border-t border-border align-top">
                <td className="py-2 pr-2"><div className="flex items-center gap-2">{r.preview_url ? <img src={r.preview_url} alt="" className="h-8 w-8 rounded object-cover" /> : null}<span className="line-clamp-2 font-medium">{r.name}</span></div></td>
                <td className="whitespace-nowrap py-2 pl-3 text-right tabular-nums">{money(r.daily_budget, r.currency)}</td><td className="whitespace-nowrap py-2 pl-3 text-right tabular-nums">{money(r.spend, r.currency)}</td>
                <td className="whitespace-nowrap py-2 pl-3 text-right tabular-nums">{r.results}</td><td className="whitespace-nowrap py-2 pl-3 text-right tabular-nums">{money(r.cpr, r.currency)}</td><td className="whitespace-nowrap py-2 pl-3 text-right tabular-nums">{r.ctr}%</td>
                <td className="py-2 pl-4"><span className={cn("rounded-full px-2 py-0.5 text-[11px] font-medium capitalize", VERDICT[r.verdict] ?? "bg-muted")}>{r.verdict}</span><p className="mt-1 max-w-[220px] text-[11px] text-muted-foreground">{r.why}</p></td>
                {owner && <td className="py-2 pl-2">{r.status === "ACTIVE" && <button type="button" title="Pause this ad set" className="rounded-full p-1.5 hover:bg-muted" disabled={!!busy} onClick={() => run(r.adset_id, async () => { await api(`${M}/pause`, { adset_ids: [r.adset_id] }); setP(await api<Perf>(`${M}/perf`)); setNote(`Paused ${r.name}.`); })}>{busy === r.adset_id ? <Loader2 size={13} className="animate-spin" /> : <Pause size={13} />}</button>}</td>}
              </tr>
            ))}</tbody>
          </table>
        </div>
      ) : <p className="mt-2 text-[13px] text-muted-foreground">No campaigns launched from here yet. Say “launch these ads” after making some.</p>}
      {note && <p className="mt-2 text-[12.5px] text-muted-foreground">{note}</p>}
      {owner && rows.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" className={btn} disabled={!!busy || !losers} onClick={() => run("pl", async () => { const r = await api<{ action?: Action; proposed?: unknown[] }>(`${M}/pause`, { losers: true }); if (r.action) { setScaleAct({ ...r.action, can_approve: true }); setNote(`Pause for ${r.proposed?.length ?? 0} loser${r.proposed?.length === 1 ? "" : "s"} is ready below. Nothing changes in Meta until you approve.`); } else setNote("Nothing qualifies as a loser yet."); })}>{busy === "pl" ? <Loader2 size={13} className="animate-spin" /> : <Pause size={13} />} Pause losers{losers ? ` (${losers})` : ""}</button>
          <button type="button" className={btn} disabled={!!busy || !winners} onClick={() => run("sc", async () => { const r = await api<{ status: string; action?: Action }>(`${M}/scale`, { pct: 20 }); if (r.action) setScaleAct({ ...r.action, can_approve: true }); else setNote("No winner can be raised right now (max 20% per 24 hours)."); })}>{busy === "sc" ? <Loader2 size={13} className="animate-spin" /> : <TrendingUp size={13} />} Scale winner{winners > 1 ? "s" : ""} +20%</button>
          <button type="button" className={btn} disabled={!!busy} onClick={refresh}>{busy === "ref" ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />} Refresh</button>
        </div>
      )}
      {scaleAct && <div className="mt-3"><MetaActionCard c={{ action: scaleAct, can_approve: true }} /></div>}
      {err && <p className="mt-2 text-[12.5px] text-bad">{err}</p>}
    </div>
  );
}
