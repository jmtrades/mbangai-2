import { visibleLabel } from "../lib/scrub";
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Card, CardHeader, Empty, ErrorBox, LiveBadge, PageHeader, Skeleton, Stat, useAsync } from "@/components/ui";
import { Tabs } from "@/components/form";

interface Src { key: string; path: string; exists: boolean; rows: number; updated: string | null }
interface Login { feature: string; needs: string; login: string }
interface Summary { label: string; paused: boolean; sources: Src[]; prospects: number; unclear_rows: number; connected?: boolean; status?: string; status_note?: string | null;
  funnel: Record<string, number | string>; skool: Record<string, number | string | null> | null;
  kb: { corpus: string; licence: string; ok: number; live: number; words: number }[]; logins: Login[] }
interface Prospect { id: string; name: string; handle: string; stage: string; touches: number; last_touch: string | null; days_quiet: number | null; score: number | null; sender: string; next_step: string; unclear: boolean }
interface Cite { file: string; line: number; quote: string; title: string }
interface Stage { key: string; label: string; numerator: number; denominator: number; rate_pct: number | null; status: string; benchmark: string | { min_pct: number; good_pct: number | null; context: string; cite: Cite[] }; note?: string }
interface Diag { stages: Stage[]; bottleneck: Stage | null; funnel: Record<string, number> }
interface Rescue { headline: string; note?: string; paused: boolean; leads: { id: string; lead: string; why: string; text: string; touches: number }[] }
interface Audit { headline: string; counts: { name: string; sent: number; replies: number }[]; sends_per_day: { date: string; sends: number; cap: number; over_cap: boolean }[]; warnings_logged: number; cap_note: string }

const FUN = ["sent", "opened", "replied", "quality_conversation", "link_sent", "booked", "showed", "closed"];
const lab = (k: string) => k.replace(/_/g, " ");
const SRC: Record<string, string> = { lead_tracker: "Lead tracker", send_log: "Send log", dossiers: "Prospect dossiers", skool_log: "Skool log" };

export default function Live(_: { me: Me; go: (k: string) => void }) {
  const [tab, setTab] = React.useState("overview");
  const s = useAsync(() => api<Summary>("/api/live/summary"), []);
  // D5: when none of the owner's data files is on this server, say so in plain words and offer only what still works
  const off = s.data?.connected === false;
  return (
    <div>
      <PageHeader title="Live (owner)" subtitle={<>Your own outreach data, read from files on this server: the lead tracker, the send log, the dossiers and the Skool log. It names real people, so it is owner only and never appears in the pitch, screenshots, student views or MCP tools. Read-only: nothing here queues or sends. <LiveBadge className="ml-1 align-middle" /></>}
        actions={s.data?.status ? <Badge tone={s.data.connected ? (s.data.status === "connected" ? "ok" : "warn") : "neutral"}>{s.data.status === "connected" ? "Connected" : s.data.status === "partly connected" ? "Partly connected" : "Not connected"}</Badge> : undefined} />
      {s.data?.paused && <div className="mb-4 rounded-[12px] px-3 py-2 text-[12.5px] ring-1 ring-[var(--warn)]">DM pause is on. Nothing should be sent until it is cleared.</div>}
      {off && <div role="note" data-testid="live-not-connected" className="mb-4 border-l-2 border-warn py-1 pl-4 text-[13px]"><span className="font-medium">Not connected.</span> <span className="text-muted-foreground">{s.data?.status_note?.replace(/^Not connected[:. ]*/i, "") ?? "None of your data files is on this server yet, so there is nothing to show."}</span></div>}
      <Tabs className="mb-4" value={tab} onChange={setTab} items={off ? [["overview", "Overview"], ["logins", "Logins needed"]] : [["overview", "Overview"], ["prospects", "Prospects"], ["diagnostic", "Diagnostic"], ["rescue", "Lead rescue"], ["audit", "Send audit"], ["logins", "Logins needed"]]} />
      {s.error !== undefined && <ErrorBox error={s.error} />}
      {tab === "overview" && (s.loading ? <Skeleton className="h-40" /> : s.data && (off ? <NotConnected d={s.data} /> : <Overview d={s.data} />))}
      {tab === "prospects" && <Prospects />}
      {tab === "diagnostic" && <Diagnostic />}
      {tab === "rescue" && <RescueTab />}
      {tab === "audit" && <AuditTab />}
      {tab === "logins" && s.data && <Logins items={s.data.logins} />}
    </div>
  );
}

