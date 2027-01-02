import { ClientScope, useClientScope } from "@/components/ClientScope";
import { useRead } from "@/lib/useRead";
/* Memory (upgrade round D): one simple page for what is remembered about the member. They can read every item, edit it, delete it,
   or delete everything. "How I write for you" shows the writing rules worked out from what they have said (no emojis, keep it
   short, a tone) and which saved item each rule came from, so deleting that item removes the rule. Private to the signed-in member. */
import { ClientCard, type Client } from "./MyClients";
import * as React from "react";
import { api, newClientId, type Me } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { Button, Card, CardHeader, Demo, ErrorBox, PageHeader } from "@/components/ui";
import { Input } from "@/components/form";
import { MemoryManager } from "@/components/AgentExtras";

interface Rule { rule: string; text: string; from?: number | string | null }
const A = `${ASK_API}/agent`;

export default function Memory(props: { me: Me; go: (k: string) => void }) {
  const scope = useClientScope();
  return <><ClientScope {...scope} />{scope.client ? <ClientMemory key={scope.client} id={scope.client} /> : <MemoryPanel {...props} />}</>;
}

function ClientMemory({id}: {id: string}) {
  const {data, error, reload} = useRead(signal => api<{clients: Client[]}>(ASK_API + "/clients", undefined, undefined, signal), []);
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  if (!data) return <p>Loading client details…</p>;
  const client = data.clients.find(c => c.id === id);
  return client ? <ClientCard c={client} canMakeAds={false} onChange={reload} /> : <p>Choose an active client.</p>;
}

function MemoryPanel(_: { me: Me; go: (k: string) => void }) {

  const [text, setText] = React.useState("");
  const [note, setNote] = React.useState("");
  const [err, setErr] = React.useState("");
  const [tick, setTick] = React.useState(0);
  const {data: rules, loading, error, reload: load} = useRead(async signal =>
    (await api<{rules: Rule[]}>(A + "/memory/style", undefined, undefined, signal)).rules, []);
  const pending = React.useRef(false);
  const add = async () => {
    const t = text.trim(); if (pending.current || t.length < 3) return;
    pending.current = true;
    setErr(""); setNote("");
    try { await api(`${A}/memory/item`, { kind: "preference", text: t }, newClientId()); setText(""); setNote("Saved. Everything made for you from now on follows it."); await load(); setTick((n) => n + 1); }
    catch (e) { setErr(String((e as Error).message || e)); }
    finally { pending.current = false; }
  };
  const where = (f: Rule["from"]) => (typeof f === "number" ? "from a preference saved below" : f ? `from your ${f}` : "");
  return (
    <>
      <PageHeader title="Memory" subtitle={<>What is remembered about you and your business, so you never have to repeat yourself. Only you can see it. Edit or delete anything, at any time. <Demo className="ml-1 align-middle" /></>} />
      <Card className="mb-4">
        <CardHeader title="How I write for you" />
        {error !== undefined ? <ErrorBox error={error} onRetry={load} /> : loading && !rules ? <p className="text-[13px] text-muted-foreground">Loading…</p> : !rules?.length ? (
          <p data-testid="memory-style-empty" className="text-[13px] leading-[1.55] text-muted-foreground">No writing rules yet. Tell me once how you like things written, here or in any chat, and every deck, ad, page and reply follows it.</p>
        ) : (
          <ul data-testid="memory-style" className="grid gap-1.5 text-[13.5px]">
            {rules.map((r, i) => <li key={i} className="flex flex-wrap items-baseline gap-x-2"><span className="font-medium">{r.text}</span><span className="text-[12px] text-muted-foreground">{where(r.from)}</span></li>)}
          </ul>
        )}
        <div className="mt-4 flex min-w-0 flex-wrap items-end gap-2">
          <label className="min-w-0 flex-1 basis-[240px] text-[12.5px] text-muted-foreground">Add a preference
            <Input data-testid="memory-add-text" className="mt-1" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void add(); }} placeholder="e.g. I hate emojis. Keep it short." maxLength={300} />
          </label>
          <Button data-testid="memory-add" variant="primary" onClick={() => void add()} disabled={text.trim().length < 3}>Remember this</Button>
        </div>
        {note && <p role="status" data-testid="memory-note" className="mt-2 text-[12.5px] text-ok">{note}</p>}
        {err && <p role="alert" className="mt-2 text-[12.5px] text-bad">{err}</p>}
      </Card>
      <Card className="min-w-0 overflow-x-hidden">
        <CardHeader title="Everything remembered" />
        <p className="text-[12.5px] leading-[1.5] text-muted-foreground">Grouped by kind. Deleting an item is permanent, and anything that relied on it stops using it straight away.</p>
        <div className="text-[13px]"><MemoryManager key={tick} startOpen onChange={load} /></div>
      </Card>
    </>
  );
}
