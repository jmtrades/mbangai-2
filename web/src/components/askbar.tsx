import { Md } from "@/components/agent";
import { offlineStatus } from "@/lib/scrub";
/* Ask the assistant: the command bar (top bar on every screen + home hero) and the deliverable document renderer. */
import * as React from "react";
import { Customise, FallbackNotice } from "@/components/Customise";
import { DeckDesign } from "@/components/DeckDesign";
import { ASK_API } from "@/lib/brand";
import { ArrowUp, BookMarked, Check, Copy, CornerDownLeft, Download, FileDown, Sparkles, Trash2 } from "lucide-react";
import { askAI, loadCaps, type Deliverable } from "@/lib/ask";
import { scrub } from "@/lib/scrub";
import { cn } from "@/lib/utils";
import { Badge, Button, useBrand, NeutralContext, useStaffSources } from "@/components/ui";
import { METHOD_LABEL } from "@/lib/brand";
import { SiteCard } from "@/components/SiteCard";
import { example } from "@/lib/currency";

const PROMPTS = ["Make me 3 ads for my offer", "Write my VSL script", "Build my funnel", "Plan my webinar", `Do the media buying, ${example("50")}/day`, "Find me clients"];

/** Compact command bar for the top bar. Opens the Ask screen; ⌘/ or "/" focuses it. */
export function AskBarTop() {
  const brand = useBrand();
  const [v, setV] = React.useState("");
  const ref = React.useRef<HTMLInputElement>(null);
  React.useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      const typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable);
      if ((e.key === "/" && !typing) || ((e.metaKey || e.ctrlKey) && e.key === "/")) { e.preventDefault(); ref.current?.focus(); }
    };
    addEventListener("keydown", on); return () => removeEventListener("keydown", on);
  }, []);
  return (
    <form role="search" aria-label={`Ask ${brand}`} onSubmit={(e) => { e.preventDefault(); askAI(v); setV(""); ref.current?.blur(); }}
      className="group flex h-9 min-w-0 flex-1 items-center gap-2 rounded-full bg-[color-mix(in_oklab,var(--foreground)_4%,transparent)] px-3.5 ring-1 ring-transparent transition-shadow focus-within:bg-card focus-within:ring-[color-mix(in_oklab,var(--signal)_55%,transparent)] sm:max-w-[520px]">
      <Sparkles size={14} className="shrink-0 text-signal" aria-hidden />
      <input ref={ref} value={v} onChange={(e) => setV(e.target.value)} aria-label={`Ask ${brand} to do something`} placeholder={`Ask ${brand} anything. Ads, copy, funnel, media buying…`}
        className="ask-input h-full min-w-0 flex-1 bg-transparent text-[13.5px] outline-none placeholder:text-muted-foreground" />
      <kbd className="hidden rounded-[5px] bg-[color-mix(in_oklab,var(--foreground)_6%,transparent)] px-1.5 text-[11px] text-muted-foreground md:inline group-focus-within:hidden">/</kbd>
      {v.trim() && <button type="submit" aria-label="Ask" className="grid h-6 w-6 place-items-center rounded-full bg-primary text-primary-foreground"><CornerDownLeft size={12} aria-hidden /></button>}
    </form>
  );
}

