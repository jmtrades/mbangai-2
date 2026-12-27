/* Creative set (upgrade round C): several ad designs, each in three sizes, plus mockups, drawn in-house from the member's own words.
   Every picture is a PNG the member can download; each size also comes as a PowerPoint with a matching PDF, and one zip holds it all.
   The files are the member's own: the address only works while they are signed in as themselves. */
import * as React from "react";
import { Download, Loader2 } from "lucide-react";
import { ASK_API } from "@/lib/brand";
import { api, send } from "@/lib/api";
import { CtaLink } from "@/components/CtaLink";

interface Item { file: string; w: number; h: number; kind: "ad" | "mockup" | "carousel" | "thumbnail"; n?: number; name: string; hook?: string; size?: string; size_name?: string; pixels?: string }
interface Doc { base: string; label: string; pptx: string; pdf: string; pages: number }
interface SetView { review?: string; id: string; title: string; items: Item[]; docs: Doc[]; zip: string; counts: { ads: number; sizes: number; previews: number; carousel: number; thumbnail: number }; cta_url?: string; cta_label?: string }

const SIZES: [string, string][] = [["feed", "Feed 4:5"], ["story", "Story 9:16"], ["square", "Square 1:1"]];
const btn = "inline-flex min-h-[36px] items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium text-foreground/85 transition hover:border-foreground/30 hover:text-foreground";

/* The member's saved sets (Brand kit page). Nothing is shown until they have one. */
export function CreativeSets({ client }: { client: string }) {
  return <ClientGallery key={client} client={client} />;
}

function ClientGallery({ client }: { client: string }) {
  const [sets, setSets] = React.useState<{ id: string; title: string; created: number; counts: SetView["counts"] }[] | null>(null);
  const [open, setOpen] = React.useState("");
  const [revision, reload] = React.useReducer((n: number) => n + 1, 0);
  const [error, setError] = React.useState("");
  React.useEffect(() => {
    let live = true;
    api<{ sets: NonNullable<typeof sets> }>(`${ASK_API}/creative-sets?client=${encodeURIComponent(client)}`)
      .then((r) => { if (live) { setSets(r.sets); setError(""); } })
      .catch(() => { if (live) setError("Couldn’t load your saved designs."); });
    return () => { live = false; };
  }, [client, revision]);
  const remove = async (id: string) => {
    if (!window.confirm("Delete this creative set and its files? This can't be undone.")) return;
    try {
      await send("DELETE", `${ASK_API}/creative-sets/${id}`);
      if (open === id) setOpen("");
      reload();
    } catch {
      setError("Couldn’t confirm the deletion. Refresh the list to check.");
    }
  };
  if (error) return <p role="alert" className="mt-4 text-sm">{error} <button type="button" className={btn} onClick={reload}>Refresh list</button></p>;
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

function Preview({ src, label, item }: { src: string; label: string; item: Item }) {
  const [failed, setFailed] = React.useState(false);
  const [attempt, retry] = React.useReducer((n: number) => n + 1, 0);
  if (failed) return (
    <div className="grid min-h-32 place-content-center justify-items-center gap-3 rounded-md bg-background p-3 text-center text-sm">
      <p role="status">Couldn’t load this preview.</p>
      <button type="button" className={btn} onClick={() => { retry(); setFailed(false); }}>Retry preview</button>
    </div>
  );
  return (
    <a href={src} target="_blank" rel="noopener" className="block">
      <img src={attempt ? `${src}?retry=${attempt}` : src} onError={() => setFailed(true)}
        alt={label} loading={attempt ? "eager" : "lazy"} width={item.w} height={item.h}
        className="block h-auto w-full rounded-[6px] border border-border/60 bg-background" />
    </a>
  );
}

export function CreativeSet({ id }: { id: string }) {
  return <SetContents key={id} id={id} />;
}

function SetContents({ id }: { id: string }) {
  const [revision, reload] = React.useReducer((n: number) => n + 1, 0);
  const base = `${ASK_API}/creative-sets/${id}`;
  const [v, setV] = React.useState<SetView | null>(null);
  const [err, setErr] = React.useState("");
  const [size, setSize] = React.useState("feed");
  React.useEffect(() => {
    let live = true;
    api<SetView>(base).then((r) => { if (live) setV(r); }).catch(() => { if (live) setErr("This creative set isn't available. It may have been deleted."); });
    return () => { live = false; };
  }, [base, revision]);
  const url = (f: string) => `${base}/file/${f}`;
  if (err) return <p role="alert" data-testid="creative-set-error" className="rounded-[10px] border border-border bg-card p-3 text-[13px]">{err} <button type="button" className={btn} onClick={() => { setErr(""); reload(); }}>Retry</button></p>;
  if (!v) return <p className="inline-flex items-center gap-2 text-[13px] text-muted-foreground"><Loader2 size={14} className="animate-spin" />Loading your creatives…</p>;
  const ads = v.items.filter((i) => i.kind === "ad" && i.size === size);
  const rest = v.items.filter((i) => i.kind !== "ad");
  const tile = (i: Item, label: string, sub?: string) => (
    <li key={i.file} data-testid="creative-item" className="min-w-0 rounded-[10px] border border-border p-2.5">
      <Preview src={url(i.file)} label={sub ? `${label}: ${sub}` : label} item={i} />
      <p className="mt-2 text-[13px] font-medium">{label}</p>
      {sub ? <p className="text-[12px] leading-[1.45] text-muted-foreground">{sub}</p> : null}
      <a href={url(i.file)} download="ad-creative.png" className={`${btn} mt-2`}><Download size={13} />PNG{i.pixels ? ` · ${i.pixels}` : ""}</a>
      {i.kind === "ad" || i.kind === "carousel" || i.kind === "mockup" ? <CtaLink label={v.cta_label || "Open destination"} url={v.cta_url} compact /> : null}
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
