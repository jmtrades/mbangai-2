import { AdPreview } from "./AdPreview";
/* Fix 13 Nov v2 (I-2, I-4, AD-09): "Your ads". Every finished ad this workspace made (newest first) with a preview, a download and
   "Make another"; plus a format picker. The cost is shown before you press, and credits are only taken when a file is delivered. */
import { AdDirection, type Direction } from "./AdDirection";
import { CtaLink } from "./CtaLink";
import { VideoEditor } from "./VideoEditor";
import { ASK_API } from "@/lib/brand";
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox } from "@/components/ui";

interface Job { direction?: Direction; for_client?: string; preview?: boolean; id: string; kind: string; aspect: string; status: string; stage?: string; progress?: number; message?: string; url?: string; brief?: string;
  renderer?: string; spec?: string; variants?: { label: string; url: string }[]; charged?: number; error?: { type?: string; text?: string };
  label?: string; ai_generated?: boolean; script?: string; consent_text?: string; cta_url?: string; cta_label?: string; copy?: { cta?: string } }
interface Limits { image_available?: boolean; video_available?: boolean; on?: boolean; used?: number; limit?: number; left?: number; global_left?: number; credits_per_render?: number; video_credits_per_second?: number; image_credits?: number; resets?: string;
  presenter?: { consented: boolean; consent_text: string; looks: string[]; max_words: number; label: string };
  ad_styles?: { id: string; label: string; hint: string }[]; ad_aspects?: string[]; ad_seconds?: { min: number; max: number; default: number } }
interface List { done: Job[]; queued: Job[]; render_credits?: number | null; limits?: Limits }
import { pollRender } from "@/lib/renderPoll";
const LIVE = ["queued", "generating", "checking"];
const KINDS: [string, string, string[]][] = [["photo", "AI image ad", ["1:1", "4:5", "9:16", "16:9"]], ["image", "Designed graphic", ["1:1", "4:5", "9:16"]], ["video", "AI video", ["9:16", "16:9", "1:1"]], ["preview", "Motion preview", ["9:16", "1:1", "4:5", "16:9"]],
  ["carousel", "Carousel", ["1:1", "4:5"]], ["ugc", "UGC (person on camera)", []], ["presenter", "AI presenter (AI-generated person)", ["9:16"]]];
const VIDEO = ["video", "presenter"];

