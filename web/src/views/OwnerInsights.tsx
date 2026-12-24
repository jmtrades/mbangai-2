/* owner-analytics: "Members and usage" (#/insights), platform owner only. Who signed up, who is using it, how much, what it costs and
   what it earns, from GET /api/owner/insights* (operator_ai/owner_analytics.py; the server refuses members and the public).
   Test, QA, E2E and demo workspaces are left out of every number unless "Show test accounts" is ticked. Chat text is never shown:
   thread titles, counts and times only. A member's detail page opens at #/insights?m=<workspace id>. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Card, CardHeader, Demo, ErrorBox, LoadingOrSlow, PageHeader, Stat, useAsync } from "@/components/ui";
import { TestTag, useShowTest } from "@/components/TestFilter";
import { cn } from "@/lib/utils";

type Money = Record<string, number>;
type Named = { name: string; count?: number; members?: number; usd?: number };
interface Summary {
  generated: number; members_counted: number; test_hidden: number; test_total: number; all_total: number; ms?: number; privacy?: string;
  headline: { signups_total: number; signups_today: number; signups_week: number; signups_month: number; active_1d: number; active_7d: number; active_30d: number };
  funnel: { signed_up: number; first_chat: number; activated: number; first_chat_pct: number; activated_pct: number; activated_means: string };
  days: string[]; signups_daily: number[]; active_daily: number[]; messages_daily: number[]; errors_daily: number[]; ai_cost_daily_usd: number[];
  usage: { messages_30d: number; replies_30d: number; error_replies_30d: number; error_rate_pct: number; top_features: Named[]; top_jobs: Named[]; top_tools: Named[]; connectors: Named[] };
  ai_cost: { total_usd: number; last_30d_usd: number; platform_and_owner_usd: number; by_model: Named[]; note: string };
  approvals: { pending: number; approved: number; rejected: number; held_by_guardrail: number; failed: number };
  revenue: { stripe_mode: string; test_mode: boolean; label: string; collected_by_kind: Record<string, Money>; mrr: Money; mrr_means: string; credits_sold: number; credit_pack_sales: Money };
  revenue_by_source?: { stripe: Record<string, Money>; whop_estimated: Record<string, Money>; total: Money; whop_notes: Record<string, number>; whop_note: string };
  gaps: string[];
  retention?: { cohort: number; returns: { day: number; label: string; eligible: number; returned: number; pct: number }[];
    first_build: { members: number; of: number; pct: number; within_first_hour: number; median_hours: number | null };
    feature_members: { name: string; members: number }[]; means: string };
}
interface Row {
  id: string; name: string; email: string; username: string; workspace: string; plan: string; source: string; code_hint: string; signed_up?: number; last_active?: number;
  chats: number; messages: number; jobs: number; builds: number; credits_used: number; credits_left: number | null; ai_cost_usd: number; revenue: Money;
  actions?: number; revenue_by_source?: Record<string, Record<string, number>>;
  connectors: string[]; test: boolean; test_why: string; activated: boolean; status?: string; error?: string;
}
interface Page { rows: Row[]; total: number; page: number; per: number; sort: string; desc: boolean }
interface Detail {
  member: Row; users: { username: string; display?: string; role: string; last_login?: number; last_seen?: number }[];
  timeline: { ts: number; kind: string; what: string; who?: string }[]; threads: { id: number; title: string; created?: number; last?: number; messages: number }[];
  usage: Record<string, Record<string, unknown> | number>; active_days: string[]; connectors: Record<string, { on: boolean; at: number }>;
  ai_cost_usd: number; orders: { credits: number; price_minor: number; currency: string; mode: string; paid?: number }[]; stripe_mode: string; privacy: string;
}

const TZ = "Europe/London";
const n = (v?: number | null, d = 0) => (v == null ? "–" : Number(v).toLocaleString("en-GB", { maximumFractionDigits: d }));
const when = (t?: number | null) => (t ? new Date(t * 1000).toLocaleString("en-GB", { timeZone: TZ, day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "never");
const usd = (v?: number) => (v == null ? "–" : `$${v < 1 && v > 0 ? v.toFixed(3) : v.toFixed(2)}`);
function money(m?: Money) {
  const e = Object.entries(m || {}).filter(([, v]) => v);
  if (!e.length) return "$0.00";   // t936u: nothing collected yet is $0, not a dash (a dash read as "broken")
  return e.map(([c, v]) => { try { return (v / 100).toLocaleString("en-GB", { style: "currency", currency: c.toUpperCase() }); } catch { return `${(v / 100).toFixed(2)} ${c}`; } }).join(" + ");
}
function ago(t?: number | null) {
  if (!t) return "never"; const s = Math.max(0, Date.now() / 1000 - t);
  return s < 3600 ? `${Math.max(1, Math.floor(s / 60))}m ago` : s < 86400 ? `${Math.floor(s / 3600)}h ago` : `${Math.floor(s / 86400)}d ago`;
}

/** A plain 30-day bar chart: one bar per day, the value on hover, first and last day labelled. */
export function Bars({ days, values, label, fmt = (v: number) => n(v) }: { days: string[]; values: number[]; label: string; fmt?: (v: number) => string }) {
  const max = Math.max(1, ...values); const total = values.reduce((a, b) => a + b, 0);
  return (
    <figure className="grid gap-2" aria-label={`${label}, last ${days.length} days`}>
      <figcaption className="flex items-baseline justify-between text-[12.5px] text-muted-foreground"><span>{label}</span><span className="tabular-nums">{fmt(total)} in {days.length} days</span></figcaption>
      <div className="flex h-24 items-end gap-[2px]" role="img">
        {values.map((v, i) => (
          <div key={days[i]} title={`${days[i]}: ${fmt(v)}`} className="min-w-0 flex-1 rounded-t-[3px] bg-foreground/70" style={{ height: `${Math.max(v ? 4 : 1, (v / max) * 100)}%`, opacity: v ? 1 : 0.15 }} />
        ))}
      </div>
      <div className="flex justify-between text-[11px] text-muted-foreground"><span>{days[0]}</span><span>{days[days.length - 1]}</span></div>
    </figure>
  );
}

