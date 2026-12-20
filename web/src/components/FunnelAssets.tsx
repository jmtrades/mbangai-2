import * as React from "react";
import { Check, Film, FileText, Image as Picture, RotateCw, X } from "lucide-react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import type { Funnel } from "./VslFunnelCard";

interface ChatFile {
  id: string;
  name: string;
  kind: "image" | "video" | "document";
  seconds?: number;
}
interface Library {
  revision: string;
  live: boolean;
  stories: { key: string; name: string; quote: string }[];
  files: ChatFile[];
}
type Slot = "watch" | "confirm" | "testimonial";
const field = "block mt-1 min-h-10 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm";
const action = "inline-flex min-h-10 items-center justify-center gap-2 rounded-full border border-border px-3 py-2 text-sm hover:bg-muted disabled:opacity-50";

export function FunnelAssets({ funnel, busy, run, close }: {
  funnel: Funnel;
  busy: string;
  run: (key: string, save: () => Promise<Funnel>) => Promise<void>;
  close: () => void;
}) {
  const url = ASK_API + "/vslfunnel/" + funnel.slug + "/chat-assets";
  const [data, setData] = React.useState<Library>();
  const [error, setError] = React.useState("");
  const [status, setStatus] = React.useState("");
  const [refresh, setRefresh] = React.useState(0);
  const [slot, setSlot] = React.useState<Slot>("watch");
  const [id, setId] = React.useState("");
  const [name, setName] = React.useState("");
  const [quote, setQuote] = React.useState("");
  const [permission, setPermission] = React.useState(false);
  const [live, setLive] = React.useState(false);
  const [removing, setRemoving] = React.useState("");
  const section = React.useRef<HTMLDivElement>(null);
  const inFlight = React.useRef(false);
  const selected = data?.files.find(f => f.id === id);
  const testimonial = slot === "testimonial";
  const existing = slot !== "testimonial" && (slot === "watch"
    ? !!(funnel.copy.video || funnel.copy.video_file)
    : !!(funnel.copy.confirm_video || funnel.copy.confirm_video_file));
  const verified = permission && (!data?.live || live);
  const ready = !!data && verified && !busy && !removing && (testimonial
    ? name.trim() && (quote.trim() || selected?.kind === "video")
    : selected?.kind === "video");

  React.useEffect(() => { section.current?.scrollIntoView({ block: "nearest" }); }, []);
  React.useEffect(() => {
    const controller = new AbortController();
    setData(undefined);
    setError("");
    api<Library>(url, undefined, undefined, controller.signal).then(res => {
      if (!controller.signal.aborted) setData(res);
    }).catch(e => { if (!controller.signal.aborted) setError(e.message || "Couldn’t load files."); });
    return () => controller.abort();
  }, [url, refresh]);

  const reset = () => {
    setId(""); setName(""); setQuote(""); setPermission(false); setLive(false); setRemoving("");
  };
  const save = (remove = false) => {
    if (!data || inFlight.current || busy || (!remove && !ready)) return;
    inFlight.current = true;
    setError(""); setStatus("");
    void run("asset", async () => {
      try {
        const result = await api<Funnel>(url, {
          slot: remove && removing !== "video" ? "testimonial" : slot,
          remove, key: removing, id: remove ? "" : id, revision: data.revision,
          name: testimonial ? name.trim() : "", quote: testimonial ? quote.trim() : "",
          permission, update_live: live,
        });
        reset(); setRefresh(n => n + 1);
        setStatus(remove ? "Removed from your page. The original chat file is unchanged."
          : data.live ? "Saved to your live page." : "Added to your private preview. Review it before going live.");
        return result;
      } catch (err) {
        const msg = (err as Error).message || "Unable to confirm the change. Refresh to check your page.";
        setError(msg);
        throw err;
      }
    }).finally(() => { inFlight.current = false; });
  };
  return <div ref={section} className="mx-4 mb-4 grid min-w-0 gap-4 rounded-2xl border border-border bg-background p-4 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-semibold">Videos &amp; testimonials</h3>
      <div className="flex gap-2">
        <button type="button" className={action} disabled={!!busy} onClick={() => { reset(); setRefresh(n => n + 1); setStatus(""); }}><RotateCw size={14} /> Refresh</button>
        <button type="button" className={action} aria-label="Close media panel" disabled={!!busy} onClick={close}><X size={16}/></button>
      </div>
    </div>
    {status && <p role="status" className="flex gap-2 text-ok"><Check className="shrink-0" size={16}/>{status}</p>}
    {error && <p role="alert" className="text-warn">{error}</p>}
    {!data && !error && <p role="status">Looking for files in this chat…</p>}
    {data && <>
      <label className="font-medium">Where should it appear?
        <select className={field} disabled={!!busy} value={slot} onChange={e => { reset(); setSlot(e.target.value as Slot); setStatus(""); }}>
          <option value="watch">Main sales video</option>
          <option value="confirm">Thank-you video</option>
          <option value="testimonial">Client testimonial</option>
        </select>
      </label>
      {existing && <div className="flex flex-wrap items-center justify-between gap-2"><span>Saving a video replaces the current one.</span>
        <button type="button" className={action} disabled={!!busy} onClick={() => { reset(); setRemoving("video"); }}>Remove video</button></div>}
      {!removing && <>
        <div className="grid gap-2">
          <p className="font-medium">{testimonial ? "Choose a file or enter a quote below" : "Choose a video from this chat"}</p>
          <div className="grid max-h-48 gap-1 overflow-y-auto">
            {data.files.filter(f => testimonial || f.kind === "video").map(f => {
              const Icon = f.kind === "video" ? Film : f.kind === "image" ? Picture : FileText;
              return <button type="button" aria-pressed={id === f.id} key={f.id} disabled={!!busy}
                className="flex w-full min-w-0 items-center gap-3 rounded-xl border border-border px-3 py-3 text-left aria-pressed:border-foreground aria-pressed:bg-muted"
                onClick={() => { reset(); setId(id === f.id ? "" : f.id); setStatus(""); }}>
                <Icon size={18} className="shrink-0"/><span className="min-w-0 flex-1 truncate">{f.name}</span>
                {f.seconds ? <span className="text-xs">{Math.round(f.seconds)}s</span> : null}{id === f.id && <Check size={16}/>}
              </button>;
            })}
          </div>
          <p className="text-xs text-muted-foreground">Attach a file with the paperclip in this chat, then choose “Use in funnel”. Only files you select can appear on the page.</p>
          {selected && selected.kind === "video" && <video aria-label="Selected clip" key={selected.id} controls playsInline preload="metadata" src={ASK_API + "/agent/uploads/" + selected.id} className="max-h-72 w-full rounded-lg bg-black" />}
          {selected && selected.kind === "image" && <img alt="Selected client photo" className="size-20 rounded-full object-cover" src={ASK_API + "/agent/uploads/" + selected.id} />}
          {selected && selected.kind === "document" && <p className="text-xs">Copy the exact approved lines from <a className="underline" target="_blank" rel="noreferrer" href={ASK_API + "/agent/uploads/" + selected.id}>your original document</a>. The document stays private.</p>}
        </div>
        {testimonial && <>
          <label>Approved client name or initials<input className={field} maxLength={70} value={name} onChange={e => { setName(e.target.value); setPermission(false); }} /></label>
          <label>Exact client quote{selected?.kind === "video" ? " (optional)" : ""}
            <textarea className={field} rows={4} maxLength={600} value={quote} onChange={e => { setQuote(e.target.value); setPermission(false); }} /></label>
        </>}
        <label className="flex items-start gap-3"><input className="mt-0.5 size-4 shrink-0" type="checkbox" checked={permission} onChange={e => setPermission(e.target.checked)}/>
          {testimonial ? "This is a real client’s experience. I have permission to publish these words and any media shown." : "I have permission to use this video on my page."}</label>
      </>}
      {removing && <p>Remove {removing === "video" ? "the current video" : "this client’s story"} from the page?</p>}
      {data.live && <label className="flex items-start gap-3"><input type="checkbox" className="mt-0.5 size-4 shrink-0" checked={live} onChange={e => setLive(e.target.checked)}/>Apply this change to my live page immediately.</label>}
      <div className="flex flex-wrap gap-2">
        <button type="button" className={action + " bg-foreground text-background hover:opacity-85 hover:!bg-foreground"} disabled={removing ? !!busy || (data.live && !live) : !ready} onClick={() => save(!!removing)}>
          {busy ? "Saving…" : removing ? "Confirm removal" : data.live ? "Update live page" : "Add to preview"}
        </button>
        {removing && <button type="button" disabled={!!busy} className={action} onClick={reset}>Cancel</button>}
      </div>
      {!!data.stories.length && <div className="grid gap-3 border-t border-border pt-3">
        <h4 className="font-medium">Testimonials on this page</h4>
        {data.stories.map(s => <div key={s.key} className="flex min-w-0 items-center justify-between gap-2">
          <div className="min-w-0 break-words"><strong>{s.name}</strong><p className="line-clamp-2">{s.quote || "Video testimonial"}</p></div>
          <button className={action} type="button" disabled={!!busy} aria-label={"Remove testimonial from " + s.name} onClick={() => { reset(); setRemoving(s.key); }}>Remove</button>
        </div>)}
      </div>}
    </>}
  </div>;
}