function NotConnected({ d }: { d: Summary }) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card><CardHeader title="Data sources" subtitle="Each one is a file on this server. None is there yet, so no numbers are shown." />
        <ul className="grid gap-1.5 text-[12.5px]">{d.sources.map((x) => <li key={x.key} className="flex justify-between gap-2"><span>{SRC[x.key] ?? lab(x.key)}</span><span className="text-muted-foreground">Not connected</span></li>)}</ul></Card>
      <Card><CardHeader title="Knowledge base (real content)" subtitle="Third-party material is awaiting licence and source checks." />
        <ul className="grid gap-1.5 text-[12.5px]">{d.kb.map((x) => <li key={x.corpus} className="flex justify-between gap-2"><span>{x.corpus} <Badge>{String(x.licence).replace(/pending_junior_decision/g, "Awaiting owner review").replace(/_/g," ")}</Badge></span><span className="tabular-nums text-muted-foreground">{x.live} live / {x.ok} ingested</span></li>)}</ul></Card>
    </div>
  );
}

function Overview({ d }: { d: Summary }) {
  const sk = d.skool;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card><CardHeader title="Outreach funnel" subtitle={`${d.prospects} tracked prospects${d.unclear_rows ? `; ${d.unclear_rows} rows have free text in a Y/N column and are counted as not sent` : ""}`} />
        <div className="grid grid-cols-4 gap-3">{FUN.map((k) => <Stat key={k} label={lab(k)} value={String(d.funnel[k] ?? 0)} />)}</div></Card>
      <Card><CardHeader title="Skool community" subtitle={sk ? `Latest reading ${sk.at}` : "No Skool log"} />
        {sk ? <div className="grid grid-cols-3 gap-3"><Stat label="members" value={String(sk.members ?? "-")} /><Stat label="visitors (30 days)" value={String(sk.visitors_30d ?? "-")} /><Stat label="sign-ups (30 days)" value={String(sk.signups_30d ?? "-")} />
          <Stat label="conversion %" value={String(sk.conversion_pct ?? "-")} /><Stat label="engagement %" value={String(sk.engagement_pct ?? "-")} /><Stat label="MRR" value={String(sk.mrr ?? "-")} /></div> : <Empty title="No Skool readings" />}</Card>
      <Card><CardHeader title="Sources" subtitle="Read at request time; never copied." />
        <ul className="grid gap-1.5 text-[12.5px]">{d.sources.map((x) => <li key={x.key} className="flex justify-between gap-2"><span>{SRC[x.key] ?? lab(x.key)}</span><span className="text-muted-foreground">{x.exists ? `${x.rows} rows · ${x.updated}` : "Not connected"}</span></li>)}</ul></Card>
      <Card><CardHeader title="Knowledge base (real content)" subtitle="Third-party material is awaiting licence and source checks." />
        <ul className="grid gap-1.5 text-[12.5px]">{d.kb.map((x) => <li key={x.corpus} className="flex justify-between gap-2"><span>{x.corpus} <Badge>{String(x.licence).replace(/pending_junior_decision/g, "Awaiting owner review").replace(/_/g," ")}</Badge></span><span className="tabular-nums text-muted-foreground">{x.live} live / {x.ok} ingested</span></li>)}</ul></Card>
    </div>
  );
}

function Prospects() {
  const r = useAsync(() => api<{ prospects: Prospect[] }>("/api/live/prospects"), []);
  if (r.error !== undefined) return <ErrorBox error={r.error} />;
  if (!r.data) return <Skeleton className="h-60" />;
  return (
    <Card><CardHeader title="Prospects" subtitle="From the lead tracker. Fit score from the dossier where one exists." />
      <div className="overflow-x-auto"><table className="w-full text-[12.5px]"><thead><tr className="text-left text-muted-foreground"><th className="py-1.5 pr-3 font-medium">Prospect</th><th className="pr-3 font-medium">Stage</th><th className="pr-3 font-medium">Touches</th><th className="pr-3 font-medium">Last touch</th><th className="pr-3 font-medium">Score</th><th className="font-medium">Next step</th></tr></thead>
        <tbody>{r.data.prospects.map((p) => <tr key={p.id} className="border-t border-border align-top"><td className="py-1.5 pr-3">{p.name || p.handle}<span className="block text-[11.5px] text-muted-foreground">{p.handle}</span></td><td className="pr-3">{lab(p.stage)}{p.unclear && <Badge tone="warn" className="ml-1">check row</Badge>}</td><td className="pr-3 tabular-nums">{p.touches}</td><td className="pr-3">{p.last_touch ?? "-"}{p.days_quiet != null && <span className="block text-[11.5px] text-muted-foreground">{p.days_quiet} days quiet</span>}</td><td className="pr-3 tabular-nums">{p.score ?? "-"}</td><td className="max-w-[320px]">{p.next_step || "-"}</td></tr>)}</tbody></table></div></Card>
  );
}

