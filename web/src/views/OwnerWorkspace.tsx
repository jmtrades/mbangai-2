import { ASK_API } from "@/lib/brand";
/* Owner versions of the client-workspace pages (Get started, Team, Plan and billing). The client pages read /api/tenant/*, which
   only exists inside a client workspace, so the owner used to fall back to Home. These read the owner's own data instead. */
import * as React from "react";
import { CheckCircle2, Circle } from "lucide-react";
import { api, timeLimit, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, LoadingOrSlow, PageHeader, Skeleton, LoadingBlock, ErrorBox, useAsync } from "@/components/ui";
import { PersonaliseCard } from "@/components/Personalise";
import { n } from "@/lib/format";

interface Prof { data: Record<string, unknown>; filled: number; total: number }
interface Corpus { id: string; label: string; enabled: boolean; live: number }
interface Conn { id: string; label: string; connected: boolean; needs?: string }
interface Health { llm: string; ai: { label: string }; chunks: number }

function Row({ done, title, hint, action, go }: { done: boolean; title: string; hint: string; action: string; go: () => void }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 border-t border-rule py-3 first:border-t-0">
      <span className="flex items-start gap-2.5">{done ? <CheckCircle2 size={16} className="mt-0.5 text-[var(--ok,#16a34a)]" /> : <Circle size={16} className="mt-0.5 text-muted-foreground" />}
        <span><span className="block text-[13.5px] font-medium">{title}</span><span className="block text-[12.5px] text-muted-foreground">{hint}</span></span></span>
      <Button size="sm" onClick={go}>{action}</Button>
    </li>
  );
}

export function OwnerSetup({ go }: { me: Me; go: (k: string) => void }) {
  const [tick, setTick] = React.useState(0);
  const prof = useAsync(() => api<Prof>("/api/profile"), [tick]);
  const kb = useAsync(() => api<Corpus[]>("/api/owner/kb"), []);
  const con = useAsync(() => api<Conn[]>("/api/connectors"), []);
  const h = useAsync(() => timeLimit(api<Health>("/api/owner/ai-health"), 15000, "Could not load this report. Try again."), []);
  const dl = useAsync(() => api<{ items: { skill: string; practice?: boolean }[] }>(`${ASK_API}/deliverables`), []);
  const built = (dl.data?.items ?? []).filter((x) => !x.practice && (x.skill === "webinar" || x.skill === "ads")).length;
  const p = prof.data; const d = (p?.data ?? {}) as Record<string, unknown>;
  const personal = ["business_name", "niche", "offer", "price", "tone"].filter((k) => d[k] != null && d[k] !== "").length;
  const docs = (kb.data ?? []).filter((c) => c.enabled).reduce((a, c) => a + (c.live || 0), 0);
  const conns = (con.data ?? []).filter((c) => c.connected).length;
  const caps = useAsync(() => api<{ defaults?: boolean; ad_cap_month?: number; credits_cap?: number }>(`${ASK_API}/autonomy`), []);
  const steps = [
    { done: !!caps.data && !caps.data.defaults, title: "Set your spending limits", hint: caps.data ? (caps.data.defaults ? "Not set yet: every action waits for your approval." : `Ad cap ${caps.data.ad_cap_month ?? 0}/month · credits cap ${caps.data.credits_cap ?? 0}.`) : "…", action: "Settings → Autonomy", go: () => go("settings/autonomy") },
    { done: personal === 5, title: "Personalise your builds", hint: `${personal} of 5 filled (business name, niche, offer, price, tone). Below.`, action: "Edit below", go: () => document.getElementById("personalise")?.scrollIntoView({ behavior: "smooth" }) },
    { done: !!p && p.filled >= Math.ceil(p.total * 0.6), title: "Fill in the business profile", hint: p ? `${p.filled} of ${p.total} fields. Real numbers, real math, real forecasts.` : "…", action: "Open profile", go: () => go("profile") },
    { done: docs > 0, title: "Load your knowledge", hint: docs ? "Your reference materials are ready." : "Add the materials you want to use in your workspace.", action: "Your knowledge", go: () => go("kbimport") },
    { done: conns > 0, title: "Connect your tools (read-only first)", hint: `${conns} of ${(con.data ?? []).length} connected. Meta, CRM and calendar unlock live numbers. Ones not set up yet say "Coming soon".`, action: "Connections", go: () => go("connections") },
    { done: h.data?.llm === "available", title: "AI is on", hint: h.data ? h.data.ai.label : "…", action: "Settings", go: () => go("settings") },
    { done: built > 0, title: "Build your first full deliverable", hint: built ? `${built} webinar or ad package${built === 1 ? "" : "s"} built. Build another any time.` : "A webinar (script, slides, emails) or an ad package. About a minute.", action: "Build my webinar", go: () => go("webinar") },
  ];
  const setup = [prof, kb, con, h, dl, caps];
  const failed = setup.find(x => x.error);
  if (failed) return <><PageHeader title="Get started" /><ErrorBox error={failed.error} onRetry={failed.reload} /></>;
  if (setup.some(x => x.loading && !x.data)) return <><PageHeader title="Get started" /><LoadingBlock label="Checking your setup…" /></>;
  const doneN = steps.filter((s) => s.done).length;
  return (
    <>
      <PageHeader eyebrow="Workspace" title="Get started" subtitle="Set it up once. Every build after that is written for your business." actions={<Badge tone={doneN === steps.length ? "ok" : "neutral"}>{doneN} of {steps.length} done</Badge>} />
      <div className="grid max-w-[880px] gap-4">
        <Card>{prof.loading && !p ? <Skeleton className="h-40" /> : <ul>{steps.map((s) => <Row key={s.title} {...s} />)}</ul>}</Card>
        <div id="personalise"><PersonaliseCard onSaved={() => setTick((t) => t + 1)} /></div>
      </div>
    </>
  );
}

