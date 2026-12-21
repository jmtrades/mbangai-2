import { AdPreview } from "./AdPreview";
import { ASK_API } from "@/lib/brand";
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader } from "@/components/ui";
import { CtaLink } from "@/components/CtaLink";

/** "Generate image ad" / "Generate video ad": every press starts a NEW Higgsfield job, polled until done.
 *  Never a blank or error page: missing key, busy, limit and failures all render a friendly message. */
interface Job { for_client?: string; id: string; kind: "image" | "video"; aspect: string; status: string; stage?: string; progress?: number; credit_estimate?: number; message?: string; url?: string; brief?: string; cta_url?: string; cta_label?: string }
const FALLBACK = "Couldn't reach the generator just now. Nothing was charged for a failed request; try again in a minute.";
const LIVE = ["queued", "generating", "checking"];

export default function AdGenerator({ client, initialBrief }: { client: string; initialBrief: string }) {
  const [jobs, setJobs] = React.useState<Job[]>([]);
  const [pending, setPending] = React.useState(false);
  const [brief, setBrief] = React.useState(initialBrief);
  const [aspect, setAspect] = React.useState<{ image: string; video: string }>({ image: "1:1", video: "9:16" });
  const [note, setNote] = React.useState<string | null>(null);
  const [configured, setConfigured] = React.useState<boolean | null>(null);
  React.useEffect(() => {
    api<{ configured: boolean; jobs: Job[] }>(`${ASK_API}/creatives/live`).then((r) => { setConfigured(r.configured); setJobs(r.jobs ?? []); }).catch(() => setConfigured(null));
  }, []);
  // poll every live job
  React.useEffect(() => {
    const live = jobs.filter((j) => LIVE.includes(j.status));
    if (!live.length) return;
    const t = window.setTimeout(async () => {
      const next = await Promise.all(live.map((j) => api<Job>(`${ASK_API}/creatives/jobs/${j.id}`).catch(() => j)));
      setJobs((cur) => cur.map((j) => next.find((n) => n.id === j.id) ?? j));
    }, 3000);
    return () => window.clearTimeout(t);
  }, [jobs]);
  const [quote, setQuote] = React.useState<{kind: "image" | "video"; amount: number; key: string}>();
  const requestKey = JSON.stringify([client, brief, aspect]);
  const go = async (kind: "image" | "video", confirmed?: number) => {
    if (pending || !brief.trim()) return;
    setPending(true); setNote(null); setQuote(undefined);
    try {
      const j = await api<Job>(`${ASK_API}/creatives/generate`, { kind, aspect: aspect[kind], prompt: brief, direction: {}, confirmed_credits: confirmed, for_client: client || null });
      if (j.status === "needs_confirmation" && j.credit_estimate) {
        setQuote({kind, amount: j.credit_estimate, key: requestKey});
      }
      if (!j.id) { setNote(j.message || FALLBACK); return; }
      setJobs((cur) => [j, ...cur].slice(0, 8));
    } catch (e) { setNote(e instanceof Error && e.message ? e.message : FALLBACK); } finally { setPending(false); }
  };
  return (
    <Card className="mb-4">
      <CardHeader title="Ad creatives" />
      <p className="mb-2 text-[13px] text-muted-foreground">Review your brief before generating. Each new render uses credits. Nothing is uploaded to an ad account.</p>
      {configured === false && <p className="mb-2 rounded-md border border-amber-300 bg-amber-50 p-2 text-[13px]">Ad generation isn't switched on yet.</p>}
      <textarea aria-label="Describe the ad" maxLength={900} className="mb-2 w-full rounded-md border p-2 text-[13px]" rows={client ? 6 : 2} placeholder="Describe the audience, scene, offer and next step" value={brief} onChange={(e) => setBrief(e.target.value)} />
      <div className="mb-3 flex flex-wrap items-center gap-2 text-[13px]">
        <select aria-label="Image aspect ratio" className="rounded border px-1 py-1" value={aspect.image} onChange={(e) => setAspect({ ...aspect, image: e.target.value })}>{["1:1", "9:16", "16:9"].map((a) => <option key={a}>{a}</option>)}</select>
        <Button disabled={pending || !brief.trim() || configured === false} onClick={() => go("image")}>Generate image ad</Button>
        <select aria-label="Video aspect ratio" className="rounded border px-1 py-1" value={aspect.video} onChange={(e) => setAspect({ ...aspect, video: e.target.value })}>{["9:16", "16:9", "1:1"].map((a) => <option key={a}>{a}</option>)}</select>
        <Button disabled={pending || !brief.trim() || configured === false} onClick={() => go("video")}>Generate video ad</Button>
      </div>
      {quote?.key === requestKey && <Button disabled={pending} onClick={() => go(quote.kind, quote.amount)}>Confirm up to {quote.amount} credits</Button>}
      {note && <p className="mb-2 text-[13px] text-amber-700">{note}</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        {jobs.filter((j) => (j.for_client ?? "") === client).map((j) => (
          <div key={j.id} className="rounded-md border p-2 text-[13px]">
            <div className="mb-1 flex items-center gap-2"><Badge tone={j.status === "done" ? "ok" : LIVE.includes(j.status) ? "neutral" : "warn"}>{j.kind} · {j.aspect}</Badge><span className="text-muted-foreground">{LIVE.includes(j.status) ? "Generating…" : j.stage}</span></div>
            {LIVE.includes(j.status) && <><div className="h-1.5 w-full overflow-hidden rounded bg-muted"><div className="h-full bg-primary transition-all" style={{ width: `${Math.max(5, j.progress ?? 5)}%` }} /></div><p className="mt-1 text-muted-foreground">{j.stage ?? "Queued"}{j.kind === "video" ? " · videos take a few minutes" : ""}</p></>}
            {j.status === "done" && j.url && (j.kind === "video" ? <AdPreview url={j.url} video label="Generated video ad" /> : <><AdPreview url={j.url} label="Generated ad" /><CtaLink label={j.cta_label || "Open destination"} url={j.cta_url} compact /></>)}
            {!LIVE.includes(j.status) && j.status !== "done" && <p>{j.message ?? FALLBACK}</p>}
          </div>
        ))}
      </div>
    </Card>
  );
}
