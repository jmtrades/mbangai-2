/* v6 (4 Dec 2026, Junior t913u/t914u): direction C "engraved metal": true black, platinum-gold metal on display type and the
   primary button only, the engraved dial in the hero, and the copy brief (t914ua0) with the founder's approved first-person hero.
   Public landing v3 (15 Nov 2026): autonomy-led copy, the full "everything it runs for you" inventory (items not live for
   everyone explain their requirements or appear in the roadmap), the one-AI team stack (roles only, no money figures) and an example day.
   Built on v2: Prerendered into door.html at build time (scripts/prerender-door.mjs) and hydrated, so the headline
   paints before any JavaScript runs. Section order (layout backbone kept from the reference study): hero with a working product
   visual, commitments strip, what it does (bento), who it's for, how it works (4-step walkthrough), why it's different (3 rows),
   price, fit, FAQ, final call to action, plus a mobile sticky call to action.
   Rules: no testimonials, logos, user counts, income or results claims, invented stats or urgency; every visual with sample data
   says "Example"; the avatar is always labelled as an AI avatar and never speaks as a person; no outside vendor names;
   the product is `${PRODUCT_BRAND}`, an AI assistant, not a person. Render-safe: nothing here reads window during render. */
import * as React from "react";
import { CONTACT_EMAIL, FOUNDER_HERO, PRODUCT_BRAND } from "@/lib/brand";
import "./landing.css";
import avatarLoop from "./media/avatar-loop.mp4";
import avatarPoster from "./media/avatar-poster.webp";
import dialArt from "./media/dial.svg";

const cx = (...a: (string | false | undefined | null)[]) => a.filter(Boolean).join(" ");
const INK = "bg-[#030303] text-white";   // v6: one true-black canvas; sections are separated by hairlines, not by alternating paper
const WRAP = "mx-auto w-full max-w-[1200px] px-5 sm:px-8";
const reduced = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/* ------------------------------------------------------------------ small pieces */
function CtaLink({ href, children, kind = "solid", className, id, onClick, tabIndex }: { href: string; children: React.ReactNode; kind?: "solid" | "ghost" | "ink"; className?: string; id?: string; onClick?: (e: React.MouseEvent) => void; tabIndex?: number }) {
  return (
    <a id={id} href={href} onClick={onClick} tabIndex={tabIndex} className={cx(
      "inline-flex h-12 items-center justify-center gap-2 rounded-[8px] px-6 text-[13px] font-bold uppercase tracking-[0.16em] transition-[background-color,transform] duration-200 active:scale-[0.98] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#d4c29a]",
      kind === "solid" && "metal-fill",
      kind === "ghost" && "bg-white/[0.03] text-white ring-1 ring-inset ring-white/[0.14] hover:bg-white/[0.07]",
      kind === "ink" && "bg-[#ebe6da] text-[#030303] hover:bg-[#d6d0c4]",
      className)}>{children}</a>
  );
}
/* P0 (17 Nov): one-click "Continue with Google" is the primary sign-up whenever the server has a Google client (GET /api/signup/mail
   -> google: true). Prerendered HTML shows the email CTA; it swaps after load. Google off -> the email path only, as before. */
export const GOOGLE_SIGNUP_HREF = "/api/auth/google/start?intent=signup";
let googleOnce: Promise<boolean> | null = null;
function useGoogleOn() {
  const [on, setOn] = React.useState(false);
  React.useEffect(() => {
    googleOnce ??= fetch("/api/signup/mail", { credentials: "same-origin" }).then((r) => r.json()).then((j) => !!(j && j.google)).catch(() => false);
    let live = true; googleOnce.then((v) => { if (live) setOn(v); }); return () => { live = false; };
  }, []);
  return on;
}
const GoogleG = () => <svg aria-hidden="true" width="18" height="18" viewBox="0 0 48 48" className="shrink-0"><path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z"/><path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/><path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z"/><path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z"/></svg>;
function StartCta({ className, id, tabIndex, label = "Become a member", center, compact }: { className?: string; id?: string; tabIndex?: number; label?: string; center?: boolean; compact?: boolean }) {
  const google = useGoogleOn();
  if (!google) return <CtaLink id={id} href="#/signup" className={className} tabIndex={tabIndex}>{label} <Arrow /></CtaLink>;
  return (
    <span className={cx("grid gap-2", center && "justify-items-center text-center")} data-google-signup="">
      <CtaLink id={id} href={GOOGLE_SIGNUP_HREF} className={cx("!bg-white !text-[#1f1f1f] ring-1 ring-black/15 hover:!bg-[#f4f4f4]", className)} tabIndex={tabIndex}><GoogleG /> Continue with Google</CtaLink>
      {compact ? <span className="max-w-[26rem] text-[11.5px] leading-tight text-[#9c9587]">
        $297 a month or $2,497 a year. By continuing you agree to the <a className="tap-pad underline underline-offset-2" href="/terms" target="_blank" rel="noopener" tabIndex={tabIndex}>terms</a>, <a className="tap-pad underline underline-offset-2" href="/privacy" target="_blank" rel="noopener" tabIndex={tabIndex}>privacy policy</a> and <a className="tap-pad underline underline-offset-2" href="/ai-disclaimer" target="_blank" rel="noopener" tabIndex={tabIndex}>AI disclaimer</a>.
      </span> : <span className="max-w-[26rem] text-[12px] leading-snug text-[#9c9587]">
        Membership is $297 a month or $2,497 a year. By continuing with Google you agree to the <a className="tap-pad underline underline-offset-2" href="/terms" target="_blank" rel="noopener" tabIndex={tabIndex}>terms</a> and <a className="tap-pad underline underline-offset-2" href="/privacy" target="_blank" rel="noopener" tabIndex={tabIndex}>privacy policy</a>, and confirm you've read the <a className="tap-pad underline underline-offset-2" href="/ai-disclaimer" target="_blank" rel="noopener" tabIndex={tabIndex}>AI disclaimer</a>. Or <a className="tap-pad underline underline-offset-2" href="#/signup" tabIndex={tabIndex}>sign up with your email</a>.
      </span>}
    </span>
  );
}
const Arrow = () => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8h9M8.5 4.5 12 8l-3.5 3.5" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" /></svg>;
const Example = ({ dark, className }: { dark?: boolean; className?: string }) => (
  <span className={cx("inline-flex items-center rounded-full px-2 py-[3px] text-[10.5px] font-semibold uppercase leading-none tracking-[0.08em]",
    dark ? "bg-white/10 text-white/80" : "bg-[#1c1910] text-[#d4c29a] ring-1 ring-[#3d3628]", className)}>Example</span>
);
const Tick = ({ className }: { className?: string }) => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className={cx("shrink-0", className)}><circle cx="8" cy="8" r="8" fill="currentColor" opacity=".14" /><path d="M4.8 8.2l2.1 2.1 4.3-4.6" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>;
const Dash = ({ className }: { className?: string }) => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className={cx("shrink-0", className)}><circle cx="8" cy="8" r="8" fill="currentColor" opacity=".14" /><path d="M5.5 5.5l5 5M10.5 5.5l-5 5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>;
const Eyebrow = ({ children, dark }: { children: React.ReactNode; dark?: boolean }) => (
  <p className={cx("inline-flex items-center gap-2 font-mono text-[11px] font-medium uppercase tracking-[0.08em] sm:text-[12px]", dark ? "text-[#9c9587]" : "text-[#948d80]")}><span aria-hidden="true" className="h-1.5 w-1.5 rounded-[2px] bg-[#d4c29a]" />{children}</p>
);
/* Two-tone section heading: a statement, then a quieter supporting clause in the same sentence. */
function H2({ id, lead, rest, dark, className }: { id: string; lead: string; rest?: string; dark?: boolean; className?: string }) {
  return (
    <h2 id={id} className={cx("font-display text-balance text-[28px] leading-[1.1] sm:text-[40px] lg:text-[46px]", dark ? "text-white" : "text-[#ebe6da]", className)}>
      {lead}{rest ? <> <span className="metal-text">{rest}</span></> : null}
    </h2>
  );
}

/* The labelled AI avatar: a muted loop that only loads after the page is ready and only plays while on screen. Reduced motion: a still. */
function Avatar({ size, className, still }: { size: number; className?: string; still?: boolean }) {
  const ref = React.useRef<HTMLVideoElement>(null);
  React.useEffect(() => {
    const v = ref.current; if (!v || still || reduced() || !("IntersectionObserver" in window)) return;
    let io: IntersectionObserver | undefined;
    const start = () => {
      io = new IntersectionObserver(([e]) => {
        if (!e.isIntersecting) { v.pause(); return; }
        if (!v.hasAttribute("src")) v.src = avatarLoop;
        v.play().catch(() => {});
      });
      io.observe(v);
    };
    const t = window.setTimeout(start, 1200);   // after first paint and hydration, so it never competes with the headline
    return () => { window.clearTimeout(t); io?.disconnect(); };
  }, [still]);
  return (
    <span className={cx("relative block shrink-0 overflow-hidden rounded-full bg-[#18181b] ring-1 ring-white/15", className)} style={{ width: size, height: size }}>
      <video ref={ref} poster={avatarPoster} muted loop playsInline preload="none" aria-hidden="true" tabIndex={-1} width={size} height={size}
        className="h-full w-full scale-[1.04] object-cover" />
    </span>
  );
}
const AvatarLabel = ({ className }: { className?: string }) => (
  <span className={cx("inline-flex items-center gap-1.5 rounded-full bg-[#ebe6da] px-2 py-[3px] text-[11px] font-medium leading-none text-[#030303] ring-1 ring-white/15", className)}>
    <span className="h-1.5 w-1.5 rounded-full bg-[#8ccf9f]" aria-hidden="true" />AI avatar
  </span>
);

