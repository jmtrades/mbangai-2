import * as React from "react";
import { ArrowDown, ArrowUp, Clapperboard, Film, Plus, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { Button, ErrorBox } from "./ui";

type Shot = { seconds: number; caption: string; position: string; prompt: string; upload?: string; start?: number; focus?: string; sound?: "original" | "background" | "mute" };
type Titles = {head: string; body: string; layout: string; entry: string; scale: string};
type Choices = {head: Record<string,string>; body: Record<string,string>; layout: string[]; entry: string[]; scale: string[]};
type Plan = { titles?: Titles; title: string; aspect: string; world: string; style: string; accent: string; shots: Shot[]; cta: string; narration: string };
type Project = { title_options?: Choices; id: string; status: string; revision: number; message: string; plan: Plan; brief: string;
  voice: boolean; music: boolean; mode: string; ready: number[] };
type Quote = { upscale?: number[]; batch: number; credits: number; unit: string; studio: boolean; missing: number; note: string; scenes: number[]; narration: number; voice_estimate: number; one: boolean };
type Item = { id: string; title: string; status: string };
const input = "border-foreground/20 mt-1 w-full min-w-0 rounded-md border bg-background px-3 py-2 font-normal";
const row = "flex flex-wrap items-center gap-2";
const filmLink = () => new URLSearchParams(location.hash.split("?")[1]).get("film") || "";
const length = (shots: Shot[]) => shots.reduce((a, b) => a + b.seconds, 0);
const formats = [["9:16", "Vertical · 9:16"], ["1:1", "Square · 1:1"], ["16:9", "Wide · 16:9"]];

function TitleLayer({src}: {src: string}) {
  const [failed, setFailed] = React.useState(false);
  const [attempt, retry] = React.useReducer((v: number) => v + 1, 0);
  if (failed) return <div className="absolute inset-x-1 top-1/3 rounded bg-black/90 p-2 text-center text-xs text-white">
    Title preview unavailable
    <button type="button" className="block w-full py-2 underline" onClick={() => {setFailed(false);retry();}}>Retry preview</button>
  </div>;
  return <img alt="" src={src + "&attempt=" + attempt} onError={() => setFailed(true)}
    className="pointer-events-none absolute inset-0 h-full w-full" />;
}

function Typography({choices, titles, update}: {choices: Choices; titles?: Titles; update: (next: Titles) => void}) {
  if (!titles) return <Button onClick={() => update({head:"inter",body:"manrope",layout:"Open",entry:"Fade",scale:"Standard"})}>Customise typography</Button>;
  const fields = [["head","Headline font"],["body","Action font"],["layout","Layout"],["entry","Entrance"],["scale","Type size"]] as const;
  return <div className="grid min-w-0 grid-cols-2 gap-2 lg:grid-cols-5">
    {fields.map(([key,label]) => {
      const options=choices[key];
      const pairs=Array.isArray(options) ? options.map(x => [x,x]) : Object.entries(options).sort((a,b) => a[1].localeCompare(b[1]));
      return <label key={key} className="min-w-0">{label}
        <select className={input} value={titles[key]} onChange={e => update({...titles,[key]:e.target.value})}>
          {pairs.map(([id,name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>;
    })}
  </div>;
}

export default function FilmStudio({ client, initialBrief }: { client: string; initialBrief: string }) {
  const root = ASK_API + "/agent/films";
  const url = (path = "") => root + path + "?client=" + encodeURIComponent(client);
  const [open, setOpen] = React.useState(Boolean(filmLink()));
  const [items, setItems] = React.useState<Item[]>([]);
  const [f, set] = React.useState<Project>();
  const [brief, setBrief] = React.useState(initialBrief);
  const [script, setScript] = React.useState(false);
  const [aspect, setAspect] = React.useState("9:16");
  const [duration, setDuration] = React.useState(15);
  const [dirty, setDirty] = React.useState(false);
  const [rights, setRights] = React.useState(false);
  const [removing, setRemoving] = React.useState<number | string>();
  const [busy, setBusy] = React.useState("");
  const [quote, setQuote] = React.useState<Quote>();
  const [error, setError] = React.useState<unknown>();
  const [reload, refresh] = React.useReducer((v: number) => v + 1, 0);
  const active = f?.status === "rendering";
  const p = f?.plan;
  const section = React.useRef<HTMLElement>(null);
  const previous = React.useRef("");
  const scenes = React.useRef<(HTMLDivElement | null)[]>([]);
  React.useEffect(() => {
    if (previous.current === "rendering" && f?.status === "done") section.current?.scrollIntoView({block:"start"});
    previous.current = f?.status ?? "";
  }, [f?.status]);
  const file = (slot: string | number) => url("/" + f?.id + "/file/" + slot) + "&v=" + f?.revision;

  function accept(next: Project) {
    set(next); setDirty(false); setQuote(undefined);
    setAspect(next.plan.aspect); setDuration(length(next.plan.shots)); setBrief(next.brief);
  }
  async function work(label: string, run: () => Promise<void>) {
    setBusy(label); setError(undefined); setQuote(undefined);
    try { await run(); } catch (e) { setError(e); } finally { setBusy(""); }
  }
  function load(id: string) {
    if (dirty && !window.confirm("Discard unsaved changes?")) return;
    setRights(false);
    if (!id) {
      set(undefined); setDirty(false); setQuote(undefined); setError(undefined); setBrief(initialBrief); setScript(false); return;
    }
    void work("Opening film…", async () => {
      const next = await api<Project>(url("/" + encodeURIComponent(id)));
      accept(next); setBrief(next.brief); setAspect(next.plan.aspect); setDuration(length(next.plan.shots)); setScript(next.mode === "script");
    });
  }
  React.useEffect(() => {
    if (filmLink()) { if (filmLink() !== 'new') load(filmLink()); section.current?.scrollIntoView({ block: "start" }); }
  }, []);
  React.useEffect(() => {
    if (!open) return;
    let stop = false;
    api<Item[]>(url()).then(list => { if (!stop) setItems(list); }).catch(e => { if (!stop) setError(e); });
    return () => { stop = true; };
  }, [open, reload, f?.id, f?.status]);
  React.useEffect(() => {
    if (!f || !active) return;
    let stop = false;
    const timer = setTimeout(() => {
      api<Project>(url("/" + f.id)).then(next => { if (!stop) { accept(next); setError(undefined); } })
        .catch(e => { if (!stop) { setError(e); refresh(); } });
    }, 4000);
    return () => { stop = true; clearTimeout(timer); };
  }, [f, active, reload]);

  function change(patch: Partial<Plan>, voice = f?.voice) {
    if (f && p) {
      set({ ...f, plan: { ...p, ...patch }, voice: !!voice }); setDirty(true); setQuote(undefined);
    }
  }
  function scene(i: number, patch: Partial<Shot>) {
    change({ shots: p?.shots.map((s, j) => i === j ? { ...s, ...patch } : s) });
  }
  function move(i: number, j: number) {
    if (!p) return;
    const shots = [...p.shots];
    const [removed] = shots.splice(i, 1);
    if (j >= 0) shots.splice(j, 0, removed!);
    change({ shots });
  }
  function post<T = Project>(body: object) {
    return api<T>(url("/" + f?.id), { revision: f?.revision, ...body });
  }
  async function save() {
    if (dirty) { accept(await post({ plan: p, voice: f?.voice })); refresh(); }
  }
  function upload(slot: number | string, attached: boolean) {
    const music = slot === "music";
    const label = music ? "Soundtrack" : "Footage " + (Number(slot) + 1);
    return attached ? <Button size="sm" disabled={dirty} onClick={() => work("Removing file…", async () => {
      setRemoving(slot);
      try { accept(await post({ action: "remove", slot })); }
      finally { setRemoving(undefined); }
    })}>Remove {music ? "soundtrack" : "clip"}</Button> :
      <label className="block min-w-0 text-xs text-muted-foreground">{music ? "Music or voice mix · MP3, WAV, M4A" : "Use your own clip · H.264 MP4"}
        <input aria-label={label} className="mt-1 block w-full min-w-0 max-w-full truncate disabled:opacity-50" disabled={!rights || dirty}
          type="file" accept={music ? ".mp3,.m4a,.wav" : "video/mp4"} onChange={e => {
            const media = e.target.files?.[0]; e.target.value = "";
            if (media) void work("Checking media…", async () => {
              if (media.size > 40 * 1024 * 1024) throw new Error("Use a file under 40 MB.");
              const r = await fetch(url("/" + f?.id + "/attach/" + slot) + "&rights=true&revision=" + f?.revision,
                { method: "POST", credentials: "same-origin", body: media });
              const result = await r.json();
              if (!r.ok) throw new Error(result.detail || "Upload failed.");
              accept(result);
            });
          }} />
      </label>;
  }
  const draft = () => work("Planning your film…", async () => {
    accept(await api<Project>(url(), { brief, script, aspect, duration, avoid: p?.shots.map(s => s.prompt).join(" ").slice(0, 900) || "" }));
    setRights(false);
  });
  return <section ref={section} className="mb-4 min-w-0 scroll-mt-20 overflow-hidden rounded-xl border border-foreground/20 text-[13px] [&_select]:border-foreground/20">
    <div className="flex flex-wrap items-center justify-between gap-3 bg-foreground/[.035] p-4">
      <div className="flex min-w-0 items-center gap-3"><Clapperboard size={24} className="shrink-0" />
        <div><h3 className="text-sm font-semibold">Full video ad</h3>
          <p className="text-muted-foreground">2–12 scenes · AI and your footage · 1080p MP4</p></div></div>
      <Button onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "Collapse" : "Open film studio"}</Button>
    </div>
    {open && <div className="grid min-w-0 grid-cols-1 gap-4 border-t p-4">
      <div className={row}>
        <select aria-label="Saved films" disabled={!!busy} className="min-w-0 flex-1 truncate rounded border p-2" value={f?.id ?? ""} onChange={e => load(e.target.value)}>
          <option value="">New film</option>
          {items.map(item => <option key={item.id} value={item.id}>{item.title} · {item.status}</option>)}
        </select>
        {f && <Button disabled={!!busy} onClick={() => load("")}><Plus size={15} /> New film</Button>}
      </div>
      {!f && <fieldset className="grid min-w-0 gap-3" disabled={!!busy}>
        <label className="font-medium">{script ? "One camera shot per line" : "Creative brief"}
          <textarea className={input} rows={5} maxLength={2400} value={brief} onChange={e => setBrief(e.target.value)}
            placeholder="What should the viewer notice? Describe the customer, product, look, action and final invitation." /></label>
        <label><input type="checkbox" checked={script} onChange={e => setScript(e.target.checked)} /> Use my shot list verbatim · 3–5 seconds per line</label>
        <div className={row}>
          <select aria-label="Film format" className="rounded border p-2" value={aspect} onChange={e => setAspect(e.target.value)}>
            {formats.map(([a, label]) => <option key={a} value={a}>{label}</option>)}</select>
          <label><input aria-label="Film duration" className="w-16 rounded border p-2" type="number" min={6} max={60} value={duration || ""}
            onChange={e => setDuration(Number(e.target.value))} /> sec</label>
          <Button variant="primary" disabled={!brief.trim() || duration < 6 || duration > 60} onClick={draft}>Build storyboard</Button>
        </div>
        <p className="text-muted-foreground">The writer uses your selected business and brief. Planning orders no footage. Use your own clips for exact branding, people and real demonstrations.</p>
      </fieldset>}
      {f && p && <>
        <div className={row}><Film size={16} /><strong>{p.aspect} · {length(p.shots)}s</strong>
          <span>{f.ready.length}/{p.shots.length} scenes ready</span>
          <span className="text-muted-foreground">{({ guided: "Course-guided draft", writer: "AI draft", outline: "Starter outline · writer unavailable, refine before ordering", script: "Your shot list" } as Record<string, string>)[f.mode]}</span>
        </div>
        {f.message && <p role="status">{f.message}</p>}
        {f.status === "done" && !dirty && removing === undefined && <div className="grid gap-2">
          <video key={file("final")} controls playsInline className="mx-auto max-h-[60vh] w-full rounded-lg bg-black" src={file("final")} />
          <a className="font-semibold underline" href={file("final")} download={p.title + ".mp4"}>Download finished MP4</a>
        </div>}
        <fieldset disabled={!!busy || active} className="grid min-w-0 grid-cols-1 gap-3">
          <details><summary className="cursor-pointer font-medium">Original brief</summary>
            <p className="my-2 whitespace-pre-wrap break-words">{f.brief}</p>
            {!script && <Button disabled={dirty} onClick={draft}>Try a different concept</Button>}
          </details>
          <label>Film title<input className={input} maxLength={100} value={p.title} onChange={e => change({title:e.target.value})} /></label>
          <label>Visual continuity · subject, light, setting and palette
            <textarea className={input} rows={2} maxLength={240} value={p.world} onChange={e => change({world:e.target.value})} /></label>
          <div className={row}>
            <label>Titles <select className="rounded border p-2" value={p.style} onChange={e => change({style:e.target.value})}>
              {["Editorial","Clean","Bold"].map(s => <option key={s}>{s}</option>)}</select></label>
            <label className={row}>Accent <input type="color" value={p.accent} onChange={e => change({accent:e.target.value})} /></label>
          </div>
          {f.title_options && <Typography choices={f.title_options} titles={p.titles} update={titles => change({titles})} />}
          <p className="text-xs text-muted-foreground">Save to preview the title design. Font, colour and entrance changes reuse your existing footage.</p>
          <label><input type="checkbox" checked={rights} onChange={e => setRights(e.target.checked)} /> I have rights to use the files I upload. Each file must cover its runtime and fit within 40 MB.</label>
          <p className="text-xs text-muted-foreground">Set a start time and crop position for uploaded footage. AI scenes are for objects and environments. Editing a scene’s camera direction, placement or shared visual continuity can require new footage.</p>
          <div className="min-w-0 overflow-x-auto" role="group" aria-label="Scene timeline">
            <div className="flex gap-1 pb-1">
              {p.shots.map((s,i) => {
                const ready = f.ready.includes(i) && !dirty;
                const start = length(p.shots.slice(0,i));
                return <button key={i} type="button" style={{flex:s.seconds}}
                  aria-label={`Scene ${i+1}, ${start} to ${start+s.seconds} seconds, ${ready ? "footage ready" : dirty ? "edited" : "needs footage"}`}
                  onClick={() => { const el = scenes.current[i]; el?.scrollIntoView({block:"center"}); el?.focus({preventScroll:true}); }}
                  className="grid min-h-11 min-w-16 gap-1 rounded-md bg-foreground/5 px-2 py-1 text-left text-xs tabular-nums hover:bg-foreground/10">
                  <span className="flex justify-between gap-1"><strong>{String(i+1).padStart(2,"0")}</strong>{s.seconds}s</span>
                  <span className="h-1 rounded bg-foreground/20" style={{backgroundColor:ready ? p.accent : undefined}} />
                  <span className="text-muted-foreground">{dirty ? "Edit" : ready ? "Ready" : "Add clip"}</span>
                </button>;
              })}
            </div>
          </div>
          <div className="grid min-w-0 grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
            {p.shots.map((s,i) => <div key={i} ref={node => { scenes.current[i]=node; }} tabIndex={-1} className="grid min-w-0 content-start gap-2 focus:ring-2 focus:ring-ring rounded-lg border border-foreground/15 bg-foreground/[.035] p-3">
              <div className={row}><span className="mr-auto font-semibold">{String(i+1).padStart(2,"0")} · {length(p.shots.slice(0,i))}–{length(p.shots.slice(0,i+1))}s</span>
                <Button size="sm" aria-label="Move earlier" disabled={!i} onClick={() => move(i,i-1)}><ArrowUp size={14} /></Button>
                <Button size="sm" aria-label="Move later" disabled={i===p.shots.length-1} onClick={() => move(i,i+1)}><ArrowDown size={14} /></Button>
                <Button size="sm" aria-label="Delete scene" disabled={p.shots.length<=2} onClick={() => move(i,-1)}><Trash2 size={14} /></Button>
              </div>
              {!dirty && !active && removing !== i && (f.ready.includes(i) || !!s.caption || i === p.shots.length-1) &&
                <div className="relative mx-auto overflow-hidden rounded-md bg-zinc-800"
                  style={{aspectRatio:p.aspect.replace(":"," / "), width:"100%", maxWidth:p.aspect==="9:16" ? 175 : 340}}>
                  {f.ready.includes(i) && <video controls playsInline muted={!s.sound || s.sound==="mute"} key={s.sound || "mute"}
                    onLoadedMetadata={e => { if (s.sound === "background") e.currentTarget.volume = 0.18; }} preload="metadata" aria-label={"Scene " + (i+1)}
                    className="absolute inset-0 h-full w-full object-cover" style={{objectPosition:s.focus || "center"}}
                    src={file(i) + "#t=" + (s.start || 0) + "," + ((s.start || 0)+s.seconds)} />}
                  {!f.ready.includes(i) && <span className="absolute inset-x-0 top-1/2 text-center text-xs text-white/70">Title preview</span>}
                  {(!!s.caption || i === p.shots.length-1) && <TitleLayer key={file("titles-"+i)} src={file("titles-"+i)} />}
                </div>}
              <label>Camera and action<textarea className={input} rows={4} maxLength={500} value={s.prompt} onChange={e => scene(i,{prompt:e.target.value})} /></label>
              <label>{!i ? "Opening hook" : "Caption"}<input className={input} maxLength={88} value={s.caption} onChange={e => scene(i,{caption:e.target.value})} /></label>
              <div className={row}>
                <select aria-label="Scene duration" className="rounded border p-1" value={s.seconds} onChange={e => scene(i,{seconds:Number(e.target.value)})}>
                  {[3,4,5].map(n => <option key={n} value={n}>{n}s</option>)}</select>
                <select aria-label="Caption position" className="rounded border p-1" value={s.position} onChange={e => scene(i,{position:e.target.value})}>
                  <option value="top">Top</option><option value="bottom">Bottom</option></select>
              </div>
              {s.upload && <div className={row}>
                <label>Start (s) <input className="w-20 rounded border p-1" type="number" step="0.01" min={0}
                  value={s.start ?? 0} onChange={e => scene(i,{start:Number(e.target.value)})} /></label>
                <label>Crop <select className="rounded border p-1" value={s.focus || "center"} onChange={e => scene(i,{focus:e.target.value})}>
                  {["center","left","right","top","bottom"].map(edge => <option key={edge} value={edge}>{edge === "center" ? "centre" : edge}</option>)}</select></label>
              </div>}
              {s.upload && <label>Clip sound
                <select className={input} value={s.sound || "mute"} onChange={e => scene(i,{sound:e.target.value as Shot["sound"]})}>
                  <option value="mute">Mute</option><option value="original">Keep original audio</option>
                  <option value="background">Quiet background</option>
                </select>
              </label>}
              {upload(i,!!s.upload)}
            </div>)}
          </div>
          {p.shots.length<12 && <Button onClick={() => change({shots:[...p.shots,{seconds:5,prompt:"",caption:"",position:"bottom"}]})}>Add scene</Button>}
          <label>Closing call to action<input className={input} maxLength={60} value={p.cta} onChange={e => change({cta:e.target.value})} /></label>
          <label>Voice-over script<textarea className={input} rows={3} maxLength={1200} value={p.narration} onChange={e => change({narration:e.target.value})} /></label>
          <label><input type="checkbox" checked={f.voice} onChange={e => change({},e.target.checked)} /> Generate an English stock voice · AI audio usage applies</label>
          {upload("music",f.music)}
          <p className="text-xs text-muted-foreground">Clips start muted. Keep speech or lower ambient sound on individual uploads. The final mix plays in the finished MP4. {dirty && "Save changes to enable uploads."}</p>
          <div className={row}>
            <Button disabled={!dirty} onClick={() => work("Saving…",save)}>Save changes</Button>
            <Button variant="primary" disabled={dirty} onClick={() => work("Checking scenes…",async () => setQuote(await post<Quote>({action:"review"})))}>Review render cost</Button>
          </div>
          {quote && <div className="grid gap-2 rounded-md border border-foreground/20 p-3">
            <strong>{quote.missing ? quote.batch + " of " + quote.missing + " new shots · " + quote.credits + " " + quote.unit : "Assemble saved clips · no footage credits"}</strong>
            {quote.studio && <p>Also uses {quote.batch} Studio Video units.</p>}
            {!!quote.batch && <p>Scenes {quote.scenes.slice(0,quote.batch).map(i => i+1).join(", ")} will be sent for generation. Each delivered scene is billed separately, even if the edit stops.</p>}
            {p.shots.some(s => s.sound && s.sound!=="mute") && <p>Includes sound from scene(s) {p.shots.flatMap((s,i) => s.sound && s.sound!=="mute" ? [i+1] : []).join(", ")}. {f.voice && p.shots.some(s => s.sound==="original") && "Voice-over and original speech will play together."}</p>}
            {!!quote.narration && <p>AI voice · {quote.narration} characters · estimated ${quote.voice_estimate.toFixed(4)}.</p>}
            {quote.batch > 1 && <Button onClick={() => work("Checking cost…",async () => setQuote(await post<Quote>({action:"review",one:true})))}>
              Price the first missing shot only</Button>}
            {quote.one && <p>Review this take before paying for the remaining shots.</p>}
            {!!quote.upscale?.length && <p>Scene(s) {quote.upscale.join(", ")} need enlarging after the crop. Higher resolution source footage will look sharper.</p>}
            {quote.note && <p>{quote.note}</p>}
            <div className={row}>
              <Button variant="primary" disabled={quote.missing>0 && !quote.batch} onClick={() => work("Starting…",async () => accept(await post({action:"render",approved:quote})))}>
                {quote.missing ? "Confirm render" : "Export MP4"}</Button>
              <Button onClick={() => setQuote(undefined)}>Cancel</Button>
            </div>
          </div>}
        </fieldset>
      </>}
      {busy && <p role="status">{busy}</p>}
      {error !== undefined && <ErrorBox error={error} />}
    </div>}
  </section>;
}
