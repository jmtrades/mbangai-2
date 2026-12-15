import * as React from "react";
import { FileText, Link2, Upload } from "lucide-react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, useAsync } from "@/components/ui";
import { Field, GoLive, TextArea } from "@/components/form";
import { LibraryLicences } from "@/components/LibraryLicences";

interface Item { id: number; batch: number; src: string; title: string; words: number; status: string; reason: string; queue_id?: number }
interface Home { items: Item[]; demo_urls: string[]; live: boolean; max: number }
interface Result { batch: number; queue_id: number | null; items: Item[]; counts: Record<string, number>; demo: boolean }
const TONE: Record<string, "ok" | "warn" | "bad" | "neutral"> = { staged: "ok", approved: "ok", held: "bad", blocked: "warn", refused: "bad", error: "bad", skipped: "neutral" };

export default function KbImport({ me, go }: { me: Me; go: (k: string) => void }) {
  const h = useAsync(() => api<Home>("/api/owner/kb-import"), []);
  const [urls, setUrls] = React.useState(""); const [docs, setDocs] = React.useState<{ title: string; text: string }[]>([]);
  const [res, setRes] = React.useState<Result>(); const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<unknown>();
  const run = async () => {
    setErr(undefined); setBusy(true); setRes(undefined);
    try { setRes(await api<Result>("/api/owner/kb-import", { urls: urls.split(/\s+/).filter(Boolean), docs })); setDocs([]); h.reload(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const addFiles = async (fl: FileList | null) => {
    if (!fl) return; const out: { title: string; text: string }[] = [];
    for (const f of Array.from(fl)) out.push({ title: f.name, text: await f.text() });
    setDocs((d) => [...d, ...out]);
  };
  return (
    <>
      <PageHeader title="Knowledge import" subtitle={<>Add many web pages or documents at once. Each one is read, checked against the content policy and guardrails, and staged. Nothing enters the knowledge base until you approve it in the queue, and then it goes live at the next knowledge-base build. <Demo className="ml-1 align-middle" /></>}
        actions={<Button size="sm" onClick={() => go("queue")}>Open the approval queue</Button>} />
      {h.error !== undefined && <ErrorBox error={h.error} />}
      <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader title="Bulk import" subtitle={`One URL per line, plus any text / markdown files. Up to ${h.data?.max ?? 50} items per batch.`} />
          <div className="mb-3 flex flex-wrap gap-2"><Button size="sm" variant="ghost" onClick={() => setUrls((h.data?.demo_urls ?? []).join("\n"))}><Link2 size={13} />Load the 3 DEMO pages</Button></div>
          <Field label="URLs"><TextArea rows={5} value={urls} onChange={(e) => setUrls(e.target.value)} placeholder="https://…" /></Field>
          <label className="mt-2 inline-flex w-fit cursor-pointer items-center gap-1.5 text-[12.5px] text-muted-foreground"><Upload size={13} />Add text / markdown files
            <input type="file" multiple accept=".txt,.md,.csv" className="hidden" onChange={(e) => addFiles(e.target.files)} /></label>
          {docs.length > 0 && <ul className="mt-1 grid gap-0.5 text-[12.5px]">{docs.map((d, i) => <li key={i}><FileText size={12} className="inline" /> {d.title}</li>)}</ul>}
          <div className="mt-4 flex flex-wrap items-center gap-2"><Button variant="primary" onClick={run} disabled={busy || (!urls.trim() && !docs.length)}>{busy ? "Reading…" : "Read, check and stage"}</Button>
            {h.data && !h.data.live && <GoLive>Live URL reads: owner switch live_web_read_enabled is OFF (the DEMO pages work).</GoLive>}</div>
          {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
          {res && <div className="mt-4 text-[13px]">
            <div className="mb-2 flex flex-wrap gap-2">{Object.entries(res.counts).filter(([, n]) => n).map(([k, n]) => <Badge key={k} tone={TONE[k]}>{n} {k}</Badge>)}
              {res.queue_id && <Button size="sm" onClick={() => go("queue")}>Review the batch in the queue</Button>}</div>
            <Rows items={res.items} /></div>}
        </Card>
        <Card>
          <CardHeader title="How it stays safe" />
          <ul className="grid gap-1.5 text-[13px] text-muted-foreground">
            <li>Only public web pages (http or https). Internal addresses, raw IPs and odd ports are refused, and every redirect is re-checked.</li>
            <li>Income claims, guarantees, banned names and policy breaches are held, not staged.</li>
            <li>Duplicates and very short pages are skipped.</li>
            <li>Staged items are marked source unconfirmed and licence pending, and wait for your approval.</li>
            <li>Content priority per collection stays in the Owner console.</li>
          </ul>
        </Card>
      </div>
      {me.user.role === "owner" && !me.user.demo && !me.tenant && <LibraryLicences />}
      <Card className="mt-4"><CardHeader title="Recent imports" />
        {(h.data?.items ?? []).length === 0 ? <Empty title="Nothing imported yet" hint="Load the DEMO pages and run a batch." /> : <Rows items={h.data!.items.slice(0, 30)} />}</Card>
    </>
  );
}

function Rows({ items }: { items: Item[] }) {
  return <ul className="grid gap-1.5 text-[13px]">{items.map((r) => (
    <li key={r.id} className="flex flex-wrap items-baseline gap-2"><Badge tone={TONE[r.status] ?? "neutral"}>{r.status}</Badge><b>{r.title}</b>
      {r.words > 0 && <span className="text-muted-foreground">{r.words} words</span>}{r.reason && <span className="text-muted-foreground">· {r.reason}</span>}</li>))}</ul>;
}