export function OwnerTeam({ go }: { me: Me; go: (k: string) => void }) {
  const roles: [string, string][] = [
    ["Owner", "Everything: settings, knowledge, every run and deliverable, approvals."],
    ["Coach", "Students, coaching, call reviews and deliverables. Can generate ad creatives."],
    ["Setter", "Their leads and DM drafts. Sees only their own runs plus the sales tabs."],
    ["Closer", "Booked calls, call reviews and follow-ups. Sees only their own runs."],
    ["Student", "Their own coach, check-ins and deliverables. Never sees anyone else's."],
  ];
  return (
    <>
      <PageHeader eyebrow="Workspace" title="Team" subtitle="Who can see what. Each person only sees their own runs, deliverables and settings unless their role says otherwise." />
      <div className="grid max-w-[880px] gap-4">
        <Card><CardHeader title="Roles and access" />
          <ul>{roles.map(([r, d]) => <li key={r} className="flex gap-3 border-t border-rule py-2.5 text-[13.5px] first:border-t-0"><span className="w-20 shrink-0 font-medium">{r}</span><span className="text-muted-foreground">{d}</span></li>)}</ul></Card>
        <Card><CardHeader title="Members and invites" subtitle="Workspace members and invites live in the owner console. Invites are drafted for approval, never sent automatically." />
          <Button size="sm" onClick={() => go("console")}>Open owner console</Button></Card>
      </div>
    </>
  );
}

type AiBudget = { state: string | null; reason?: string | null; cap_usd: number | null; spent_usd: number | null; used_usd: number | null; used_pct: number | null;
  member: { state: string; today_usd: number | null; daily_cap_usd: number | null; workspace_daily_cap_usd: number | null; per_call_max_usd: number | null; reasons: string[] };
  activation: { state: string; deploy_commit: string | null; activated_commit: string | null; rerun_needed: boolean; message: string | null } };
