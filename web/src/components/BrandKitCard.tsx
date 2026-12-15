/* The brand kit, as shown in chat after it is built or changed: colour swatches, fonts, the files, and the way to the full page. */
interface KitCard {
  client?: string | null;
  kit?: { name?: string; colours?: Record<string, string>; fonts?: Record<string, string>; vibe?: string; niche?: string; tone?: string };
  assets?: { id: string; name: string; role_name?: string; url: string }[];
}

export function BrandKitCard({ c: raw }: { c: unknown }) {
  const c = (raw || {}) as KitCard;
  const k = c.kit || {};
  const cols = ["accent", "accent2", "ink", "paper"].map((x) => k.colours?.[x]).filter((x): x is string => !!x && /^#[0-9a-fA-F]{6}$/.test(x));
  const fonts = [k.fonts?.heading, k.fonts?.body].filter((x, i, a): x is string => !!x && a.indexOf(x) === i);
  return (
    <div data-testid="brand-kit-card" className="my-2 min-w-0 max-w-full rounded-[12px] border border-border p-3">
      <p className="text-[13px] font-medium">{c.client ? `Brand kit: ${c.client}` : k.name ? `Brand kit: ${k.name}` : "Your brand kit"}</p>
      {cols.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-2" aria-label="Brand colours">
          {cols.map((x) => <li key={x} className="flex items-center gap-1.5 text-[12px] text-muted-foreground"><span className="size-5 rounded-[5px] border border-border" style={{ backgroundColor: x }} aria-hidden />{x}</li>)}
        </ul>
      )}
      {(fonts.length > 0 || k.vibe) && <p className="mt-2 break-words text-[12.5px] text-muted-foreground">{[fonts.length ? `Fonts: ${fonts.join(" and ")}` : "", k.vibe ? `Feel: ${k.vibe}` : ""].filter(Boolean).join(" · ")}</p>}
      {k.niche && <p className="mt-1 break-words text-[12.5px] text-muted-foreground">Niche: {k.niche}</p>}
      {(c.assets?.length ?? 0) > 0 && (
        <ul className="mt-2 flex flex-wrap gap-2">
          {c.assets!.map((a) => <li key={a.id}><img src={a.url} alt={a.role_name || a.name} loading="lazy" className="size-14 rounded-[8px] border border-border bg-muted object-contain" /></li>)}
        </ul>
      )}
      <a href="#/brand" className="mt-2 inline-block text-[12.5px] underline">Open Brand kit</a>
    </div>
  );
}
