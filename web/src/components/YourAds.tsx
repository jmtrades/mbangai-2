/* Fix 13 Nov v2 (I-2, I-4, AD-09): "Your ads". Every finished ad this workspace made (newest first) with a preview, a download and
   "Make another"; plus a format picker. The cost is shown before you press, and credits are only taken when a file is delivered. */
import { ASK_API } from "@/lib/brand";
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox } from "@/components/ui";

interface Job { id: string; kind: string; aspect: string; status: string; stage?: string; progress?: number; message?: string; url?: string; brief?: string;
  renderer?: string; spec?: string; variants?: { label: string; url: string }[]; charged?: number; error?: { type?: string; text?: string } }
interface List { done: Job[]; queued: Job[]; render_credits?: number | null }
const LIVE = ["queued", "generating", "checking"];
const KINDS: [string, string, string[]][] = [["image", "Image", ["1:1", "4:5", "9:16"]], ["video", "Video", ["9:16", "1:1", "4:5", "16:9"]],
  ["carousel", "Carousel", ["1:1", "4:5"]], ["ugc", "UGC (person on camera)", []]];

export default function YourAds() {
  const [list, setList] = React.useState<List | null>(null);
  const [live, setLive] = React.useState<Job[]>([]);
  const [kind, setKind] = React.useState("image");
  const [aspect, setAspect] = React.useState("1:1");
  const [brief, setBrief] = React.useState("");
  const [confirm, setConfirm] = React.useState(false);
  const [note, setNote] = React.useState<string | null>(null);
  const [err, setErr] = React.useState<unknown>();
  const load = React.useCallback(() => { api<List>(`${ASK_API}/creatives`).then(setList, setErr); }, []);
  React.useEffect(() => { load(); }, [load]);
  React.useEffect(() => {
    const run = live.filter((j) => LIVE.includes(j.status));
    if (!run.length) return;
    const t = window.setTimeout(async () => {
      const next = await Promise.all(run.map((j) => api<Job>(`${ASK_API}/creatives/jobs/${j.id}`).catch(() => j)));
      setLive((cur) => cur.map((j) => next.find((n) => n.id === j.id) ?? j));
      if (next.some((n) => !LIVE.includes(n.status))) load();
    }, 3000);
    return () => window.clearTimeout(t);
  }, [live, load]);
  const aspects = KINDS.find((k) => k[0] === kind)?.[2] ?? [];
  const cost = list?.render_credits;
  const make = async (body: Record<string, unknown>) => {
    setNote(null); setErr(undefined); setConfirm(false);
    try {
      const j = await api<Job>(`${ASK_API}/creatives/generate`, body);
      if (j.status === "not_offered" || j.status === "use_footage") { setNote(j.message ?? "That format isn't offered yet. Nothing was charged."); return; }
      setLive((cur) => [j, ...cur].slice(0, 6));
    } catch (e) { setErr(e); }
  };
  const done = (list?.done ?? []).filter((j) => j.url);
  return (
    <Card className="mb-4">
      <CardHeader title="Your ads" subtitle="Every ad you've made here. Open, download or make another cut. Nothing is uploaded to any ad account." />
      <div className="mb-3 grid gap-2 text-[13px]">
        <div className="flex flex-wrap items-center gap-2">
          <select aria-label="Format" className="rounded border px-1 py-1" value={kind}
            onChange={(e) => { const k = e.target.value; setKind(k); setAspect((KINDS.find((x) => x[0] === k)?.[2] ?? [""])[0] ?? ""); setConfirm(false); }}>
            {KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          {aspects.length > 0 && <select aria-label="Aspect ratio" className="rounded border px-1 py-1" value={aspect} onChange={(e) => setAspect(e.target.value)}>{aspects.map((a) => <option key={a}>{a}</option>)}</select>}
          {!confirm
            ? <Button onClick={() => (kind === "ugc" ? make({ kind }) : setConfirm(true))}>Make it</Button>
            : <><Button variant="primary" onClick={() => make({ kind, aspect, prompt: brief })}>Confirm{cost ? ` (${cost} credits)` : ""}</Button><Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button></>}
        </div>
        <textarea aria-label="What the ad is about (optional)" rows={2} className="w-full rounded-md border p-2" placeholder="Optional: what this ad is about. Blank uses your saved offer." value={brief} onChange={(e) => setBrief(e.target.value)} />
        <p className="text-muted-foreground">{cost ? `One render is ${cost} credits. ` : ""}Credits are only taken when a file is delivered. A failed render, or one identical to an ad you already have, is not charged.</p>
      </div>
      {note && <p role="status" className="mb-3 border-l-2 border-warn py-1 pl-3 text-[13px]">{note}</p>}
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {live.filter((j) => j.status !== "done").map((j) => (
          <div key={j.id} className="rounded-md border p-2 text-[13px]">
            <Badge tone={LIVE.includes(j.status) ? "neutral" : "warn"}>{j.kind} · {j.aspect}</Badge>
            <p className="mt-1">{LIVE.includes(j.status) ? (j.stage ?? "Working…") : (j.message ?? j.error?.text ?? "Stopped.")}</p>
          </div>
        ))}
        {done.map((j) => (
          <div key={j.id} className="rounded-md border p-2 text-[13px]">
            <div className="mb-1 flex flex-wrap items-center gap-1.5"><Badge tone="ok">{j.kind} · {j.aspect}</Badge>{j.renderer === "basic" && <Badge tone="warn">simple layout</Badge>}</div>
            {j.kind === "video" ? <video src={j.url} controls className="w-full rounded" /> : <img src={j.url} alt={`Your ${j.kind} ad`} className="w-full rounded" />}
            {j.variants?.length ? <p className="mt-1 text-muted-foreground">{j.variants.length} more {j.kind === "carousel" ? "slides" : "files"}: {j.variants.slice(0, 6).map((v, i) => <a key={i} className="mr-2 underline" href={v.url} target="_blank" rel="noreferrer">{v.label}</a>)}</p> : null}
            <div className="mt-2 flex gap-3"><a className="underline" href={j.url} download>Download</a>
              <button type="button" className="underline" onClick={() => make({ kind: j.kind, aspect: j.aspect, prompt: j.brief ?? "" })}>Make another</button></div>
          </div>
        ))}
        {!done.length && !live.length && <p className="text-[13px] text-muted-foreground">No ads yet. Pick a format and press Make it.</p>}
      </div>
    </Card>
  );
}
