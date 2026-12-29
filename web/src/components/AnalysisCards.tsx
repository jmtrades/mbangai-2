import { refreshFailed } from "@/components/ActionNotice";
/** W2 chat cards: ad-account analysis (goal I) and per-user client memory (goal J).
 *  ads_analysis: every platform's pull status, the bottlenecks with evidence + fix, and one-tap fixes.
 *  "Prepare" only creates a gated action (ExActionCard); nothing changes until the owner approves it. */
import * as React from "react";
import { AlertTriangle, Building2, Globe, Loader2, Wrench } from "lucide-react";
import { ASK_API } from "@/lib/brand";
import { api, ApiError, send } from "@/lib/api";
import { shell } from "@/components/AgentPlus";
import { ExActionCard } from "@/components/ExecCards";

type Any = Record<string, unknown>;
const A = `${ASK_API}/ads-analysis`;
const C = `${ASK_API}/clients`;
const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
const btn = "inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30 disabled:opacity-50";
const errText = (e: unknown) => e instanceof ApiError ? e.message : "Something went wrong. Try again.";
const money = (n: unknown, cur = "GBP") => typeof n === "number" ? n.toLocaleString("en-GB", { style: "currency", currency: cur, maximumFractionDigits: n >= 100 ? 0 : 2 }) : "–";

interface Act { op: string; platform: string; id: string; name: string; label: string; why?: string; key: string }
interface Finding { id: string; type: string; severity: "high" | "medium" | "low"; platform: string; title: string; evidence: string[]; fix: string; actions: Act[]; mode?: string }
interface Plat { platform: string; label: string; mode: string; status: string; message?: string; fix?: string; note?: string; account?: { name?: string; currency?: string } | null;
  totals?: Record<string, number | null> | null; missing?: { what: string; fix?: string }[]; ads?: { id: string; name: string; creative?: { thumb?: string | null; title?: string | null } | null }[] }
interface Run { id: string; headline: string; demo: boolean; demo_tag: string; client?: string | null; range: { label: string; days: number }; platforms: Plat[]; findings: Finding[] }

const SEV: Record<string, string> = { high: "bg-bad/10 text-bad", medium: "bg-warn/10 text-warn", low: "bg-muted text-muted-foreground" };
const STATUS: Record<string, string> = { ok: "text-ok", partial: "text-warn", empty: "text-muted-foreground" };

function FixButton({ run, a }: { run: string; a: Act }) {
  const [out, setOut] = React.useState<Any | null>(null);
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState("");
  if (out) return <div className="mt-2"><ExActionCard c={out} /></div>;
  const go = () => { setBusy(true); setErr(""); api<Any>(`${A}/${run}/fix`, { key: a.key }).then(setOut).catch((e) => setErr(errText(e))).finally(() => setBusy(false)); };
  return (
    <span className="inline-flex flex-col">
      <button className={btn} disabled={busy} onClick={go} title={a.why} data-testid="aa-fix">{busy ? <Loader2 size={13} className="animate-spin" /> : <Wrench size={13} />}{a.label}</button>
      {err && <span className="mt-1 text-[11.5px] text-bad">{err}</span>}
    </span>
  );
}

