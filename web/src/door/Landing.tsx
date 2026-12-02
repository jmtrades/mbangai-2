/* Public landing v3 (15 Nov 2026): autonomy-led copy, the full "everything it runs for you" inventory (items not live for
   everyone carry a "Rolling out" tag), the one-AI team stack (roles only, no money figures) and an example day.
   Built on v2: Prerendered into door.html at build time (scripts/prerender-door.mjs) and hydrated, so the headline
   paints before any JavaScript runs. Section order (layout backbone kept from the reference study): hero with a working product
   visual, commitments strip, what it does (bento), who it's for, how it works (4-step walkthrough), why it's different (3 rows),
   price, fit, FAQ, final call to action, plus a mobile sticky call to action.
   Rules: no testimonials, logos, user counts, income or results claims, invented stats or urgency; every visual with sample data
   says "Example"; the avatar is always labelled as an AI avatar and never speaks as a person; no outside vendor names;
   the product is `${PRODUCT_BRAND}`, an AI assistant, not a person. Render-safe: nothing here reads window during render. */
import * as React from "react";
import { CONTACT_EMAIL, PRODUCT_BRAND } from "@/lib/brand";
import "./landing.css";
import avatarLoop from "./media/avatar-loop.mp4";
import avatarPoster from "./media/avatar-poster.webp";