export default function YourAds({ client, initialBrief }: { client: string; initialBrief: string }) {
  const [list, setList] = React.useState<List | null>(null);
  const [live, setLive] = React.useState<Job[]>([]);
  const [selection, setKind] = React.useState<string | null>(null);
  const kind = selection ?? "image";
  const [direction, setDirection] = React.useState<Direction>({});
  const directed = kind === "photo" || kind === "video";
  const [aspect, setAspect] = React.useState("1:1");
  const [pending, setPending] = React.useState(false);
  const [brief, setBrief] = React.useState(initialBrief);
  const [style, setStyle] = React.useState("cinematic_product_demo");
  const [customStyle, setCustomStyle] = React.useState("");
  const [seconds, setSeconds] = React.useState(15);
  const [captions, setCaptions] = React.useState(true);
  const [hook, setHook] = React.useState("");
  const [cta, setCta] = React.useState("GET STARTED BELOW");
  const [confirm, setConfirm] = React.useState(false);
  const [note, setNote] = React.useState<string | null>(null);
  const [err, setErr] = React.useState<unknown>();
  const [lim, setLim] = React.useState<Limits | null>(null);
  const [editing, setEditing] = React.useState<string | null>(null);
  const [script, setScript] = React.useState("");
  const [look, setLook] = React.useState("friendly");
  const [agree, setAgree] = React.useState(false);
  const [revision, load] = React.useReducer((n: number) => n + 1, 0);
  React.useEffect(() => {
    let active = true;
    api<List>(`${ASK_API}/creatives?for_client=${encodeURIComponent(client)}`).then((data) => {
      if (!active) return;
      setList(data);
      setLive((cur) => {
        const queued = data.queued ?? [];
        const known = new Set([...queued, ...(data.done ?? [])].map((j) => j.id));
        return [...queued, ...cur.filter((j) => !known.has(j.id) && j.status !== "done")];
      });
    }, (e) => { if (active) setErr(e); });
    api<Limits>(`${ASK_API}/creatives/limits`).then(
      (limits) => {
        if (!active) return;
        setLim(limits);
        // Pick an available format on first load only. Job polling must never override a member's choice.
        setKind((current) => current ?? (limits.image_available ? "photo" : "image"));
      },
      () => { if (active) { setLim(null); setKind((current) => current ?? "image"); } },
    );
    return () => { active = false; };
  }, [client, revision]);
  React.useEffect(() => {
    const run = live.filter((j) => LIVE.includes(j.status));
    if (!run.length) return;
    let active = true;
    const t = window.setTimeout(async () => {
      const next = await Promise.all(run.map((j) => pollRender(j, () => api<Job>(`${ASK_API}/creatives/jobs/${j.id}`))));
      if (!active) return;
      setLive((cur) => cur.map((j) => next.find((n) => n.id === j.id) ?? j));
      if (next.some((n) => n.status === "done")) load();
    }, 3000);
    return () => { active = false; window.clearTimeout(t); };
  }, [live, load]);
  const aspects = KINDS.find((k) => k[0] === kind)?.[2] ?? [];
  const minLength = lim?.ad_seconds?.min ?? 15;
  const maxLength = lim?.ad_seconds?.max ?? 300;
  const badLength = kind === "video" && (!Number.isInteger(seconds) || seconds < minLength || seconds > maxLength);
  const motion = kind === "video" || kind === "presenter";
  const [quote, setQuote] = React.useState<{ key: string; amount: number }>();
  const quoteKey = JSON.stringify(kind === "presenter" ? { kind, script } : { kind, style, seconds, aspect, custom_style: customStyle });
  React.useEffect(() => {
    if (!confirm || !motion || badLength) { setQuote(undefined); return; }
    let active = true;
    const fail = () => {
      if (!active) return;
      active = false;
      setConfirm(false);
      setNote("Couldn’t check the credit cost. No render started. Try again.");
    };
    const timer = window.setTimeout(fail, 8000);
    api<{ credits: number }>(`${ASK_API}/creatives/estimate`, JSON.parse(quoteKey)).then(res => {
      if (!Number.isFinite(res?.credits) || res.credits < 0) throw new Error();
      if (active) setQuote({ key: quoteKey, amount: res.credits });
    }).catch(fail).finally(() => window.clearTimeout(timer));
    return () => { active = false; window.clearTimeout(timer); };
  }, [confirm, motion, badLength, quoteKey]);
  const cost = motion ? (quote?.key === quoteKey ? quote.amount : undefined)
    : kind === "photo" ? lim?.image_credits : list?.render_credits;
  const checking = motion && cost == null;
  const make = async (body: Record<string, unknown>) => {
    if (pending) return;
    setPending(true); setNote(null); setErr(undefined); setConfirm(false);
    try {
      const j = await api<Job>(`${ASK_API}/creatives/generate`, { ...body, confirmed_credits: cost });
      if (!j.id) {
        setNote(j.message ?? "That format isn't offered yet. Nothing was charged."); load(); return;
      }
      setLive((cur) => [j, ...cur.filter((prev) => prev.id !== j.id)]); load();
    } catch (e) { setErr(e); } finally { setPending(false); }
  };
  const matches = (j: Job) => (j.for_client ?? "") === client;
  const done = (list?.done ?? []).filter((j) => j.url && matches(j));
  const visible = live.filter((j) => j.status !== "done" && matches(j));
  const pres = lim?.presenter;
  const consent = async () => {
    setErr(undefined);
    try { await api(`${ASK_API}/creatives/presenter-consent`, { text: pres?.consent_text ?? "" }); setAgree(false); load(); } catch (e) { setErr(e); }
  };
  return (
    <Card className="mb-4">
      <CardHeader title="Your ads" subtitle="Ads for the selected business. Open, download or make another cut. Nothing is uploaded to any ad account." />
      <div className="mb-3 grid min-w-0 grid-cols-1 gap-2 text-[13px]">
        <div className="flex flex-wrap items-center gap-2">
          <select aria-label="Format" className="min-w-0 max-w-full rounded border px-1 py-1" value={kind}
            onChange={(e) => { const k = e.target.value; setKind(k); setAspect((KINDS.find((x) => x[0] === k)?.[2] ?? [""])[0] ?? ""); setConfirm(false); }}>
            {KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          {aspects.length > 0 && <select aria-label="Aspect ratio" className="rounded border px-1 py-1" value={aspect} onChange={(e) => { setAspect(e.target.value); setConfirm(false); }}>{aspects.map((a) => <option key={a}>{a}</option>)}</select>}
          {!confirm
            ? <Button disabled={pending || badLength || !selection || (kind === "photo" && lim?.image_available === false) || (kind === "video" && lim?.video_available === false) || (kind === "presenter" ? (!pres?.consented || !script.trim()) : kind !== "ugc" && !brief.trim())} onClick={() => { setNote(null); if (kind === "ugc") void make({ kind }); else setConfirm(true); }}>Make it</Button>
            : <><Button variant="primary" disabled={pending || checking || badLength} onClick={() => make(kind === "presenter" ? { kind, script, look, for_client: client || null } : { kind: kind === "preview" ? "video" : kind === "photo" ? "image" : kind, direction: directed ? direction : undefined, graphic: kind === "image", preview: kind === "preview", aspect, prompt: brief, for_client: client || null, ...(kind === "video" ? { style, custom_style: customStyle, seconds, captions, hook, cta, music: true } : {}) })}>{checking ? "Checking credits…" : "Confirm"}{cost != null ? ` (${motion ? "est. " : ""}${cost} credits)` : ""}</Button><Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button></>}
          {kind === "presenter" && pres?.looks?.length ? <select aria-label="Presenter look" className="rounded border px-1 py-1" value={look} onChange={(e) => { setLook(e.target.value); setConfirm(false); }}>{pres.looks.map((l) => <option key={l}>{l}</option>)}</select> : null}
        </div>
        {kind === "photo" ? <p className="text-muted-foreground">{lim?.image_available === false
          ? "AI images are unavailable. Choose Designed graphic for a layout using your brand assets."
          : "Describe a photograph, illustration, collage or 3D scene. Choose whether to include text below."}</p>
          : kind === "video" ? <>
          <p className="text-muted-foreground">{lim?.video_available === false
          ? "AI video is unavailable. Choose Motion preview to animate your copy instead."
          : "Pick a style, length and format. Narrative styles keep one protagonist across scenes, then finish with captions and a call to action."}</p>
        <div className="grid gap-2">
          <p className="font-medium">Ad style</p>
          <p className="text-muted-foreground">These are starting points. Describe any look, or a change of look partway through, in the custom style box.</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {(lim?.ad_styles ?? [
              { id: "3d_animated_story", label: "3D animated story", hint: "Cinematic animated narrative with one consistent protagonist." },
              { id: "ugc_presenter", label: "UGC presenter", hint: "A realistic presenter talking to camera." },
              { id: "hybrid_story_to_lifestyle", label: "Story to lifestyle", hint: "Animated story that turns into a lifestyle montage." },
              { id: "cinematic_product_demo", label: "Cinematic product demo", hint: "High-production B-roll and offer showcase." },
              { id: "podcast_interview", label: "Podcast interview", hint: "Podcast or street-interview dialogue clips." },
              { id: "fast_cut_montage", label: "Fast-cut montage", hint: "Rapid kinetic shots with bold captions." },
              { id: "custom", label: "Custom style", hint: "Describe any look you want." },
            ]).map((s) => (
              <button key={s.id} type="button" aria-pressed={style === s.id} onClick={() => { setStyle(s.id); setConfirm(false); }}
                className={"rounded-lg border p-2 text-left " + (style === s.id ? "border-foreground bg-foreground/[.08]" : "border-foreground/15")}>
                <strong className="block">{s.label}</strong><span className="text-xs text-muted-foreground">{s.hint}</span>
              </button>))}
          </div>
          <textarea aria-label="Describe the custom style" maxLength={240} rows={2} className="w-full rounded-md border p-2" placeholder="Any look, or a mid-video change such as talking head, then your real face" value={customStyle} onChange={(e) => { setCustomStyle(e.target.value); if (e.target.value.trim()) setStyle("custom"); setConfirm(false); }} />
          <div className="flex flex-wrap items-center gap-3">
            <label>Length <input aria-label="Ad length" className="w-16 rounded border p-1" type="number" min={lim?.ad_seconds?.min ?? 15} max={lim?.ad_seconds?.max ?? 300} value={seconds} onChange={(e) => { setSeconds(Number(e.target.value)); setConfirm(false); }} /> sec</label>
            {badLength && <span role="alert">Choose a whole number from {minLength} to {maxLength} seconds.</span>}
            <label className="flex items-center gap-1.5"><input type="checkbox" checked={captions} onChange={(e) => { setCaptions(e.target.checked); setConfirm(false); }} /> Burned-in captions</label>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <label>Hook banner<input className="mt-1 w-full rounded border p-1" maxLength={48} placeholder="Optional opening line" value={hook} onChange={(e) => { setHook(e.target.value); setConfirm(false); }} /></label>
            <label>End-card call to action<input className="mt-1 w-full rounded border p-1" maxLength={40} value={cta} onChange={(e) => { setCta(e.target.value); setConfirm(false); }} /></label>
          </div>
        </div>
          </>
          : kind === "preview" ? <p className="text-muted-foreground">Add three photos to the selected brand kit for a photo preview with captions. With fewer photos, the preview uses animated text.</p>
          : kind === "image" ? <p className="text-muted-foreground">Create a graphic using the selected brand’s colours, type and available photos.</p>
          : lim?.on ? <p className="text-muted-foreground">Professional renders today: {lim.used ?? 0} of {lim.limit} used{(lim.global_left ?? 1) <= 0 ? " (today's shared limit is reached, so ads are designed in-house)" : ""}. Resets {lim.resets ?? "00:00 UTC"}.</p>
          : lim ? <p className="text-muted-foreground">Ads are designed in-house (simple layouts set in real type).</p> : null}
        {kind === "presenter" ? (
          <div className="grid gap-2">
            {!lim?.on ? <p className="text-muted-foreground">AI presenter ads aren't switched on for this workspace yet.</p> : null}
            {pres && !pres.consented ? (
              <div className="rounded-md border p-2">
                <label className="flex items-start gap-2"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} /><span>{pres.consent_text}</span></label>
                <Button className="mt-2" disabled={!agree} onClick={consent}>Confirm the presenter terms</Button>
              </div>
            ) : null}
            <textarea aria-label="What the AI presenter says" rows={2} maxLength={140} className="w-full rounded-md border p-2"
              placeholder={`One short line about your offer, up to ${pres?.max_words ?? 16} words. No testimonials, results or income claims.`} value={script} onChange={(e) => { setScript(e.target.value); setConfirm(false); }} />
            <p className="text-muted-foreground">The presenter is an AI-generated person, never a real or named one. The clip is labelled as AI; say so in your ad too.</p>
          </div>
        ) : <textarea aria-label="What the ad is about" maxLength={900} rows={client ? 6 : 2} className="w-full rounded-md border p-2" placeholder="Describe the audience, scene, offer and next step" value={brief} onChange={(e) => { setBrief(e.target.value); setConfirm(false); }} />}
        {directed && <AdDirection key={client} client={client} video={kind === "video"} value={direction}
          onChange={(next) => { setDirection((prev) => ({ ...prev, ...next })); setConfirm(false); }} />}
        {kind !== "ugc" && <p className="text-muted-foreground" role="status">
          {motion ? (cost != null ? `Estimated cost for this cut is ${cost} credits. ` : "Review the credit estimate before confirming. ")
            : cost != null ? `One render is ${cost} credits. ` : ""}
          Credits are only taken when a file is delivered. A failed render is not charged. Caption and trim re-renders use no generation credits.
        </p>}
      </div>
      {note && <p role="status" className="mb-3 border-l-2 border-warn py-1 pl-3 text-[13px]">{note}</p>}
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}
      {!list && err === undefined && <p role="status">Loading ads…</p>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {visible.map((j) => (
          <div key={j.id} className="rounded-md border p-2 text-[13px]">
            <Badge tone={LIVE.includes(j.status) ? "neutral" : "warn"}>{j.kind} · {j.aspect}</Badge>
            <p className="mt-1">{LIVE.includes(j.status) ? (j.stage ?? "Working…") : (j.message ?? j.error?.text ?? "Stopped.")}</p>
          </div>
        ))}
        {done.map((j) => (
          <div key={j.id} className="rounded-md border p-2 text-[13px]">
            <div className="mb-1 flex flex-wrap items-center gap-1.5"><Badge tone="ok">{j.kind} · {j.aspect}</Badge>{j.renderer === "basic" && <Badge tone="warn">simple layout</Badge>}{j.ai_generated && <Badge tone="warn">{j.label ?? "AI-generated presenter"}</Badge>}</div>
            {j.url && <AdPreview url={j.url} video={VIDEO.includes(j.kind)} label={`Your ${j.kind} ad`} />}
            {!VIDEO.includes(j.kind) ? <CtaLink label={j.cta_label || j.copy?.cta || "Open destination"} url={j.cta_url} compact /> : null}
            {j.variants?.length ? <p className="mt-1 text-muted-foreground">{j.variants.length} more {j.kind === "carousel" ? (j.variants.length === 1 ? "slide" : "slides") : (j.variants.length === 1 ? "file" : "files")}: {j.variants.slice(0, 6).map((v, i) => <a key={i} className="mr-2 inline-block rounded bg-muted px-1 underline" href={v.url} target="_blank" rel="noreferrer">{v.label}</a>)}</p> : null}
            <div className="mt-2 flex flex-wrap gap-3"><a className="underline" href={j.url} download>Download</a>
              {VIDEO.includes(j.kind) && <button type="button" className="underline" onClick={() => setEditing(j.id)}>Edit Video</button>}
              {j.kind !== "presenter" && <button type="button" className="underline" disabled={pending} onClick={() => {
                setDirection(j.direction ?? {}); setKind(j.preview ? "preview" : j.kind === "image" && j.direction ? "photo" : j.kind); setAspect(j.aspect);
                setBrief(j.brief || ""); setConfirm(false); setNote("Brief restored. Review it above and press Make it.");
              }}>Make another</button>}</div>
          </div>
        ))}
        {list && !done.length && !visible.length && <p className="text-[13px] text-muted-foreground">No ads yet. Pick a format and press Make it.</p>}
      </div>
      {editing && <VideoEditor jobId={editing} onClose={() => setEditing(null)} />}
    </Card>
  );
}
