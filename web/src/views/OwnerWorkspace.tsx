import { ASK_API } from "@/lib/brand";
/* Owner versions of the client-workspace pages (Get started, Team, Plan and billing). The client pages read /api/tenant/*, which
   only exists inside a client workspace, so the owner used to fall back to Home. These read the owner's own data instead. */
import * as React from "react";
import { CheckCircle2, Circle } from "lucide-react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { PersonaliseCard } from "@/components/Personalise";
import { n } from "@/lib/format";

interface Prof { data: Record<string, unknown>; filled: number; total: number }
interface Corpus { id: string; label: string; enabled: boolean; live: number }
interface Conn { id: string; label: string; connected: boolean; needs?: string }
interface Health { llm: string; ai: { label: string }; model: string; chunks: number }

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
  const h = useAsync(() => api<Health>("/api/health"), []);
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
    { done: docs > 0, title: "Load your knowledge", hint: `${n(docs)} documents live across ${(kb.data ?? []).filter((c) => c.enabled).length} sources. Answers cite them.`, action: "Your knowledge", go: () => go("kbimport") },
    { done: conns > 0, title: "Connect your tools (read-only first)", hint: `${conns} of ${(con.data ?? []).length} connected. Meta, CRM and calendar unlock live numbers. Ones not set up yet say "Coming soon"; the Channels page is a simulator, not a connection.`, action: "Settings → Connections", go: () => go("settings") },
    { done: h.data?.llm === "available", title: "AI is on", hint: h.data ? `${h.data.ai.label} · ${h.data.model}` : "…", action: "Settings", go: () => go("settings") },
    { done: built > 0, title: "Build your first full deliverable", hint: built ? `${built} webinar or ad package${built === 1 ? "" : "s"} built. Build another any time.` : "A webinar (script, slides, emails) or an ad package. About a minute.", action: "Build my webinar", go: () => go("webinar") },
  ];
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
        <Card><CardHeader title="Members and invites" subtitle="Programme members and invites live in the owner console. Invites are drafted for approval, never sent automatically." />
          <Button size="sm" onClick={() => go("console")}>Open owner console</Button></Card>
      </div>
    </>
  );
}

export function OwnerPlan({ go }: { me: Me; go: (k: string) => void }) {
  const s = useAsync(() => api<{ ai_token_budget: number; critique_token_budget: number }>("/api/settings"), []);
  const h = useAsync(() => api<Health>("/api/health"), []);
  const runs = useAsync(() => api<{ started: number; llm?: string | null }[]>("/api/runs?limit=200"), []);
  const day = Date.now() / 1000 - 86400; const today = (runs.data ?? []).filter((r) => r.started > day);
  return (
    <>
      <PageHeader eyebrow="Workspace" title="Plan and usage" subtitle="Your own instance. No card on file and nothing billed from here; client workspaces have their own plan page." />
      <div className="grid max-w-[880px] gap-4 sm:grid-cols-2">
        <Card><CardHeader title="AI budget" subtitle="Approved token budgets. Changed only by you, outside the app." />
          {s.data ? <dl className="grid gap-2 text-[13.5px]"><div className="flex justify-between"><dt>Builds and answers</dt><dd className="font-mono">{n(s.data.ai_token_budget)} tokens</dd></div>
            <div className="flex justify-between"><dt>Self-critique</dt><dd className="font-mono">{n(s.data.critique_token_budget)} tokens</dd></div></dl> : <Skeleton className="h-12" />}</Card>
        <Card><CardHeader title="Activity" subtitle="Last 24 hours" />
          <dl className="grid gap-2 text-[13.5px]"><div className="flex justify-between"><dt>Runs</dt><dd className="font-mono">{runs.data ? n(today.length) : "…"}</dd></div>
            <div className="flex justify-between"><dt>AI status</dt><dd>{h.data?.ai.label ?? "…"}</dd></div>
            <div className="flex justify-between"><dt>Model</dt><dd className="font-mono text-[12px]">{h.data?.model ?? "…"}</dd></div></dl></Card>
        <Card className="sm:col-span-2"><CardHeader title="Client plans" subtitle="Each client workspace has its own Plan and billing page with its plan and limits." />
          <Button size="sm" onClick={() => go("settings")}>Settings</Button></Card>
      </div>
    </>
  );
}
