/* Creative set (upgrade round C): several ad designs, each in three sizes, plus mockups, drawn in-house from the member's own words.
   Every picture is a PNG the member can download; each size also comes as a PowerPoint with a matching PDF, and one zip holds it all.
   The files are the member's own: the address only works while they are signed in as themselves. */
import * as React from "react";
import { Download, Loader2 } from "lucide-react";
import { ASK_API } from "@/lib/brand";
import { api, send } from "@/lib/api";

interface Item { file: string; w: number; h: number; kind: "ad" | "mockup" | "carousel" | "thumbnail"; n?: number; name: string; hook?: string; size?: string; size_name?: string; pixels?: string }
interface Doc { base: string; label: string; pptx: string; pdf: string; pages: number }
interface SetView { review?: string; id: string; title: string; items: Item[]; docs: Doc[]; zip: string; counts: { ads: number; sizes: number; previews: number; carousel: number; thumbnail: number } }

const SIZES: [string, string][] = [["feed", "Feed 4:5"], ["story", "Story 9:16"], ["square", "Square 1:1"]];
const btn = "inline-flex min-h-[36px] items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium text-foreground/85 transition hover:border-foreground/30 hover:text-foreground";

/* The member's saved sets (Brand kit page). Nothing is shown until they have one. */
export function CreativeSets({ client }: { client: string }) {
  const [sets, setSets] = React.useState<{ id: string; title: string; created: number; counts: SetView["counts"] }[] | null>(null);
  const [open, setOpen] = React.useState("");
  const load = React.useCallback(() => { api<{ sets: { id: string; title: string; created: number; counts: SetView["counts"] }[] }>(`${ASK_API}/creative-sets?client=${encodeURIComponent(client)}`).then((r) => setSets(r.sets)).catch(() => setSets([])); }, [client]);
  React.useEffect(() => { load(); }, [load]);
  const remove = async (id: string) => {
    if (!window.confirm("Delete this creative set and its files? This can't be undone.")) return;
    try { await send("DELETE", `${ASK_API}/creative-sets/${id}`); } catch { /* already gone */ }
    if (open === id) setOpen(""); load();
  };
  if (!sets || sets.length === 0) return null;
  return (
    <section data-testid="creative-sets" aria-label="Your creative sets" className="mt-6 rounded-[12px] border border-border bg-card p-4">
      <p className="text-[14px] font-medium">Your creative sets</p>
      <p className="mt-1 text-[12.5px] leading-[1.5] text-muted-foreground">Ad designs and mockups you asked for in chat. To make a new one, ask: make me ad creatives.</p>
      <ul className="mt-3 grid gap-2">
        {sets.map((s) => <li key={s.id} className="min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
            <span className="min-w-0">{s.title} <span className="text-muted-foreground">· {new Date(s.created * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })} · {s.counts.ads} designs, {s.counts.previews} mockups</span></span>
            <span className="flex gap-1.5">
              <button type="button" data-testid="creative-open" onClick={() => setOpen(open === s.id ? "" : s.id)} className={btn}>{open === s.id ? "Close" : "Open"}</button>
              <button type="button" data-testid="creative-delete" onClick={() => remove(s.id)} className={btn}>Delete</button>
            </span>
          </div>
          {open === s.id && <div className="mt-2"><CreativeSet id={s.id} /></div>}
        </li>)}
      </ul>
    </section>
  );
}