/** Large hero version, with one-click starter prompts. */
export function AskHero({ title, subtitle, autoFocus, initial = "" }: { title?: string; subtitle?: string; autoFocus?: boolean; initial?: string }) {
  const brand = useBrand();
  const [v, setV] = React.useState(initial);
  const [starters, setStarters] = React.useState<string[]>(PROMPTS);
  React.useEffect(() => { loadCaps().then((c) => setStarters(c.capabilities.map((x) => x.starters[0]).filter(Boolean).slice(0, 8))).catch(() => null); }, []);
  const ta = React.useRef<HTMLTextAreaElement>(null);
  React.useEffect(() => { if (autoFocus) ta.current?.focus(); }, [autoFocus]);
  const [how, setHow] = React.useState<"" | "scratch" | "method">("");
  const owner = !React.useContext(NeutralContext);
  const HOW = { "": "", scratch: " Make it fully custom from scratch for my business.", method: owner ? METHOD_LABEL.ownerAsk : " Build it on the proven approach, step by step." };
  const go = () => { if (v.trim()) askAI(v.trim() + HOW[how]); };
  return (
    <section aria-label={`Ask ${brand}`} className="relative">
      {title && <h1 className="font-display text-[30px] leading-[1.08] text-balance sm:text-[38px]">{title}</h1>}
      {subtitle && <p className="mt-3 max-w-[60ch] text-[15.5px] leading-[1.55] text-muted-foreground text-pretty">{subtitle}</p>}
      <div className={cn("mt-7 rounded-[18px] bg-card p-2 shadow-[0_1px_0_rgba(0,0,0,0.03),0_12px_40px_-18px_rgba(30,20,10,0.25)] ring-1 ring-[color-mix(in_oklab,var(--foreground)_10%,transparent)] transition-shadow focus-within:ring-[color-mix(in_oklab,var(--signal)_60%,transparent)]")}>
        <textarea ref={ta} value={v} onChange={(e) => setV(e.target.value)} rows={2} aria-label={`Tell ${brand} what to do`}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go(); } }}
          placeholder={`Tell it what you want done. “Make me 3 ads for my ${example("2k")} fitness offer”, “do the media buying on ${example("50")} a day”, “build the funnel”…`}
          className="ask-input block w-full resize-none bg-transparent px-3.5 pt-3 pb-1 text-[16px] leading-[1.5] outline-none placeholder:text-muted-foreground" />
        <div className="flex items-center justify-between gap-3 px-2 pb-1">
          <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-[11.5px] text-muted-foreground" role="radiogroup" aria-label="How the AI should build it">
            {([["", "AI decides"], ["scratch", "Fully custom"], ["method", owner ? METHOD_LABEL.ownerShort : "Proven approach"]] as const).map(([k, l]) => (
              <button key={k} type="button" role="radio" aria-checked={how === k} onClick={() => setHow(k)}
                className={cn("rounded-full px-2 py-0.5 ring-1", how === k ? "bg-foreground text-background ring-foreground" : "ring-border hover:text-foreground")}>{l}</button>))}
            <span className="hidden sm:inline">· drafts only · nothing is sent without your approval</span>
          </div>
          <Button variant="primary" size="sm" onClick={go} disabled={!v.trim()} aria-label="Ask"><ArrowUp size={14} aria-hidden />Ask</Button>
        </div>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        {starters.map((s) => (
          <button key={s} type="button" onClick={() => askAI(s)}
            className="rounded-full px-3 py-1.5 text-[12.5px] text-muted-foreground ring-1 ring-[color-mix(in_oklab,var(--foreground)_12%,transparent)] transition-colors hover:bg-card hover:text-foreground hover:ring-[color-mix(in_oklab,var(--signal)_45%,transparent)]">
            {s}
          </button>))}
      </div>
    </section>
  );
}

