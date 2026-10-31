import * as React from "react";
import { Download, ExternalLink, Globe, Inbox } from "lucide-react";
import { cn } from "@/lib/utils";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";

export interface SitePage { key: string; label: string; url: string }
export interface Site { slug: string; kind: string; title: string; brand?: string; url: string; pages: SitePage[]; zip: string; submissions?: number }
interface Sub { page: string; fields: Record<string, string>; at: number }

/** Live, scaled preview of one built page. The page itself runs no scripts; the frame is display-only. */
export function PageThumb({ url, label, className }: { url: string; label: string; className?: string }) {
  return (
    <div className={cn("relative overflow-hidden rounded-[10px] border border-border bg-background", className)}>
      <iframe title={label} src={url} loading="lazy" tabIndex={-1} aria-hidden="true" sandbox=""
        className="pointer-events-none absolute top-0 left-0 h-[300%] w-[300%] origin-top-left scale-[0.3333] border-0" />
    </div>
  );
}

/** The chat card for a built funnel: page previews, open each live, see form entries, download the HTML. */
export function SiteCard({ site, label }: { site: Site; label?: string }) {
  const [sel, setSel] = React.useState(0);
  const [subs, setSubs] = React.useState<Sub[] | null>(null);
  const page = site.pages[sel] ?? site.pages[0];
  const [count, setCount] = React.useState<number | null>(typeof site.submissions === "number" ? site.submissions : null);
  const fetchSubs = React.useCallback(() => api<{ submissions: Sub[] }>(`${ASK_API}/sites/${site.slug}/submissions`).then((r) => { setCount(r.submissions.length); return r.submissions; }), [site.slug]);
  const loadSubs = () => (subs !== null ? setSubs(null) : fetchSubs().then(setSubs).catch(() => setSubs([])));
  React.useEffect(() => {   // live count: refresh when the owner comes back from testing the form in the other tab
    const on = () => { if (document.visibilityState === "visible") fetchSubs().then((l) => setSubs((cur) => (cur === null ? cur : l))).catch(() => undefined); };
    on(); window.addEventListener("focus", on); document.addEventListener("visibilitychange", on);
    return () => { window.removeEventListener("focus", on); document.removeEventListener("visibilitychange", on); };
  }, [fetchSubs]);
  return (
    <div className="mt-3 overflow-hidden rounded-[14px] border border-border bg-card">
      <div className="flex flex-wrap items-center justify-between gap-2 px-5 pt-4">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase"><Globe size={12} /> {site.kind === "webinar" ? "Webinar funnel" : "VSL funnel"} · built · {site.pages.length} pages</p>
          <p className="mt-0.5 truncate text-[15px] font-medium">{site.title}</p>
        </div>
        <a href={site.zip} className="inline-flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 text-[12.5px] font-medium hover:bg-muted"><Download size={13} /> HTML (.zip)</a>
      </div>
      <div className="mt-3 flex gap-1.5 overflow-x-auto px-5">
        {site.pages.map((p, i) => (
          <button key={p.key} onClick={() => setSel(i)} className={cn("shrink-0 rounded-full border px-3 py-1 text-[12px]", i === sel ? "border-foreground bg-foreground text-background" : "border-border text-muted-foreground hover:text-foreground")}>{p.label}</button>
        ))}
      </div>
      <div className="grid gap-3 px-5 pt-3 pb-4 sm:grid-cols-[1fr_120px]">
        <a href={page.url} target="_blank" rel="noreferrer" className="group block"><PageThumb url={page.url} label={page.label} className="aspect-[16/10] transition group-hover:border-foreground/40" /></a>
        <a href={page.url} target="_blank" rel="noreferrer" className="hidden sm:block"><PageThumb url={page.url} label={`${page.label} on a phone`} className="aspect-[9/19] w-[120px]" /></a>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border/70 px-5 py-3 text-[12.5px]">
        <a href={page.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium underline decoration-rule underline-offset-2 hover:text-signal"><ExternalLink size={12} /> Open {page.label.toLowerCase()}</a>
        <button onClick={loadSubs} className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground"><Inbox size={12} /> Form entries{count !== null ? ` (${count})` : ""}</button>
        <span className="text-[11.5px] text-muted-foreground">{label ?? "Preview, not live. Entries stay in your workspace; nothing is emailed."}</span>
      </div>
      {subs !== null && (
        <div className="border-t border-border/70 px-5 py-3 text-[12.5px]">
          {subs.length === 0 ? <p className="text-muted-foreground">No entries yet. Open the page and fill the form to test it.</p> :
            <ul className="grid gap-1.5">{subs.slice(0, 8).map((s, i) => <li key={i} className="rounded-[8px] bg-background px-3 py-2"><span className="font-medium">{s.fields.name || s.fields.email || "Entry"}</span> <span className="text-muted-foreground">· {s.page} · {new Date(s.at * 1000).toLocaleString()}</span></li>)}</ul>}
        </div>
      )}
    </div>
  );
}