function List({ title, rows, unit = "" }: { title: string; rows: Named[]; unit?: string }) {
  return (
    <div className="min-w-0">
      <h3 className="mb-2 text-[13px] font-medium">{title}</h3>
      {!rows.length ? <p className="text-[12.5px] text-muted-foreground">Nothing yet.</p> : (
        <ol className="grid gap-1 text-[13px]">
          {rows.map((r) => <li key={r.name} className="flex justify-between gap-3"><span className="truncate">{r.name}</span><span className="tabular-nums text-muted-foreground">{r.usd != null ? usd(r.usd) : n(r.count ?? r.members)}{unit}</span></li>)}
        </ol>
      )}
    </div>
  );
}

function ModeTag({ label, test }: { label: string; test: boolean }) {
  return <span className={cn("rounded-full px-2 py-0.5 text-[11px] font-semibold tracking-wide", test ? "bg-warn/15 text-warn" : "bg-muted text-muted-foreground")} data-testid="revenue-mode">{label}</span>;
}

function useParam(k: string) {
  const read = () => new URLSearchParams(location.hash.split("?")[1] || "").get(k) || "";
  const [v, set] = React.useState(read);
  React.useEffect(() => { const h = () => set(read()); addEventListener("hashchange", h); return () => removeEventListener("hashchange", h); }, []); // eslint-disable-line
  return v;
}

const COLS: { k: string; label: string; num?: boolean }[] = [
  { k: "name", label: "Member" }, { k: "plan", label: "Plan" }, { k: "source", label: "Joined via" }, { k: "signed_up", label: "Signed up", num: true },
  { k: "last_active", label: "Last active", num: true }, { k: "chats", label: "Chats", num: true }, { k: "messages", label: "Messages", num: true },
  { k: "jobs", label: "Jobs", num: true }, { k: "credits_used", label: "Credits used", num: true }, { k: "credits_left", label: "Credits left", num: true },
  { k: "ai_cost_usd", label: "AI cost", num: true }, { k: "actions", label: "Actions", num: true }, { k: "revenue", label: "Revenue", num: true },
];

/* OAB-57 P4: revenue per member by source. Stripe amounts are as recorded; Whop amounts are estimated from list prices. */
const srcMoney = (by: Record<string, Record<string, number>> | undefined, cur: string, src: string) => (by?.[cur]?.[src] || 0);
function RevenueCell({ r }: { r: Row }) {
  const cur = Object.keys(r.revenue || {});
  if (!cur.length) return <span className="text-muted-foreground">$0.00</span>;
  return <>{cur.map((c) => {
    const st = srcMoney(r.revenue_by_source, c, "stripe"), wh = srcMoney(r.revenue_by_source, c, "whop");
    const tip = `Stripe ${money({ [c]: st })} · Whop (estimated) ${money({ [c]: wh })}`;
    return <span key={c} title={tip}>{money({ [c]: r.revenue[c] })}</span>;
  })}</>;
}

