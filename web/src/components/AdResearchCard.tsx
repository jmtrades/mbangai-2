/* Research-first ads (w3): cited evidence cards for winning ads in the user's market (Meta Ad Library public page, TikTok Creative
   Center public preview, competitor landing pages), why each is a winner, what we borrowed, and the fresh concepts written in that structure. */
import * as React from "react";
import { BadgeCheck, Clock, ExternalLink, Layers, Search, ShieldCheck, Sparkles, TriangleAlert } from "lucide-react";
import { cn } from "@/lib/utils";
import { count } from "@/lib/format";

type Ev = { t: string; [k: string]: unknown };
type Src = { source: string; status: string; detail: string; url: string };
type Win = { source: string; url: string; library_id: string; advertiser: string; started: string; days: number | null; multi_versions: boolean; domain: string;
  hook: string; hook_type: string; angle: string; format: string; length: string; offer: string; cta: string; visual_style: string; longevity: string; why: string[]; borrow: string };
type TT = { objective: string; industry: string; likes: string; ctr: string; budget: string };
type Page = { url: string; title: string; headline: string; offer: string; cta: string; shot?: string };
type Concept = { copy: { headline: string; primary_text: string; cta: string; eyebrow?: string }; from: { advertiser: string; url: string; days: number | null }; borrowed: string[]; changed: string; claims_check: string; originality: string; kind: string };

const tone: Record<string, string> = { ok: "bg-ok/10 text-ok", empty: "bg-muted text-muted-foreground", blocked: "bg-warn/10 text-warn", timeout: "bg-warn/10 text-warn", error: "bg-bad/10 text-bad" };
const host = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; } };

function Chip({ k, v }: { k: string; v?: string }) {
  if (!v) return null;
  return <span className="inline-flex max-w-full items-baseline gap-1 rounded-[8px] bg-background px-2 py-1 text-[12px]"><span className="text-muted-foreground">{k}</span><span className="truncate font-medium">{v}</span></span>;
}

function WinnerCard({ w, i }: { w: Win; i: number }) {
  return (
    <li className="rounded-[14px] border border-border bg-card p-4" data-testid="ad-winner">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">Winner {i + 1} · {w.source}</p>
          <p className="mt-1 text-[15px] leading-[1.45] font-medium">“{w.hook}”</p>
          <p className="mt-0.5 text-[12px] text-muted-foreground">{w.advertiser}{w.domain ? ` · ${w.domain}` : ""}</p>
        </div>
        {w.days != null && <span className="flex shrink-0 items-center gap-1 rounded-full bg-ok/10 px-2.5 py-1 text-[12px] font-medium text-ok"><Clock size={12} />{w.days} days</span>}
      </div>
      <div className="mt-3 flex flex-wrap gap-1.5">
        <Chip k="Hook" v={w.hook_type} /><Chip k="Angle" v={w.angle} /><Chip k="Format" v={w.format} /><Chip k="Length" v={w.length} />
        <Chip k="Offer" v={w.offer} /><Chip k="CTA" v={w.cta} /><Chip k="Visual" v={w.visual_style} />
      </div>
      <div className="mt-3 grid gap-2 md:grid-cols-2">
        <div className="rounded-[10px] bg-ok/[0.05] px-3 py-2"><p className="flex items-center gap-1 text-[11.5px] font-medium text-ok"><BadgeCheck size={12} /> Why it's a winner</p>
          <ul className="mt-1 grid gap-0.5 text-[12.5px] leading-[1.5]">{w.why.map((x, j) => <li key={j}>· {x}</li>)}</ul></div>
        <div className="rounded-[10px] bg-signal/[0.06] px-3 py-2"><p className="flex items-center gap-1 text-[11.5px] font-medium text-signal"><Layers size={12} /> What we borrowed</p>
          <p className="mt-1 text-[12.5px] leading-[1.5]">{w.borrow}</p></div>
      </div>
      <a href={w.url} target="_blank" rel="noreferrer noopener" className="mt-3 inline-flex items-center gap-1 text-[12.5px] font-medium underline decoration-rule underline-offset-2 hover:text-signal">
        Source: Meta Ad Library #{w.library_id}<ExternalLink size={12} /></a>
    </li>
  );
}

function ConceptCard({ c, i }: { c: Concept; i: number }) {
  const [open, setOpen] = React.useState(i === 0);
  return (
    <li className="rounded-[14px] border border-border bg-card p-4" data-testid="ad-concept">
      <p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">Concept {i + 1} · {c.kind}</p>
      <p className="mt-1 text-[15px] font-medium leading-[1.45]">{c.copy.headline}</p>
      <button onClick={() => setOpen(!open)} className="mt-1 text-[12px] text-muted-foreground underline decoration-rule underline-offset-2">{open ? "Hide the ad text" : "Show the ad text"}</button>
      {open && <p className="mt-2 whitespace-pre-line rounded-[10px] bg-background px-3 py-2 text-[13px] leading-[1.55]">{c.copy.primary_text}</p>}
      <div className="mt-2 flex flex-wrap gap-1.5">{c.borrowed.map((b) => <span key={b} className="rounded-full border border-border px-2 py-0.5 text-[11.5px]">{b}</span>)}</div>
      <p className="mt-2 text-[12px] text-muted-foreground">{c.changed}</p>
      <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11.5px]">
        <span className="flex items-center gap-1 text-ok"><ShieldCheck size={12} /> Claims check {c.claims_check}</span>
        <span className="flex items-center gap-1 text-ok"><BadgeCheck size={12} /> Originality {c.originality.split(":")[0]}</span>
        {c.from?.url && <a href={c.from.url} target="_blank" rel="noreferrer noopener" className="text-muted-foreground underline decoration-rule underline-offset-2">Structure from {c.from.advertiser}{c.from.days != null ? ` (${c.from.days} days)` : ""}</a>}
      </p>
    </li>
  );
}