/* ---------- deliverable document ---------- */
const BRAND_LINE = /an AI assistant built on|^_AI-generated draft by/;
type Block = { kind: "h2" | "p" | "ul" | "ol" | "note" | "hr"; lines: string[]; start?: number };   // start: the number the first item was written with
function parse(md: string): { title: string; sections: { heading: string; blocks: Block[] }[] } {
  const out: { heading: string; blocks: Block[] }[] = [{ heading: "", blocks: [] }]; let title = "";
  for (const raw of md.split("\n")) {
    const line = raw.trimEnd(); const sec = out[out.length - 1]; const last = sec.blocks[sec.blocks.length - 1];
    if (!line.trim()) { sec.blocks.push({ kind: "p", lines: [] }); continue; }
    if (BRAND_LINE.test(line)) continue;
    if (/^# /.test(line)) { title = line.slice(2); continue; }
    if (/^\s*#{2,5} /.test(line)) { out.push({ heading: line.replace(/^\s*#+\s+/, ""), blocks: [] }); continue; }
    if (/^---+$/.test(line)) continue;
    const ul = /^\s*[-*]\s+/.test(line), ol = /^\s*\d+\.\s+/.test(line), note = /^_.*_$/.test(line.trim());
    const kind: Block["kind"] = ul ? "ul" : ol ? "ol" : note ? "note" : "p";
    const body = ul ? line.replace(/^\s*[-*]\s+/, "") : ol ? line.replace(/^\s*\d+\.\s+/, "") : note ? line.trim().slice(1, -1) : line;
    // 15 Dec evening, item 4: an item with a line of explanation under it starts a new <ol>; without `start` every one began at 1 ("1. 1. 1.")
    if (last && last.kind === kind && last.lines.length && kind !== "note") last.lines.push(body); else sec.blocks.push({ kind, lines: [body], ...(ol ? { start: Number(/^\s*(\d+)\./.exec(line)?.[1] ?? 1) } : {}) });
  }
  return { title, sections: out.filter((s) => s.heading || s.blocks.some((b) => b.lines.length)) };
}
function Inl({ text, onRef }: { text: string; onRef?: (r: string) => void }) {
  const showSources = useStaffSources();
  const parts = scrub(text).split(/(\*\*[^*]+\*\*|(?:\[S\d+\])+|\b_[^_]+_\b)/g);
  return <>{parts.map((p, i) => /^\*\*/.test(p) ? <strong key={i} className="font-semibold text-foreground">{p.slice(2, -2)}</strong>
    : /^\[S\d/.test(p) ? (showSources ? <span key={i} className="whitespace-nowrap">{p.match(/S\d+/g)!.map((r) => (
        <button key={r} type="button" onClick={() => onRef?.(r)} aria-label={`Source ${r}`} className="ml-0.5 rounded-[4px] bg-signal-soft px-1 align-[1px] text-[10.5px] font-medium text-signal tabular-nums hover:underline">{r.slice(1)}</button>))}</span> : null)
    : /^_[^_]+_$/.test(p) ? <em key={i}>{p.slice(1, -1)}</em> : p)}</>;
}
const BP = "Extra plays";   // un-cited section; provenance shown to staff only

export function DeliverableDoc({ d, history = [], onDelete, go, onNew }: { d: Deliverable; history?: { id: number; created: number; version?: number }[]; onDelete?: () => void; go?: (k: string) => void; onNew?: (nd: Deliverable) => void }) {
  const brand = useBrand();
  const showSources = useStaffSources();
  const [linkCopied, setLinkCopied] = React.useState(false);
  const [share, setShare] = React.useState(false);
  React.useEffect(() => setShare(false), [d.id]);
  const doc = React.useMemo(() => parse(d.markdown), [d.markdown]);
  const [copied, setCopied] = React.useState(false);
  const [open, setOpen] = React.useState<string | null>(null);
  const showRef = (r: string) => { setOpen(r); requestAnimationFrame(() => document.getElementById(`src-${d.id}-${r}`)?.scrollIntoView({ behavior: "smooth", block: "center" })); };
  const copy = async () => {
    const txt = d.markdown.split("\n").filter((l) => !BRAND_LINE.test(l)).join("\n");
    try { await navigator.clipboard.writeText(txt); setCopied(true); setTimeout(() => setCopied(false), 1600); } catch { /* clipboard blocked */ }
  };
  const body = doc.sections.filter((s) => s.heading !== "Sources");
  return (
    <article className="min-w-0">
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-rule pb-6">
        <div className="min-w-0 max-w-[60ch]">
          <p className="eyebrow flex items-center gap-2"><span aria-hidden className="h-1.5 w-1.5 rounded-full bg-signal" />{d.stage || d.skill_title}</p>
          <h2 className="mt-3 font-display text-[26px] leading-[1.1] text-balance sm:text-[30px]">v{d.meta.version ?? 1} · {scrub(doc.title || d.title)}</h2>
          {history.length > 1 && <nav aria-label="Version history" className="mt-3 flex flex-wrap gap-2 text-sm">
            {history.map((item, index) => <a key={item.id} href={"#/deliverables?id=" + item.id}
              aria-current={item.id === d.id ? "page" : undefined}
              className={item.id === d.id ? "font-bold underline" : "text-signal"}>
              {index === 0 ? "Current version" : "v" + (item.version ?? history.length - index)} · {new Date(item.created * 1000).toLocaleString("en-GB")}
            </a>)}
          </nav>}
          <p className="mt-2 flex flex-wrap items-center gap-2 text-[12.5px] text-muted-foreground">
            <span>Built by {brand} · {new Date(d.created * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" })}</span>
            <Badge tone={d.meta.ai ? "neutral" : "warn"}>{d.meta.ai ? "Written with AI" : offlineStatus(d.meta?.fallback_label || "Draft · no AI credits used")}</Badge>
            {!!d.meta.queued?.length && <Badge tone="warn">{d.meta.queued.length} draft{d.meta.queued.length > 1 ? "s" : ""} awaiting approval</Badge>}
            {d.meta.practice_build && <Badge>Practice campaign · paused</Badge>}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2" role="toolbar" aria-label="Export">
          <Button size="sm" aria-expanded={share} onClick={async () => {
            setShare(!share); setLinkCopied(false);
            if (!share) try { await navigator.clipboard.writeText(window.location.origin + window.location.pathname + "#/deliverables?id=" + d.id); setLinkCopied(true); } catch { /* select the displayed link manually */ }
          }}>{share && linkCopied ? "Link copied" : "Share"}</Button>
          {share && <label>Private link · existing access required<input readOnly onFocus={ev => ev.target.select()} value={window.location.origin + window.location.pathname + "#/deliverables?id=" + d.id} /></label>}
          <Button size="sm" onClick={copy} aria-live="polite">{copied ? <Check size={13} aria-hidden /> : <Copy size={13} aria-hidden />}{copied ? "Copied" : "Copy"}</Button>
          <a className="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium ring-1 ring-[color-mix(in_oklab,var(--foreground)_16%,transparent)] hover:bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)]" href={`${ASK_API}/deliverables/${d.id}/md`}><Download size={13} aria-hidden />Markdown</a>
          <a className="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium ring-1 ring-[color-mix(in_oklab,var(--foreground)_16%,transparent)] hover:bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)]" href={`${ASK_API}/deliverables/${d.id}/docx`}><FileDown size={13} aria-hidden />Word</a>
          <a className="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium ring-1 ring-[color-mix(in_oklab,var(--foreground)_16%,transparent)] hover:bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)]" href={`${ASK_API}/deliverables/${d.id}/print?print=1`} target="_blank" rel="noopener"><FileDown size={13} aria-hidden />Print / Save PDF</a>
          {onDelete && <Button size="sm" variant="ghost" onClick={onDelete} aria-label="Delete deliverable"><Trash2 size={13} aria-hidden /></Button>}
        </div>
      </header>
      {d.site && <section aria-label="Built pages and download pack" className="mt-6"><SiteCard site={d.site} /></section>}
      {d.meta.deck?.design && <section aria-label="Slides" className="mt-6 grid gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {d.meta.deck.pptx && <a className="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium ring-1 ring-[color-mix(in_oklab,var(--foreground)_16%,transparent)] hover:bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)]" href={`${ASK_API}/deliverables/${d.id}/deck.pptx`}><Download size={13} aria-hidden />Slides (PowerPoint)</a>}
          {d.meta.deck.pdf && <a className="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium ring-1 ring-[color-mix(in_oklab,var(--foreground)_16%,transparent)] hover:bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)]" href={`${ASK_API}/deliverables/${d.id}/deck.pdf`}><FileDown size={13} aria-hidden />Slides (PDF)</a>}
          {d.meta.deck.html && <a className="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium ring-1 ring-[color-mix(in_oklab,var(--foreground)_16%,transparent)] hover:bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)]" href={`${ASK_API}/deliverables/${d.id}/deck.html`} target="_blank" rel="noopener">Open slides</a>}
        </div>
        <DeckDesign id={d.id} />
      </section>}
      <div className="grid gap-3 pt-6"><FallbackNotice d={d} />{onNew && <Customise d={d} onNew={onNew} />}</div>
      <div className={cn("grid gap-10 pt-8", showSources && "lg:grid-cols-[minmax(0,1fr)_280px]")}>
        <div className="grid min-w-0 gap-9">
          {body.map((s, i) => {
            const bp = s.heading === BP; const practice = /^Practice build/.test(s.heading);
            return (
              <section key={i} className={cn("min-w-0", bp && "rounded-[14px] bg-[color-mix(in_oklab,var(--foreground)_3.5%,transparent)] p-5 ring-1 ring-[color-mix(in_oklab,var(--foreground)_8%,transparent)]", practice && "rounded-[14px] p-5 ring-1 ring-[color-mix(in_oklab,var(--signal)_35%,transparent)]")}>
                {s.heading && <h3 className={cn("mb-3 text-[15px] font-semibold tracking-[-0.01em]", bp && "flex items-center gap-2 text-[13px] text-muted-foreground")}>{bp ? <><BookMarked size={14} aria-hidden />{BP}</> : s.heading}</h3>}
                <div className={cn("grid gap-3 text-[15px] leading-[1.65] text-pretty", !s.heading && "text-[16.5px] leading-[1.6] text-foreground", bp && "text-[14px]")}>
                  {s.blocks.filter((b) => b.lines.length).map((b, j) => b.kind === "ul" ? <ul key={j} className="grid list-disc gap-1.5 pl-5 marker:text-signal">{b.lines.map((l, k) => <li key={k}><Inl text={l} onRef={showRef} /></li>)}</ul>
                    : b.kind === "ol" ? <ol key={j} start={b.start ?? 1} className="grid list-decimal gap-1.5 pl-5 marker:text-muted-foreground marker:tabular-nums">{b.lines.map((l, k) => <li key={k}><Inl text={l} onRef={showRef} /></li>)}</ol>
                    : b.kind === "note" ? <p key={j} className="text-[12.5px] text-muted-foreground"><Inl text={b.lines.join(" ")} /></p>
                    : b.lines.some((line) => /^\s*\|/.test(line)) ? <Md key={j} text={b.lines.join("\n")} />
                    : <p key={j}>{b.lines.map((l, k) => <React.Fragment key={k}>{k > 0 && <br />}<Inl text={l} onRef={showRef} /></React.Fragment>)}</p>)}
                </div>
              </section>);
          })}
        </div>
        {showSources && <aside aria-label="Sources" className="min-w-0 lg:sticky lg:top-20 lg:self-start">
          <p className="eyebrow mb-3">Sources</p>
          {d.sources.length ? <ol className="grid gap-1.5">{d.sources.map((s) => (
            <li key={s.ref} id={`src-${d.id}-${s.ref}`}>
              <button type="button" onClick={() => setOpen(open === s.ref ? null : s.ref)} aria-expanded={open === s.ref}
                className={cn("grid w-full grid-cols-[22px_1fr] gap-2 rounded-[10px] px-2.5 py-2 text-left text-[12.5px] transition-colors hover:bg-[color-mix(in_oklab,var(--foreground)_4%,transparent)]", open === s.ref && "bg-[color-mix(in_oklab,var(--signal)_8%,transparent)]")}>
                <span className="font-medium text-signal tabular-nums">{s.ref.slice(1)}</span>
                <span className="min-w-0"><span className="block truncate font-medium text-foreground">{scrub(s.title || s.method || "Saved material")}</span>
                  <span className="text-muted-foreground">{s.source_label ? `${s.source_label}${s.source_type === "course" && s.kind === "sop" ? " (SOP)" : ""}` : s.kind === "sop" ? "SOP" : s.kind === "transcript" ? "Training" : "Saved material"}</span>
                  {open === s.ref && s.quote && <span className="mt-1.5 block border-l-2 border-signal pl-2 leading-[1.5] text-muted-foreground">“{scrub(s.quote).slice(0, 320)}{(s.quote ?? "").length > 320 ? "…" : ""}”</span>}</span>
              </button>
            </li>))}</ol> : <p className="text-[12.5px] text-muted-foreground">Built around your business.</p>}
        </aside>}
        <p className={cn("text-[11.5px] leading-[1.5] text-muted-foreground", showSources ? "lg:col-span-2 border-t border-rule pt-4" : "border-t border-rule pt-4")}>AI-generated draft by {brand}, an AI assistant. Check it before you use it. Nothing has been sent.</p>
        {(go && !!d.meta.queued?.length) || (go && d.meta.practice_build) ? <div className={cn("flex flex-wrap gap-2", showSources && "lg:col-span-2")}>
          {go && !!d.meta.queued?.length && <Button size="sm" onClick={() => go("queue")}>Open approval queue</Button>}
          {go && d.meta.practice_build && <Button size="sm" onClick={() => go("ads")}>Open Ads ops</Button>}
        </div> : null}
      </div>
    </article>
  );
}