/* ------------------------------------------------------------------ the product visual (rebuilt from the app's own components)
   Tokens are the app's (index.css): warm paper workspace, dark sidebar, signal orange. Chips mirror components/sources.tsx
   (dashed "Programme library" chip with a ref), the approval card mirrors components/ExecCards.tsx ("Ready for your approval",
   "This spends money"), the cost line mirrors components/CostConfirmCard.tsx. All text is sample content. */
const ANSWER = "On it. I'll write the hook, build the registration page, write four show-up value emails and three ad angles, then queue anything that sends or spends for your yes. The hook first: lead with the cost of waiting.";
const HOOK = "“How new coaches are signing their first high-ticket client from one webinar a week.”";
function Words({ text, start, step = 0.035, className }: { text: string; start: number; step?: number; className?: string }) {
  return <span className={className}>{text.split(" ").map((w, i) => <span key={i} className="lx-w" style={{ animationDelay: `${(start + i * step).toFixed(2)}s` }}>{w} </span>)}</span>;
}
const d = (s: number) => ({ animationDelay: `${s}s` });

function CiteChip({ refId, label, lib }: { refId?: string; label: string; lib?: boolean }) {
  return (
    <span className={cx("inline-flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11.5px] leading-5",
      lib ? "border-dashed border-[#3b3628] bg-[#141412]/60 text-[#a39c8e]" : "border-[#1f1d19] bg-[#0b0b0a] text-[#ebe6da]")}>
      {refId ? <span className="text-[10px] font-medium tabular-nums text-[#948d80]">{refId}</span> : null}<span className="truncate">{label}</span>
    </span>
  );
}
function ApprovalCard({ className, style }: { className?: string; style?: React.CSSProperties }) {
  return (
    <div className={cx("w-full min-w-0 max-w-[300px] rounded-[14px] bg-[#111110] p-4 text-[#ebe6da] shadow-[0_24px_60px_-12px_rgba(0,0,0,0.7)] ring-1 ring-[#1f1d19]", className)} style={style}>
      <div className="flex items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-[12px] font-semibold"><span className="h-1.5 w-1.5 rounded-full bg-[#d4c29a]" />Ready for your approval</p>
        <span className="text-[11px] text-[#948d80]">Ads</span>
      </div>
      <p className="mt-2 text-[14px] font-semibold leading-snug">Webinar campaign, 3 angles</p>
      <p className="mt-1 text-[12px] font-medium text-[#e8b960]">This spends money</p>
      <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-1.5 rounded-[10px] bg-[#030303] px-3 py-2.5 text-[12px]">
        <dt className="text-[#948d80]">Daily budget</dt><dd className="text-right font-medium tabular-nums">$20</dd>
        <dt className="text-[#948d80]">Your cap</dt><dd className="text-right font-medium tabular-nums">$140 a week</dd>
        <dt className="text-[#948d80]">Status</dt><dd className="text-right font-medium">Paused</dd>
      </dl>
      <div className="mt-3 flex flex-wrap gap-2 text-[12.5px] font-semibold">
        <span className="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-[8px] bg-[#ebe6da] text-[#030303]"><Tick className="text-[#030303]" />Approve</span>
        <span className="inline-flex h-8 items-center justify-center rounded-[8px] px-3 ring-1 ring-[#2b2820]">Edit</span>
        <span className="inline-flex h-8 items-center justify-center rounded-[8px] px-3 text-[#a39c8e]">Not now</span>
      </div>
    </div>
  );
}
const NAV = [["Ask", true], ["Build", false], ["Approvals", false], ["Library", false], ["Reports", false]] as const;
const BUILD: [string, "done" | "run" | "wait", string][] = [["Bottleneck: show-up rate", "done", "Found"], ["Registration page", "done", "Ready"], ["Webinar outline, 14 slides", "done", "Ready"], ["Show-up value emails, 4", "run", "Writing"], ["Ads, 3 angles", "wait", "Needs your yes"]];

function ProductStage() {
  return (
    <figure className="relative mx-auto w-full" aria-labelledby="stage-cap">
      <div aria-hidden="true" className="relative">
        {/* app window */}
        <div className="lx-rise overflow-hidden rounded-[16px] bg-[#030303] text-left text-[#ebe6da] ring-1 ring-white/15" style={d(0.15)}>
          <div className="relative flex h-11 items-center gap-3 border-b border-[#1f1d19] bg-[#0b0b0a] px-4">
            <span className="flex gap-1.5"><i className="h-2.5 w-2.5 rounded-full bg-[#2b2820]" /><i className="h-2.5 w-2.5 rounded-full bg-[#2b2820]" /><i className="h-2.5 w-2.5 rounded-full bg-[#2b2820]" /></span>
            <span className="absolute left-1/2 hidden -translate-x-1/2 text-[12px] font-medium text-[#a39c8e] md:block">Ask · Webinar launch for the 12-week program</span>
            <span className="ml-auto flex items-center gap-2 text-[12px] text-[#948d80]"><span className="hidden sm:inline">Your workspace</span><Example /></span>
          </div>
          <div className="grid md:grid-cols-[176px_1fr] lg:grid-cols-[176px_1fr_300px]">
            {/* sidebar (the app's dark sidebar) */}
            <div className="hidden flex-col gap-0.5 bg-[#0c0c0e] p-3 text-[13px] text-[#c6bfb1] md:flex">
              <p className="px-2 pb-2 pt-1 text-[11px] font-medium uppercase tracking-[0.1em] text-[#948d80]">Workspace</p>
              {NAV.map(([t, on]) => (
                <span key={t} className={cx("flex items-center justify-between rounded-[8px] px-2 py-1.5", on && "bg-[#161512] text-white")}>
                  {t}{t === "Approvals" ? <span className="rounded-full bg-[#d4c29a] px-1.5 text-[10.5px] font-semibold leading-[18px] text-[#14110a]">3</span> : null}
                </span>
              ))}
              <div className="mt-auto rounded-[10px] bg-[#151518] p-2.5 text-[11.5px] leading-snug text-[#a39c8e]">Credits<span className="mt-1 block text-[15px] font-semibold tabular-nums text-white">{EXAMPLE_PRICE.monthly_credits.toLocaleString("en-US")}</span>left this month</div>
            </div>
            {/* chat */}
            <div className="grid content-start gap-3.5 p-4 pb-12 sm:min-h-[392px] sm:p-6">
              <p className="lx-rise ml-auto max-w-[88%] rounded-[14px] rounded-br-[4px] bg-[#ebe6da] px-3.5 py-2.5 text-[13.5px] leading-snug text-[#030303]" style={d(0.3)}>
                Plan and build my webinar launch. My buyers are new coaches who've never sold a high-ticket offer.
              </p>
              <div className="relative max-w-[96%]">
                <span className="lx-think absolute left-0 top-1 flex gap-1" style={d(0.5)}><i className="h-1.5 w-1.5 rounded-full bg-[#57524a]" /><i className="h-1.5 w-1.5 rounded-full bg-[#57524a]" /><i className="h-1.5 w-1.5 rounded-full bg-[#57524a]" /></span>
                <p className="text-[13.5px] leading-relaxed text-[#d6d0c4]"><Words text={ANSWER} start={0.9} step={0.018} /></p>
                <p className="mt-2.5 rounded-[10px] border-l-2 border-[#d4c29a] bg-[#0b0b0a] px-3 py-2 text-[13.5px] font-medium leading-snug ring-1 ring-[#1f1d19]"><Words text={HOOK} start={1.6} step={0.02} /></p>
                <div className="lx-fade mt-3 flex flex-wrap items-center gap-1.5" style={d(2.0)}>
                  <CiteChip label="Your offer profile" />
                  <CiteChip label="Your webinar dates" />
                </div>
              </div>
              <div className="lx-slide mt-1 hidden flex-wrap items-center sm:flex justify-between gap-3 rounded-[12px] bg-[#0b0b0a] px-3.5 py-3 ring-1 ring-[#1f1d19]" style={d(2.3)}>
                <div className="text-[12.5px] leading-snug"><p className="font-semibold">Run the whole launch build?</p><p className="text-[#948d80]">{EXAMPLE_PRICE.webinar_build.toLocaleString("en-US")} credits · {(EXAMPLE_PRICE.monthly_credits - EXAMPLE_PRICE.webinar_build).toLocaleString("en-US")} left after · nothing used until you say go</p></div>
                <span className="flex gap-2 text-[12px] font-semibold"><span className="rounded-[8px] bg-[#ebe6da] px-3 py-1.5 text-[#030303]">Go ahead</span><span className="rounded-[8px] px-3 py-1.5 ring-1 ring-[#2b2820]">Cancel</span></span>
              </div>
            </div>
            {/* build panel */}
            <div className="hidden border-l border-[#1f1d19] bg-[#0b0b0a] p-5 lg:block">
              <p className="text-[11px] font-medium uppercase tracking-[0.1em] text-[#948d80]">Running on its own · Webinar launch</p>
              <ul className="mt-3 grid gap-2">
                {BUILD.map(([t, s, l], i) => (
                  <li key={t} className="lx-rise rounded-[10px] bg-[#111110] px-3 py-2.5 text-[12.5px] ring-1 ring-[#1f1d19]" style={d(0.5 + i * 0.2)}>
                    <span className="flex items-center justify-between gap-2"><span className="font-medium">{t}</span>
                      <span className={cx("text-[11px] font-medium", s === "done" ? "text-[#8ccf9f]" : s === "run" ? "text-[#d4c29a]" : "text-[#948d80]")}>{l}</span></span>
                    {s === "run" ? <span className="mt-2 block h-1 overflow-hidden rounded-full bg-[#141412]"><span className="lx-fill block h-full w-full scale-x-[0.72] rounded-full bg-[#d4c29a]" style={d(1.2)} /></span> : null}
                  </li>
                ))}
              </ul>
              <div className="lx-rise mt-4 rounded-[10px] bg-[#111110] p-3 ring-1 ring-[#1f1d19]" style={d(1.4)}>
                <p className="text-[11px] text-[#948d80]">Registration page · preview</p>
                <div className="mt-2 rounded-[8px] bg-[#141412] p-3 ring-1 ring-[#2b2820]">
                  <span className="block h-2 w-3/4 rounded-full bg-white/80" /><span className="mt-1.5 block h-2 w-1/2 rounded-full bg-white/80" />
                  <span className="mt-3 block h-1.5 w-full rounded-full bg-white/25" /><span className="mt-1 block h-1.5 w-5/6 rounded-full bg-white/25" />
                  <span className="mt-3 inline-block h-5 w-24 rounded-full bg-[#d4c29a]" />
                </div>
              </div>
            </div>
          </div>
        </div>
        {/* floating approval card */}
        <ApprovalCard className="lx-slide relative mx-auto -mt-8 sm:absolute sm:-bottom-10 sm:right-6 sm:mt-0 lg:-right-6" style={d(2.6)} />
        {/* floating labelled avatar: the assistant reading its answer aloud */}
        <div className="lx-pop absolute -top-8 left-3 flex items-center gap-3 rounded-full bg-[#111110] py-1.5 pl-1.5 pr-4 ring-1 ring-white/15 sm:-left-6 sm:-top-9" style={d(0.6)}>
          <Avatar size={56} />
          <span className="grid gap-1">
            <AvatarLabel />
            <span className="flex items-center gap-2 text-[12px] text-white/80">Reading the answer aloud
              <span className="lx-wave flex h-3 items-end gap-[2px]">{[0, 1, 2, 3, 4].map((i) => <i key={i} className="block h-3 w-[2px] rounded-full bg-[#d4c29a]" />)}</span>
            </span>
          </span>
        </div>
      </div>
      <figcaption id="stage-cap" className="mt-8 text-center text-[12.5px] text-[#9c9587] sm:mt-16">
        Example: the {PRODUCT_BRAND} workspace with sample content, not a real member's work or results. The avatar is AI-generated.
      </figcaption>
    </figure>
  );
}

/* ------------------------------------------------------------------ bento visuals (small, honest, each labelled Example) */
const Card = ({ className, children, title, text }: { className?: string; children: React.ReactNode; title: string; text: string }) => (
  <article className={cx("lx-reveal flex flex-col overflow-hidden rounded-[14px] bg-[#0b0b0a] ring-1 ring-[#1f1d19]", className)}>
    <div className="p-6 pb-0 sm:p-7 sm:pb-0"><h3 className="text-[18px] font-semibold tracking-[-0.02em]">{title}</h3><p className="mt-1.5 max-w-[34rem] text-[15px] leading-relaxed text-[#a39c8e]">{text}</p></div>
    <div className="relative mt-6 flex-1 px-6 pb-6 sm:px-7 sm:pb-7" aria-hidden="true">{children}</div>
  </article>
);
const Panel = ({ children, className }: { children: React.ReactNode; className?: string }) => (
  <div className={cx("relative h-full rounded-[14px] bg-[#030303] p-4 ring-1 ring-[#1f1d19]", className)}><Example className="absolute right-3 top-3" />{children}</div>
);
function Bento() {
  return (
    <div className="mt-12 grid gap-4 sm:mt-16 md:grid-cols-6">
      <Card className="md:col-span-4" title="A coach that knows our SOPs" text="Ask anything about growing your business. Answers follow our SOPs step by step.">
        <Panel>
          <p className="max-w-[85%] text-[13px] font-medium">Why do people register for my webinar but not turn up?</p>
          <p className="mt-2 text-[13px] leading-relaxed text-[#d6d0c4]">Usually the gap between sign-up and start is too long and too quiet. Shorten it to 48 hours and send value before the webinar, not just reminders, because people need reasons to prioritize.</p>
          <div className="mt-3 flex flex-wrap gap-1.5"><CiteChip label="Your webinar dates" /></div>
        </Panel>
      </Card>
      <Card className="md:col-span-2" title="Pages that publish when you say" text="Landing, registration, sales and thank-you pages, written for your buyer.">
        <Panel className="grid place-items-center">
          <div className="w-full max-w-[220px] rounded-[10px] bg-[#111110] p-3 ring-1 ring-[#1f1d19]">
            <span className="block h-2 w-4/5 rounded-full bg-[#ebe6da]" /><span className="mt-1.5 block h-2 w-3/5 rounded-full bg-[#ebe6da]" />
            <span className="mt-3 block h-1.5 w-full rounded-full bg-[#2b2820]" /><span className="mt-1 block h-1.5 w-11/12 rounded-full bg-[#2b2820]" /><span className="mt-1 block h-1.5 w-4/5 rounded-full bg-[#2b2820]" />
            <span className="mt-3 block h-6 w-28 rounded-full bg-[#d4c29a]" />
          </div>
        </Panel>
      </Card>
      <Card className="md:col-span-2" title="VSLs and webinars" text="Scripts, outlines and slides, timed and structured.">
        <Panel><ul className="mt-5 grid gap-2 text-[12.5px]">{[["00:00", "Hook: the cost of waiting"], ["02:10", "The three mistakes"], ["09:30", "Proof you can show"], ["14:45", "The offer, plainly"]].map(([t, s]) => <li key={t} className="flex gap-3"><span className="tabular-nums text-[#948d80]">{t}</span><span className="font-medium">{s}</span></li>)}</ul></Panel>
      </Card>
      <Card className="md:col-span-2" title="Ads in several angles" text="Hooks, copy and creative briefs. Practice mode spends nothing.">
        <Panel><ul className="mt-5 grid gap-2 text-[12.5px]">{["Angle 1 · The cost of waiting", "Angle 2 · The first call", "Angle 3 · Proof, not promises"].map((a) => <li key={a} className="rounded-[8px] bg-[#111110] px-2.5 py-2 font-medium ring-1 ring-[#1f1d19]">{a}</li>)}</ul></Panel>
      </Card>
      <Card className="md:col-span-2" title="Follow-up that actually happens" text="Value emails and follow-ups, queued for your yes.">
        <Panel><ol className="mt-5 grid gap-2.5 border-l border-[#2b2820] pl-3 text-[12.5px]">{[["Day 0", "Thanks for booking"], ["Day 1", "What to prepare"], ["On the day", "See you at 3pm"]].map(([a, b]) => <li key={a}><span className="text-[#948d80]">{a}</span> · <span className="font-medium">{b}</span></li>)}</ol></Panel>
      </Card>
      <Card className="md:col-span-3" title="A weekly report you can read in a minute" text="What was done, what happened, what's next, and the credits each action used.">
        <Panel>
          <div className="mt-6 flex h-20 items-end gap-2">{[34, 52, 41, 66, 58, 74, 62].map((h, i) => <span key={i} className={cx("flex-1 rounded-t-[4px]", i === 5 ? "bg-[#d4c29a]" : "bg-[#2b2820]")} style={{ height: `${h}%` }} />)}</div>
          <p className="mt-3 text-[12px] text-[#a39c8e]">Registrations by day, sample week</p>
        </Panel>
      </Card>
      <Card className="md:col-span-3" title="One queue for everything outgoing" text="Emails, messages, posts, pages and ad changes wait here. Approve, edit or bin.">
        <Panel><ul className="mt-5 grid gap-2 text-[12.5px]">{[["Email", "Show-up value email", "This sends a message"], ["Ad", "New campaign, paused", "This spends money"], ["Page", "Registration page", "This publishes a page"]].map(([k, t, g]) => (
          <li key={k} className="flex items-center justify-between gap-3 rounded-[8px] bg-[#111110] px-3 py-2 ring-1 ring-[#1f1d19]"><span><span className="font-medium">{k}</span> · {t}<span className="block text-[11.5px] text-[#e8b960]">{g}</span></span><span className="rounded-[6px] bg-[#ebe6da] px-2 py-1 text-[11.5px] font-semibold text-[#030303]">Approve</span></li>))}</ul></Panel>
      </Card>
    </div>
  );
}

/* QA audit D18: the credit figures in the example screens are the real ones from the price table (operator_ai/price_book.py, DEFAULT_BOOK
   actions and the membership allowance). tests/test_qa_audit_ui_copy2.py fails when these drift from that table. */
export const EXAMPLE_PRICE = { followup_message: 10, webinar_build: 1650, monthly_credits: 50000 };

/* ------------------------------------------------------------------ walkthrough: 4 steps, sticky screen on desktop, stacked on mobile */
const STEPS: { t: string; d: string; screen: () => React.ReactNode }[] = [
  { t: "Tell it about your business", d: "A guided set-up covers your offer, your buyer, your price, the proof you can actually show and how you talk. Once. Edit it any time.",
    screen: () => (<Screen title="Business profile">{[["Offer", "12-week coaching program"], ["Buyer", "New coaches, first high-ticket clients"], ["Price", "$1,500"], ["Proof you can show", "2 case studies, with permission"], ["How you sound", "Direct, warm, no hype"]].map(([k, v]) => <Row key={k} k={k} v={v} />)}</Screen>) },
  { t: "Get your plan", d: "Your business is a machine with seven numbers, so it runs a bottleneck analysis, finds the one that's easiest to fix and has the most impact on your revenue, and coaches you through that first. The rest waits.",
    screen: () => (<Screen title="Your plan this week"><p className="rounded-[10px] bg-[#1c1910] px-3 py-2.5 text-[13px] text-[#e3d3a8] ring-1 ring-[#3d3628]"><span className="font-semibold">Bottleneck:</span> follow-up. Leads go quiet after they register.</p>
      <ul className="mt-3 grid gap-2 text-[13px]">{["Shorten the gap to the webinar to 48 hours", "Send value before the webinar, three emails", "Call back everyone who missed it"].map((x, i) => <li key={x} className="flex items-center gap-2.5 rounded-[10px] bg-[#111110] px-3 py-2.5 ring-1 ring-[#1f1d19]"><span className="grid h-5 w-5 place-items-center rounded-full bg-[#ebe6da] text-[11px] font-semibold text-[#030303]">{i + 1}</span>{x}</li>)}</ul></Screen>) },
  { t: "Let it build", d: "Ask for a page, a VSL script, a webinar, an ad campaign or a follow-up sequence. It's written for your offer, and the credit cost is shown before it starts.",
    screen: () => (<Screen title="Build · Show-up value emails"><div className="rounded-[10px] bg-[#111110] p-3 ring-1 ring-[#1f1d19] text-[13px]"><p className="font-semibold">Write 3 value emails?</p><p className="text-[#948d80]">{3 * EXAMPLE_PRICE.followup_message} credits · nothing used until you say go</p>
      <div className="mt-2.5 flex gap-2 text-[12px] font-semibold"><span className="rounded-[8px] bg-[#ebe6da] px-3 py-1.5 text-[#030303]">Go ahead</span><span className="rounded-[8px] px-3 py-1.5 ring-1 ring-[#2b2820]">Cancel</span></div></div>
      <ul className="mt-3 grid gap-2 text-[13px]">{[["48 hours before", "Ready"], ["Morning of", "Ready"], ["10 minutes before", "Writing"]].map(([a, b]) => <li key={a} className="flex justify-between rounded-[10px] bg-[#111110] px-3 py-2.5 ring-1 ring-[#1f1d19]"><span>{a}</span><span className={b === "Ready" ? "text-[#8ccf9f]" : "text-[#d4c29a]"}>{b}</span></li>)}</ul></Screen>) },
  { t: "Approve it, then it runs", d: "Every email, message, post, page and ad change waits for your yes. Once you approve it, it goes out through the account you connected, then it follows up and reports back every week.",
    screen: () => (<Screen title="Waiting for your approval"><div className="grid place-items-center py-1"><ApprovalCard className="!shadow-none" /></div></Screen>) },
];
function Row({ k, v }: { k: string; v: string }) {
  return <div className="flex items-baseline justify-between gap-4 border-b border-[#1f1d19] py-2.5 text-[13px] last:border-0"><span className="text-[#948d80]">{k}</span><span className="text-right font-medium">{v}</span></div>;
}
function Screen({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-[18px] bg-[#030303] p-2 ring-1 ring-[#1f1d19]" aria-hidden="true">
      <div className="rounded-[13px] bg-[#0b0b0a] p-4 ring-1 ring-[#1f1d19] sm:p-5">
        <div className="mb-3 flex items-center justify-between gap-2"><p className="text-[13px] font-semibold">{title}</p><Example /></div>
        {children}
      </div>
    </div>
  );
}
function Walkthrough() {
  const [active, setActive] = React.useState(0);
  const refs = React.useRef<(HTMLLIElement | null)[]>([]);
  React.useEffect(() => {
    if (!("IntersectionObserver" in window)) return;
    const io = new IntersectionObserver((es) => { for (const e of es) if (e.isIntersecting) setActive(Number((e.target as HTMLElement).dataset.i)); }, { rootMargin: "-45% 0px -45% 0px" });
    refs.current.forEach((el) => el && io.observe(el)); return () => io.disconnect();
  }, []);
  return (
    <div className="mt-12 grid gap-10 sm:mt-16 lg:grid-cols-[1fr_1.05fr] lg:gap-16">
      <ol className="grid gap-6 lg:gap-0">
        {STEPS.map((s, i) => (
          <li key={s.t} ref={(el) => { refs.current[i] = el; }} data-i={i} className="lx-reveal lg:flex lg:min-h-[48vh] lg:items-center">
            <div className={cx("w-full border-l-2 pl-5 transition-colors duration-300 sm:pl-6", active === i ? "border-[#d4c29a]" : "border-[#1f1d19]")}>
              <p className="text-[13px] font-semibold tabular-nums text-[#d4c29a]">Step {i + 1} of 4</p>
              <h3 className={cx("mt-1.5 text-[24px] font-semibold tracking-[-0.03em] transition-colors duration-300 sm:text-[30px]", active === i ? "text-[#ebe6da]" : "lg:text-[#948d80]")}>{s.t}</h3>
              <p className="mt-2 max-w-[30rem] text-[16px] leading-relaxed text-[#a39c8e]">{s.d}</p>
              <div className="mt-5 lg:hidden">{s.screen()}</div>
            </div>
          </li>
        ))}
      </ol>
      <div className="relative hidden lg:block">
        <div className="sticky top-[calc(50vh-210px)] h-[420px]">
          {STEPS.map((s, i) => (
            <div key={s.t} className={cx("lx-screen absolute inset-0 flex items-center", active === i ? "opacity-100" : "pointer-events-none translate-y-3 opacity-0")}><div className="w-full">{s.screen()}</div></div>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ why it's different (dark rows) */
function DiffRows() {
  const rows: { t: string; r: string; d: string; v: React.ReactNode }[] = [
    { t: "It knows our SOPs,", r: "and it'll tell you what you don't want to hear.", d: "Answers follow our SOPs and your own business profile. If it doesn't know, it says so.",
      v: (<div className="grid gap-2 text-[13px]"><div className="rounded-[12px] bg-white/[0.06] p-4 ring-1 ring-white/10"><p className="text-white/85">Built on your business</p>
        <ul className="mt-3 grid gap-2 text-white/70"><li className="border-l-2 border-white/20 pl-3"><span className="text-white">Your offer profile</span><span className="block">Buyer: new coaches, first high-ticket clients</span></li></ul></div></div>) },
    { t: "It talks you through it.", r: "Out loud, if you like.", d: "Turn on spoken replies on a supported device, or choose a voice or avatar call when available in your workspace. It's always marked as AI, and the text is always there.",
      v: (<div className="flex items-center gap-4 rounded-[12px] bg-white/[0.06] p-4 ring-1 ring-white/10"><Avatar size={88} still /><div className="grid gap-2"><AvatarLabel /><p className="text-[13.5px] leading-snug text-white/80">“Let's fix your show-up rate first. Three value emails, starting 48 hours out.”</p></div></div>) },
    { t: "It asks before it acts.", r: "Every time.", d: "Nothing is sent, posted, published or spent until you approve it. Ad spend stays inside caps you set. Every build shows its credit cost first.",
      v: (<div className="grid place-items-center"><ApprovalCard /></div>) },
  ];
  return (
    <div className="mt-12 grid gap-16 sm:mt-20 sm:gap-24">
      {rows.map((x, i) => (
        <div key={x.t} className="lx-reveal grid items-center gap-8 md:grid-cols-2 md:gap-16">
          <div className={i % 2 ? "md:order-2" : undefined}>
            <h3 className="lx-tight text-[28px] font-semibold leading-[1.08] text-white sm:text-[36px]">{x.t} <span className="text-[#8a8478]">{x.r}</span></h3>
            <p className="mt-4 max-w-[30rem] text-[16.5px] leading-relaxed text-[#b3ac9e]">{x.d}</p>
          </div>
          <div className="relative" aria-hidden="true"><Example dark className="absolute -top-3 right-0 z-10" />{x.v}</div>
        </div>
      ))}
    </div>
  );
}

/* Public catalogue. Plain items are built in. S is conditional and carries the actual prerequisite.
   R is excluded from the offer. scripts/promise_audit.py reads the same catalogue and checks both
   built-in and conditional routes using a fresh member, without starting a paid action. */
type Item = string | [string, "R"] | [string, "S", string];
const RUNS: { g: string; items: Item[] }[] = [
  { g: "24/7 coaching", items: ["Ask anything, day or night", "A weekly action plan based on your numbers", "Remembers your business", "Runs a bottleneck analysis on your seven numbers", "Your next moves, in order", "Objection and script practice", "Feedback on anything you paste", ["Answers grounded in our SOPs", "S", "The coach draws on the relevant playbook when it covers your question. Add your own numbers for a recommendation."]] },
  { g: `Talk to ${PRODUCT_BRAND}`, items: [["Speak your question", "S", "When the mic appears in chat, allow microphone access and tap to record. You can also type."], ["Hear every answer read aloud", "S", "Turn on spoken replies in chat. Playback depends on your device and can be shorter for long messages."], ["Live voice and video calls with the AI (members)", "S", "Choose voice or the labelled AI avatar from the call menu. Calls depend on workspace access and daily limits."]] },
  { g: "Reviews", items: ["Sales call reviews", ["Loom reviews, from the link", "R"], "Ad reviews", "Funnel and page reviews", "VSL reviews", "Webinar reviews", ["Recording reviews", "S", "For a Loom review, upload the recording or paste a transcript. Visual feedback uses only the frames the reviewer can read."]] },
  { g: "Offer and positioning", items: ["Niche and ideal client", "Offer stack", "Unique mechanism", "Price and value logic", "Messaging in your buyer's words"] },
  { g: "Research", items: ["Market research", "Competitor ad breakdowns", "Live web search, with linked sources", "Reads accessible public pages", "Reads the files and images you upload", "Where your buyers hang out", "Who to contact, and how many a day"] },
  { g: "Getting clients", items: ["Outreach plan", "DM, email and video-pitch scripts", "Follow-up sequences", "Sales call scripts", "Objection handling", "Lead qualifying", ["Books calls into your calendar", "R"]] },
  { g: "Funnels and pages", items: ["Funnel maps", "Landing pages", "Registration pages", "Sales pages", "Thank-you pages", "Lead magnets", "Publishes when you approve", ["Your own domain", "S", "On an eligible plan, choose a published page, add your DNS records and wait for verification."], ["Builds web apps with their own database (publishing is Beta)", "S", "Test your app privately before publishing. Public hosting depends on your workspace."]] },
  { g: "VSLs", items: ["Full scripts with timings", "Hooks", "Story, mechanism, offer, call to action", "VSL reviews", "VSL funnel builds"] },
  { g: "Webinars", items: ["Webinar plan", "Slide-by-slide script", "The pitch", "Registration page", "Scheduling and the webinar room", "Calendar invites", "Show-up plan, with value before the webinar"] },
  { g: "Ads", items: ["Angles and hooks", "Ad copy, 3+ variations", "Creative briefs", "Static ad creatives", ["Ads cut from your own footage", "S", "Attach a clip you have permission to use. Review the proposed cuts and cost before rendering."], "Video ad scripts", "Carousels", "Campaign plans with kill and scale rules", "Practice campaigns that spend nothing", ["UGC-style and studio video ads", "S", "Plan the shots and script in chat. Rendering requires video access and enough credits. You see the cost before you decide."], ["Launch and optimize in your Meta account", "R"]] },
  { g: "Follow-up", items: ["Lead follow-up sequences", "Show-up value emails", "Win-back emails", "Renewal scripts", "Drafts you can review and edit", ["Sends from your connected inbox", "R"]] },
  { g: "Onboarding and your scaling plan", items: ["Guided set-up", "Business memory", "A scaling plan on your numbers", "90-day client delivery plans", "Kickoff agendas and welcome messages", ["Goals that turn into a running plan", "S", "Workspace owners and coaches can review the steps, track progress and pause a run."]] },
  { g: "Accountability", items: ["Check-ins", "Weekly scorecard", "This week's actions, with owners", "Progress against your plan"] },
  { g: "Reporting", items: ["Weekly report", "KPI tree and targets", "Financial model", "Client reports, drafted", "Credits used per action", "A log of everything it did"] },
  { g: "Content and team", items: ["Content pillars", "Two-week posting plan", "Short-form scripts", "Fulfillment system and SOPs", "Retention and upsell plans", "Hiring plan and role scorecards"] },
  { g: "Watch it work", items: ["Progress on active jobs", "Run history", ["Its own computer and browser", "R"], ["Does tasks on websites for you, with your approval (Beta)", "S", "Browser access depends on the workspace. Review the proposed action before it runs."], ["Runs code for you", "R"], "Scheduled reminders and in-app reports", ["Connects to the apps you use", "S", "Choose an available tool in Connections and test your account. You can only run actions after a successful connection test."]] },
  { g: "Your command center", items: ["Everything in one view", "What's waiting for you", "Credits and usage", "Activity across your workspace"] },
  { g: "Control and approvals", items: ["One queue for everything outgoing", "Approve, edit or bin", "Spend caps you set", "Cost shown before it starts", "Practice mode", "Private workspace", "Plain warnings: “This spends money”"] },
];
const examples: Record<string, string> = {
  "24/7 coaching": "I’ll paste this month’s bookings, show-ups and sales. Which step should I fix first? Give me one change to test this week and the number to watch.",
  [`Talk to ${PRODUCT_BRAND}`]: "Practise a price objection with me. Play the buyer, wait for my answer, then show me the sentence I should change.",
  "Reviews": "Review my uploaded sales call. Point to the first moment I lost the buyer and suggest a better question for that point.",
  "Offer and positioning": "Compare my offer with the alternatives my buyers mention. Where is the difference hard to explain? Rewrite that part in their words.",
  "Research": "Compare the promises on three public competitor pages. Link to each source and separate observations from your hypotheses.",
  "Getting clients": "Turn this enquiry into a three-message follow-up that ends with a booking invitation. Keep all three as drafts.",
  "Funnels and pages": "Build a registration page for my workshop. Use my brand colours, include the speaker photo I uploaded and keep one clear action above the fold.",
  "VSLs": "Build a video sales letter funnel around my offer. Include a timed opening, space for my video and an application page. Show me the draft first.",
  "Webinars": "Turn my outline into a workshop with one exercise, a short demonstration and a closing invitation. Give me speaker notes for each slide.",
  "Ads": "Cut my uploaded footage into three vertical ads with different openings. Keep the original audio and show me the proposed cuts before rendering.",
  "Follow-up": "Write two short emails for people who registered but missed my event. Use the replay and the questions from the room. Keep them as drafts.",
  "Onboarding and your scaling plan": "Use my target and current numbers to create a 90-day plan. Give each task an owner and a review date.",
  "Accountability": "Compare this week’s actions with last week’s commitments. Which unfinished task matters most for my target?",
  "Reporting": "Build a client report from the numbers I uploaded. Flag missing data and explain which changes are worth testing next.",
  "Content and team": "Turn these customer questions into a two-week posting plan. Assign a format and an owner to each post.",
  "Watch it work": "Every Monday at 9am, show me my weekly report in this workspace.",
  "Your command center": "Show me unfinished projects and pending approvals. Which one is holding up the next step?",
  "Control and approvals": "List my pending approvals. For each one, show me what would happen and what it would cost. Leave everything on hold.",
};
const titleOf = (item: Item) => typeof item === "string" ? item : item[0];
const planned = (item: Item) => typeof item !== "string" && item[1] === "R";
const roadmap = RUNS.flatMap(({ items }) => items.filter(planned).map(titleOf));
const labels: Record<string, string> = {
  "Hear every answer read aloud": "Read replies aloud",
  "Live voice and video calls with the AI (members)": "Voice and video calls with an AI avatar",
  "Connects to the apps you use": "Connect supported apps",
  "Answers grounded in our SOPs": "Coaching based on our SOPs",
};
const taskExamples: Record<string, string> = {
  "UGC-style and studio video ads": "Plan a 15-second vertical video for my offer. Open with a buyer’s question, demonstrate the product and end with one invitation. Show the shot list and cost before rendering.",
  "Recording reviews": "Review my uploaded recording. Quote the opening, flag the first unclear moment with a timestamp and rewrite the ending. Tell me if you can only read the transcript.",
  "Your own domain": "I have a published funnel. Walk me through connecting my domain and checking the address before I share it. Leave my DNS unchanged.",
  "Connects to the apps you use": "Which connected tools can I use in this workspace? Show me how to check each connection without sending anything.",
  "Goals that turn into a running plan": "Build a four-week plan around one measurable goal. Give each step a deadline and tell me where I need to approve an action.",
  "Scheduled reminders and in-app reports": "Show me my weekly report here every Monday at 9am. Keep it in this workspace.",
  "Builds web apps with their own database (publishing is Beta)": "Make a private calculator that estimates six months of extra revenue from my average fee and the number of new clients. Show the formula beside the result.",
  "Does tasks on websites for you, with your approval (Beta)": "Check the public page I shared for mobile booking friction. Stop before submitting a form or changing anything.",
  "Practice campaigns that spend nothing": "Draft two practice campaigns for my offer. Use a separate audience and a clear stopping rule for each. Leave both paused.",
  "Follow-up sequences": "Write a three-message sequence that helps a new lead decide whether a call makes sense. Keep each message as a draft.",
};
const alternatives: Record<string, string> = {
  "Loom reviews, from the link": "Upload your recording or paste the transcript to get a review today.",
  "Books calls into your calendar": "Draft an invitation with your booking link and review it before sharing.",
  "Launch and optimize in your Meta account": "Build a practice campaign and compare ad variations without spending money.",
  "Sends from your connected inbox": "Prepare the sequence in chat, then review and copy the drafts.",
  "Its own computer and browser": "Ask for a public page review or check the browser tools in your workspace.",
  "Runs code for you": "Describe an interactive calculator or quiz to build a private preview.",
};
const matches = (word: string, query: string) => word.toLowerCase().includes(query);
function PromptExample({ prompt }: { prompt: string }) {
  const [message, setMessage] = React.useState("");
  const text = React.useRef<HTMLParagraphElement>(null);
  async function copy() {
    try {
      await navigator.clipboard.writeText(prompt);
      setMessage("Copied");
    } catch {
      if (text.current) window.getSelection()?.selectAllChildren(text.current);
      setMessage("Select the example to copy it");
    }
  }
  React.useEffect(() => {
    if (!message) return;
    const timer = window.setTimeout(() => setMessage(""), 3500);
    return () => window.clearTimeout(timer);
  }, [message]);
  return <div className="lx-ask">
    <div><span>Try asking</span>
      <button type="button" onClick={copy} aria-label="Copy example prompt">
        <svg aria-hidden="true" viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5"><rect x="7" y="6" width="10" height="12" rx="2"/><path d="M4 14H3a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v1"/></svg>
        <span role="status">{message || "Copy"}</span>
      </button>
    </div>
    <p ref={text}>{prompt}</p>
  </div>;
}
function Inventory() {
  const [term, setTerm] = React.useState("");
  const query = term.trim().toLowerCase();
  const groups = RUNS.map(({ g, items }) => ({
    g, items: items.filter(item => !planned(item) && (!query || matches(g, query) ||
      matches([titleOf(item), labels[titleOf(item)], typeof item !== "string" ? item[2] : ""].join(" "), query))),
  })).filter(group => group.items.length);
  const later = roadmap.filter(name => matches(name, query));
  const found = groups.reduce((sum, group) => sum + group.items.length, 0);
  const result = found ? `${found} ${found === 1 ? "feature" : "features"}${later.length ? " · See also Coming soon" : ""}` :
    later.length ? "See what you can do while you wait" : "No matches. Try a shorter term or clear the search.";
  return (
    <div className="lx-catalogue">
      <div className="lx-find">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>
        <input aria-label="Search features" placeholder="Search for ads, video, domains…" type="search" value={term} onChange={e => setTerm(e.target.value)} />
        {term && <button type="button" onClick={e => { setTerm(""); e.currentTarget.parentElement?.querySelector("input")?.focus(); }}>Clear</button>}
      </div>
      <div className="lx-results" role="status">{query ? result : `${groups.length} sections · Select a topic to explore`}</div>
      <div className="lx-topics">
        {groups.map(({g, items}) => (
          <details key={g + ":" + query} className="lx-topic" open={!!query || g === RUNS[0].g}>
            <summary><h3>{g}</h3><span aria-hidden="true" /></summary>
            <div className="lx-topic-content">
              <ul>{items.map(item => {
                const title = titleOf(item);
                const requirement = typeof item !== "string" && item[1] === "S" ? item[2] : "";
                return <li key={title} data-availability={requirement ? "conditional" : "included"}>
                  <span>{labels[title] || title}</span>{requirement && <p>{requirement}</p>}
                </li>;
              })}</ul>
              <PromptExample prompt={(query && items.length === 1 && taskExamples[titleOf(items[0])]) || examples[g]} />
            </div>
          </details>
        ))}
      </div>
      {!!later.length && <details className="lx-topic lx-roadmap" key={"future:" + query} open={!!query}>
        <summary><h3>Coming soon</h3><span aria-hidden="true" /></summary>
        <p>These features are still in development and are excluded from membership.</p>
        <ul>{later.map(name => <li key={name}>{name}<p>{alternatives[name]}</p></li>)}</ul>
      </details>}
    </div>
  );
}

/* ------------------------------------------------------------------ one AI, the whole team (value stack: roles only, never money) */
const TEAM: [string, string][] = [
  ["Business coach", "Coaching on my method and your numbers, 24/7"],
  ["Strategist", "Finds the one bottleneck and sets the next moves"],
  ["Researcher", "Your market, your competitors' ads, your buyer's words"],
  ["Copywriter", "Pages, emails, ads and scripts, written for your offer"],
  ["Funnel builder", "Maps the funnel, builds the pages, publishes on your yes"],
  ["VSL and webinar writer", "Timed scripts, slide-by-slide decks, the pitch"],
  ["Ad creative and editor", "Static ads, carousels and cuts from your own footage"],
  ["Media planner", "Draft budgets and a plan for when to pause or scale ads"],
  ["Appointment setter", "Lead qualification, follow-up drafts and booking scripts"],
  ["Sales call reviewer", "Reviews your calls and fixes the objections"],
  ["Ops and reporting", "Weekly report, scorecard and check-ins"],
];
function TeamStack() {
  return (
    <div className="lx-reveal mt-12 overflow-hidden rounded-[16px] ring-1 ring-white/12 sm:mt-16">
      <ul className="divide-y divide-white/[0.08]">
        {TEAM.map(([role, what]) => (
          <li key={role} className="grid gap-1 px-5 py-4 sm:grid-cols-[240px_1fr_auto] sm:items-center sm:gap-6 sm:px-8 sm:py-5">
            <span className="flex items-center gap-2.5 text-[16px] font-semibold text-white"><Tick className="text-[#d4c29a]" />{role}</span>
            <span className="pl-[26px] text-[14.5px] leading-snug text-[#b3ac9e] sm:pl-0">{what}</span>
            <span className="hidden text-[12.5px] font-medium text-[#b6afa1] sm:block">Included</span>
          </li>
        ))}
      </ul>
      <div className="flex flex-col gap-4 bg-white/[0.05] px-5 py-6 sm:flex-row sm:items-center sm:justify-between sm:px-8">
        <p className="text-[17px] font-semibold text-white">Your {PRODUCT_BRAND} membership<span className="block text-[14px] font-normal text-[#9c9587]">Membership is $297 a month or $2,497 a year, with 50,000 credits every month.</span></p>
        <StartCta />
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ a day with the assistant (example timeline) */
const DAY: [string, string, string, "done" | "wait" | "you"][] = [
  ["06:00", "Reads yesterday's numbers", "From the numbers you've logged, finds today's bottleneck. Ad figures stay practice sample numbers until you connect a real ad account.", "done"],
  ["07:00", "Writes three show-up value emails", "48 hours, morning of, 10 minutes before. Queued for your yes.", "wait"],
  ["09:30", "Reviews your sales call", "Flags the moment the price objection landed, and the line to use next time.", "done"],
  ["11:00", "Builds Thursday's registration page", "Written for your buyer. Publishes when you approve it.", "wait"],
  ["13:00", "Researches three competitors' ads", "Turns what it found into three new angles for your offer.", "done"],
  ["14:30", "Coaches you through it", "You ask how to answer “I need to think about it”. It talks you through it in chat, following our SOPs.", "you"],
  ["16:00", "Cuts two ads from your own footage", "Set up paused in the practice account: no real spend until you connect an account and approve.", "wait"],
  ["18:00", "Drafts follow-ups for today's new leads", "One per lead, from what they told you.", "wait"],
  ["21:00", "Logs the day", "What it did, what it used, and the two things it needs from you tomorrow.", "done"],
];
function Day() {
  const tag = { done: ["Done", "text-[#8ccf9f]"], wait: ["Waiting for your yes", "text-[#d4c29a]"], you: ["With you", "text-white"] } as const;
  return (
    <div className="relative mt-12 sm:mt-16">
      <Example dark className="absolute -top-8 right-0" />
      <ol className="relative grid border-l border-white/15 pl-6 sm:pl-10">
        {DAY.map(([t, h, x, s]) => (
          <li key={t} className="lx-reveal relative grid gap-1 py-5 sm:grid-cols-[88px_1fr_auto] sm:items-baseline sm:gap-8">
            <span aria-hidden="true" className={cx("absolute -left-[29px] top-[26px] h-2.5 w-2.5 rounded-full ring-4 ring-[#030303] sm:-left-[45px]", s === "wait" ? "bg-[#d4c29a]" : s === "you" ? "bg-white" : "bg-[#8ccf9f]")} />
            <span className="text-[14px] font-medium tabular-nums text-[#9c9587]">{t}</span>
            <span><span className="block text-[18px] font-semibold tracking-[-0.02em] text-white sm:text-[20px]">{h}</span><span className="mt-1 block max-w-[38rem] text-[15px] leading-relaxed text-[#b3ac9e]">{x}</span></span>
            <span className={cx("text-[12.5px] font-medium", tag[s][1])}>{tag[s][0]}</span>
          </li>
        ))}
      </ol>
      <p className="mt-8 max-w-[44rem] text-[13px] leading-relaxed text-[#9c9587]">Example day with sample content. Anything that sends, publishes or spends waits for your approval. Scheduled reports arrive in your workspace. Check Connections before planning work that needs another account.</p>
    </div>
  );
}

const FAQ: [string, string][] = [
  [`What is ${PRODUCT_BRAND}?`, FOUNDER_HERO.faqWhat],
  [`Is ${PRODUCT_BRAND} part of the Webinar Mentorship?`, "Yes, everyone in the mentorship gets it, and it's also a standalone offer."],
  ["How much does it do on its own?", "It plans, researches, writes, builds, reviews and reports without you asking for each step. Anything that sends a message, publishes a page or spends money waits in one queue for your yes. Ad spend stays inside caps you set."],
  ["What does “Coming soon” mean?", "These features are still in development and excluded from your membership. Where a tool needs a file, a connected account or a specific plan, the feature list explains what to check."],
  ["Is it a person?", `No. ${PRODUCT_BRAND} is an AI assistant, not a person, and it never pretends to be one. The avatar is AI-generated and labelled. It can be wrong, so check anything important before you act on it.`],
  ["Will it email, message or post for me?", "Only when you approve each one. Until an email account is connected, anything it writes is saved as a draft."],
  ["Will it touch my ad account or spend money?", "Only with your approval and inside the caps you set. Ad work runs in practice mode, which spends nothing, until you connect an account and approve a live change."],
  ["How is it different from a general AI chat app?", `A chat app knows a bit about everything and leaves the work to you. ${PRODUCT_BRAND} is trained on our SOPs, keeps your business on file, builds the finished assets, runs the follow-up once you approve it and reports what happened.`],
  ["Do you promise results?", "No. Nobody can honestly promise income or results. It helps you do the work faster and more consistently; what happens next depends on your offer, your market and what you do with it."],
  ["What does it cost?", "Membership is $297 a month or $2,497 a year, with 50,000 credits included each month on either plan. Every action shows its credit price before it starts, and nothing is used until you say go."],
  ["How do I get access?", "Create your account with Google or your email, then choose monthly or yearly membership to open the app. Invite and community codes work too. Not ready? Join the waitlist."],
  ["I forgot my password.", "Ask for a reset link by email, or use the recovery code you saved when you signed up."],
];

/* mobile sticky call to action: shows once the hero button has scrolled away, hides at the final call to action */
function StickyCta({ hidden }: { hidden: boolean }) {
  const [show, setShow] = React.useState(false);
  React.useEffect(() => {
    // t984u: measured on scroll, not with an IntersectionObserver on the hero button: the Google swap re-mounts that button, and an observer left
    // on the removed node reported "hero not visible" from the first paint, so the bar sat on top of the hero and covered "See how it works".
    let raf = 0;
    const measure = () => {
      raf = 0;
      const hero = document.getElementById("hero-cta"), fin = document.getElementById("final");
      if (!hero || !fin) { setShow(false); return; }
      const h = hero.getBoundingClientRect(), f = fin.getBoundingClientRect();
      const heroGone = h.height > 0 && h.bottom < 0;   // scrolled past (above the screen), not merely not painted yet
      const finalNear = f.top < window.innerHeight;
      const catalogue = document.getElementById("everything")?.getBoundingClientRect();
      const browsing = !!catalogue && catalogue.top < window.innerHeight && catalogue.bottom > 0;
      setShow(heroGone && !finalNear && !browsing);
    };
    const on = () => { if (!raf) raf = requestAnimationFrame(measure); };
    measure(); window.addEventListener("scroll", on, { passive: true }); window.addEventListener("resize", on);
    return () => { window.removeEventListener("scroll", on); window.removeEventListener("resize", on); if (raf) cancelAnimationFrame(raf); };
  }, []);
  const on = show && !hidden;
  return (
    <div className={cx("lx-sticky-cta fixed inset-x-0 bottom-0 z-40 border-t border-white/10 bg-[#030303] px-4 pb-[max(12px,env(safe-area-inset-bottom))] pt-3 sm:hidden", on ? "translate-y-0 opacity-100" : "pointer-events-none translate-y-full opacity-0")}
      aria-hidden={!on}>
      <StartCta className="w-full" tabIndex={on ? 0 : -1} center compact />
    </div>
  );
}

/* ------------------------------------------------------------------ page */
function useReveal() {
  React.useEffect(() => {
    if (reduced() || !("IntersectionObserver" in window)) return;
    const els = [...document.querySelectorAll<HTMLElement>(".lx-reveal")];
    for (const el of els) if (el.getBoundingClientRect().top < window.innerHeight) el.classList.add("lx-in");
    const io = new IntersectionObserver((es) => { for (const e of es) if (e.isIntersecting) { e.target.classList.add("lx-in"); io.unobserve(e.target); } }, { rootMargin: "0px 0px -8% 0px" });
    els.filter((el) => !el.classList.contains("lx-in")).forEach((el) => io.observe(el));
    document.documentElement.classList.add("lx-on");
    return () => { io.disconnect(); document.documentElement.classList.remove("lx-on"); };
  }, []);
}
export function Landing({ cookieOpen }: { cookieOpen: boolean }) {
  useReveal();
  const toHow = (e: React.MouseEvent) => {
    const section = document.getElementById("how");
    if (!section || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    section.focus({ preventScroll: true });
    section.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
  };
  return (
    <>
      {/* HERO: the engraved dial (one SVG, shading inside the file) sits behind the right side; text stays on flat black */}
      <section className={cx(INK, "relative overflow-hidden")} aria-labelledby="hero-h">
        <div className={cx(WRAP, "relative pb-20 pt-8 sm:pb-28 sm:pt-14 lg:pt-24")}>
          <div aria-hidden="true" className="pointer-events-none -mr-24 ml-auto w-[300px] sm:-mr-32 sm:w-[420px] lg:absolute lg:-right-[300px] lg:top-[-30px] lg:mr-0 lg:w-[780px] xl:-right-[240px]">
            <img src={dialArt} alt="" width={900} height={900} decoding="async" className="h-auto w-full select-none" />
          </div>
          <div className="relative z-10 -mt-24 sm:-mt-32 lg:mt-0 lg:max-w-[660px]">
            <Eyebrow dark>For coaches, course sellers and growth operators</Eyebrow>
            <h1 id="hero-h" className="font-display mt-6 text-balance text-[34px] leading-[1.06] text-[#ebe6da] sm:text-[50px] lg:text-[60px]">
              {FOUNDER_HERO.headlineLead} <span className="metal-text">{FOUNDER_HERO.headlineMetal}</span>
            </h1>
            <p className="mt-7 max-w-[38rem] text-pretty text-[16px] leading-relaxed text-[#c6bfb1] sm:text-[17.5px]">
              <strong className="font-semibold text-[#ebe6da]">{FOUNDER_HERO.intro}</strong> {FOUNDER_HERO.body} You approve anything that spends money or goes out.
            </p>
            <div className="mt-9 grid gap-3 sm:flex sm:items-center">
              <StartCta id="hero-cta" className="h-[52px] px-7" />
              <CtaLink href="#how" kind="ghost" className="h-[52px]" onClick={toHow}>See how it works</CtaLink>
            </div>
            <p className="mt-5 text-[13.5px] leading-relaxed text-[#9c9587]"><span className="font-semibold text-[#ebe6da]">$297 a month</span> or <span className="font-semibold text-[#ebe6da]">$2,497 a year</span>, 50,000 credits included every month · You approve what sends or spends · An AI assistant, not a person</p>
          </div>
          <div className="relative z-10 mt-16 sm:mt-24"><ProductStage /></div>
        </div>
      </section>

      {/* COMMITMENTS (where most pages put logos: we put what it will and won't do) */}
      <section aria-label="Our commitments" className={cx(INK, "border-y border-white/[0.08]")}>
        <ul className={cx(WRAP, "grid grid-cols-2 gap-x-5 lg:grid-cols-4")}>
          {[["Approval first", "Nothing is sent, posted or spent without your yes."], ["Costs shown first", "Every build quotes its credits before it starts."], ["Your caps", "Ad spend stays inside the limits you set."], ["No promises", "No income claims. An AI assistant, not a person."]].map(([t, x]) => (
            <li key={t} className="py-5 sm:py-8 sm:pr-6"><p className="flex items-center gap-2 text-[14.5px] font-semibold text-white sm:text-[15px]"><Tick className="text-[#d4c29a]" />{t}</p><p className="mt-1.5 text-[13.5px] leading-relaxed text-[#9c9587] sm:pl-6 sm:text-[14.5px]">{x}</p></li>
          ))}
        </ul>
      </section>

      {/* EVERYTHING IT RUNS FOR YOU */}
      <section id="everything" aria-labelledby="runs" className="scroll-mt-20 border-t border-white/[0.07] bg-[#030303] text-[#ebe6da]">
        <div className={cx(WRAP, "py-20 sm:py-32")}>
          <Eyebrow>Inside your membership</Eyebrow>
          <H2 id="runs" className="mt-4 max-w-[24ch]" lead="What do you want" rest="to work on?" />
          <p className="mt-5 max-w-[38rem] text-[16px] leading-relaxed text-[#bbb5ac]">Explore what you can make, what to bring and how to ask for it. Each example is yours to adapt in chat.</p>
          <Inventory />
        </div>
      </section>

      {/* ONE AI, THE WHOLE TEAM */}
      <section aria-labelledby="team" className={INK}>
        <div className={cx(WRAP, "py-20 sm:py-32")}>
          <Eyebrow dark>The team you'd otherwise hire</Eyebrow>
          <H2 id="team" dark className="mt-4 max-w-[22ch]" lead="You don't have a team?" rest="Now you have eleven, in one AI." />
          <p className="mt-5 max-w-[38rem] text-[17px] leading-relaxed text-[#b3ac9e]">Once you have an offer, you need a team to scale it, closers, setters, editors, someone on your pages and someone on your emails, and that's usually where people get stuck. This is the work that team would do, run by one AI you approve.</p>
          <TeamStack />
        </div>
      </section>

      {/* HOW IT WORKS */}
      <section id="how" tabIndex={-1} aria-labelledby="how-h" className="scroll-mt-20 border-t border-white/[0.07] bg-[#030303] text-[#ebe6da]">
        <div className={cx(WRAP, "py-20 sm:py-32")}>
          <Eyebrow>How it works</Eyebrow>
          <H2 id="how-h" className="mt-4" lead="Four steps." rest="Then it runs." />
          <Walkthrough />
        </div>
      </section>

      {/* A DAY WITH THE ASSISTANT */}
      <section aria-labelledby="day" className={INK}>
        <div className={cx(WRAP, "py-20 sm:py-32")}>
          <Eyebrow dark>A day with {PRODUCT_BRAND}</Eyebrow>
          <H2 id="day" dark className="mt-4 max-w-[20ch]" lead="While you're on calls," rest="it keeps moving, because speed is everything." />
          <Day />
        </div>
      </section>

      {/* WHAT THE WORK LOOKS LIKE */}
      <section aria-labelledby="what" className="border-t border-white/[0.07] bg-[#030303] text-[#ebe6da]">
        <div className={cx(WRAP, "py-20 sm:py-32")}>
          <Eyebrow>What the work looks like</Eyebrow>
          <H2 id="what" className="mt-4 max-w-[22ch]" lead="Finished work" rest="you can just go out and use." />
          <Bento />
        </div>
      </section>

      {/* WHY IT'S DIFFERENT */}
      <section aria-labelledby="diff" className={INK}>
        <div className={cx(WRAP, "py-20 sm:py-32")}>
          <Eyebrow dark>Why it's different</Eyebrow>
          <H2 id="diff" dark className="mt-4 max-w-[20ch]" lead="It's trained on my mind," rest="and it can actually do the work." />
          <DiffRows />
        </div>
      </section>

      {/* PRICE + FIT */}
      <section aria-labelledby="price" className="border-t border-white/[0.07] bg-[#030303] text-[#ebe6da]">
        <div className={cx(WRAP, "grid gap-12 py-20 sm:py-32 lg:grid-cols-[1fr_440px] lg:gap-20")}>
          <div>
            <Eyebrow>Pricing</Eyebrow>
            <H2 id="price" className="mt-4" lead="One membership." rest="Everything included." />
            <p className="mt-5 max-w-[32rem] text-[16.5px] leading-relaxed text-[#a39c8e]">Every action shows its credit price before it starts, and nothing is used until you say go. Membership is $297 a month or $2,497 a year, with 50,000 credits included each month on either plan.</p>
            <a href="/pricing" className="mt-6 inline-flex min-h-[44px] items-center gap-2 text-[15px] font-semibold underline decoration-[#3b3628] underline-offset-4 hover:decoration-[#ebe6da]">See pricing <Arrow /></a>
          </div>
          <div className="lx-reveal metal-edge engraved rounded-[16px] p-7 text-white sm:p-9">
            <p className="font-mono text-[11px] font-medium uppercase tracking-[0.14em] text-[#9c9587]">Membership</p>
            <p className="mt-3 flex items-baseline gap-2"><span className="font-display metal-text text-[56px] leading-none">$297</span><span className="text-[15px] text-[#9c9587]">a month</span></p>
            <p className="mt-2 text-[14px] text-[#9c9587]">or <span className="font-semibold text-[#ebe6da]">$2,497 a year</span></p>
            <ul className="mt-6 grid gap-3 text-[15px] text-[#d6d0c4]">{["50,000 credits every month, on either plan", "Your own private workspace", "Every action priced before it runs", "Nothing sends or spends without your yes"].map((x) => <li key={x} className="flex items-center gap-2.5"><Tick className="text-[#d4c29a]" />{x}</li>)}</ul>
            <span className="mt-8 grid"><StartCta className="w-full" center /></span>
          </div>
        </div>
        <div className={cx(WRAP, "pb-20 sm:pb-32")}>
          <h2 className="font-display text-[26px] sm:text-[34px]">Is it right for you?</h2>
          <div className="mt-8 grid gap-4 md:grid-cols-2">
            <div className="lx-reveal rounded-[14px] bg-[#0b0b0a] p-7 ring-1 ring-[#1f1d19]"><h3 className="text-[17px] font-semibold">It's built for you if</h3>
              <ul className="mt-4 grid gap-3 text-[15px] leading-relaxed text-[#c6bfb1]">{["You run webinars, for clients or for your own offer, and you can put one out every single week.", "You want the bottleneck found and fixed the same day, because speed is everything.", "You're bought into how we do it, and you'll actually run the plan."].map((x) => <li key={x} className="flex gap-2.5"><Tick className="mt-1 text-[#8ccf9f]" /><span>{x}</span></li>)}</ul></div>
            <div className="lx-reveal rounded-[14px] bg-[#0b0b0a] p-7 ring-1 ring-[#1f1d19]"><h3 className="text-[17px] font-semibold">It's not for you if</h3>
              <ul className="mt-4 grid gap-3 text-[15px] leading-relaxed text-[#c6bfb1]">{["You want guaranteed income. Nobody can honestly promise that.", "You want something that sends or spends without asking.", "You want a course to watch, or occasional advice.", "You won't use what it builds. I respect the hustle, it's just for another time."].map((x) => <li key={x} className="flex gap-2.5"><Dash className="mt-1 text-[#948d80]" />{x}</li>)}</ul></div>
          </div>
        </div>
      </section>

      {/* FAQ */}
      <section aria-labelledby="faq" className="border-t border-white/[0.07] bg-[#030303] text-[#ebe6da]">
        <div className={cx(WRAP, "grid gap-10 py-20 sm:py-32 lg:grid-cols-[1fr_1.6fr] lg:gap-20")}>
          <div><H2 id="faq" lead="The questions people ask me." /><p className="mt-4 text-[16px] text-[#a39c8e]">Anything else? Email <a className="underline underline-offset-4" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>.</p></div>
          <div className="divide-y divide-[#1f1d19] border-y border-[#1f1d19]">
            {FAQ.map(([q, a]) => (
              <details key={q} className="group">
                <summary className="flex min-h-[56px] cursor-pointer list-none items-center justify-between gap-4 py-4 text-[16.5px] font-medium [&::-webkit-details-marker]:hidden">
                  {q}<span aria-hidden="true" className="grid h-7 w-7 shrink-0 place-items-center rounded-full text-[18px] leading-none text-[#948d80] ring-1 ring-[#2b2820] transition-transform group-open:rotate-45">+</span>
                </summary>
                <p className="pb-5 pr-10 text-[15.5px] leading-relaxed text-[#b6afa1]">{a}</p>
              </details>
            ))}
          </div>
        </div>
      </section>

      {/* FINAL CTA */}
      <section aria-labelledby="final" className={cx(INK, "relative overflow-hidden")}>
        <div className={cx(WRAP, "relative py-24 text-center sm:py-36")}>
          <div className="mx-auto flex w-fit flex-col items-center gap-3"><Avatar size={88} /><AvatarLabel /></div>
          <h2 id="final" className="font-display mx-auto mt-8 max-w-[20ch] text-balance text-[32px] leading-[1.08] sm:text-[52px]">Nobody goes to sleep with <span className="metal-text">the same problem.</span></h2>
          <p className="mx-auto mt-5 max-w-[32rem] text-[17px] leading-relaxed text-[#bab3a5]">Membership is $297 a month or $2,497 a year, 50,000 credits a month included, and nothing goes out without your yes.</p>
          <div className="mt-9 flex flex-col items-stretch justify-center gap-3 sm:flex-row sm:items-center">
            <StartCta className="h-[52px] px-7 text-[16px]" center />
            <CtaLink href="#/signin" kind="ghost" className="h-[52px]">Sign in</CtaLink>
          </div>
          <p className="mt-6 text-[14px] text-[#9c9587]">Have an invite code? Use it when you sign up. Not ready? <a href="#/request" className="inline-flex min-h-[44px] items-center underline underline-offset-4 hover:text-white">Join the waitlist</a></p>
        </div>
      </section>
      <StickyCta hidden={cookieOpen} />
    </>
  );
}