const usd = (v: number | null | undefined) => (v == null ? "not known" : `$${v.toFixed(2)}`);
/** The server keeps the exact versions for support; the owner reads what it means and what to do. */
function plainActivation(a: AiBudget["activation"]): string {
  if (a.state === "ACTIVE") return "AI is switched on for this version of the app.";
  return a.rerun_needed ? "AI is on hold for your own calls because the app was updated since it was last switched on. Ask whoever runs your server to switch it on again." : "AI is on hold for your own calls. Ask whoever runs your server to check why.";
}
/** E3 (c0c8e26a): AI state, cap, spend, today's member spend vs the daily cap, and a plain "re-run activation" line when HELD. */
export function AiBudgetCard() {
  const b = useAsync(() => timeLimit(api<AiBudget>("/api/ops/ai-budget"), 15000, "Could not load this report. Try again."), []);
  const d = b.data;
  return <Card className="sm:col-span-2"><CardHeader title="AI spend" subtitle="Real money spent on AI calls. Read-only here: the spending limits are set outside the app." />
    {b.error !== undefined ? <p role="alert" className="text-[13px] text-muted-foreground">Couldn't load the AI spend just now. Refresh the page to try again.</p> : !d ? <LoadingOrSlow label="Loading your AI spend…" className="h-16" onRetry={b.reload} /> : <div data-testid="ai-budget-card">
      {d.activation.message && <p role="alert" className="mb-3 rounded-[10px] border border-[var(--warn,#c98a1b)] px-3 py-2 text-[13px]">{plainActivation(d.activation)}</p>}
      <dl className="grid gap-2 text-[13.5px] sm:grid-cols-2">
        <div className="flex justify-between gap-3"><dt>AI state</dt><dd className="font-medium">{d.state ?? "not known"}</dd></div>
        <div className="flex justify-between gap-3"><dt>Lifetime cap</dt><dd className="font-mono">{usd(d.cap_usd)}</dd></div>
        <div className="flex justify-between gap-3"><dt>Spent so far</dt><dd className="font-mono">{usd(d.spent_usd)}{d.used_pct != null ? ` (${d.used_pct}% incl. reserved)` : ""}</dd></div>
        <div className="flex justify-between gap-3"><dt>Member AI</dt><dd className="font-medium">{d.member.state}</dd></div>
        <div className="flex justify-between gap-3"><dt>Member spend today</dt><dd className="font-mono">{usd(d.member.today_usd)} of {usd(d.member.daily_cap_usd)}</dd></div>
        <div className="flex justify-between gap-3"><dt>Per workspace / per call</dt><dd className="font-mono">{usd(d.member.workspace_daily_cap_usd)} / {usd(d.member.per_call_max_usd)}</dd></div>
      </dl>
      {d.state !== "ACTIVE" && d.reason && !d.activation.message && <p className="mt-2 text-[12.5px] text-muted-foreground">{d.reason}</p>}</div>}
  </Card>;
}

export function OwnerPlan({ go }: { me: Me; go: (k: string) => void }) {
  const s = useAsync(() => api<{ ai_token_budget: number; critique_token_budget: number }>("/api/settings"), []);
  const h = useAsync(() => timeLimit(api<Health>("/api/owner/ai-health"), 15000, "Could not load this report. Try again."), []);
  const runs = useAsync(() => timeLimit(api<{turns:number; runs:number}>(ASK_API+"/agent/activity-day"), 15000, "Could not load activity."), []);
  return (
    <>
      <PageHeader eyebrow="Workspace" title="Plan and usage" subtitle="Your own instance. No card on file and nothing billed from here; client workspaces have their own plan page." />
      <div className="grid max-w-[880px] gap-4 sm:grid-cols-2">
        <Card><CardHeader title="AI budget" subtitle="How much AI use you have approved. Only you can change it, outside the app." />
          {s.data ? <dl className="grid gap-2 text-[13.5px]"><div className="flex justify-between"><dt>Builds and answers</dt><dd className="font-mono">{n(s.data.ai_token_budget)} tokens</dd></div>
            <div className="flex justify-between"><dt>Self-critique AI rewrites</dt><dd className="font-mono">{s.data.critique_token_budget ? `${n(s.data.critique_token_budget)} tokens` : "off (rules checks still run)"}</dd></div></dl> : <Skeleton className="h-12" />}</Card>
        <AiBudgetCard />
        <Card><CardHeader title="Activity" subtitle="Last 24 hours" />
          <dl className="grid gap-2 text-[13.5px]"><div className="flex justify-between"><dt>Chat turns and build runs · last 24 hours</dt><dd className="font-mono">{runs.data ? n(runs.data.turns) + " turns · " + n(runs.data.runs) + " runs" : runs.error !== undefined ? "Couldn't load" : <span role="status" className="font-sans text-muted-foreground">Checking…</span>}</dd></div>
            <div className="flex justify-between"><dt>AI status</dt><dd>{h.data?.ai.label ?? (h.error !== undefined ? "Couldn't load" : <span role="status" className="text-muted-foreground">Checking…</span>)}</dd></div>
            <p className="text-[12px] text-muted-foreground">Members' credit use is on <button className="underline" onClick={() => go("usage")}>Usage</button>.</p></dl></Card>
        <Card className="sm:col-span-2"><CardHeader title="Client plans" subtitle="Each client workspace has its own Plan and billing page with its plan and limits." />
          <Button size="sm" onClick={() => go("settings")}>Settings</Button></Card>
      </div>
    </>
  );
}
