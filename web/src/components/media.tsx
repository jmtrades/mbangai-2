/* Visual layer (Higgsfield-generated stills and loops, see docs/MEDIA.md). Everything here is decorative:
 * lazy-loaded, muted, never autoplays for people who ask for reduced motion, and never shows a person or real data. */
import * as React from "react";
import { cn } from "@/lib/utils";

const BASE = `${import.meta.env.BASE_URL}media/`;
export const mediaUrl = (f: string) => BASE + f;

export function useReducedMotion() {
  const q = typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  const [r, set] = React.useState(() => !!q?.matches);
  React.useEffect(() => { if (!q) return; const on = () => set(q.matches); q.addEventListener?.("change", on); return () => q.removeEventListener?.("change", on); }, [q]);
  return r;
}

/** A still as <picture>: AVIF first, WebP fallback. Lazy unless `eager`. Empty alt = decorative. */
export function Still({ name, alt = "", className, imgClassName, imgStyle, eager, width, height }: { name: string; alt?: string; className?: string; imgClassName?: string; imgStyle?: React.CSSProperties; eager?: boolean; width?: number; height?: number }) {
  return (
    <picture className={cn("block h-full w-full", className)}>
      <source srcSet={mediaUrl(`${name}.avif`)} type="image/avif" />
      <img src={mediaUrl(`${name}.webp`)} alt={alt} aria-hidden={alt ? undefined : true} loading={eager ? "eager" : "lazy"} decoding="async" width={width} height={height} style={imgStyle} className={cn("block h-full w-full object-cover", imgClassName)} />
    </picture>
  );
}

/** A silent ambient loop. Loads only when scrolled into view; reduced motion (or no autoplay) shows the poster still instead. */
export function Loop({ name, poster, className, label }: { name: string; poster: string; className?: string; label?: string }) {
  const reduced = useReducedMotion();
  const ref = React.useRef<HTMLVideoElement>(null);
  const [near, setNear] = React.useState(false);
  React.useEffect(() => {
    const el = ref.current; if (!el || reduced) return;
    if (!("IntersectionObserver" in window)) { setNear(true); return; }
    const io = new IntersectionObserver((es) => { for (const e of es) { if (e.isIntersecting) { setNear(true); el.play().catch(() => null); } else el.pause(); } }, { rootMargin: "200px" });
    io.observe(el); return () => io.disconnect();
  }, [reduced]);
  React.useEffect(() => { const el = ref.current; if (near && el) { el.load(); el.play().catch(() => null); } }, [near]);
  if (reduced) return <Still name={poster} alt={label ?? ""} className={className} />;
  return (
    <video ref={ref} className={cn("block h-full w-full object-cover", className)} muted loop playsInline preload="none"
      poster={mediaUrl(`${poster}.webp`)} aria-label={label} aria-hidden={label ? undefined : true} tabIndex={-1} disablePictureInPicture>
      {near && <source src={mediaUrl(`${name}.webm`)} type="video/webm" />}
      {near && <source src={mediaUrl(`${name}.mp4`)} type="video/mp4" />}
    </video>
  );
}

/** The product tour (captions burned in; the VTT track is the accessible copy): real screens from the pitch demo workspace (fictional data), with controls. Never autoplays. */
export function Tour({ className }: { className?: string }) {
  return (
    <video className={cn("block w-full rounded-[12px] bg-[var(--color-bg-secondary)] ring-1 ring-border", className)} controls preload="none" playsInline
      poster={mediaUrl("tour-poster.webp")} aria-label="Product tour, recorded in the pitch demo workspace with fictional data">
      <source src={mediaUrl("tour.mp4")} type="video/mp4" />
      <track kind="captions" src={mediaUrl("tour.vtt")} srcLang="en" label="English" />
    </video>
  );
}

