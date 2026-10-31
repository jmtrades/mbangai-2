/* Buyer workspace: help for the signed-in role, the AI disclosure and the draft legal pages. */
import { api, type Me } from "@/lib/api";
import { Button, Demo, Card, CardHeader, PageHeader, useAsync } from "@/components/ui";
import { AI_DISCLOSURE, HELP, PRIVACY_DRAFT, TERMS_DRAFT } from "@/lib/docs";

interface Tips { role: string; sample: boolean; knowledge_docs: number; setup_finished: boolean; workspace: string }
export default function Help({ me, go }: { me: Me; go: (k: string) => void }) {
  const t = useAsync(() => (me.tenant ? api<Tips>("/api/tenant/tips") : Promise.resolve(null as Tips | null)), []);
  const role = me.user.role; const mine = HELP.filter((a) => a.roles.includes(role)); const rest = HELP.filter((a) => !a.roles.includes(role));
  const has = (f: string) => me.features.includes(f);
  const tips: [string, string, string][] = [];
  if (t.data && role === "owner" && !t.data.setup_finished && has("setup")) tips.push(["Finish setting up", "Business, voice, knowledge, integrations and team.", "setup"]);
  if (t.data && !t.data.knowledge_docs && has("knowledge")) tips.push(["Add your first document", "Answers cite your own material once it's added.", "knowledge"]);
  if (role === "student") { if (has("coach")) tips.push(["Ask the coach a question", "Answers cite your programme's material.", "coach"]); if (has("checkin")) tips.push(["Send this week's check-in", "Takes two minutes.", "checkin"]); }
  if ((role === "setter" || role === "closer") && has("leads")) tips.push(["Work through your leads", "Hot leads first; every reply is a draft.", "leads"]);
  if (role === "coach" && has("students")) tips.push(["See who needs a nudge", "Check-ins and accountability in one list.", "accountability"]);
  return (
    <div className="grid gap-6">
      <PageHeader eyebrow="Workspace" title="Help" subtitle={t.data ? `${t.data.workspace} · signed in as ${role}` : undefined} actions={<Demo title="Sample workspace: example data" />} />
      <Card><CardHeader title="About the assistant" /><p className="text-[13.5px] leading-[1.55] text-muted-foreground">{AI_DISCLOSURE}</p></Card>
      {tips.length > 0 && <Card><CardHeader title="Next steps" /><ul className="grid gap-2">{tips.map(([a, b, k]) => <li key={k} className="border-t border-rule flex flex-wrap items-center justify-between gap-2 py-3"><span className="text-[13px]"><span className="font-medium">{a}</span> <span className="text-muted-foreground">{b}</span></span><Button size="sm" onClick={() => go(k)}>Open</Button></li>)}</ul></Card>}
      {[...mine, ...rest].map((a) => <Card key={a.id}><CardHeader title={a.title} />{a.body.map((p, i) => <p key={i} className="mt-2 text-[13.5px] leading-[1.55] text-muted-foreground">{p}</p>)}</Card>)}
      <Card><CardHeader title="Terms of use (draft)" />{TERMS_DRAFT.map((p, i) => <p key={i} className="mt-2 text-[13px] leading-[1.5] text-muted-foreground">{p}</p>)}</Card>
      <Card><CardHeader title="Privacy notice (draft)" />{PRIVACY_DRAFT.map((p, i) => <p key={i} className="mt-2 text-[13px] leading-[1.5] text-muted-foreground">{p}</p>)}</Card>
    </div>
  );
}