const cx = (...a: (string | false | undefined | null)[]) => a.filter(Boolean).join(" ");
const INK = "bg-[#0b0a1f] text-white";
const WRAP = "mx-auto w-full max-w-[1200px] px-5 sm:px-8";
const reduced = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/* ------------------------------------------------------------------ small pieces */
function CtaLink({ href, children, kind = "solid", className, id, onClick, tabIndex }: { href: string; children: React.ReactNode; kind?: "solid" | "ghost" | "ink"; className?: string; id?: string; onClick?: (e: React.MouseEvent) => void; tabIndex?: number }) {
  return (
    <a id={id} href={href} onClick={onClick} tabIndex={tabIndex} className={cx(
      "inline-flex h-12 items-center justify-center gap-2 rounded-full px-6 text-[15px] font-semibold tracking-[-0.01em] transition-[background-color,transform] duration-200 active:scale-[0.98] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#ff6a2e]",
      kind === "solid" && "bg-[#ff6a2e] text-[#160b05] hover:bg-[#ff7f4a]",
      kind === "ghost" && "text-white ring-1 ring-white/20 hover:bg-white/[0.07]",
      kind === "ink" && "bg-[#17160f] text-white hover:bg-[#2b2a22]",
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
function StartCta({ className, id, tabIndex, label = "Start free with 500 credits", center }: { className?: string; id?: string; tabIndex?: number; label?: string; center?: boolean }) {
  const google = useGoogleOn();
  if (!google) return <CtaLink id={id} href="#/signup" className={className} tabIndex={tabIndex}>{label} <Arrow /></CtaLink>;
  return (
    <span className={cx("grid gap-2", center && "justify-items-center text-center")} data-google-signup="">
      <CtaLink id={id} href={GOOGLE_SIGNUP_HREF} className={cx("!bg-white !text-[#1f1f1f] ring-1 ring-black/15 hover:!bg-[#f4f4f4]", className)} tabIndex={tabIndex}><GoogleG /> Continue with Google</CtaLink>
      <span className="max-w-[26rem] text-[12px] leading-snug text-[#a8a6c4]">
        Free, 500 credits a month. By continuing with Google you agree to the <a className="underline underline-offset-2" href="/terms" target="_blank" rel="noopener" tabIndex={tabIndex}>terms</a> and <a className="underline underline-offset-2" href="/privacy" target="_blank" rel="noopener" tabIndex={tabIndex}>privacy policy</a>, and confirm you've read the <a className="underline underline-offset-2" href="/ai-disclaimer" target="_blank" rel="noopener" tabIndex={tabIndex}>AI disclaimer</a>. Or <a className="underline underline-offset-2" href="#/signup" tabIndex={tabIndex}>sign up with your email</a>.
      </span>
    </span>
  );
}
const Arrow = () => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8h9M8.5 4.5 12 8l-3.5 3.5" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" /></svg>;
const Example = ({ dark, className }: { dark?: boolean; className?: string }) => (
  <span className={cx("inline-flex items-center rounded-full px-2 py-[3px] text-[10.5px] font-semibold uppercase leading-none tracking-[0.08em]",
    dark ? "bg-white/10 text-white/80" : "bg-[#f1ece2] text-[#7a3a12] ring-1 ring-[#e6dccb]", className)}>Example</span>
);
const Tick = ({ className }: { className?: string }) => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className={cx("shrink-0", className)}><circle cx="8" cy="8" r="8" fill="currentColor" opacity=".14" /><path d="M4.8 8.2l2.1 2.1 4.3-4.6" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>;
const Dash = ({ className }: { className?: string }) => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className={cx("shrink-0", className)}><circle cx="8" cy="8" r="8" fill="currentColor" opacity=".14" /><path d="M5.5 5.5l5 5M10.5 5.5l-5 5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>;
const Eyebrow = ({ children, dark }: { children: React.ReactNode; dark?: boolean }) => (
  <p className={cx("text-[11.5px] font-medium uppercase tracking-[0.1em] sm:text-[12.5px] sm:tracking-[0.14em]", dark ? "text-[#a8a6c4]" : "text-[#66645b]")}>{children}</p>
);
/* Two-tone section heading: a statement, then a quieter supporting clause in the same sentence. */
function H2({ id, lead, rest, dark, className }: { id: string; lead: string; rest?: string; dark?: boolean; className?: string }) {
  return (
    <h2 id={id} className={cx("lx-tight text-balance text-[34px] font-semibold leading-[1.04] sm:text-[48px] lg:text-[56px]", dark ? "text-white" : "text-[#17160f]", className)}>
      {lead}{rest ? <> <span className={dark ? "text-[#8f8dab]" : "text-[#7b786d]"}>{rest}</span></> : null}
    </h2>
  );
}

/* The labelled AI avatar: a muted loop that only loads after the page is ready and only plays while on screen. Reduced motion: a still. */
function Avatar({ size, className, still }: { size: number; className?: string; still?: boolean }) {
  const ref = React.useRef<HTMLVideoElement>(null);
  React.useEffect(() => {
    const v = ref.current; if (!v || still || reduced()) return;
    let io: IntersectionObserver | undefined;
    const start = () => {
      v.src = avatarLoop; v.load();
      io = new IntersectionObserver(([e]) => { if (e.isIntersecting) v.play().catch(() => {}); else v.pause(); });
      io.observe(v);
    };
    const t = window.setTimeout(start, 1200);   // after first paint and hydration, so it never competes with the headline
    return () => { window.clearTimeout(t); io?.disconnect(); };
  }, [still]);
  return (
    <span className={cx("relative block shrink-0 overflow-hidden rounded-full bg-[#1d1a4a] ring-1 ring-white/15", className)} style={{ width: size, height: size }}>
      <video ref={ref} poster={avatarPoster} muted loop playsInline preload="none" aria-hidden="true" tabIndex={-1} width={size} height={size}
        className="h-full w-full scale-[1.04] object-cover" />
    </span>
  );
}
const AvatarLabel = ({ className }: { className?: string }) => (
  <span className={cx("inline-flex items-center gap-1.5 rounded-full bg-[#17160f] px-2 py-[3px] text-[11px] font-medium leading-none text-white ring-1 ring-white/15", className)}>
    <span className="h-1.5 w-1.5 rounded-full bg-[#4cc38a]" aria-hidden="true" />AI avatar
  </span>
);

/* ------------------------------------------------------------------ the product visual (rebuilt from the app's own components)
   Tokens are the app's (index.css): warm paper workspace, dark sidebar, signal orange. Chips mirror components/sources.tsx
   (dashed "Programme library" chip with a ref), the approval card mirrors components/ExecCards.tsx ("Ready for your approval",
   "This spends money"), the cost line mirrors components/CostConfirmCard.tsx. All text is sample content. */
const ANSWER = "On it. I'll write the hook, build the registration page, write four show-up reminders and three ad angles, then queue anything that sends or spends for your yes. The hook first: lead with the cost of waiting.";
const HOOK = "“Your first high-ticket client won't come from more content. It comes from one conversation, done right.”";
function Words({ text, start, step = 0.035, className }: { text: string; start: number; step?: number; className?: string }) {
  return <span className={className}>{text.split(" ").map((w, i) => <span key={i} className="lx-w" style={{ animationDelay: `${(start + i * step).toFixed(2)}s` }}>{w} </span>)}</span>;
}
const d = (s: number) => ({ animationDelay: `${s}s` });

function CiteChip({ refId, label, lib }: { refId?: string; label: string; lib?: boolean }) {
  return (
    <span className={cx("inline-flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11.5px] leading-5",
      lib ? "border-dashed border-[#cfcabd] bg-[#ebe9e2]/60 text-[#55534a]" : "border-[#e2dfd5] bg-[#fbfaf7] text-[#17160f]")}>
      {refId ? <span className="text-[10px] font-medium tabular-nums text-[#66645b]">{refId}</span> : null}<span className="truncate">{label}</span>
    </span>
  );
}
function ApprovalCard({ className, style }: { className?: string; style?: React.CSSProperties }) {
  return (
    <div className={cx("w-[300px] max-w-full rounded-[14px] bg-[#fffefb] p-4 text-[#17160f] shadow-[0_24px_60px_-12px_rgba(5,4,20,0.55)] ring-1 ring-[#e2dfd5]", className)} style={style}>
      <div className="flex items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-[12px] font-semibold"><span className="h-1.5 w-1.5 rounded-full bg-[#c4410e]" />Ready for your approval</p>
        <span className="text-[11px] text-[#66645b]">Ads</span>
      </div>
      <p className="mt-2 text-[14px] font-semibold leading-snug">Webinar campaign, 3 angles</p>
      <p className="mt-1 text-[12px] font-medium text-[#985300]">This spends money</p>
      <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-1.5 rounded-[10px] bg-[#f6f5f1] px-3 py-2.5 text-[12px]">
        <dt className="text-[#66645b]">Daily budget</dt><dd className="text-right font-medium tabular-nums">£20</dd>
        <dt className="text-[#66645b]">Your cap</dt><dd className="text-right font-medium tabular-nums">£140 a week</dd>
        <dt className="text-[#66645b]">Status</dt><dd className="text-right font-medium">Paused</dd>
      </dl>
      <div className="mt-3 flex gap-2 text-[12.5px] font-semibold">
        <span className="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-[8px] bg-[#17160f] text-white"><Tick className="text-white" />Approve</span>
        <span className="inline-flex h-8 items-center justify-center rounded-[8px] px-3 ring-1 ring-[#d8d4c8]">Edit</span>
        <span className="inline-flex h-8 items-center justify-center rounded-[8px] px-3 text-[#55534a]">Not now</span>
      </div>
    </div>
  );
}
const NAV = [["Ask", true], ["Build", false], ["Approvals", false], ["Library", false], ["Reports", false]] as const;
const BUILD: [string, "done" | "run" | "wait", string][] = [["Bottleneck: show-up rate", "done", "Found"], ["Registration page", "done", "Ready"], ["Webinar outline, 14 slides", "done", "Ready"], ["Reminder emails, 4", "run", "Writing"], ["Ads, 3 angles", "wait", "Needs your yes"]];

function ProductStage() {
  return (
    <figure className="relative mx-auto w-full" aria-labelledby="stage-cap">
      <div aria-hidden="true" className="relative">
        {/* app window */}
        <div className="lx-rise overflow-hidden rounded-[16px] bg-[#f6f5f1] text-left text-[#17160f] ring-1 ring-white/15" style={d(0.15)}>
          <div className="relative flex h-11 items-center gap-3 border-b border-[#e2dfd5] bg-[#fbfaf7] px-4">
            <span className="flex gap-1.5"><i className="h-2.5 w-2.5 rounded-full bg-[#d8d4c8]" /><i className="h-2.5 w-2.5 rounded-full bg-[#d8d4c8]" /><i className="h-2.5 w-2.5 rounded-full bg-[#d8d4c8]" /></span>
            <span className="absolute left-1/2 hidden -translate-x-1/2 text-[12px] font-medium text-[#55534a] md:block">Ask · Webinar launch for the 12-week programme</span>
            <span className="ml-auto flex items-center gap-2 text-[12px] text-[#66645b]"><span className="hidden sm:inline">Your workspace</span><Example /></span>
          </div>
          <div className="grid md:grid-cols-[176px_1fr] lg:grid-cols-[176px_1fr_300px]">
            {/* sidebar (the app's dark sidebar) */}
            <div className="hidden flex-col gap-0.5 bg-[#12110d] p-3 text-[13px] text-[#c9c6bb] md:flex">
              <p className="px-2 pb-2 pt-1 text-[11px] font-medium uppercase tracking-[0.1em] text-[#8f8c81]">Workspace</p>
              {NAV.map(([t, on]) => (
                <span key={t} className={cx("flex items-center justify-between rounded-[8px] px-2 py-1.5", on && "bg-[#1f1d17] text-white")}>
                  {t}{t === "Approvals" ? <span className="rounded-full bg-[#ff6a2e] px-1.5 text-[10.5px] font-semibold leading-[18px] text-[#160b05]">3</span> : null}
                </span>
              ))}
              <div className="mt-auto rounded-[10px] bg-[#1a1813] p-2.5 text-[11.5px] leading-snug text-[#a9a69a]">Credits<span className="mt-1 block text-[15px] font-semibold tabular-nums text-white">380</span>left this month</div>
            </div>
            {/* chat */}
            <div className="grid content-start gap-3.5 p-4 pb-12 sm:min-h-[392px] sm:p-6">
              <p className="lx-rise ml-auto max-w-[88%] rounded-[14px] rounded-br-[4px] bg-[#17160f] px-3.5 py-2.5 text-[13.5px] leading-snug text-white" style={d(0.3)}>
                Plan and build my webinar launch. My buyers are new coaches who've never sold a high-ticket offer.
              </p>
              <div className="relative max-w-[96%]">
                <span className="lx-think absolute left-0 top-1 flex gap-1" style={d(0.5)}><i className="h-1.5 w-1.5 rounded-full bg-[#66645b]" /><i className="h-1.5 w-1.5 rounded-full bg-[#66645b]" /><i className="h-1.5 w-1.5 rounded-full bg-[#66645b]" /></span>
                <p className="text-[13.5px] leading-relaxed text-[#2b2a22]"><Words text={ANSWER} start={0.9} step={0.018} /></p>
                <p className="mt-2.5 rounded-[10px] border-l-2 border-[#c4410e] bg-[#fbfaf7] px-3 py-2 text-[13.5px] font-medium leading-snug ring-1 ring-[#e2dfd5]"><Words text={HOOK} start={1.6} step={0.02} /></p>
                <div className="lx-fade mt-3 flex flex-wrap items-center gap-1.5" style={d(2.0)}>
                  <CiteChip lib refId="L14" label="Programme library · Webinar hooks" />
                  <CiteChip label="Your offer profile" />
                  <span className="text-[11.5px] text-[#66645b]">Where this comes from · 2 sources</span>
                </div>
              </div>
              <div className="lx-slide mt-1 hidden flex-wrap items-center sm:flex justify-between gap-3 rounded-[12px] bg-[#fbfaf7] px-3.5 py-3 ring-1 ring-[#e2dfd5]" style={d(2.3)}>
                <div className="text-[12.5px] leading-snug"><p className="font-semibold">Run the whole launch build?</p><p className="text-[#66645b]">240 credits · 140 left after · nothing used until you say go</p></div>
                <span className="flex gap-2 text-[12px] font-semibold"><span className="rounded-[8px] bg-[#17160f] px-3 py-1.5 text-white">Go ahead</span><span className="rounded-[8px] px-3 py-1.5 ring-1 ring-[#d8d4c8]">Cancel</span></span>
              </div>
            </div>
            {/* build panel */}
            <div className="hidden border-l border-[#e2dfd5] bg-[#fbfaf7] p-5 lg:block">
              <p className="text-[11px] font-medium uppercase tracking-[0.1em] text-[#66645b]">Running on its own · Webinar launch</p>
              <ul className="mt-3 grid gap-2">
                {BUILD.map(([t, s, l], i) => (
                  <li key={t} className="lx-rise rounded-[10px] bg-[#fffefb] px-3 py-2.5 text-[12.5px] ring-1 ring-[#e2dfd5]" style={d(0.5 + i * 0.2)}>
                    <span className="flex items-center justify-between gap-2"><span className="font-medium">{t}</span>
                      <span className={cx("text-[11px] font-medium", s === "done" ? "text-[#1a7049]" : s === "run" ? "text-[#c4410e]" : "text-[#66645b]")}>{l}</span></span>
                    {s === "run" ? <span className="mt-2 block h-1 overflow-hidden rounded-full bg-[#ebe9e2]"><span className="lx-fill block h-full w-full scale-x-[0.72] rounded-full bg-[#c4410e]" style={d(1.2)} /></span> : null}
                  </li>
                ))}
              </ul>
              <div className="lx-rise mt-4 rounded-[10px] bg-[#fffefb] p-3 ring-1 ring-[#e2dfd5]" style={d(1.4)}>
                <p className="text-[11px] text-[#66645b]">Registration page · preview</p>
                <div className="mt-2 rounded-[8px] bg-[#17160f] p-3">
                  <span className="block h-2 w-3/4 rounded-full bg-white/80" /><span className="mt-1.5 block h-2 w-1/2 rounded-full bg-white/80" />
                  <span className="mt-3 block h-1.5 w-full rounded-full bg-white/25" /><span className="mt-1 block h-1.5 w-5/6 rounded-full bg-white/25" />
                  <span className="mt-3 inline-block h-5 w-24 rounded-full bg-[#ff6a2e]" />
                </div>
              </div>
            </div>
          </div>
        </div>
        {/* floating approval card */}
        <ApprovalCard className="lx-slide relative mx-auto -mt-8 sm:absolute sm:-bottom-10 sm:right-6 sm:mt-0 lg:-right-6" style={d(2.6)} />
        {/* floating labelled avatar: the assistant reading its answer aloud */}
        <div className="lx-pop absolute -top-8 left-3 flex items-center gap-3 rounded-full bg-[#14123a] py-1.5 pl-1.5 pr-4 ring-1 ring-white/15 sm:-left-6 sm:-top-9" style={d(0.6)}>
          <Avatar size={56} />
          <span className="grid gap-1">
            <AvatarLabel />
            <span className="flex items-center gap-2 text-[12px] text-white/80">Reading the answer aloud
              <span className="lx-wave flex h-3 items-end gap-[2px]">{[0, 1, 2, 3, 4].map((i) => <i key={i} className="block h-3 w-[2px] rounded-full bg-[#ff8a52]" />)}</span>
            </span>
          </span>
        </div>
      </div>
      <figcaption id="stage-cap" className="mt-8 text-center text-[12.5px] text-[#a8a6c4] sm:mt-16">
        Example: the {PRODUCT_BRAND} workspace with sample content, not a real member's work or results. The avatar is AI-generated.
      </figcaption>
    </figure>
  );
}

/* ------------------------------------------------------------------ bento visuals (small, honest, each labelled Example) */
const Card = ({ className, children, title, text }: { className?: string; children: React.ReactNode; title: string; text: string }) => (
  <article className={cx("lx-reveal flex flex-col overflow-hidden rounded-[20px] bg-[#fbfaf7] ring-1 ring-[#e2dfd5]", className)}>
    <div className="p-6 pb-0 sm:p-7 sm:pb-0"><h3 className="text-[18px] font-semibold tracking-[-0.02em]">{title}</h3><p className="mt-1.5 max-w-[34rem] text-[15px] leading-relaxed text-[#55534a]">{text}</p></div>
    <div className="relative mt-6 flex-1 px-6 pb-6 sm:px-7 sm:pb-7" aria-hidden="true">{children}</div>
  </article>
);
const Panel = ({ children, className }: { children: React.ReactNode; className?: string }) => (
  <div className={cx("relative h-full rounded-[14px] bg-[#f6f5f1] p-4 ring-1 ring-[#e2dfd5]", className)}><Example className="absolute right-3 top-3" />{children}</div>
);
function Bento() {
  return (
    <div className="mt-12 grid gap-4 sm:mt-16 md:grid-cols-6">
      <Card className="md:col-span-4" title="A coach that knows the method" text="Ask anything about growing your business. Answers follow the programme's method, step by step, and show where they come from.">
        <Panel>
          <p className="max-w-[85%] text-[13px] font-medium">Why do people register for my webinar but not turn up?</p>
          <p className="mt-2 text-[13px] leading-relaxed text-[#2b2a22]">Usually the gap between sign-up and start is too long and too quiet. Shorten it to 48 hours and send three reminders, each with a reason to show up.</p>
          <div className="mt-3 flex flex-wrap gap-1.5"><CiteChip lib refId="L22" label="Programme library · Show-up rate" /><CiteChip label="Your webinar dates" /></div>
        </Panel>
      </Card>
      <Card className="md:col-span-2" title="Pages that publish when you say" text="Landing, registration, sales and thank-you pages, written for your buyer.">
        <Panel className="grid place-items-center">
          <div className="w-full max-w-[220px] rounded-[10px] bg-[#fffefb] p-3 ring-1 ring-[#e2dfd5]">
            <span className="block h-2 w-4/5 rounded-full bg-[#17160f]" /><span className="mt-1.5 block h-2 w-3/5 rounded-full bg-[#17160f]" />
            <span className="mt-3 block h-1.5 w-full rounded-full bg-[#d8d4c8]" /><span className="mt-1 block h-1.5 w-11/12 rounded-full bg-[#d8d4c8]" /><span className="mt-1 block h-1.5 w-4/5 rounded-full bg-[#d8d4c8]" />
            <span className="mt-3 block h-6 w-28 rounded-full bg-[#ff6a2e]" />
          </div>
        </Panel>
      </Card>
      <Card className="md:col-span-2" title="VSLs and webinars" text="Scripts, outlines and slides, timed and structured.">
        <Panel><ul className="mt-5 grid gap-2 text-[12.5px]">{[["00:00", "Hook: the cost of waiting"], ["02:10", "The three mistakes"], ["09:30", "Proof you can show"], ["14:45", "The offer, plainly"]].map(([t, s]) => <li key={t} className="flex gap-3"><span className="tabular-nums text-[#66645b]">{t}</span><span className="font-medium">{s}</span></li>)}</ul></Panel>
      </Card>
      <Card className="md:col-span-2" title="Ads in several angles" text="Hooks, copy and creative briefs. Practice mode spends nothing.">
        <Panel><ul className="mt-5 grid gap-2 text-[12.5px]">{["Angle 1 · The cost of waiting", "Angle 2 · The first call", "Angle 3 · Proof, not promises"].map((a) => <li key={a} className="rounded-[8px] bg-[#fffefb] px-2.5 py-2 font-medium ring-1 ring-[#e2dfd5]">{a}</li>)}</ul></Panel>
      </Card>
      <Card className="md:col-span-2" title="Follow-up that actually happens" text="Reminders and follow-ups, queued for your yes.">
        <Panel><ol className="mt-5 grid gap-2.5 border-l border-[#d8d4c8] pl-3 text-[12.5px]">{[["Day 0", "Thanks for booking"], ["Day 1", "What to prepare"], ["On the day", "See you at 3pm"]].map(([a, b]) => <li key={a}><span className="text-[#66645b]">{a}</span> · <span className="font-medium">{b}</span></li>)}</ol></Panel>
      </Card>
      <Card className="md:col-span-3" title="A weekly report you can read in a minute" text="What was done, what happened, what's next, and the credits each action used.">
        <Panel>
          <div className="mt-6 flex h-20 items-end gap-2">{[34, 52, 41, 66, 58, 74, 62].map((h, i) => <span key={i} className={cx("flex-1 rounded-t-[4px]", i === 5 ? "bg-[#c4410e]" : "bg-[#d8d4c8]")} style={{ height: `${h}%` }} />)}</div>
          <p className="mt-3 text-[12px] text-[#55534a]">Registrations by day, sample week</p>
        </Panel>
      </Card>
      <Card className="md:col-span-3" title="One queue for everything outgoing" text="Emails, messages, posts, pages and ad changes wait here. Approve, edit or bin.">
        <Panel><ul className="mt-5 grid gap-2 text-[12.5px]">{[["Email", "Webinar reminder", "This sends a message"], ["Ad", "New campaign, paused", "This spends money"], ["Page", "Registration page", "This publishes a page"]].map(([k, t, g]) => (
          <li key={k} className="flex items-center justify-between gap-3 rounded-[8px] bg-[#fffefb] px-3 py-2 ring-1 ring-[#e2dfd5]"><span><span className="font-medium">{k}</span> · {t}<span className="block text-[11.5px] text-[#985300]">{g}</span></span><span className="rounded-[6px] bg-[#17160f] px-2 py-1 text-[11.5px] font-semibold text-white">Approve</span></li>))}</ul></Panel>
      </Card>
    </div>
  );
}

/* ------------------------------------------------------------------ walkthrough: 4 steps, sticky screen on desktop, stacked on mobile */
const STEPS: { t: string; d: string; screen: () => React.ReactNode }[] = [
  { t: "Tell it about your business", d: "A guided set-up covers your offer, your buyer, your price, the proof you can actually show and how you talk. Once. Edit it any time.",
    screen: () => (<Screen title="Business profile">{[["Offer", "12-week coaching programme"], ["Buyer", "New coaches, first high-ticket clients"], ["Price", "£1,500"], ["Proof you can show", "2 case studies, with permission"], ["How you sound", "Direct, warm, no hype"]].map(([k, v]) => <Row key={k} k={k} v={v} />)}</Screen>) },
  { t: "Get your plan", d: "It finds what's holding you back right now (offer, funnel, traffic or follow-up) and coaches you through the next moves.",
    screen: () => (<Screen title="Your plan this week"><p className="rounded-[10px] bg-[#fbe7dd] px-3 py-2.5 text-[13px]"><span className="font-semibold">Bottleneck:</span> follow-up. Leads go quiet after they register.</p>
      <ul className="mt-3 grid gap-2 text-[13px]">{["Shorten the gap to the webinar to 48 hours", "Add three show-up reminders", "Call back everyone who missed it"].map((x, i) => <li key={x} className="flex items-center gap-2.5 rounded-[10px] bg-[#fffefb] px-3 py-2.5 ring-1 ring-[#e2dfd5]"><span className="grid h-5 w-5 place-items-center rounded-full bg-[#17160f] text-[11px] font-semibold text-white">{i + 1}</span>{x}</li>)}</ul></Screen>) },
  { t: "Let it build", d: "Ask for a page, a VSL script, a webinar, an ad campaign or a follow-up sequence. It's written for your offer, and the credit cost is shown before it starts.",
    screen: () => (<Screen title="Build · Show-up reminders"><div className="rounded-[10px] bg-[#fffefb] p-3 ring-1 ring-[#e2dfd5] text-[13px]"><p className="font-semibold">Write 3 reminder emails?</p><p className="text-[#66645b]">60 credits · nothing used until you say go</p>
      <div className="mt-2.5 flex gap-2 text-[12px] font-semibold"><span className="rounded-[8px] bg-[#17160f] px-3 py-1.5 text-white">Go ahead</span><span className="rounded-[8px] px-3 py-1.5 ring-1 ring-[#d8d4c8]">Cancel</span></div></div>
      <ul className="mt-3 grid gap-2 text-[13px]">{[["48 hours before", "Ready"], ["Morning of", "Ready"], ["10 minutes before", "Writing"]].map(([a, b]) => <li key={a} className="flex justify-between rounded-[10px] bg-[#fffefb] px-3 py-2.5 ring-1 ring-[#e2dfd5]"><span>{a}</span><span className={b === "Ready" ? "text-[#1a7049]" : "text-[#c4410e]"}>{b}</span></li>)}</ul></Screen>) },
  { t: "Approve it, then it runs", d: "Every email, message, post, page and ad change waits for your yes. Approve it and it goes out, then it follows up and reports back every week.",
    screen: () => (<Screen title="Waiting for your approval"><div className="grid place-items-center py-1"><ApprovalCard className="!shadow-none" /></div></Screen>) },
];
function Row({ k, v }: { k: string; v: string }) {
  return <div className="flex items-baseline justify-between gap-4 border-b border-[#e2dfd5] py-2.5 text-[13px] last:border-0"><span className="text-[#66645b]">{k}</span><span className="text-right font-medium">{v}</span></div>;
}
function Screen({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-[18px] bg-[#f6f5f1] p-2 ring-1 ring-[#e2dfd5]" aria-hidden="true">
      <div className="rounded-[13px] bg-[#fbfaf7] p-4 ring-1 ring-[#e2dfd5] sm:p-5">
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
    const io = new IntersectionObserver((es) => { for (const e of es) if (e.isIntersecting) setActive(Number((e.target as HTMLElement).dataset.i)); }, { rootMargin: "-45% 0px -45% 0px" });
    refs.current.forEach((el) => el && io.observe(el)); return () => io.disconnect();
  }, []);
  return (
    <div className="mt-12 grid gap-10 sm:mt-16 lg:grid-cols-[1fr_1.05fr] lg:gap-16">
      <ol className="grid gap-6 lg:gap-0">
        {STEPS.map((s, i) => (
          <li key={s.t} ref={(el) => { refs.current[i] = el; }} data-i={i} className="lx-reveal lg:flex lg:min-h-[48vh] lg:items-center">
            <div className={cx("w-full border-l-2 pl-5 transition-colors duration-300 sm:pl-6", active === i ? "border-[#c4410e]" : "border-[#e2dfd5]")}>
              <p className="text-[13px] font-semibold tabular-nums text-[#c4410e]">Step {i + 1} of 4</p>
              <h3 className={cx("mt-1.5 text-[24px] font-semibold tracking-[-0.03em] transition-colors duration-300 sm:text-[30px]", active === i ? "text-[#17160f]" : "lg:text-[#8a877c]")}>{s.t}</h3>
              <p className="mt-2 max-w-[30rem] text-[16px] leading-relaxed text-[#55534a]">{s.d}</p>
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
    { t: "It knows the method.", r: "Not the whole internet.", d: "Answers follow the programme's method and your own business profile, and show where each part comes from. If it doesn't know, it says so.",
      v: (<div className="grid gap-2 text-[13px]"><div className="rounded-[12px] bg-white/[0.06] p-4 ring-1 ring-white/10"><p className="text-white/85">Where this comes from · 2 sources</p>
        <ul className="mt-3 grid gap-2 text-white/70"><li className="border-l-2 border-white/20 pl-3"><span className="text-white">L14 · Programme library</span><span className="block">Webinar hooks that hold attention</span></li><li className="border-l-2 border-white/20 pl-3"><span className="text-white">Your offer profile</span><span className="block">Buyer: new coaches, first high-ticket clients</span></li></ul></div></div>) },
    { t: "It talks you through it.", r: "Out loud, if you like.", d: "Answers can be read aloud by a labelled AI avatar, so it feels like a session, not a search box. It's always marked as AI, and the text is always there.",
      v: (<div className="flex items-center gap-4 rounded-[12px] bg-white/[0.06] p-4 ring-1 ring-white/10"><Avatar size={88} still /><div className="grid gap-2"><AvatarLabel /><p className="text-[13.5px] leading-snug text-white/80">“Let's fix your show-up rate first. Three reminders, starting 48 hours out.”</p></div></div>) },
    { t: "It asks before it acts.", r: "Every time.", d: "Nothing is sent, posted, published or spent until you approve it. Ad spend stays inside caps you set. Every build shows its credit cost first.",
      v: (<div className="grid place-items-center"><ApprovalCard /></div>) },
  ];
  return (
    <div className="mt-12 grid gap-16 sm:mt-20 sm:gap-24">
      {rows.map((x, i) => (
        <div key={x.t} className="lx-reveal grid items-center gap-8 md:grid-cols-2 md:gap-16">
          <div className={i % 2 ? "md:order-2" : undefined}>
            <h3 className="lx-tight text-[28px] font-semibold leading-[1.08] text-white sm:text-[36px]">{x.t} <span className="text-[#8f8dab]">{x.r}</span></h3>
            <p className="mt-4 max-w-[30rem] text-[16.5px] leading-relaxed text-[#b9b7d0]">{x.d}</p>
          </div>
          <div className="relative" aria-hidden="true"><Example dark className="absolute -top-3 right-0 z-10" />{x.v}</div>
        </div>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ everything it runs for you (the full inventory)
   Every item maps to a real part of the product. Items marked R are built but not switched on for every member yet, and the
   page says so ("Rolling out"). Source of truth for statuses: the 15 Nov readiness review. Never add an item that doesn't exist. */
type Item = string | [string, "R" | "S"];   // R = Rolling out (built, being switched on); S = Coming soon (B-08: not working on live yet)
const RUNS: { g: string; items: Item[] }[] = [
  { g: "24/7 coaching", items: ["Ask anything, day or night", "Coached in the programme's method", "Remembers your business", "Finds your one bottleneck", "Your next moves, in order", "Objection and script practice", "Feedback on anything you paste", ["Cited lessons on every answer", "R"]] },
  { g: `Talk to ${PRODUCT_BRAND}`, items: [["Speak your question", "S"], ["Hear every answer read aloud", "R"], ["Talking AI avatar sessions", "R"], ["Live voice and video calls with the AI", "S"]] },
  { g: "Reviews", items: ["Sales call reviews", ["Loom reviews, from the link", "R"], "Ad reviews", "Funnel and page reviews", "VSL reviews", "Webinar reviews", ["Watches the recording itself", "R"]] },
  { g: "Offer and positioning", items: ["Niche and ideal client", "Offer stack", "Unique mechanism", "Price and value logic", "Messaging in your buyer's words"] },
  { g: "Research", items: ["Market research", "Competitor ad breakdowns", "Reads any web page", "Where your buyers hang out", "Who to contact, and how many a day"] },
  { g: "Getting clients", items: ["Outreach plan", "DM, email and video-pitch scripts", "Follow-up sequences", "Sales call scripts", "Objection handling", "Lead qualifying", ["Books calls into your calendar", "R"]] },
  { g: "Funnels and pages", items: ["Funnel maps", "Landing pages", "Registration pages", "Sales pages", "Thank-you pages", "Lead magnets", "Publishes when you approve", ["Your own domain", "R"]] },
  { g: "VSLs", items: ["Full scripts with timings", "Hooks", "Story, mechanism, offer, call to action", "VSL reviews", ["VSL funnel builds", "R"]] },
  { g: "Webinars", items: ["Webinar plan", "Slide-by-slide script", "The pitch", "Registration page", "Scheduling and the webinar room", "Calendar invites", "Show-up plan"] },
  { g: "Ads", items: ["Angles and hooks", "Ad copy, 3+ variations", "Creative briefs", "Static ad creatives", "Ads cut from your own footage", "Video ad scripts", "Carousels", "Campaign plans with kill and scale rules", "Practice campaigns that spend nothing", ["UGC-style and studio video ads", "R"], ["Launch and optimise in your Meta account", "R"]] },
  { g: "Follow-up", items: ["Lead follow-up sequences", "Show-up reminders", "Win-back emails", "Renewal scripts", "Saved as drafts until your inbox is connected", ["Sends from your connected inbox", "R"]] },
  { g: "Onboarding and your scaling plan", items: ["Guided set-up", "Business memory", "A scaling plan on your numbers", "90-day client delivery plans", "Kickoff agendas and welcome messages", ["Goals that turn into a running plan", "R"]] },
  { g: "Accountability", items: ["Check-ins", "Weekly scorecard", "This week's actions, with owners", "Progress against your plan"] },
  { g: "Reporting", items: ["Weekly report", "KPI tree and targets", "Financial model", "Client reports, drafted", "Credits used per action", "A log of everything it did"] },
  { g: "Content and team", items: ["Content pillars", "Two-week posting plan", "Short-form scripts", "Fulfilment system and SOPs", "Retention and upsell plans", "Hiring plan and role scorecards"] },
  { g: "Watch it work", items: ["Live progress on every job", "Every step it took, on the record", ["Its own computer and browser", "R"], ["Recurring jobs on a schedule", "R"], ["Connects to the apps you use", "R"]] },
  { g: "Your command centre", items: ["Everything in one view", "What's waiting for you", "Credits and usage", "Activity across your workspace"] },
  { g: "Control and approvals", items: ["One queue for everything outgoing", "Approve, edit or bin", "Spend caps you set", "Cost shown before it starts", "Practice mode", "Private workspace", "Plain warnings: “This spends money”"] },
];
const RUNS_SOON = RUNS.reduce((n, x) => n + x.items.filter((i) => typeof i !== "string" && i[1] === "R").length, 0);
const RUNS_LATER = RUNS.reduce((n, x) => n + x.items.filter((i) => typeof i !== "string" && i[1] === "S").length, 0);
const RUNS_LIVE = RUNS.reduce((n, x) => n + x.items.length, 0) - RUNS_SOON - RUNS_LATER;
const Soon = ({ later }: { later?: boolean }) => <span className="ml-1 inline-flex -translate-y-px items-center rounded-full bg-[#f1ece2] px-1.5 py-[2px] align-middle text-[10px] font-semibold uppercase leading-none tracking-[0.06em] text-[#7a3a12] ring-1 ring-[#e6dccb]">{later ? "Coming soon" : "Rolling out"}</span>;
function Inventory() {
  return (
    <div className="mt-12 grid gap-x-10 sm:mt-16 md:grid-cols-2 lg:grid-cols-3">
      {RUNS.map(({ g, items }) => (
        <article key={g} className="lx-reveal border-t border-[#d8d4c8] py-6">
          <h3 className="flex items-baseline gap-3 text-[17px] font-semibold tracking-[-0.02em]"><span className="lx-tight w-9 shrink-0 text-[28px] font-semibold leading-none tabular-nums text-[#c4410e]">{items.length}</span>{g}</h3>
          <p className="mt-3 text-[14.5px] leading-[1.75] text-[#4a483f] sm:pl-12">
            {items.map((it, i) => {
              const [t, r] = typeof it === "string" ? [it, ""] : it;
              return <React.Fragment key={t}>{i ? <span aria-hidden="true" className="px-1.5 text-[#b5b1a5]">·</span> : null}<span className={r ? "text-[#7b786d]" : undefined}>{t}{r ? <Soon later={r === "S"} /> : null}</span></React.Fragment>;
            })}
          </p>
        </article>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ one AI, the whole team (value stack: roles only, never money) */
const TEAM: [string, string, boolean?][] = [
  ["Business coach", "Coaching in the programme's method, on your numbers, 24/7"],
  ["Strategist", "Finds the one bottleneck and sets the next moves"],
  ["Researcher", "Your market, your competitors' ads, your buyer's words"],
  ["Copywriter", "Pages, emails, ads and scripts, written for your offer"],
  ["Funnel builder", "Maps the funnel, builds the pages, publishes on your yes"],
  ["VSL and webinar writer", "Timed scripts, slide-by-slide decks, the pitch"],
  ["Ad creative and editor", "Static ads, carousels and cuts from your own footage"],
  ["Media buyer", "Campaign plans, budgets, kill and scale rules; live launches rolling out", true],
  ["Appointment setter", "Qualifies leads and drafts every follow-up; calendar booking rolling out", true],
  ["Sales call reviewer", "Reviews your calls and fixes the objections"],
  ["Ops and reporting", "Weekly report, scorecard and check-ins"],
];
function TeamStack() {
  return (
    <div className="lx-reveal mt-12 overflow-hidden rounded-[24px] ring-1 ring-white/12 sm:mt-16">
      <ul className="divide-y divide-white/[0.08]">
        {TEAM.map(([role, what, soon]) => (
          <li key={role} className="grid gap-1 px-5 py-4 sm:grid-cols-[240px_1fr_auto] sm:items-center sm:gap-6 sm:px-8 sm:py-5">
            <span className="flex items-center gap-2.5 text-[16px] font-semibold text-white"><Tick className="text-[#ff8a52]" />{role}</span>
            <span className="pl-[26px] text-[14.5px] leading-snug text-[#b9b7d0] sm:pl-0">{what}</span>
            <span className={cx("hidden text-[12.5px] font-medium sm:block", soon ? "text-[#ffb48f]" : "text-[#8f8dab]")}>{soon ? "Partly rolling out" : "Included"}</span>
          </li>
        ))}
      </ul>
      <div className="flex flex-col gap-4 bg-white/[0.05] px-5 py-6 sm:flex-row sm:items-center sm:justify-between sm:px-8">
        <p className="text-[17px] font-semibold text-white">All of it, in one AI: {PRODUCT_BRAND}<span className="block text-[14px] font-normal text-[#a8a6c4]">Start free with 500 credits a month. No card.</span></p>
        <StartCta label="Start free" />
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ a day with the assistant (example timeline) */
const DAY: [string, string, string, "done" | "wait" | "you"][] = [
  ["06:00", "Reads yesterday's numbers", "From the numbers you've logged, finds today's bottleneck. Ad figures stay practice sample numbers until you connect a real ad account.", "done"],
  ["07:00", "Writes three show-up reminders", "48 hours, morning of, 10 minutes before. Queued for your yes.", "wait"],
  ["09:30", "Reviews your sales call", "Flags the moment the price objection landed, and the line to use next time.", "done"],
  ["11:00", "Builds Thursday's registration page", "Written for your buyer. Publishes when you approve it.", "wait"],
  ["13:00", "Researches three competitors' ads", "Turns what it found into three new angles for your offer.", "done"],
  ["14:30", "Coaches you through it", "You ask how to answer “I need to think about it”. It talks you through it in chat, in the method. Voice calls are coming soon.", "you"],
  ["16:00", "Cuts two ads from your own footage", "Set up paused in the practice account: no real spend until you connect an account and approve.", "wait"],
  ["18:00", "Drafts follow-ups for today's new leads", "One per lead, from what they told you.", "wait"],
  ["21:00", "Logs the day", "What it did, what it used, and the two things it needs from you tomorrow.", "done"],
];
function Day() {
  const tag = { done: ["Done", "text-[#7fd6a8]"], wait: ["Waiting for your yes", "text-[#ffb48f]"], you: ["With you", "text-white"] } as const;
  return (
    <div className="relative mt-12 sm:mt-16">
      <Example dark className="absolute -top-8 right-0" />
      <ol className="relative grid border-l border-white/15 pl-6 sm:pl-10">
        {DAY.map(([t, h, x, s]) => (
          <li key={t} className="lx-reveal relative grid gap-1 py-5 sm:grid-cols-[88px_1fr_auto] sm:items-baseline sm:gap-8">
            <span aria-hidden="true" className={cx("absolute -left-[29px] top-[26px] h-2.5 w-2.5 rounded-full ring-4 ring-[#0b0a1f] sm:-left-[45px]", s === "wait" ? "bg-[#ff8a52]" : s === "you" ? "bg-white" : "bg-[#7fd6a8]")} />
            <span className="text-[14px] font-medium tabular-nums text-[#a8a6c4]">{t}</span>
            <span><span className="block text-[18px] font-semibold tracking-[-0.02em] text-white sm:text-[20px]">{h}</span><span className="mt-1 block max-w-[38rem] text-[15px] leading-relaxed text-[#b9b7d0]">{x}</span></span>
            <span className={cx("text-[12.5px] font-medium", tag[s][1])}>{tag[s][0]}</span>
          </li>
        ))}
      </ol>
      <p className="mt-8 max-w-[44rem] text-[13px] leading-relaxed text-[#a8a6c4]">Example day with sample content. Anything that sends, publishes or spends waits for your approval. Calendar booking, sending from your inbox, live ad launches, scheduled jobs and voice are rolling out.</p>
    </div>
  );
}

const FAQ: [string, string][] = [
  [`What is ${PRODUCT_BRAND}?`, "An AI that runs the growth side of your business for you. It coaches you 24/7 in a step-by-step method, reviews your calls and marketing, and builds and runs the work: offer, funnels, VSLs, webinars, ads, follow-up and reporting. Anything that sends or spends waits for your approval."],
  ["How much does it do on its own?", "It plans, researches, writes, builds, reviews and reports without you asking for each step. Anything that sends a message, publishes a page or spends money waits in one queue for your yes. Ad spend stays inside caps you set."],
  ["What does “Rolling out” mean?", "The feature is built and is being switched on for members now, so it may not be in your workspace yet. Everything else on this page is live today."],
  ["Is it a person?", `No. ${PRODUCT_BRAND} is an AI assistant, not a person, and it never pretends to be one. The avatar is AI-generated and labelled. It can be wrong, so check anything important before you act on it.`],
  ["Will it email, message or post for me?", "Only when you approve each one. Until an email account is connected, anything it writes is saved as a draft."],
  ["Will it touch my ad account or spend money?", "Only with your approval and inside the caps you set. Ad work runs in practice mode, which spends nothing, until you connect an account and approve a live change."],
  ["How is it different from a general AI chat app?", `A chat app answers and leaves the work to you. ${PRODUCT_BRAND} keeps your business on file, builds the finished assets, runs the follow-up once you approve it and reports what happened.`],
  ["Do you promise results?", "No. Nobody can honestly promise income or results. It helps you do the work faster and more consistently; what happens next depends on your offer, your market and what you do with it."],
  ["What does it cost?", "Start free with 500 credits a month, one seat, no card. Every action shows its credit price before it starts. The pricing page lists paid plans and credit packs in pounds, and says whether paid plans are open yet."],
  ["How do I get access?", "Enter your email and we send a single-use link to finish your account. Invite and community codes work too. Not ready? Join the waitlist."],
  ["I forgot my password.", "Ask for a reset link by email, or use the recovery code you saved when you signed up."],
];

/* mobile sticky call to action: shows once the hero button has scrolled away, hides at the final call to action */
function StickyCta({ hidden }: { hidden: boolean }) {
  const [show, setShow] = React.useState(false);
  React.useEffect(() => {
    const hero = document.getElementById("hero-cta"), fin = document.getElementById("final");
    if (!hero || !fin) return;
    const seen = { hero: true, fin: false };
    const io = new IntersectionObserver((es) => { for (const e of es) { if (e.target === hero) seen.hero = e.isIntersecting || e.boundingClientRect.top > 0; else seen.fin = e.isIntersecting; } setShow(!seen.hero && !seen.fin); });
    io.observe(hero); io.observe(fin); return () => io.disconnect();
  }, []);
  const on = show && !hidden;
  return (
    <div className={cx("lx-sticky-cta fixed inset-x-0 bottom-0 z-40 border-t border-white/10 bg-[#0b0a1f] px-4 pb-[max(12px,env(safe-area-inset-bottom))] pt-3 sm:hidden", on ? "translate-y-0 opacity-100" : "pointer-events-none translate-y-full opacity-0")}
      aria-hidden={!on}>
      <StartCta className="w-full" tabIndex={on ? 0 : -1} center />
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
  const toHow = (e: React.MouseEvent) => { e.preventDefault(); document.getElementById("how")?.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" }); };
  return (
    <>
      {/* HERO */}
      <section className={cx(INK, "relative overflow-hidden")} aria-labelledby="hero-h">
        <svg className="pointer-events-none absolute inset-0 h-full w-full text-white/[0.05]" aria-hidden="true"><defs><pattern id="lx-grid" width="56" height="56" patternUnits="userSpaceOnUse"><path d="M56 0H0v56" fill="none" stroke="currentColor" /></pattern></defs><rect width="100%" height="100%" fill="url(#lx-grid)" /></svg>
        <div className={cx(WRAP, "relative pb-20 pt-12 sm:pb-28 sm:pt-20 lg:pt-24")}>
          <div><Eyebrow dark>For coaches, creators and course sellers</Eyebrow></div>
          <h1 id="hero-h" className="lx-tighter mt-5 max-w-[16ch] text-[42px] font-semibold leading-[0.98] sm:text-[64px] lg:max-w-[18ch] lg:text-[84px]">
            <span className="text-balance">Everything it takes to scale your business.</span> <span className="block text-balance text-[#9896b8]">Run by <span className="whitespace-nowrap">{PRODUCT_BRAND},</span> <span className="whitespace-nowrap">24/7.</span></span>
          </h1>
          <div className="mt-7 grid gap-8 lg:grid-cols-[1fr_auto] lg:items-end">
            <p className="max-w-[36rem] text-pretty text-[17px] leading-relaxed text-[#c3c1d9] sm:text-[19px]">
              It plans, builds, launches and follows up on its own: your offer, funnels, VSLs, webinars, ads, lead follow-up, call reviews and round-the-clock coaching. You approve anything that spends money or goes out.
            </p>
            <div className="grid gap-3 sm:flex sm:items-center">
              <StartCta id="hero-cta" className="h-[52px] px-7 text-[16px]" />
              <CtaLink href="#how" kind="ghost" className="h-[52px]" onClick={toHow}>See how it works</CtaLink>
            </div>
          </div>
          <p className="mt-5 text-[13.5px] text-[#a8a6c4] lg:text-right">Free to start, no card · You approve what sends or spends · An AI assistant, not a person</p>
          <div className="mt-16 sm:mt-20"><ProductStage /></div>
        </div>
      </section>

      {/* COMMITMENTS (where most pages put logos: we put what it will and won't do) */}
      <section aria-label="Our commitments" className={cx(INK, "border-y border-white/[0.08]")}>
        <ul className={cx(WRAP, "grid grid-cols-2 gap-x-5 lg:grid-cols-4")}>
          {[["Approval first", "Nothing is sent, posted or spent without your yes."], ["Costs shown first", "Every build quotes its credits before it starts."], ["Your caps", "Ad spend stays inside the limits you set."], ["No promises", "No income claims. An AI assistant, not a person."]].map(([t, x]) => (
            <li key={t} className="py-5 sm:py-8 sm:pr-6"><p className="flex items-center gap-2 text-[14.5px] font-semibold text-white sm:text-[15px]"><Tick className="text-[#ff8a52]" />{t}</p><p className="mt-1.5 text-[13.5px] leading-relaxed text-[#a8a6c4] sm:pl-6 sm:text-[14.5px]">{x}</p></li>
          ))}
        </ul>
      </section>

      {/* EVERYTHING IT RUNS FOR YOU */}
      <section id="everything" aria-labelledby="runs" className="scroll-mt-20 bg-[#f6f5f1] text-[#17160f]">
        <div className={cx(WRAP, "py-20 sm:py-32")}>
          <Eyebrow>Everything it runs for you</Eyebrow>
          <H2 id="runs" className="mt-4 max-w-[22ch]" lead={`${RUNS_LIVE} jobs. One AI.`} rest="On call 24/7." />
          <div className="mt-6 grid gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
            <p className="max-w-[40rem] text-[17px] leading-relaxed text-[#55534a]">It doesn't just tell you what to do. It does it. Here's every job {PRODUCT_BRAND} takes off your plate, from the first offer to the weekly report, plus {RUNS_SOON} more rolling out.</p>
            <p className="flex items-center gap-2 text-[13px] text-[#66645b]"><span className="inline-flex items-center rounded-full bg-[#f1ece2] px-1.5 py-[2px] text-[10px] font-semibold uppercase leading-none tracking-[0.06em] text-[#7a3a12] ring-1 ring-[#e6dccb]">Rolling out</span> Built, being switched on for members now</p>
            <p className="flex items-center gap-2 text-[13px] text-[#66645b]"><Soon later /> Not switched on yet</p>
          </div>
          <Inventory />
        </div>
      </section>

      {/* ONE AI, THE WHOLE TEAM */}
      <section aria-labelledby="team" className={INK}>
        <div className={cx(WRAP, "py-20 sm:py-32")}>
          <Eyebrow dark>The team you'd otherwise hire</Eyebrow>
          <H2 id="team" dark className="mt-4 max-w-[20ch]" lead="One AI." rest="Eleven roles. No hiring." />
          <p className="mt-5 max-w-[38rem] text-[17px] leading-relaxed text-[#b9b7d0]">Coaches, creators and course sellers who already have an offer usually need a team to scale it. This is the work that team would do, run by one assistant you approve.</p>
          <TeamStack />
        </div>
      </section>

      {/* HOW IT WORKS */}
      <section id="how" aria-labelledby="how-h" className="scroll-mt-20 bg-[#f6f5f1] text-[#17160f]">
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
          <H2 id="day" dark className="mt-4 max-w-[20ch]" lead="While you coach," rest="it runs the rest." />
          <Day />
        </div>
      </section>

      {/* WHAT THE WORK LOOKS LIKE */}
      <section aria-labelledby="what" className="bg-[#f6f5f1] text-[#17160f]">
        <div className={cx(WRAP, "py-20 sm:py-32")}>
          <Eyebrow>What the work looks like</Eyebrow>
          <H2 id="what" className="mt-4 max-w-[22ch]" lead="Finished work." rest="Not just answers." />
          <Bento />
        </div>
      </section>

      {/* WHY IT'S DIFFERENT */}
      <section aria-labelledby="diff" className={INK}>
        <div className={cx(WRAP, "py-20 sm:py-32")}>
          <Eyebrow dark>Why it's different</Eyebrow>
          <H2 id="diff" dark className="mt-4 max-w-[20ch]" lead="Not another chatbot." rest="It does the work." />
          <DiffRows />
        </div>
      </section>

      {/* PRICE + FIT */}
      <section aria-labelledby="price" className="bg-[#f6f5f1] text-[#17160f]">
        <div className={cx(WRAP, "grid gap-12 py-20 sm:py-32 lg:grid-cols-[1fr_440px] lg:gap-20")}>
          <div>
            <Eyebrow>Pricing</Eyebrow>
            <H2 id="price" className="mt-4" lead="Start free." rest="Pay only when you need more." />
            <p className="mt-5 max-w-[32rem] text-[16.5px] leading-relaxed text-[#55534a]">Every action shows its credit price before it starts, and nothing is used until you say go. The pricing page lists paid plans and credit packs in pounds, and says whether paid plans are open yet.</p>
            <a href="/pricing" className="mt-6 inline-flex min-h-[44px] items-center gap-2 text-[15px] font-semibold underline decoration-[#d8d4c8] underline-offset-4 hover:decoration-[#17160f]">See all plans <Arrow /></a>
          </div>
          <div className="lx-reveal rounded-[24px] bg-[#0b0a1f] p-7 text-white sm:p-9">
            <p className="text-[15px] font-semibold">Free</p>
            <p className="mt-3 flex items-baseline gap-2"><span className="lx-tight text-[64px] font-semibold leading-none">£0</span><span className="text-[15px] text-[#a8a6c4]">a month</span></p>
            <ul className="mt-6 grid gap-3 text-[15px] text-[#d9d7ea]">{["500 credits every month", "One seat, your own private workspace", "No card needed", "Every action priced before it runs"].map((x) => <li key={x} className="flex items-center gap-2.5"><Tick className="text-[#ff8a52]" />{x}</li>)}</ul>
            <span className="mt-8 grid"><StartCta className="w-full" center /></span>
          </div>
        </div>
        <div className={cx(WRAP, "pb-20 sm:pb-32")}>
          <h2 className="lx-tight text-[28px] font-semibold sm:text-[36px]">Is it right for you?</h2>
          <div className="mt-8 grid gap-4 md:grid-cols-2">
            <div className="lx-reveal rounded-[20px] bg-[#fbfaf7] p-7 ring-1 ring-[#e2dfd5]"><h3 className="text-[17px] font-semibold">It's built for you if you're</h3>
              <ul className="mt-4 grid gap-3 text-[15px] leading-relaxed text-[#3d3b33]">{[["Ready to scale.", "You sell, or are about to sell, a coaching programme, course or service, and you want more of the right clients."], ["Done guessing.", "You want the one thing holding you back found, and the fix built, not another theory."], ["Short on time.", "You want the work done for you, not another course to get through alone."]].map(([h, x]) => <li key={h} className="flex gap-2.5"><Tick className="mt-1 text-[#1a7049]" /><span><span className="font-semibold text-[#17160f]">{h}</span> {x}</span></li>)}</ul></div>
            <div className="lx-reveal rounded-[20px] bg-[#fbfaf7] p-7 ring-1 ring-[#e2dfd5]"><h3 className="text-[17px] font-semibold">It's not for you if</h3>
              <ul className="mt-4 grid gap-3 text-[15px] leading-relaxed text-[#3d3b33]">{["You want guaranteed income. Nobody can honestly promise that.", "You want something that sends or spends without asking.", "You won't approve or use what it builds. Honestly, save your credits."].map((x) => <li key={x} className="flex gap-2.5"><Dash className="mt-1 text-[#66645b]" />{x}</li>)}</ul></div>
          </div>
        </div>
      </section>

      {/* FAQ */}
      <section aria-labelledby="faq" className="border-t border-[#e2dfd5] bg-[#f6f5f1] text-[#17160f]">
        <div className={cx(WRAP, "grid gap-10 py-20 sm:py-32 lg:grid-cols-[1fr_1.6fr] lg:gap-20")}>
          <div><H2 id="faq" lead="Straight answers." /><p className="mt-4 text-[16px] text-[#55534a]">Anything else? Email <a className="underline underline-offset-4" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>.</p></div>
          <div className="divide-y divide-[#e2dfd5] border-y border-[#e2dfd5]">
            {FAQ.map(([q, a]) => (
              <details key={q} className="group">
                <summary className="flex min-h-[56px] cursor-pointer list-none items-center justify-between gap-4 py-4 text-[16.5px] font-medium [&::-webkit-details-marker]:hidden">
                  {q}<span aria-hidden="true" className="grid h-7 w-7 shrink-0 place-items-center rounded-full text-[18px] leading-none text-[#66645b] ring-1 ring-[#d8d4c8] transition-transform group-open:rotate-45">+</span>
                </summary>
                <p className="pb-5 pr-10 text-[15.5px] leading-relaxed text-[#4a483f]">{a}</p>
              </details>
            ))}
          </div>
        </div>
      </section>

      {/* FINAL CTA */}
      <section aria-labelledby="final" className={cx(INK, "relative overflow-hidden")}>
        <div className={cx(WRAP, "relative py-24 text-center sm:py-36")}>
          <div className="mx-auto flex w-fit flex-col items-center gap-3"><Avatar size={88} /><AvatarLabel /></div>
          <h2 id="final" className="lx-tighter mx-auto mt-8 max-w-[18ch] text-balance text-[40px] font-semibold leading-[1.0] sm:text-[64px]">Don't settle for doing it all yourself.</h2>
          <p className="mx-auto mt-5 max-w-[30rem] text-[17px] leading-relaxed text-[#c3c1d9]">Let {PRODUCT_BRAND} run it. 500 free credits a month, no card, and nothing goes out without your yes.</p>
          <div className="mt-9 flex flex-col items-stretch justify-center gap-3 sm:flex-row sm:items-center">
            <StartCta className="h-[52px] px-7 text-[16px]" center />
            <CtaLink href="#/signin" kind="ghost" className="h-[52px]">Sign in</CtaLink>
          </div>
          <p className="mt-6 text-[14px] text-[#a8a6c4]">Have an invite code? Use it when you sign up. Not ready? <a href="#/request" className="inline-flex min-h-[44px] items-center underline underline-offset-4 hover:text-white">Join the waitlist</a></p>
        </div>
      </section>
      <StickyCta hidden={cookieOpen} />
    </>
  );
}
