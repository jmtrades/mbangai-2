import * as React from "react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { Button } from "@/components/ui";

export type Direction = Partial<Record<"angle" | "reason" | "hook" | "scene" | "cta" | "pattern", string>> & { text?: boolean };
type Plan = {
  market: string;
  angles: { id: string; label: string; reason: string; shot: string }[];
  references: { title: string; url?: string; pattern: string }[];
  sources: { source: string; status: string }[];
};

export function AdDirection({ client, value, onChange, video }: {
  client: string; value: Direction; onChange: (d: Direction) => void; video: boolean;
}) {
  const [plan, setPlan] = React.useState<Plan>();
  const [market, setMarket] = React.useState("");
  const [country, setCountry] = React.useState("GB");
  const [sample, setSample] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [status, setStatus] = React.useState("");
  const request = React.useRef(0);
  const load = React.useCallback(async (query: string, code: string) => {
    const current = ++request.current;
    setBusy(true); setStatus("");
    try {
      const data = await api<Plan>(`${ASK_API}/creatives/direction`, { for_client: client || null, market: query, country: code });
      if (current !== request.current) return;
      setPlan(data);
      if (!query) setMarket((previous) => previous || data.market.slice(0, 80));
      if (query && !data.references.length) setStatus("No matching public examples came back. You can still use the saved brief.");
    } catch {
      if (current === request.current) setStatus("Couldn’t load references. You can still enter your own direction.");
    } finally { if (current === request.current) setBusy(false); }
  }, [client]);
  React.useEffect(() => {
    void load("", "GB");
    return () => { request.current++; };
  }, [load]);
  const study = async () => {
    const current = ++request.current;
    setBusy(true); setStatus("");
    try {
      const data = await api<{pattern: string}>(`${ASK_API}/creatives/direction`, { for_client: client || null, sample });
      if (current === request.current) { setSample(""); onChange({ pattern: data.pattern }); }
    } catch {
      if (current === request.current) setStatus("Couldn’t classify this example. Paste a complete ad with a hook and body.");
    } finally { if (current === request.current) setBusy(false); }
  };
  const input = "mt-1 w-full min-w-0 rounded-md border bg-transparent px-2 py-2 text-[13px]";
  return <fieldset className="min-w-0 rounded-lg border p-3">
    <legend className="px-1 text-sm font-semibold">What will make this buyer act?</legend>
    <p className="mb-2 text-muted-foreground">Choose one reason per ad. Show it in the buyer’s world.</p>
    {!!plan?.angles.length && <div className="mb-3 flex flex-wrap gap-2">
      {plan.angles.map((a) => <button type="button" key={a.id} aria-pressed={value.angle === a.id}
        className="rounded-md border px-3 py-2 aria-pressed:bg-foreground aria-pressed:text-background"
        onClick={() => onChange({ ...value, angle: a.id, reason: a.reason })}>{a.label}</button>)}
    </div>}
    {!video && <label className="mb-3 flex items-center gap-2">
      <input type="checkbox" checked={value.text === false} onChange={e => onChange({ ...value, text: !e.target.checked })} />
      Keep the image text-free
    </label>}
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
      <label>Hook<input className={input} maxLength={90} disabled={!video && value.text === false} placeholder="One opening line"
        value={value.hook ?? ""} onChange={(e) => onChange({ ...value, hook: e.target.value })} /></label>
      <label>Reason to buy<input className={input} maxLength={160} placeholder="A benefit you can show"
        value={value.reason ?? ""} onChange={(e) => onChange({ ...value, reason: e.target.value })} /></label>
      <label>{video ? "Opening shot" : "Scene"}<textarea className={input} rows={2} maxLength={165}
        placeholder="What can someone see that makes the reason believable?"
        value={value.scene ?? ""} onChange={(e) => onChange({ ...value, scene: e.target.value })} /></label>
      <label>One next step<input className={input} maxLength={48} disabled={!video && value.text === false} placeholder="What to do next"
        value={value.cta ?? ""} onChange={(e) => onChange({ ...value, cta: e.target.value })} /></label>
    </div>
    {plan?.angles.find((a) => a.id === value.angle)?.shot && <p className="mt-2">{plan.angles.find((a) => a.id === value.angle)?.shot}</p>}
    <details className="mt-3 border-t pt-2">
      <summary className="cursor-pointer font-medium">Find public ad references {plan?.references.length ? `(${plan.references.length})` : ""}</summary>
      <p className="mt-2 text-muted-foreground">Search with a public market category. Reading external pages may use workspace credits. Ad longevity and placement don’t establish sales results.</p>
      <div className="my-2 flex flex-wrap items-center gap-2">
        <input aria-label="Public market category" className="min-w-0 grow basis-full rounded border p-2 sm:basis-48" placeholder="Market category"
          maxLength={80} value={market} onChange={(e) => setMarket(e.target.value)} />
        <select aria-label="Market country" className="rounded border p-2" value={country} onChange={(e) => setCountry(e.target.value)}>
          {["GB", "US", "CA", "AU", "NZ", "IE", "ZA", "FR", "DE", "IN"].map((c) => <option key={c}>{c}</option>)}
        </select>
        <Button size="sm" disabled={busy || !market.trim()} onClick={() => { onChange({ ...value, pattern: "" }); void load(market.trim(), country); }}>
          {busy ? "Checking…" : "Find references"}</Button>
      </div>
      <div className="mb-3 flex flex-wrap gap-3">
        <a className="underline" target="_blank" rel="noreferrer"
          href={`https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=${country}&q=${encodeURIComponent(market)}`}>Open Meta Ad Library</a>
        <a className="underline" target="_blank" rel="noreferrer"
          href={`https://ads.tiktok.com/business/creativecenter/inspiration/topads/pc/en?period=30&region=${country}`}>Open TikTok Creative Center</a>
      </div>
      <label>Study an ad you found<textarea rows={2} maxLength={4000} className={input}
        placeholder="Paste public ad copy. Only its structure goes into the creative brief."
        value={sample} onChange={(e) => setSample(e.target.value)} /></label>
      <Button size="sm" variant="ghost" disabled={busy || sample.trim().split(/\s+/).length < 5} onClick={() => void study()}>Use this ad’s structure</Button>
      {status && <p role="status">{status}</p>}
      {plan?.references.map((r, i) => <div key={i} className="mt-2 flex flex-wrap items-center justify-between gap-2">
        <span>{r.url && /^https?:\/\//i.test(r.url) ? <a className="underline" target="_blank" rel="noreferrer" href={r.url}>{r.title}</a> : r.title} · {r.pattern}</span>
        <Button size="sm" variant="ghost" onClick={() => onChange({ ...value, pattern: value.pattern === r.pattern ? "" : r.pattern })}>
          {value.pattern === r.pattern ? "Remove structure" : "Use structure"}</Button>
      </div>)}
      {!!plan?.sources.length && <p className="mt-2 text-muted-foreground">{plan.sources.map((s) => s.source + " · " + s.status).join(" / ")}</p>}
    </details>
    {value.pattern && <p className="mt-2">Selected structure · {value.pattern}</p>}
  </fieldset>;
}
