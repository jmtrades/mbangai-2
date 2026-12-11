/* Buyer workspace: help for the signed-in role, the AI disclosure and the draft legal pages. */
import { api, type Me } from "@/lib/api";
import { Button, Demo, Card, CardHeader, PageHeader, useAsync } from "@/components/ui";
import * as React from "react";
import { ChevronDown, Search, Sparkles } from "lucide-react";
import { AI_DISCLOSURE, HELP } from "@/lib/docs";
import { HOWTO, HOWTO_CATS } from "@/lib/howto";
import { cn } from "@/lib/utils";
import { SupportAssistant } from "@/components/support";

export function tryInChat(prompt: string) {
  try { sessionStorage.setItem("agent_draft", prompt); } catch { /* ignore */ }
  location.hash = "#/agent";
}

function HowTos({ owner }: { owner: boolean }) {
  const [q, setQ] = React.useState(""); const [cat, setCat] = React.useState<string>(""); const [open, setOpen] = React.useState<string>("first-ten");
  const ql = q.trim().toLowerCase();
  const list = HOWTO.filter((a) => (owner || !a.owner) && (!cat || a.cat === cat) && (!ql || (a.title + " " + a.lead + " " + a.steps.join(" ")).toLowerCase().includes(ql)));
  return (
    <Card>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">How-to guides</p>
          <p className="font-display mt-1 text-[24px] leading-[1.15] tracking-[-0.01em]">Get the most out of it</p></div>
        <label className="flex w-full items-center gap-2 rounded-full border border-border bg-background px-3.5 py-2 focus-within:ring-2 focus-within:ring-ring sm:w-72"><Search size={14} className="text-muted-foreground" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search guides" aria-label="Search guides" className="min-w-0 flex-1 bg-transparent text-[13.5px] outline-none" /></label>
      </div>
      <div className="mt-4 flex flex-wrap gap-1.5">{["", ...HOWTO_CATS].map((c) => (
        <button key={c || "all"} type="button" onClick={() => setCat(c)} className={cn("rounded-full border px-3 py-1 text-[12.5px] transition", cat === c ? "border-foreground bg-foreground text-background" : "border-border hover:border-foreground/30")}>{c || "All"}</button>))}</div>
      <ul className="mt-4 divide-y divide-rule border-t border-rule">
        {list.length === 0 && <li className="py-4 text-[13px] text-muted-foreground">Nothing matches that. Try another word, or just ask in chat.</li>}
        {list.map((a) => { const on = open === a.id; return (
          <li key={a.id}>
            <button type="button" aria-expanded={on} onClick={() => setOpen(on ? "" : a.id)} className="flex w-full items-start justify-between gap-3 py-3.5 text-left">
              <span className="min-w-0"><span className="block text-[14px] font-medium">{a.title}</span><span className="block text-[12.5px] text-muted-foreground">{a.lead}</span></span>
              <span className="flex shrink-0 items-center gap-2"><span className="hidden rounded-full bg-muted px-2 py-0.5 text-[10.5px] text-muted-foreground sm:inline">{a.cat}</span><ChevronDown size={16} className={cn("text-muted-foreground transition", on && "rotate-180")} /></span>
            </button>
            {on && <div className="pb-4">
              <ol className="grid gap-1.5 pl-5 text-[13.5px] leading-[1.55] text-muted-foreground [list-style:decimal]">{a.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
              {a.prompt && <button type="button" onClick={() => tryInChat(a.prompt!)} className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-foreground px-3.5 py-1.5 text-[12.5px] font-medium text-background"><Sparkles size={13} />Try it in chat</button>}
            </div>}
          </li>); })}
      </ul>
      <p className="mt-3 text-[11.5px] text-muted-foreground">{HOWTO.filter((a) => owner || !a.owner).length} guides. Still stuck? Ask in chat: “How do I…”. It's an AI and will say when it isn't sure.</p>
    </Card>
  );
}

interface Tips { role: string; sample: boolean; knowledge_docs: number; setup_finished: boolean; workspace: string }
export default function Help({ me, go }: { me: Me; go: (k: string) => void }) {
  const t = useAsync(() => (me.tenant ? api<Tips>("/api/tenant/tips") : Promise.resolve(null as Tips | null)), []);
  const role = me.user.role; const mine = HELP.filter((a) => a.roles.includes(role)); const rest = HELP.filter((a) => !a.roles.includes(role));
  const has = (f: string) => me.features.includes(f);
  const tips: [string, string, string][] = [];
  if (t.data && role === "owner" && !t.data.setup_finished && has("setup")) tips.push(["Finish setting up", "Business, voice, knowledge, integrations and team.", "setup"]);
  if (t.data && !t.data.knowledge_docs && has("knowledge")) tips.push(["Add your first document", "Answers fit your business once it's added.", "knowledge"]);
  if (role === "student") { if (has("coach")) tips.push(["Ask the coach a question", "Straight, practical answers for your business.", "coach"]); if (has("checkin")) tips.push(["Send this week's check-in", "Takes two minutes.", "checkin"]); }
  if ((role === "setter" || role === "closer") && has("leads")) tips.push(["Work through your leads", "Hot leads first; every reply is a draft.", "leads"]);
  if (role === "coach" && has("students")) tips.push(["See who needs a nudge", "Check-ins and accountability in one list.", "accountability"]);
  return (
    <div className="grid gap-6">
      <PageHeader eyebrow="Workspace" title="Help" subtitle={t.data ? `${t.data.workspace} · signed in as ${role}` : undefined} actions={<Demo title="Sample workspace: example data" />} />
      <Card><CardHeader title="Ask the support assistant" subtitle="Instant help with connecting tools, billing and payment methods, funnels, webinars, videos, testimonials, credits and sign-in. For anything that needs a person, use the I'm stuck button." />
        <SupportAssistant endpoint={role === "owner" && !me.tenant ? "/api/owner/support/chat" : "/api/support/chat"} /></Card>
      <HowTos owner={role === "owner"} />
      <Card><CardHeader title="About the assistant" /><p className="text-[13.5px] leading-[1.55] text-muted-foreground">{AI_DISCLOSURE}</p></Card>
      {tips.length > 0 && <Card><CardHeader title="Next steps" /><ul className="grid gap-2">{tips.map(([a, b, k]) => <li key={k} className="border-t border-rule flex flex-wrap items-center justify-between gap-2 py-3"><span className="text-[13px]"><span className="font-medium">{a}</span> <span className="text-muted-foreground">{b}</span></span><Button size="sm" onClick={() => go(k)}>Open</Button></li>)}</ul></Card>}
      {[...mine, ...rest].map((a) => <Card key={a.id}><CardHeader title={a.title} />{a.body.map((p, i) => <p key={i} className="mt-2 text-[13.5px] leading-[1.55] text-muted-foreground">{p}</p>)}</Card>)}
      {/* Phase 4: the real legal pages, served by the app (operator_ai/legal.py) */}
      <Card><CardHeader title="Legal" /><nav aria-label="Legal pages" className="flex flex-wrap gap-x-5 gap-y-2 text-[13.5px]">
        {([["terms", "Terms of Service"], ["privacy", "Privacy Policy"], ["refunds", "Refunds and Credits"], ["acceptable-use", "Acceptable Use"], ["cookies", "Cookies"], ["ai-disclaimer", "AI Disclaimer"], ["support", "Support"]] as const)
          .map(([k, label]) => <a key={k} href={`/${k}`} target="_blank" rel="noopener" className="underline-offset-2 hover:underline">{label}</a>)}
      </nav></Card>
    </div>
  );
}