function Diagnostic() {
  const r = useAsync(() => api<Diag>("/api/live/diagnostic"), []);
  if (r.error !== undefined) return <ErrorBox error={r.error} />;
  if (!r.data) return <Skeleton className="h-60" />;
  return (
    <Card><CardHeader title="Bottleneck diagnostic on the real funnel" subtitle={r.data.bottleneck ? `Bottleneck: ${r.data.bottleneck.label}` : "No benchmarked stage has enough volume to call a bottleneck yet (house minimum: 20 events)."} />
      <ul className="grid gap-2">{r.data.stages.map((s) => <li key={s.key} className="border-t border-rule py-3 text-[12.5px]">
        <div className="flex flex-wrap justify-between gap-2"><span className="font-medium">{s.label}</span><span className="tabular-nums">{s.numerator} / {s.denominator}{s.rate_pct != null && ` · ${s.rate_pct}%`} <Badge tone={s.status === "below" ? "bad" : s.status === "good" ? "ok" : "neutral"}>{lab(s.status)}</Badge></span></div>
        {typeof s.benchmark === "string" ? <p className="mt-1 text-muted-foreground">{s.benchmark}{s.note ? `. ${s.note}` : ""}</p> :
          <div className="mt-1 text-muted-foreground"><p>Benchmark: at least {s.benchmark.min_pct}%{s.benchmark.good_pct ? `, good ${s.benchmark.good_pct}%` : ""} ({s.benchmark.context})</p>
            {s.benchmark.cite.map((c, i) => <p key={i} className="mt-0.5 text-[11.5px]">"{c.quote}" · {c.title}, line {c.line}</p>)}</div>}
      </li>)}</ul></Card>
  );
}

function RescueTab() {
  const r = useAsync(() => api<Rescue>("/api/live/lead-rescue"), []);
  if (r.error !== undefined) return <ErrorBox error={r.error} />;
  if (!r.data) return <Skeleton className="h-60" />;
  return (
    <Card><CardHeader title="Lead rescue on real prospects" subtitle={`${r.data.headline} ${r.data.note ?? ""}`} />
      {r.data.leads.length === 0 ? <Empty title="Nobody to rescue" /> :
        <ul className="grid gap-2">{r.data.leads.map((l) => <li key={l.id} className="border-t border-rule py-3 text-[12.5px]"><div className="flex justify-between gap-2"><span className="font-medium">{l.lead}</span><span className="text-muted-foreground">{l.why} · {l.touches} touch{l.touches === 1 ? "" : "es"}</span></div><p className="mt-1 text-muted-foreground">Draft (not queued): {l.text}</p></li>)}</ul>}</Card>
  );
}

function AuditTab() {
  const r = useAsync(() => api<Audit>("/api/live/setter-audit"), []);
  if (r.error !== undefined) return <ErrorBox error={r.error} />;
  if (!r.data) return <Skeleton className="h-60" />;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card><CardHeader title="Who sent what" subtitle={r.data.headline} />
        <ul className="grid gap-1.5 text-[12.5px]">{r.data.counts.map((c) => <li key={c.name} className="flex justify-between"><span>{c.name}</span><span className="tabular-nums text-muted-foreground">{c.sent} sent · {c.replies} replies</span></li>)}</ul></Card>
      <Card><CardHeader title="Sends per day vs the cap" subtitle={r.data.cap_note} />
        <ul className="grid gap-1.5 text-[12.5px]">{r.data.sends_per_day.map((d) => <li key={d.date} className="flex justify-between"><span>{d.date}</span><span className="tabular-nums">{d.sends} / {d.cap} {d.over_cap && <Badge tone="bad">over cap</Badge>}</span></li>)}</ul>
        <p className="mt-3 text-[12px] text-muted-foreground">Account warnings logged: {r.data.warnings_logged}</p></Card>
    </div>
  );
}

function Logins({ items }: { items: Login[] }) {
  return (
    <Card><CardHeader title="Logins needed to go live" subtitle="Each line is the one login the owner would use to create the key. Nothing is connected from here." />
      <ul className="grid gap-2">{items.map((x) => <li key={x.feature} className="border-t border-rule py-3 text-[12.5px]"><p className="font-medium">{visibleLabel(x.feature)}</p><p className="mt-0.5 text-muted-foreground">{x.needs}</p><p className="mt-0.5">Login: {x.login}</p></li>)}</ul></Card>
  );
}
