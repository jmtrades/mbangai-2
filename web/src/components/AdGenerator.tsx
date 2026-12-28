import { AdPreview } from "./AdPreview";
import { ASK_API } from "@/lib/brand";
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader } from "@/components/ui";
import { CtaLink } from "@/components/CtaLink";

/** Scope both history and references to the selected client. Eligibility is checked again at submission. */
interface Job { choice?: { buy_url?: string }; reusable?: boolean; source?: string; for_client?: string; id: string; kind: "image" | "video"; aspect: string; status: string; stage?: string; progress?: number; credit_estimate?: number; message?: string; url?: string; brief?: string; cta_url?: string; cta_label?: string }
const FALLBACK = "Couldn't reach the generator just now. Nothing was charged for a failed request; try again in a minute.";
import { pollRender } from "@/lib/renderPoll";
const LIVE = ["queued", "generating", "checking"];

export default function AdGenerator({ client, initialBrief }: { client: string; initialBrief: string }) {
  const [jobs, setJobs] = React.useState<Job[]>([]);
  const [pending, setPending] = React.useState(false);
  const [brief, setBrief] = React.useState(initialBrief);
  const [aspect, setAspect] = React.useState<{ image: string; video: string }>({ image: "1:1", video: "9:16" });
  const [note, setNote] = React.useState<string | null>(null);
  const [cinema, setCinema] = React.useState(false);
  const [topUp, setTopUp] = React.useState<string>();
  const [configured, setConfigured] = React.useState<boolean | null>(null);
  const [loadError, setLoadError] = React.useState(false);
  const [revision, reload] = React.useReducer((n: number) => n + 1, 0);
  React.useEffect(() => {
    let active = true;
    setLoadError(false);
    api<{ jobs: Job[]; queued: Job[] }>(`${ASK_API}/creatives?for_client=${encodeURIComponent(client)}`).then(r => {
      if (active) setJobs([...(r.queued ?? []), ...(r.jobs ?? [])]);
    }).catch(() => { if (active) setLoadError(true); });
    api<{ image_available: boolean; video_available: boolean; cinema_4k?: boolean }>(`${ASK_API}/creatives/limits`).then(r => {
      if (active) {
        setConfigured(r.image_available || r.video_available);
        setCinema(!!r.cinema_4k);
      }
    }).catch(() => { if (active) setConfigured(null); });
    return () => { active = false; };
  }, [client, revision]);
  // poll every live job
  React.useEffect(() => {
    const live = jobs.filter((j) => LIVE.includes(j.status));
    if (!live.length) return;
    const t = window.setTimeout(async () => {
      const next = await Promise.all(live.map((j) => pollRender(j, () => api<Job>(`${ASK_API}/creatives/jobs/${j.id}`))));
      setJobs((cur) => cur.map((j) => next.find((n) => n.id === j.id) ?? j));
      if (next.some(n => n.status === "done")) reload();
    }, 3000);
    return () => window.clearTimeout(t);
  }, [jobs]);
  const [quote, setQuote] = React.useState<{kind: "image" | "video"; amount: number; key: string; film: boolean}>();
  const [frames, setFrames] = React.useState<string[]>([]);
  const [permission, setPermission] = React.useState(false);
  const [duration, setDuration] = React.useState(5);
  const [headline, setHeadline] = React.useState("");
  const [action, setAction] = React.useState("");
  const available = jobs.filter(j => j.reusable && j.status === "done" && j.url && (j.for_client ?? "") === client);
  const referenceJobs = frames.filter(id => available.some(j => j.id === id));
  React.useEffect(() => { setFrames([]); setPermission(false); setQuote(undefined); setNote(null); setTopUp(undefined); }, [client]);
  const medium = available.find(j => j.id === referenceJobs[0])?.kind;
  const limit = medium === "video" ? 3 : 2;
  const requestKey = JSON.stringify([client, brief, aspect, referenceJobs, permission, headline, action, duration]);
  const canStart = !pending && !!brief.trim() && configured !== false && (!referenceJobs.length || permission);
  const go = async (kind: "image" | "video", confirmed?: number, film = false) => {
    if (pending || !brief.trim() || (medium === "video" && kind === "image")) return;
    if (referenceJobs.length && !permission) {
      setNote("Confirm permission to use your references first.");
      return;
    }
    setPending(true); setNote(null); setQuote(undefined); setTopUp(undefined);
    try {
      const j = await api<Job>(`${ASK_API}/creatives/generate`, {
        kind, aspect: film ? "16:9" : aspect[kind], cinema_4k: film, prompt: brief, for_client: client || null,
        direction: kind === "image" ? {hook: headline, cta: action} : {},
        reference_jobs: referenceJobs, reference_permission: permission, confirmed_credits: confirmed,
        seconds: film ? 15 : medium === "video" ? duration : undefined,
      });
      if (j.status === "needs_confirmation" && j.credit_estimate) {
        setQuote({kind, amount: j.credit_estimate, key: requestKey, film});
      } else if (j.status === "needs_credits" && j.choice?.buy_url === "#/credits") {
        setTopUp(requestKey);
      }
      if (!j.id) { setNote(j.message || FALLBACK); return; }
      setJobs((cur) => [j, ...cur]);
    } catch (e) { setNote(e instanceof Error && e.message ? e.message : FALLBACK); } finally { setPending(false); }
  };
  return (
    <Card className="mb-4">
      <CardHeader title="Reference editor" />
      {loadError && <p role="alert">Saved creatives couldn’t load. <Button variant="ghost" onClick={reload}>Retry</Button></p>}
      <p className="mb-2 text-[13px] text-muted-foreground">Review your brief before generating. Each new render uses credits. Nothing is uploaded to an ad account.</p>
      {configured === false && <p className="mb-2 rounded-md border border-amber-300 bg-amber-50 p-2 text-[13px]">Ad generation isn't switched on yet.</p>}
      <textarea aria-label="Describe the ad" maxLength={900} className="mb-2 w-full rounded-md border p-2 text-[13px]" rows={client ? 6 : 2} placeholder="Describe the audience, scene, offer and next step" value={brief} onChange={(e) => setBrief(e.target.value)} />
      {available.length > 0 && <fieldset className="mb-3 space-y-2 text-sm">
        <legend>Choose your references</legend>
        <p className="text-muted-foreground">Edit or animate one image. Add a second for the end frame, or select up to three videos to guide a new clip.</p>
        <div className="flex max-h-64 flex-wrap gap-2 overflow-auto p-1">
          {available.map(j => <button key={j.id} type="button" aria-pressed={referenceJobs.includes(j.id)}
            className="rounded-md border p-1 text-xs aria-pressed:ring-2 aria-pressed:ring-primary"
            disabled={pending || (!!medium && j.kind !== medium) || (referenceJobs.length === limit && !referenceJobs.includes(j.id))}
            aria-label={`${j.kind === "video" ? "Video" : "Image"} reference ${j.brief?.slice(0, 100) ?? ""}`}
            onClick={() => {
              setFrames(referenceJobs.includes(j.id) ? referenceJobs.filter(x => x !== j.id) : [...referenceJobs, j.id]);
              setPermission(false); setNote(null); setQuote(undefined);
            }}>
            {j.kind === "video"
              ? <video muted playsInline preload="metadata" className="h-16 w-20 rounded object-contain" src={j.url} />
              : <img loading="lazy" className="h-16 w-20 rounded object-contain" src={j.url} alt="" />}
            {referenceJobs.includes(j.id) ? (medium === "video" ? `Clip ${referenceJobs.indexOf(j.id) + 1}` : referenceJobs[0] === j.id ? "First" : "Last") : j.kind === "video" ? "Use clip" : "Use image"}
          </button>)}
        </div>
        {referenceJobs.length > 0 && <label className="flex items-start gap-2">
          <input type="checkbox" checked={permission} onChange={e => setPermission(e.target.checked)} />
          I have permission to reuse these files. They contain no real people, third-party logos or testimonials.
        </label>}
      </fieldset>}
      {medium !== "video" && <div className="mb-3 flex flex-wrap items-end gap-2 text-sm">
        <label className="min-w-0 flex-1 basis-52">Image headline (optional)
          <input className="block w-full rounded border p-2" value={headline} maxLength={90} onChange={e => setHeadline(e.target.value)} />
        </label>
        <label className="min-w-0 flex-1 basis-40">Button text (optional)
          <input className="block w-full rounded border p-2" value={action} maxLength={48} onChange={e => setAction(e.target.value)} />
        </label>
        <select aria-label="Image aspect ratio" className="rounded border px-1 py-1" value={aspect.image} onChange={(e) => setAspect({ ...aspect, image: e.target.value })}>{["1:1", "4:5", "9:16", "16:9"].map((a) => <option key={a}>{a}</option>)}</select>
        <Button disabled={!canStart} onClick={() => go("image")}>Generate image ad</Button>
      </div>}
      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
        {medium === "video" && <select aria-label="Clip length" className="rounded border p-1" value={duration} onChange={e => setDuration(Number(e.target.value))}>
          <option value={5}>5 seconds</option><option value={10}>10 seconds</option>
        </select>}
        <select aria-label="Video aspect ratio" className="rounded border px-1 py-1" value={aspect.video} onChange={(e) => setAspect({ ...aspect, video: e.target.value })}>{["9:16", "16:9", "1:1"].map((a) => <option key={a}>{a}</option>)}</select>
        <Button disabled={!canStart} onClick={() => go("video")}>Generate video ad</Button>
      </div>
      {cinema && !referenceJobs.length && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4 text-sm">
          <div><p className="font-medium">4K film with sound</p>
            <p className="text-muted-foreground">15 seconds · 16:9 widescreen · from your brief</p>
          </div>
          <Button variant="ghost" disabled={!canStart} onClick={() => go("video", undefined, true)}>Review cost</Button>
        </div>
      )}
      {note && (!quote || quote.key === requestKey) && (!topUp || topUp === requestKey) &&
        <p role="status" className="mb-2 text-[13px] text-muted-foreground">{note}</p>}
      {topUp === requestKey && <a className="text-sm underline" href="#/credits">Review credit packs</a>}
      {quote?.key === requestKey && <div className="mb-3 flex flex-wrap gap-2">
        <Button disabled={pending} onClick={() => go(quote.kind, quote.amount, quote.film)}>Confirm up to {quote.amount.toLocaleString("en-US")} credits</Button>
        <Button variant="ghost" disabled={pending} onClick={() => { setQuote(undefined); setNote(null); }}>Cancel</Button>
      </div>}
      <div className="grid gap-3 sm:grid-cols-2">
        {jobs.filter((j) => (j.for_client ?? "") === client).slice(0, 8).map((j) => (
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