const STEPS = [
  { loop: "onb-profile", title: "Tell us about the business", body: "Niche, offer, goal and the hours you have. The plan is built from this, nothing else." },
  { loop: "onb-week", title: "Get your 30/60/90-day plan", body: "A 30/60/90-day plan, and the numbers to track each week." },
  { loop: "onb-review", title: "Send work for review", body: "Paste an ad, a page or a script. It's scored against your rules, with the fixes that matter most." },
];
/** Three-step onboarding strip with quiet light loops. Dismissible (remembered on this device). */
export function OnboardingSteps({ storageKey = "onb-steps-hidden" }: { storageKey?: string }) {
  const [hidden, setHidden] = React.useState(() => { try { return localStorage.getItem(storageKey) === "1"; } catch { return false; } });
  if (hidden) return null;
  return (
    <section aria-label="How onboarding works" className="border-l-2 border-rule pl-4 mb-5 py-3">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="text-[13px] font-semibold tracking-[-0.01em]">How it works</h2>
        <button type="button" className="text-[12px] text-muted-foreground underline underline-offset-2 hover:text-foreground" onClick={() => { setHidden(true); try { localStorage.setItem(storageKey, "1"); } catch { /* private mode */ } }}>Hide</button>
      </div>
      <ol className="grid gap-3 md:grid-cols-3">
        {STEPS.map((s, i) => (
          <li key={s.loop} className="min-w-0">
            <div className="aspect-[16/9] overflow-hidden rounded-[12px] bg-[var(--color-bg-secondary)]"><Loop name={s.loop} poster={s.loop} /></div>
            <p className="mt-2.5 text-[11.5px] font-medium text-muted-foreground tabular-nums">Step {i + 1}</p>
            <h3 className="text-[13.5px] font-semibold tracking-[-0.01em]">{s.title}</h3>
            <p className="mt-0.5 text-[12.5px] leading-[1.5] text-muted-foreground">{s.body}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** Abstract coach mark (sculptural object, not a person). */
export function CoachMark({ size = 28, className }: { size?: number; className?: string }) {
  return <span className={cn("inline-block shrink-0 overflow-hidden rounded-full ring-1 ring-border", className)} style={{ width: size, height: size }}><Still name="coach-mark" eager width={size} height={size} /></span>;
}

/** Labelled AI coach strip: abstract mark only (never a person likeness). Book-a-real-call is a separate CTA. */
export function AiCoachCall({
  onAsk, onBook, className,
}: { onAsk?: () => void; onBook?: () => void; className?: string }) {
  return (
    <aside aria-label="AI coach" className={cn("flex flex-wrap items-center gap-3 rounded-[16px] border border-border bg-card px-4 py-3", className)}>
      <CoachMark size={40} />
      <div className="min-w-0 grow basis-40">
        <p className="text-[13.5px] font-medium tracking-[-0.01em]">Coach <span className="ml-1 rounded-md bg-muted px-1.5 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide text-muted-foreground">AI</span></p>
        <p className="text-[12px] leading-[1.4] text-muted-foreground">Not a real person. It answers from your own material in about a minute.</p>
      </div>
      <div className="flex flex-wrap gap-2">
        {onAsk && <button type="button" onClick={onAsk} className="rounded-full bg-foreground px-3.5 py-1.5 text-[12.5px] font-medium text-background">Ask the AI coach</button>}
        {onBook && <button type="button" onClick={onBook} className="rounded-full border border-border bg-background px-3.5 py-1.5 text-[12.5px] font-medium">Book a real call</button>}
      </div>
    </aside>
  );
}


const ADS = [
  { img: "ad-fitness", niche: "Fitness coach", headline: "Strong in 12 weeks, training at home", sub: "Three short sessions a week. A plan built around your schedule.", cta: "Book a free call" },
  { img: "ad-workshop", niche: "Business workshop", headline: "Plan your first 90 days in one afternoon", sub: "A live, hands-on workshop. Leave with a written plan.", cta: "Save a seat" },
  { img: "ad-cafe", niche: "Local café", headline: "Your new morning stop", sub: "Slow coffee, fresh bakes, two minutes from the station.", cta: "Get directions" },
];
export const EXAMPLE_AD_COPY: Record<string, string> = Object.fromEntries(ADS.map((a) => [a.img, `(Example creative, fictional business) ${a.headline}. ${a.sub} ${a.cta}.`]));
/** Example creatives for the ad-review area: fictional businesses, photography with HTML copy over it (no baked-in text). */
export function ExampleCreatives({ onUse }: { onUse?: (copy: string) => void }) {
  return (
    <section aria-label="Example creatives" className="border-l-2 border-rule pl-4 py-3">
      <header className="mb-4 grid gap-0.5">
        <h2 className="text-[14px] font-semibold tracking-[-0.01em]">Example creatives</h2>
        <p className="text-[12px] text-muted-foreground">Fictional businesses, made to practise on. Look at how each one leads with one clear promise and one action.</p>
      </header>
      <ul className="grid gap-4 sm:grid-cols-3">
        {ADS.map((a) => (
          <li key={a.img} className="min-w-0">
            <figure className="overflow-hidden rounded-[12px] bg-card">
              <div className="relative aspect-[4/5]">
                <Still name={a.img} alt={`Example creative for a fictional ${a.niche.toLowerCase()}`} />
                <span className="absolute top-2 left-2 inline-flex h-5 items-center rounded-md bg-card px-1.5 text-[10.5px] font-semibold tracking-wide text-foreground uppercase ring-1 ring-border">Example creative</span>
              </div>
              <figcaption className="border-t border-border p-3">
                <p className="text-[11px] text-muted-foreground">{a.niche} · fictional</p>
                <p className="text-[13.5px] leading-[1.3] font-semibold tracking-[-0.01em]">{a.headline}</p>
                <p className="mt-1 text-[11.5px] leading-[1.4] text-muted-foreground">{a.sub}</p>
                {onUse
                  ? <button type="button" className="mt-2 inline-flex h-6 items-center rounded-[8px] bg-foreground px-2 text-[11px] font-medium text-background" onClick={() => onUse(EXAMPLE_AD_COPY[a.img])}>{a.cta}</button>
                  : <a href="#/agent" className="mt-2 inline-flex h-6 items-center rounded-[8px] bg-foreground px-2 text-[11px] font-medium text-background">{a.cta}</a>}
              </figcaption>
            </figure>
            {onUse && <button type="button" className="mt-2 text-[12px] text-muted-foreground underline underline-offset-2 hover:text-foreground" onClick={() => onUse(EXAMPLE_AD_COPY[a.img])}>Review this example</button>}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Quiet header photograph per screen (slot list in docs/MEDIA.md). One switch hides them everywhere on this device. */
const BANNERS: Record<string, string> = {
  dayone: "banner-room", lab: "banner-room", command: "banner-tiers", leads: "banner-tiers", ads: "banner-tiers",
  chat: "banner-cards", coach: "banner-cards", coaching: "banner-cards", workers: "banner-cards",
  reviewer: "banner-draft", critique: "banner-draft", deck: "banner-draft", chain: "banner-draft", fulfilment: "banner-draft", diagnostic: "banner-draft",
  students: "banner-clock", accountability: "banner-clock", checkin: "banner-clock",
  sales: "banner-stage", calls: "banner-stage", webinar: "banner-stage",
  queue: "banner-inbox", actions: "banner-inbox", channels: "banner-inbox", studio: "banner-draft", scorecard: "banner-tiers",
};
const BANNER_KEY = "screen-banners-hidden";
/** Vertical focal point per banner so the subject stays in the thin strip. */
const FOCUS: Record<string, string> = { "banner-room": "50% 88%", "banner-tiers": "50% 75%", "banner-cards": "60% 42%", "banner-draft": "50% 72%",
  "banner-clock": "40% 62%", "banner-stage": "60% 68%", "banner-inbox": "60% 42%" };
export function ScreenBanner({ screen }: { screen: string }) {
  const [hidden, setHidden] = React.useState(() => { try { return localStorage.getItem(BANNER_KEY) === "1"; } catch { return false; } });
  const name = BANNERS[screen];
  if (!name || hidden) return null;
  return (
    <div className="relative mb-8 h-[112px] overflow-hidden rounded-[14px] bg-[var(--color-bg-secondary)] sm:h-[148px]">
      <Still key={name} name={name} imgStyle={{ objectPosition: FOCUS[name] ?? "50% 50%" }} />
      <button type="button" onClick={() => { setHidden(true); try { localStorage.setItem(BANNER_KEY, "1"); } catch { /* private mode */ } }}
        className="absolute top-2 right-2 inline-flex h-6 items-center rounded-[8px] bg-card px-2 text-[11px] text-muted-foreground ring-1 ring-border hover:text-foreground">Hide images</button>
    </div>
  );
}
