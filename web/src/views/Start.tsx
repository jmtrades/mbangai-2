/* Home: the one-screen start. Six plain-words buttons; the build buttons start a real Ask MBang AI run and open Watch it work. */
import * as React from "react";
import { ArrowRight, Clapperboard, GraduationCap, Library, Megaphone, Presentation, Stethoscope } from "lucide-react";
import { api, type Me } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { ErrorBox, useBrand } from "@/components/ui";
import { cn } from "@/lib/utils";
import { allowAsk } from "@/lib/ask";
import { AiCoachCall } from "@/components/media";

type Job = { key: string; label: string; hint: string; icon: typeof Megaphone; prompt?: string; screen?: string };
const JOBS: Job[] = [
  { key: "ads", label: "Make ads", hint: "Hooks, scripts and creative briefs", icon: Megaphone, prompt: "Make me 3 Facebook ads for my main offer" },
  { key: "webinar", label: "Build a webinar funnel", hint: "The whole funnel, end to end", icon: Presentation, prompt: "Build me a full webinar funnel for my business" },
  { key: "vsl", label: "Write a VSL", hint: "A complete video sales letter script", icon: Clapperboard, prompt: "Write me a full VSL for my main offer" },
  { key: "bottleneck", label: "Find my bottleneck", hint: "Diagnose the funnel from your numbers", icon: Stethoscope, prompt: "Help me find the bottleneck in my funnel. Ask me for my real numbers first." },
  { key: "coach", label: "Ask the coach", hint: "A usable answer in about a minute", icon: GraduationCap, screen: "coach" },
  { key: "deliverables", label: "See everything built", hint: "Deliverables, ready to click through", icon: Library, screen: "deliverables" },
];

export default function Start({ go }: { me: Me; go: (k: string) => void }) {
  const brand = useBrand();
  const [sel, setSel] = React.useState<Job>(JOBS[0]);
  const [text, setText] = React.useState(JOBS[0].prompt!);
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<unknown>();
  const run = async (t: string) => {
    if (!t.trim() || busy) return; setBusy(true); setErr(undefined);
    try { const r = await api<{ run_id: number }>(`${ASK_API}/ask`, { text: t.trim() }); location.hash = `/watch?id=${r.run_id}`; }
    catch (e) { setErr(e); setBusy(false); }
  };
  const pick = (j: Job) => { if (j.screen) return go(j.screen); setSel(j); setText(j.prompt!); };
  return (
    <div className="mx-auto max-w-[980px]">
      <p className="eyebrow flex items-center gap-2"><span className="h-1.5 w-1.5 rounded-full bg-signal" />{brand}</p>
      <h1 className="mt-4 font-display text-[44px] leading-[1.02] text-balance sm:text-[60px]">What are we <em className="text-signal">building</em> today?</h1>
      <p className="mt-4 max-w-[56ch] text-[15px] leading-[1.55] text-muted-foreground">Pick a job. It plans the work with a proven coaching playbook and builds the whole thing while you watch.</p>
      <div className="mt-6 flex flex-col gap-3 rounded-[18px] bg-card p-5 ring-1 ring-signal/25 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="text-[11px] font-medium tracking-[0.12em] text-signal uppercase">First win in 10 minutes</p>
          <p className="mt-1 max-w-[54ch] text-[14px] leading-[1.5] text-muted-foreground">Ask the coach one question about your offer or a stuck student. You'll get a usable answer in about a minute, and it uses at most 30 credits. Bigger builds (webinars and funnels) are here when you're ready.</p>
        </div>
        <button type="button" onClick={() => go("coach")} className="h-11 shrink-0 rounded-[12px] bg-signal px-5 text-[14px] font-semibold text-[var(--signal-foreground,white)] hover:opacity-90">Ask the coach now</button>
      </div>

      <div className="mt-10 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {JOBS.map((j) => {
          const I = j.icon; const on = !j.screen && sel.key === j.key;
          return (
            <button key={j.key} type="button" onClick={() => pick(j)}
              className={cn("group flex min-h-[132px] flex-col justify-between rounded-[18px] bg-card p-5 text-left ring-1 transition-all duration-200 hover:-translate-y-0.5 hover:shadow-[0_12px_32px_-18px_rgba(0,0,0,0.35)]",
                on ? "ring-2 ring-signal" : "ring-[color-mix(in_oklab,var(--foreground)_9%,transparent)] hover:ring-[color-mix(in_oklab,var(--signal)_45%,transparent)]")}>
              <span className="flex items-center justify-between"><I size={22} strokeWidth={1.6} className="text-signal" aria-hidden />
                <ArrowRight size={16} aria-hidden className="text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-signal" /></span>
              <span><span className="block text-[19px] font-semibold tracking-[-0.02em]">{j.label}</span><span className="mt-1 block text-[13px] text-muted-foreground">{j.hint}</span></span>
            </button>);
        })}
      </div>

      <form onSubmit={(e) => { e.preventDefault(); run(text); }} className="mt-8 rounded-[18px] bg-card p-2 ring-1 ring-[color-mix(in_oklab,var(--foreground)_10%,transparent)] focus-within:ring-2 focus-within:ring-ring">
        <label htmlFor="start-q" className="block px-3 pt-2 text-[11.5px] font-medium tracking-[0.12em] text-muted-foreground uppercase">{sel.label}: change the request if you like</label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input id="start-q" value={text} onChange={(e) => setText(e.target.value)} className="h-12 flex-1 bg-transparent px-3 text-[16px] outline-none" />
          <button type="submit" disabled={busy} className="h-12 rounded-[12px] bg-signal px-6 text-[15px] font-semibold text-[var(--signal-foreground,white)] transition-opacity hover:opacity-90 disabled:opacity-60">{busy ? "Starting…" : "Build it and watch"}</button>
        </div>
      </form>
      {err !== undefined && <div className="mt-4"><ErrorBox error={err} /></div>}
      <div className="mt-10">
        <AiCoachCall
          onAsk={() => go("coach")}
          onBook={() => { const t = "Book a real coaching call with a human (not the AI)"; allowAsk(t); location.hash = "/agent?ask=" + encodeURIComponent(t); }}
        />
      </div>
      <p className="mt-6 border-t border-rule pt-5 text-[12px] text-muted-foreground">Nothing goes out without you: anything addressed to a real person waits for your approval. The coach is an AI, not a real person.</p>
    </div>
  );
}