export function CreativeSet({ id }: { id: string }) {
  const base = `${ASK_API}/creative-sets/${id}`;
  const [v, setV] = React.useState<SetView | null>(null);
  const [err, setErr] = React.useState("");
  const [size, setSize] = React.useState("feed");
  React.useEffect(() => {
    let live = true;
    api<SetView>(base).then((r) => { if (live) setV(r); }).catch(() => { if (live) setErr("This creative set isn't available. It may have been deleted."); });
    return () => { live = false; };
  }, [base]);
  const url = (f: string) => `${base}/file/${f}`;
  if (err) return <p role="alert" data-testid="creative-set-error" className="rounded-[10px] border border-border bg-card p-3 text-[13px]">{err}</p>;
  if (!v) return <p className="inline-flex items-center gap-2 text-[13px] text-muted-foreground"><Loader2 size={14} className="animate-spin" />Loading your creatives…</p>;
  const ads = v.items.filter((i) => i.kind === "ad" && i.size === size);
  const rest = v.items.filter((i) => i.kind !== "ad");
  const tile = (i: Item, label: string, sub?: string) => (
    <li key={i.file} data-testid="creative-item" className="min-w-0 rounded-[10px] border border-border p-2.5">
      <a href={url(i.file)} target="_blank" rel="noopener" className="block">
        <img src={url(i.file)} alt={`${label}${sub ? `: ${sub}` : ""}`} loading="lazy" width={i.w} height={i.h} className="block h-auto w-full rounded-[6px] border border-border/60 bg-background" />
      </a>
      <p className="mt-2 text-[13px] font-medium">{label}</p>
      {sub ? <p className="text-[12px] leading-[1.45] text-muted-foreground">{sub}</p> : null}
      <a href={url(i.file)} download={i.file} className={`${btn} mt-2`}><Download size={13} />PNG{i.pixels ? ` · ${i.pixels}` : ""}</a>
    </li>
  );
  return (
    <section data-testid="creative-set" aria-label="Ad creatives" className="w-full min-w-0 rounded-[12px] border border-border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[14px] font-medium">{v.title}</p>
      {v.review && <p role="note" className="mt-2 text-[13px] leading-5">{v.review}</p>}
        <a href={url(v.zip)} download className={btn} data-testid="creative-zip"><Download size={13} />Download everything (.zip)</a>
      </div>
      <p className="mt-1 text-[12.5px] leading-[1.5] text-muted-foreground">{v.counts.ads} ad designs in {v.counts.sizes} sizes{v.counts.previews ? ` and ${v.counts.previews} mockups` : ""}. Made in-house from your own words. Nothing has been posted.</p>
      <div role="tablist" aria-label="Ad size" className="mt-3 flex flex-wrap gap-1.5">
        {SIZES.map(([k, label]) => <button key={k} type="button" role="tab" aria-selected={size === k} data-testid={`creative-size-${k}`} onClick={() => setSize(k)}
          className={`min-h-[36px] rounded-full border px-3 py-1.5 text-[12.5px] font-medium ${size === k ? "border-foreground bg-foreground text-background" : "border-border text-foreground/80 hover:border-foreground/30"}`}>{label}</button>)}
      </div>
      <ul data-testid="creative-ads" className="mt-3 grid min-w-0 gap-3 sm:grid-cols-3">{ads.map((i) => tile(i, `Design ${i.n}: ${i.name}`, i.hook))}</ul>
      {rest.length > 0 && <>
        <p className="mt-4 text-[13px] font-medium">Mockups{v.counts.carousel || v.counts.thumbnail ? " and extras" : ""}</p>
        <ul data-testid="creative-mockups" className="mt-2 grid min-w-0 gap-3 sm:grid-cols-2">{rest.map((i) => tile(i, i.name))}</ul>
      </>}
      <div className="mt-4 border-t border-border/70 pt-3">
        <p className="text-[12.5px] font-medium">Editable files (PowerPoint and a matching PDF)</p>
        <ul data-testid="creative-docs" className="mt-1.5 grid gap-1.5">
          {v.docs.map((d) => <li key={d.base} className="flex flex-wrap items-center justify-between gap-2 text-[12.5px]">
            <span>{d.label} · {d.pages} {d.pages === 1 ? "page" : "pages"}</span>
            <span className="flex flex-wrap gap-1.5"><a href={url(d.pptx)} download className={btn}><Download size={13} />PowerPoint</a><a href={url(d.pdf)} download className={btn}><Download size={13} />PDF</a></span>
          </li>)}
        </ul>
      </div>
    </section>
  );
}