export function AdsAnalysisCard({ c }: { c: Any }) {
  const r = c.run as Run;
  const [open, setOpen] = React.useState<Record<string, boolean>>({ f1: true, f2: true });
  if (!r) return null;
  const cur = r.platforms.find((p) => p.account?.currency)?.account?.currency ?? "GBP";
  return (
    <div className={shell} data-testid="ads-analysis">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className={eyebrow}>Ad account analysis · {r.range.label}{r.client ? ` · ${r.client}` : ""}</p>
        {r.demo && <span className="rounded-full bg-warn/10 px-2 py-0.5 text-[11px] font-medium text-warn">{r.demo_tag || "DEMO · simulated practice data"}</span>}
      </div>
      <p className="mt-2 text-[14px] leading-snug">{r.headline}</p>
      <div className="mt-3 grid gap-2 sm:grid-cols-3">
        {r.platforms.map((p) => (
          <div key={p.platform} className="rounded-[12px] border border-border px-3 py-2 text-[12.5px]">
            <div className="flex items-center justify-between gap-2"><span className="font-medium">{p.label}</span><span className={STATUS[p.status] ?? "text-bad"}>{p.status}</span></div>
            <p className="truncate text-muted-foreground">{p.account?.name ?? p.message ?? ""}</p>
            {p.totals && <p className="mt-1 tabular-nums">{money(p.totals.spend, cur)} spend · CPA {money(p.totals.cpa, cur)} · CTR {p.totals.ctr ?? "–"}%</p>}
            {p.fix && <p className="mt-1 text-warn">{p.fix}</p>}
            {p.note && <p className="mt-1 text-muted-foreground">{p.note}</p>}
            {(p.missing ?? []).map((m, i) => <p key={i} className="mt-1 text-warn">Missing {m.what}{m.fix ? `: ${m.fix}` : ""}</p>)}
          </div>
        ))}
      </div>
      <div className="mt-4 grid gap-2">
        {r.findings.length === 0 && <p className="text-[13px] text-muted-foreground">{r.platforms.some(p => p.mode === "live" && p.status === "ok") ? "No bottlenecks found in this range." : "No live results to assess. Check the connection and date range."}</p>}
        {r.findings.map((f) => (
          <div key={f.id} className="rounded-[12px] border border-border px-4 py-3">
            <button className="flex w-full items-start gap-2 text-left" onClick={() => setOpen((o) => ({ ...o, [f.id]: !o[f.id] }))}>
              <span className={`mt-0.5 rounded-full px-2 py-0.5 text-[10.5px] font-medium uppercase ${SEV[f.severity]}`}>{f.severity}</span>
              <span className="flex-1 text-[13.5px] font-medium leading-snug">{f.title}</span>
              <span className="text-[11px] text-muted-foreground">{f.type.replace(/_/g, " ")} · {f.platform}</span>
            </button>
            {open[f.id] && <>
              <ul className="mt-2 grid list-disc gap-0.5 pl-5 text-[12.5px] text-muted-foreground">{f.evidence.map((e, i) => <li key={i}>{e}</li>)}</ul>
              <p className="mt-2 text-[13px]"><span className="font-medium">Fix: </span>{f.fix}</p>
              {f.actions.length > 0 && <div className="mt-2 flex flex-wrap gap-2">{f.actions.map((a) => <FixButton key={a.key} run={r.id} a={a} />)}</div>}
            </>}
          </div>
        ))}
      </div>
      <p className="mt-3 flex items-center gap-1.5 text-[11.5px] text-muted-foreground"><AlertTriangle size={12} /> Fix buttons only prepare the change. Pause, scale and duplicate each wait for the owner's approval.</p>
    </div>
  );
}

interface Client { id: string; name: string; website?: string | null; status: string; research_status?: string | null; offer?: string | null; notes?: number;
  profile?: Record<string, unknown>; sources?: (string | { kind?: string; url?: string; title?: string; error?: string })[] | string | null; history?: { at: number; kind: string; text: string }[] }

const part = (v: unknown): { user?: string; web?: string } => {
  if (!v) return {}; if (typeof v === "string") return { user: v };
  const o = v as Any; const s = (x: unknown) => x == null ? undefined : typeof x === "string" ? x : Array.isArray(x) ? x.join(", ") : typeof x === "object" ? Object.values(x as Any).filter(Boolean).map(y => String(y).trim().replace(/^[·\s]+|[·\s]+$/g, "")).filter(Boolean).join(" · ") : String(x);
  return { user: s(o.user), web: s(o.web) };
};