export function AdResearchCard({ c }: { c: Ev }) {
  const src = (c.sources as Src[]) ?? [], ws = (c.winners as Win[]) ?? [], tt = (c.tiktok as TT[]) ?? [], pages = (c.pages as Page[]) ?? [];
  const cs = (c.concepts as Concept[]) ?? [], blocked = (c.blocked as { reasons: string[] }[]) ?? [], pr = (c.principles as { text: string; source: string }[]) ?? [];
  const [all, setAll] = React.useState(false);
  const shown = all ? ws : ws.slice(0, 3);
  return (
    <div className="grid gap-3" data-testid="ad-research">
      <div className="rounded-[16px] border border-border bg-card px-5 py-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="flex items-center gap-1.5 text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase"><Search size={13} /> Ad research · “{String(c.keyword ?? c.niche ?? "")}” · {String(c.country ?? "")}</p>
          <span className="text-[11.5px] text-muted-foreground">{String(c.when ?? "")}{c.cached ? " · cached today" : ""}</span>
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {src.map((s, i) => <a key={i} href={s.url || undefined} target="_blank" rel="noreferrer noopener" title={s.detail} className={cn("rounded-full px-2.5 py-0.5 text-[11.5px] font-medium", tone[s.status] ?? tone.empty)}>{s.source}: {s.status}</a>)}
        </div>
        <p className="mt-2 text-[11.5px] text-muted-foreground">{String(c.label ?? "")}</p>
        {!ws.length && <p className="mt-2 flex items-start gap-1.5 text-[13px] text-warn"><TriangleAlert size={14} className="mt-0.5" />No long-running public ads found for this market, so the concepts below come from the ad principles, not market evidence.</p>}
      </div>
      {ws.length > 0 && <ol className="grid gap-3">{shown.map((w, i) => <WinnerCard key={w.library_id || i} w={w} i={i} />)}</ol>}
      {ws.length > 3 && <button onClick={() => setAll(!all)} className="justify-self-start text-[12.5px] font-medium underline decoration-rule underline-offset-2">{all ? "Show fewer" : `Show all ${ws.length} winners`}</button>}
      {(tt.length > 0 || pages.length > 0) && (
        <div className="grid gap-3 md:grid-cols-2">
          {tt.length > 0 && <div className="rounded-[14px] border border-border bg-card p-4"><p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">TikTok Creative Center · public preview</p>
            <ul className="mt-2 grid gap-1 text-[12.5px]">{tt.map((x, i) => <li key={i}>· {x.industry || "—"} · {x.objective} · {x.ctr} CTR · {x.likes} likes · {x.budget} budget</li>)}</ul>
            <p className="mt-2 text-[11.5px] text-muted-foreground">Market signal only: the full list needs a TikTok login, which I don't use.</p></div>}
          {pages.map((p, i) => <div key={i} className="rounded-[14px] border border-border bg-card p-4"><p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">Competitor landing page</p>
            {p.shot && <img src={p.shot} alt="" className="mt-2 max-h-40 w-full rounded-[8px] border border-border object-cover object-top" />}
            <p className="mt-2 text-[13.5px] font-medium">{p.headline || p.title}</p><div className="mt-1.5 flex flex-wrap gap-1.5"><Chip k="Offer" v={p.offer} /><Chip k="CTA" v={p.cta} /></div>
            <a href={p.url} target="_blank" rel="noreferrer noopener" className="mt-2 inline-flex items-center gap-1 text-[12px] underline decoration-rule underline-offset-2">{host(p.url)}<ExternalLink size={11} /></a></div>)}
        </div>)}
      {pr.length > 0 && <div className="rounded-[14px] border border-border bg-card p-4"><p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">Ad principles applied</p>
        <ul className="mt-2 grid gap-1 text-[12.5px] leading-[1.5]">{pr.map((p, i) => <li key={i}>· {p.text} <span className="text-muted-foreground">({p.source})</span></li>)}</ul></div>}
      {cs.length > 0 && <div><p className="mb-2 flex items-center gap-1.5 text-[12px] font-medium text-muted-foreground"><Sparkles size={13} className="text-signal" /> Fresh concepts in the winners' structure (your offer, none of their words)</p>
        <ol className="grid gap-3 md:grid-cols-2">{cs.map((x, i) => <ConceptCard key={i} c={x} i={i} />)}</ol></div>}
      {blocked.length > 0 && <p className="text-[12px] text-warn">{count(blocked.length, "concept")} dropped by the claims guard: {blocked.map((b) => b.reasons.join(", ")).join("; ")}</p>}
    </div>
  );
}
