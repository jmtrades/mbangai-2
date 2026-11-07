import { ASK_API } from "@/lib/brand";
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader } from "@/components/ui";

/** "Generate image ad" / "Generate video ad": every press starts a NEW Higgsfield job, polled until done.
 *  Never a blank or error page: missing key, busy, limit and failures all render a friendly message. */
interface Job { id: string; kind: "image" | "video"; aspect: string; status: string; stage?: string; progress?: number; message?: string; url?: string; brief?: string }
const FALLBACK = "Couldn't reach the generator just now. Nothing was charged for a failed request; try again in a minute.";
const LIVE = ["queued", "generating", "checking"];

export default function AdGenerator() {
  const [jobs, setJobs] = React.useState<Job[]>([]);
  const [brief, setBrief] = React.useState("");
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
  const go = async (kind: "image" | "video") => {
    setNote(null);
    try {
      const j = await api<Job>(`${ASK_API}/creatives/generate`, { kind, aspect: aspect[kind], prompt: brief });
      setJobs((cur) => [j, ...cur].slice(0, 8));
    } catch (e) { setNote(e instanceof Error && e.message ? e.message : FALLBACK); }
  };
  return (
    <Card className="mb-4">
      <CardHeader title="Ad creatives (Higgsfield)" />
      <p className="mb-2 text-[13px] text-muted-foreground">Each press makes a brand-new ad at locked top quality (GPT Image 2.5 at 4K max; Kling 3.0 4K video). Every file is quality-checked before it shows. Nothing is uploaded to any ad account.</p>
      {configured === false && <p className="mb-2 rounded-md border border-amber-300 bg-amber-50 p-2 text-[13px]">Ad generation isn't switched on yet. An admin needs to add the Higgsfield API key (<code>HIGGSFIELD_API_KEY</code>) in Settings.</p>}
      <textarea aria-label="Describe the ad (optional)" className="mb-2 w-full rounded-md border p-2 text-[13px]" rows={2} placeholder="Optional: describe the ad (leave blank for a fresh idea each time)" value={brief} onChange={(e) => setBrief(e.target.value)} />
      <div className="mb-3 flex flex-wrap items-center gap-2 text-[13px]">
        <select aria-label="Image aspect ratio" className="rounded border px-1 py-1" value={aspect.image} onChange={(e) => setAspect({ ...aspect, image: e.target.value })}>{["1:1", "9:16", "16:9"].map((a) => <option key={a}>{a}</option>)}</select>
        <Button onClick={() => go("image")}>Generate image ad</Button>
        <select aria-label="Video aspect ratio" className="rounded border px-1 py-1" value={aspect.video} onChange={(e) => setAspect({ ...aspect, video: e.target.value })}>{["9:16", "16:9", "1:1"].map((a) => <option key={a}>{a}</option>)}</select>
        <Button onClick={() => go("video")}>Generate video ad</Button>
      </div>
      {note && <p className="mb-2 text-[13px] text-amber-700">{note}</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        {jobs.map((j) => (
          <div key={j.id} className="rounded-md border p-2 text-[13px]">
            <div className="mb-1 flex items-center gap-2"><Badge tone={j.status === "done" ? "ok" : LIVE.includes(j.status) ? "neutral" : "warn"}>{j.kind} · {j.aspect}</Badge><span className="text-muted-foreground">{LIVE.includes(j.status) ? "Generating…" : j.stage}</span></div>
            {LIVE.includes(j.status) && <><div className="h-1.5 w-full overflow-hidden rounded bg-muted"><div className="h-full bg-primary transition-all" style={{ width: `${Math.max(5, j.progress ?? 5)}%` }} /></div><p className="mt-1 text-muted-foreground">{j.stage ?? "Queued"}{j.kind === "video" ? " · videos take a few minutes" : ""}</p></>}
            {j.status === "done" && j.url && (j.kind === "video" ? <video src={j.url} controls className="w-full rounded" /> : <img src={j.url} alt="Generated ad" className="w-full rounded" />)}
            {!LIVE.includes(j.status) && j.status !== "done" && <p>{j.message ?? FALLBACK}</p>}
          </div>
        ))}
      </div>
    </Card>
  );
}