function Profile({ cl: c0 }: { cl: Client }) {
  const [cl, setCl] = React.useState<Client>(c0);
  React.useEffect(() => {
    if (cl.research_status !== "running" && cl.research_status !== "queued") return;
    const t = setInterval(() => api<Client>(`${C}/${cl.id}`).then(setCl).catch(() => refreshFailed("Could not check the analysis status. Refresh to try again.")), 2000); return () => clearInterval(t);
  }, [cl.id, cl.research_status]);
  const p = cl.profile ?? {};
  const notes = Array.isArray(p.notes) ? (p.notes as { text?: string }[]).map((n) => typeof n === "string" ? n : n.text ?? "") : [];
  const raw = Array.isArray(cl.sources) ? cl.sources : typeof cl.sources === "string" && cl.sources ? (() => { try { return JSON.parse(cl.sources as string) as unknown[]; } catch { return []; } })() : [];
  const src = (raw as (string | { kind?: string; url?: string; title?: string; error?: string })[]).map((x) => typeof x === "string" ? x : x.error ? `${x.kind ?? "source"} unavailable` : (x.url ?? x.title ?? x.kind ?? "")).filter(Boolean);
  return (
    <div className={shell} data-testid="client-profile">
      <div className="flex items-center justify-between gap-2"><p className={eyebrow}>Client profile{cl.status === "removed" ? " · removed" : ""}</p>
        <span className="text-[11px] text-muted-foreground">research: {cl.research_status ?? "–"}</span></div>
      <p className="mt-1 flex items-center gap-2 text-[16px] font-medium"><Building2 size={16} />{cl.name}</p>
      {cl.website && <p className="flex items-center gap-1.5 text-[12.5px] text-muted-foreground"><Globe size={12} />{cl.website}</p>}
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        {["offer", "audience", "funnel", "ads"].map((k) => { const v = part(p[k]); return (
          <div key={k} className="rounded-[12px] border border-border px-3 py-2 text-[12.5px]">
            <p className="font-medium capitalize">{k}</p>
            {v.user && <p className="mt-0.5">{v.user}</p>}
            {v.web && <p className="mt-0.5 text-muted-foreground">{v.web} <span className="text-[10.5px] text-warn">[public web, unverified]</span></p>}
            {!v.user && !v.web && <p className="mt-0.5 text-muted-foreground">Nothing yet.</p>}
          </div>); })}
      </div>
      {notes.length > 0 && <div className="mt-3 text-[12.5px]"><p className="font-medium">Notes</p><ul className="mt-1 grid list-disc gap-0.5 pl-5">{notes.slice(-6).map((n, i) => <li key={i}>{n}</li>)}</ul></div>}
      {(cl.history ?? []).length > 0 && <details className="mt-3 text-[12.5px]"><summary className="cursor-pointer text-muted-foreground">History ({cl.history!.length})</summary>
        <ul className="mt-1 grid gap-0.5">{cl.history!.slice(0, 12).map((h, i) => <li key={i}><span className="text-muted-foreground">{new Date(h.at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })} · {h.kind}</span> {h.text}</li>)}</ul></details>}
      {src.length > 0 && <p className="mt-2 truncate text-[11px] text-muted-foreground">Read-only sources: {src.slice(0, 4).join(" · ")}</p>}
    </div>
  );
}

export function ClientsCard({ c }: { c: Any }) {
  const [list, setList] = React.useState<Client[]>((c.clients as Client[]) ?? []);
  const [err, setErr] = React.useState("");
  if (c.mode === "profile" && c.client) return <Profile cl={c.client as Client} />;
  const remove = (id: string) => { setErr(""); send<Any>("DELETE", `${C}/${id}`).then(() => setList((l) => l.filter((x) => x.id !== id))).catch((e) => setErr(errText(e))); };
  return (
    <div className={shell} data-testid="clients-list">
      <p className={eyebrow}>Your clients · {list.length}</p>
      {c.note ? <p className="mt-1 text-[12.5px] text-muted-foreground">{String(c.note)}</p> : null}
      {list.length === 0 && <p className="mt-2 text-[13px] text-muted-foreground">No clients yet. Say “add a client called …”.</p>}
      <ul className="mt-2 grid gap-1.5">
        {list.map((x) => (
          <li key={x.id} className="flex items-center gap-3 rounded-[10px] border border-border px-3 py-2 text-[13px]">
            <Building2 size={14} className="text-muted-foreground" />
            <span className="flex-1"><span className="font-medium">{x.name}</span>{x.offer ? <span className="text-muted-foreground"> · {x.offer}</span> : null}</span>
            <span className="text-[11px] text-muted-foreground">{x.research_status ?? ""}</span>
            <button className="text-[11.5px] text-muted-foreground hover:text-bad" onClick={() => remove(x.id)}>Remove</button>
          </li>))}
      </ul>
      {err && <p className="mt-1 text-[12px] text-bad">{err}</p>}
    </div>
  );
}