function Members({ inc }: { inc: number }) {
  const [q, setQ] = React.useState(""); const [qq, setQq] = React.useState("");
  const [sort, setSort] = React.useState("signed_up"); const [desc, setDesc] = React.useState(true); const [page, setPage] = React.useState(1);
  React.useEffect(() => { const t = setTimeout(() => { setQq(q); setPage(1); }, 250); return () => clearTimeout(t); }, [q]);
  const params = `include_test=${inc}&q=${encodeURIComponent(qq)}&sort=${sort}&desc=${desc ? 1 : 0}`;
  const d = useAsync(() => api<Page>(`/api/owner/insights/members?${params}&page=${page}&per=50`), [params, page]);
  const by = (k: string) => { if (sort === k) setDesc(!desc); else { setSort(k); setDesc(true); } setPage(1); };
  return (
    <Card>
      <CardHeader title="Members" subtitle="Everyone who has a workspace. Click a member to see their activity. Sort by any column."
        actions={<>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, email, plan…" aria-label="Search members"
            className="h-9 w-64 rounded-[10px] border border-border bg-background px-3 text-[13.5px]" />
          <a href={`/api/owner/insights/members.csv?${params}`} download className="inline-flex h-9 items-center rounded-[10px] border border-border px-3 text-[13px] hover:bg-muted" data-testid="members-csv">Export CSV</a>
        </>} />
      {d.error ? <ErrorBox error={d.error} /> : !d.data ? <LoadingOrSlow label="Loading your members…" onRetry={d.reload} /> : (
        <>
          <div className="max-w-full overflow-x-auto">
            <table className="w-full min-w-[980px] text-left text-[13px]">
              <thead className="text-[12px] text-muted-foreground"><tr>
                {COLS.map((c) => (
                  <th key={c.k} className={cn("py-2 pr-3 font-medium", c.num && "text-right")}>
                    <button type="button" onClick={() => by(c.k)} className="hover:text-foreground" aria-sort={sort === c.k ? (desc ? "descending" : "ascending") : "none"}>
                      {c.label}{sort === c.k ? (desc ? " ↓" : " ↑") : ""}
                    </button>
                  </th>))}
                <th className="py-2 pr-3 font-medium">Connected</th>
              </tr></thead>
              <tbody>
                {d.data.rows.map((r) => (
                  <tr key={r.id} role="link" tabIndex={0} aria-label={`Open ${r.name}`} className="cursor-pointer border-t border-rule outline-none hover:bg-muted/50 focus-visible:bg-muted/60" onClick={() => { location.hash = `#/insights?m=${encodeURIComponent(r.id)}`; }} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); location.hash = `#/insights?m=${encodeURIComponent(r.id)}`; } }}>
                    <td className="py-2 pr-3"><div className="flex items-center gap-1.5 font-medium">{r.name}{r.test && <TestTag />}</div><div className="text-[12px] text-muted-foreground">{r.email || r.username}</div></td>
                    <td className="py-2 pr-3">{r.plan || "–"}</td>
                    <td className="py-2 pr-3">{r.source || "–"}{r.code_hint ? <span className="text-muted-foreground"> …{r.code_hint}</span> : null}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{when(r.signed_up)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{ago(r.last_active)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{n(r.chats)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{n(r.messages)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{n(r.jobs)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{n(r.credits_used, 1)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{n(r.credits_left, 1)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{usd(r.ai_cost_usd)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums" title="Chat messages, agent runs and jobs, builds, approval items and executed actions">{n(r.actions)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums"><RevenueCell r={r} /></td>
                    <td className="py-2 pr-3 text-[12px] text-muted-foreground">{r.connectors.join(", ") || "–"}</td>
                  </tr>))}
                {!d.data.rows.length && <tr><td colSpan={14} className="py-6 text-center text-muted-foreground">No members match.</td></tr>}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex items-center justify-between text-[12.5px] text-muted-foreground">
            <span>{n(d.data.total)} members</span>
            <span className="flex gap-2">
              <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)} className="disabled:opacity-40">Previous</button>
              <span>Page {page} of {Math.max(1, Math.ceil(d.data.total / d.data.per))}</span>
              <button type="button" disabled={page * d.data.per >= d.data.total} onClick={() => setPage(page + 1)} className="disabled:opacity-40">Next</button>
            </span>
          </div>
        </>)}
    </Card>
  );
}

function MemberDetail({ tid }: { tid: string }) {
  const d = useAsync(() => api<Detail>(`/api/owner/insights/members/${encodeURIComponent(tid)}`), [tid]);
  const back = <a href="#/insights" className="text-[13px] text-muted-foreground hover:text-foreground">← All members</a>;
  if (d.error) return <>{back}<ErrorBox error={d.error} /></>;
  if (!d.data) return <>{back}<LoadingOrSlow label="Loading this member…" className="h-64" onRetry={d.reload} /></>;
  const { member: m, usage } = d.data;
  const kv = (o: unknown) => Object.entries((o as Record<string, number>) || {}).map(([name, count]) => ({ name, count: typeof count === "object" ? Number((count as { events?: number }).events || 0) : Number(count) }));
  return (
    <>
      {back}
      <PageHeader title={m.name} subtitle={<>{m.email || m.username} · {m.workspace} {m.test && <TestTag />}</>} />
      <Card>
        <div className="grid grid-cols-2 gap-6 sm:grid-cols-4">
          <Stat label="Signed up" value={<span className="text-[20px]">{when(m.signed_up)}</span>} />
          <Stat label="Last active" value={<span className="text-[20px]">{ago(m.last_active)}</span>} />
          <Stat label="Chats · messages" value={`${n(m.chats)} · ${n(m.messages)}`} />
          <Stat label="Jobs run · builds" value={`${n(m.jobs)} · ${n(m.builds)}`} />
          <Stat label="Credits used" value={n(m.credits_used, 1)} />
          <Stat label="Credits left" value={n(m.credits_left, 1)} />
          <Stat label="AI cost to you" value={usd(d.data.ai_cost_usd)} />
          <Stat label={`Paid (${d.data.stripe_mode === "live" ? "live" : "TEST MODE"})`} value={<span className="text-[20px]">{money(m.revenue)}</span>} />
        </div>
        <p className="mt-4 text-[12.5px] text-muted-foreground">Plan {m.plan || "–"} · joined via {m.source || "–"}{m.code_hint ? ` (code …${m.code_hint})` : ""} · active on {d.data.active_days.length} of the last 60 days{m.test ? ` · flagged as test: ${m.test_why}` : ""}</p>
      </Card>
      <Card>
        <CardHeader title="What they use" />
        <div className="grid gap-6 sm:grid-cols-3">
          <List title="Features (30 days)" rows={kv(usage.features)} />
          <List title="Tools in chat" rows={kv(usage.tools)} />
          <List title="Builds" rows={kv(usage.builds)} />
          <List title="Agent runs" rows={kv(usage.runs)} />
          <List title="Background jobs" rows={kv(usage.jobs)} />
          <List title="Approvals" rows={kv(usage.approvals)} />
        </div>
        <p className="mt-4 text-[12.5px] text-muted-foreground">Connected: {Object.entries(d.data.connectors).filter(([, v]) => v.on).map(([k]) => k).join(", ") || "nothing yet"} · call reviews: {n(usage.call_reviews as number)}</p>
      </Card>
      <Card>
        <CardHeader title="Chats" subtitle={d.data.privacy} />
        {!d.data.threads.length ? <p className="text-[13px] text-muted-foreground">No chats yet.</p> : (
          <ul className="grid gap-1 text-[13px]">{d.data.threads.map((t) => <li key={t.id} className="flex justify-between gap-3 border-t border-rule py-1.5"><span className="truncate">{t.title}</span><span className="shrink-0 tabular-nums text-muted-foreground">{n(t.messages)} messages · {ago(t.last || t.created)}</span></li>)}</ul>)}
      </Card>
      <Card>
        <CardHeader title="Activity timeline" subtitle="Newest first, UK time." />
        <ol className="grid gap-1 text-[13px]">
          {d.data.timeline.map((e, i) => <li key={i} className="flex gap-3 border-t border-rule py-1.5"><span className="w-40 shrink-0 tabular-nums text-muted-foreground">{when(e.ts)}</span><span className="min-w-0 truncate">{e.what}</span></li>)}
        </ol>
      </Card>
      <Card>
        <CardHeader title="Logins on this workspace" />
        <ul className="grid gap-1 text-[13px]">{d.data.users.map((u) => <li key={u.username} className="flex justify-between gap-3"><span>{u.display || u.username} <span className="text-muted-foreground">({u.role})</span></span><span className="text-muted-foreground">last sign-in {ago(u.last_login)} · last seen {ago(u.last_seen)}</span></li>)}</ul>
      </Card>
    </>
  );
}

export default function OwnerInsights(_: { me: Me; go: (k: string) => void }) {
  const tid = useParam("m");
  const [showTest, setShowTest] = useShowTest(); const inc = showTest ? 1 : 0;
  const s = useAsync(() => api<Summary>(`/api/owner/insights?include_test=${inc}`), [inc]);
  if (tid) return <MemberDetail tid={tid} />;
  const toggle = (
    <label className="inline-flex items-center gap-2 text-[13px] text-muted-foreground" data-testid="insights-show-test">
      <input type="checkbox" checked={showTest} onChange={(e) => setShowTest(e.target.checked)} />
      Show test accounts{s.data ? ` (${s.data.test_total})` : ""}
      {/* Real member records by default; once test/demo workspaces are mixed in, say so. */}
      {showTest && <Demo title="Test and demo accounts are included in these numbers">Includes test accounts</Demo>}
    </label>
  );
  return (
    <>
      <PageHeader title="Members and usage" subtitle="Who signed up, who is using it, what they use, what it costs you and what it earns. Real members only unless you tick test accounts." actions={toggle} />
      {s.error ? <ErrorBox error={s.error} /> : !s.data ? <LoadingOrSlow label="Loading your dashboard…" className="h-44" onRetry={s.reload} /> : <Overview d={s.data} />}
      <Members inc={inc} />
      <ReplyChecks inc={inc} />
      {s.data && (
        <Card>
          <CardHeader title="What isn't recorded" subtitle="So you know what these numbers can't show." />
          <ul className="grid list-disc gap-1 pl-5 text-[13px] text-muted-foreground">{s.data.gaps.map((g) => <li key={g}>{g}</li>)}</ul>
          {s.data.privacy && <p className="mt-3 text-[12.5px] text-muted-foreground">{s.data.privacy}</p>}
        </Card>)}
    </>
  );
}

interface GuardRow { guard: string; rewritten: number; blocked: number; error: number; error_rate_pct: number }
interface GuardWindow { turns: number; rows: GuardRow[] }
/** What the checks on each chat reply did. Counts only: which check, how often it changed, blocked or crashed. */
function ReplyChecks({ inc }: { inc: number }) {
  const g = useAsync(() => api<{ day: GuardWindow; week: GuardWindow }>(`/api/owner/insights/guards?include_test=${inc}`), [inc]);
  const day = new Map((g.data?.day.rows || []).map((r) => [r.guard, r]));
  return (
    <Card data-testid="insights-guards">
      <CardHeader title="Reply checks" subtitle={g.data ? `${n(g.data.day.turns)} replies checked in 24 hours, ${n(g.data.week.turns)} in 7 days. Counts only, never chat text.` : "What the checks on each chat reply changed, blocked or failed to run."} />
      {g.error ? <ErrorBox error={g.error} /> : !g.data ? <LoadingOrSlow label="Loading reply checks…" onRetry={g.reload} />
        : !g.data.week.rows.length ? <p className="text-[13px] text-muted-foreground">No check has changed or blocked a reply in the last 7 days.</p> : (
        <div className="max-w-full overflow-x-auto">
          <table className="w-full min-w-[620px] text-left text-[13px]">
            <thead className="text-[12px] text-muted-foreground"><tr>
              {["Check", "Changed 24h", "Blocked 24h", "Crashed 24h", "Changed 7d", "Blocked 7d", "Crashed 7d", "Crash rate 7d"].map((h, i) => <th key={h} className={cn("py-2 pr-3 font-medium", i && "text-right")}>{h}</th>)}
            </tr></thead>
            <tbody>{g.data.week.rows.map((r) => {
              const d = day.get(r.guard);
              return (
                <tr key={r.guard} className="border-t border-rule">
                  <td className="py-2 pr-3">{r.guard.replace(/_/g, " ")}</td>
                  {[d?.rewritten || 0, d?.blocked || 0, d?.error || 0, r.rewritten, r.blocked, r.error].map((v, i) => <td key={i} className={cn("py-2 pr-3 text-right tabular-nums", i % 3 === 2 && v > 0 && "font-medium text-bad")}>{n(v)}</td>)}
                  <td className="py-2 pr-3 text-right tabular-nums">{r.error_rate_pct}%</td>
                </tr>);
            })}</tbody>
          </table>
        </div>)}
    </Card>
  );
}

function Overview({ d }: { d: Summary }) {
  const h = d.headline, f = d.funnel, u = d.usage, r = d.revenue;
  return (
    <>
      <Card data-testid="insights-headline">
        <CardHeader title="Sign-ups" subtitle={d.test_hidden ? `${d.test_hidden} test or demo accounts are left out.` : undefined} />
        <div className="grid grid-cols-2 gap-6 sm:grid-cols-4">
          <Stat label="Total sign-ups" value={n(h.signups_total)} />
          <Stat label="Today" value={n(h.signups_today)} />
          <Stat label="This week" value={n(h.signups_week)} />
          <Stat label="This month" value={n(h.signups_month)} />
        </div>
        <div className="mt-6"><Bars days={d.days} values={d.signups_daily} label="Sign-ups per day" /></div>
      </Card>
      <Card>
        <CardHeader title="Who is using it" subtitle="Active = signed in, chatted or did something in that window." />
        <div className="grid grid-cols-3 gap-6">
          <Stat label="Active today (24h)" value={n(h.active_1d)} />
          <Stat label="Active this week (7 days)" value={n(h.active_7d)} />
          <Stat label="Active this month (30 days)" value={n(h.active_30d)} />
        </div>
        <div className="mt-6"><Bars days={d.days} values={d.active_daily} label="Active members per day" /></div>
        <div className="mt-6 grid gap-2 text-[13.5px]" data-testid="insights-funnel">
          {[["Signed up", f.signed_up, 100], ["Started a chat", f.first_chat, f.first_chat_pct], ["Activated", f.activated, f.activated_pct]].map(([l, v, p]) => (
            <div key={l as string} className="flex items-center gap-3">
              <span className="w-32 shrink-0">{l}</span>
              <div className="h-2.5 flex-1 rounded-full bg-muted"><div className="h-2.5 rounded-full bg-foreground/70" style={{ width: `${p}%` }} /></div>
              <span className="w-28 shrink-0 text-right tabular-nums text-muted-foreground">{n(v as number)} · {p}%</span>
            </div>))}
          <p className="text-[12px] text-muted-foreground">Activated means {f.activated_means}.</p>
        </div>
      </Card>
      {d.retention && (
        <Card>
          <CardHeader title="Do they come back" subtitle={`${n(d.retention.cohort)} members signed up in the last 60 days.`} />
          <div className="grid grid-cols-2 gap-6 sm:grid-cols-4" data-testid="insights-retention">
            {d.retention.returns.map((r) => <Stat key={r.day} label={`${r.label} return (${n(r.returned)} of ${n(r.eligible)})`} value={r.eligible ? `${r.pct}%` : "no one yet"} />)}
            <Stat label={`Made a first build (${n(d.retention.first_build.members)} of ${n(d.retention.first_build.of)})`} value={`${d.retention.first_build.pct}%`} />
          </div>
          <p className="mt-4 text-[13px] text-muted-foreground" data-testid="insights-first-build">
            {d.retention.first_build.median_hours === null ? "No first builds in this group yet." : `Typical time from sign-up to the first build: ${d.retention.first_build.median_hours} hours. ${n(d.retention.first_build.within_first_hour)} did it within their first hour.`}
          </p>
          {d.retention.feature_members.length > 0 && (
            <div className="mt-4 grid gap-1 text-[13px] sm:grid-cols-2" data-testid="insights-feature-members">
              {d.retention.feature_members.map((f) => <div key={f.name} className="flex justify-between gap-3"><span className="min-w-0 truncate">{f.name.replace(/_/g, " ")}</span><span className="shrink-0 tabular-nums text-muted-foreground">{n(f.members)} {f.members === 1 ? "member" : "members"}</span></div>)}
            </div>
          )}
          <p className="mt-4 text-[12px] text-muted-foreground">{d.retention.means}</p>
        </Card>
      )}
      <Card>
        <CardHeader title="How much it's used" />
        <div className="grid grid-cols-2 gap-6 sm:grid-cols-4">
          <Stat label="Messages (30 days)" value={n(u.messages_30d)} />
          <Stat label="Replies (30 days)" value={n(u.replies_30d)} />
          <Stat label="Replies that errored" value={`${u.error_rate_pct}%`} tone={u.error_rate_pct > 5 ? "bad" : undefined} />
          <Stat label="Approvals waiting (all members)" value={n(d.approvals.pending)} tone={d.approvals.pending ? "warn" : undefined} />
        </div>
        <div className="mt-6 grid gap-6 sm:grid-cols-2">
          <Bars days={d.days} values={d.messages_daily} label="Member messages per day" />
          <Bars days={d.days} values={d.errors_daily} label="Errored replies per day" />
        </div>
        <div className="mt-6 grid gap-6 sm:grid-cols-4">
          <List title="Top features (30 days)" rows={u.top_features} />
          <List title="Top jobs and builds" rows={u.top_jobs} />
          <List title="Top tools in chat" rows={u.top_tools} />
          <List title="Connected apps (members)" rows={u.connectors} />
        </div>
        <p className="mt-4 text-[12.5px] text-muted-foreground">Approvals across all members' workspaces (your own queue is on the Approvals page): {n(d.approvals.pending)} waiting · {n(d.approvals.approved)} approved · {n(d.approvals.rejected)} rejected · {n(d.approvals.held_by_guardrail)} held by the safety check · {n(d.approvals.failed)} failed</p>
      </Card>
      <Card>
        <CardHeader title="AI cost" subtitle={d.ai_cost.note} />
        <div className="grid grid-cols-3 gap-6">
          <Stat label="Members, all time" value={usd(d.ai_cost.total_usd)} />
          <Stat label="Members, last 30 days" value={usd(d.ai_cost.last_30d_usd)} />
          <Stat label="You, platform and tests" value={usd(d.ai_cost.platform_and_owner_usd)} />
        </div>
        <div className="mt-6 grid gap-6 sm:grid-cols-2">
          <Bars days={d.days} values={d.ai_cost_daily_usd} label="Member AI cost per day" fmt={usd} />
          <List title="By model" rows={d.ai_cost.by_model} />
        </div>
      </Card>
      <Card>
        <CardHeader title={<span className="flex items-center gap-2">Revenue <ModeTag label={r.label} test={r.test_mode} /></span>}
          subtitle={r.test_mode ? "Stripe is on test keys, so these are test payments, not real money." : undefined} />
        <div className="grid grid-cols-2 gap-6 sm:grid-cols-4">
          <Stat label="MRR" value={<span className="text-[24px]">{money(r.mrr)}</span>} />
          <Stat label="Subscriptions collected" value={<span className="text-[24px]">{money(r.collected_by_kind.subscription)}</span>} />
          <Stat label="Credit packs collected" value={<span className="text-[24px]">{money(r.collected_by_kind.pack)}</span>} />
          <Stat label="Credits sold" value={n(r.credits_sold)} />
        </div>
        <p className="mt-4 text-[12.5px] text-muted-foreground">MRR here means {r.mrr_means}. Refunds: {money(r.collected_by_kind.refund)} · disputes lost: {money(r.collected_by_kind.dispute)}</p>
        {d.revenue_by_source && (
          <div className="mt-5 grid gap-6 sm:grid-cols-3" data-testid="revenue-by-source">
            <Stat label="Total revenue (all sources)" value={<span className="text-[22px]">{money(d.revenue_by_source.total)}</span>} />
            <Stat label="Stripe (recorded)" value={<span className="text-[22px]">{money(Object.values(d.revenue_by_source.stripe).reduce<Money>((a, m) => { for (const [c, v] of Object.entries(m)) a[c] = (a[c] || 0) + v; return a; }, {}))}</span>} />
            <Stat label="Whop (estimated)" value={<span className="text-[22px]">{money(Object.values(d.revenue_by_source.whop_estimated).reduce<Money>((a, m) => { for (const [c, v] of Object.entries(m)) a[c] = (a[c] || 0) + v; return a; }, {}))}</span>} />
            <p className="text-[12.5px] text-muted-foreground sm:col-span-3">{d.revenue_by_source.whop_note}</p>
          </div>)}
      </Card>
    </>
  );
}
