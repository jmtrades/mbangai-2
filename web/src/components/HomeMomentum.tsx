import { tell } from "@/components/ActionNotice";
import { useChatLanguage } from "@/components/ChatLanguage";
/* The home panel (upgrade round F): one calm card on the member's landing page.
   A first win for a brand-new member, pick up where you left off, today's next steps (each with the reason), progress and the
   days they were here, a milestone celebrated once, one weekly check-in question and last week's recap.
   Everything is shown here in the app. Nothing is emailed or texted. No countdowns and no pressure: a quiet week is just quiet. */
import * as React from "react";
import { ArrowRight, Award, Check, History, X } from "lucide-react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";

interface Action { id: string; title: string; why: string; prompt?: string; href?: string }
interface Home {
  first_win: { title: string; line: string; prompt: string; button: string } | null;
  resume: { chat: { id: number; title: string; when: string; href: string } | null; made: { title: string; when: string; href: string } | null } | null;
  next: Action[];
  progress: { goal: string; made_total: number; made_this_week: number; research_runs: number };
  momentum: { week: { day: string; date: string; on: boolean; future: boolean }[]; this_week: number; weeks: { start: string; days: number }[]; weeks_running: number; line: string };
  milestones: { id: string; title: string; line: string; new: boolean }[];
  checkin: { due: boolean; question: string; options: { id: string; label: string }[]; answered?: string | null };
  recap: { id: string; title: string; lines: string[] } | null;
  note: string;
}

const label = "text-[10.5px] font-medium tracking-[0.14em] text-muted-foreground uppercase";

export function HomeMomentum({ onPick }: { onPick: (t: string) => void }) {
  const language = useChatLanguage();
  const [d, setD] = React.useState<Home | null>(null);
  const [said, setSaid] = React.useState("");
  const load = React.useCallback(() => { api<Home>(`${ASK_API}/home`).then(setD).catch(() => setD(null)); }, []);   // off or failing: the page is as it was
  React.useEffect(() => { load(); }, [load]);
  if (!d || !Array.isArray(d.milestones) || !Array.isArray(d.next) || !d.progress ||
      !Array.isArray(d.momentum?.week) || !d.checkin || (d.checkin.due && !Array.isArray(d.checkin.options)) ||
      (d.recap && !Array.isArray(d.recap.lines))) return null;
  const fresh = d.milestones.filter((m) => m.new);
  const seen = () => { api(`${ASK_API}/home/seen`, { ids: fresh.map((m) => m.id) }).then(load).catch(() => tell("Could not save your progress. Please try again.")); };
  const dismiss = (id: string) => { api(`${ASK_API}/home/dismiss`, { id }).then(load).catch(() => tell("Could not dismiss this step. Please try again.")); };
  const answer = (id: string) => { api<{ reply: string }>(`${ASK_API}/home/checkin`, { answer: id }).then((r) => { setSaid(r.reply); load(); }).catch(() => tell("Could not save your check-in. Please try again.")); };
  const go = (a: { prompt?: string; href?: string }) => { if (a.href) location.hash = a.href.replace(/^#/, ""); else if (a.prompt) onPick(a.prompt); };
  const quiet = !d.first_win && !d.resume && d.next.length === 0 && !d.recap && !d.checkin.due && fresh.length === 0;
  if (quiet) return null;
  return (
    <section lang={language.code||"en"} dir={language.code==="ar"?"rtl":undefined} data-testid="home-momentum" aria-label="Your next steps and progress" className="mt-6 min-w-0 rounded-[18px] border border-border bg-card p-4 sm:p-5">
      {fresh.length > 0 && (
        <div data-testid="home-milestone" role="status" className="mb-4 flex items-start gap-3 rounded-[12px] border border-signal/30 bg-background px-3.5 py-3">
          <Award size={18} className="mt-0.5 shrink-0 text-signal" aria-hidden />
          <div className="min-w-0 flex-1">
            {fresh.map((m) => <p key={m.id} className="break-words text-[13.5px] leading-[1.5]"><span className="font-medium">{m.title}.</span> <span className="text-muted-foreground">{m.line}</span></p>)}
          </div>
          <button type="button" onClick={seen} className="shrink-0 rounded-full border border-border px-3 py-1 text-[12px] font-medium hover:border-foreground/30">Nice</button>
        </div>
      )}
      {d.first_win && (
        <div data-testid="home-first-win" className="mb-4">
          <p className={`${label} !text-signal`}>{d.first_win.title}</p>
          <p className="mt-1 break-words text-[15px] font-medium leading-[1.45]">{d.first_win.line}</p>
          <button type="button" onClick={() => onPick(d.first_win!.prompt)} className="mt-3 inline-flex items-center gap-2 rounded-full bg-foreground px-4 py-2 text-[13px] font-medium text-background hover:opacity-90">{d.first_win.button} <ArrowRight size={14} aria-hidden /></button>
        </div>
      )}
      {d.resume && (
        <div data-testid="home-resume" className="mb-4">
          <p className={label}>{language.t("Pick up where you left off")}</p>
          <div className="mt-1.5 grid gap-1 text-[13.5px]">
            {d.resume.chat && <a href={d.resume.chat.href} className="flex min-w-0 items-center gap-2 hover:text-signal"><History size={14} className="shrink-0 text-muted-foreground" aria-hidden /><span className="min-w-0 truncate">{d.resume.chat.title}</span><span className="shrink-0 text-[12px] text-muted-foreground">{d.resume.chat.when}</span></a>}
            {d.resume.made && <a href={d.resume.made.href} className="flex min-w-0 items-center gap-2 hover:text-signal"><Check size={14} className="shrink-0 text-muted-foreground" aria-hidden /><span className="min-w-0 truncate">{d.resume.made.title}</span><span className="shrink-0 text-[12px] text-muted-foreground">made {d.resume.made.when}</span></a>}
          </div>
        </div>
      )}
      {d.next.length > 0 && (
        <div data-testid="home-next" className="mb-4">
          <p className={label}>{language.t("Next best steps for you today")}</p>
          <ul className="mt-1.5 grid gap-2">
            {d.next.map((a) => (
              <li key={a.id} className="flex min-w-0 items-start gap-2 rounded-[12px] border border-border bg-background px-3 py-2.5">
                <button type="button" onClick={() => go(a)} className="min-w-0 flex-1 text-start">
                  <span className="block break-words text-[13.5px] font-medium">{language.t(a.title)}</span>
                  <span className="block break-words text-[12px] leading-[1.45] text-muted-foreground">{language.t(a.why)}</span>
                </button>
                <button type="button" onClick={() => dismiss(a.id)} aria-label={`Not now: ${a.title}`} title="Not now" className="tap-pad shrink-0 rounded-full p-1 text-muted-foreground hover:text-foreground"><X size={14} aria-hidden /></button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div data-testid="home-progress" className="grid gap-3 sm:grid-cols-2">
        <div className="min-w-0">
          <p className={label}>{language.t("Progress")}</p>
          {d.progress.goal ? <p className="mt-1 break-words text-[13px] leading-[1.5]"><span className="text-muted-foreground">Your 90-day goal:</span> {d.progress.goal}</p> : null}
          {!d.progress.goal && d.progress.made_total === 0 ? <p className="mt-1 text-[13px] text-muted-foreground">{language.t("What you make will be counted here.")}</p> : null}
          <p className={`mt-1 text-[13px] text-muted-foreground ${d.progress.made_total === 0 ? "hidden" : ""}`}><span className="text-foreground">{d.progress.made_total}</span> made so far{d.progress.made_this_week ? <>, <span className="text-foreground">{d.progress.made_this_week}</span> {d.progress.made_this_week === 1 ? "item" : "items"} made this week</> : null}.</p>
        </div>
        <div className="min-w-0">
          <p className={label}>{language.t("This week")}</p>
          <div data-testid="home-week" className="mt-1.5 flex gap-1.5" role="img" aria-label={d.momentum.line}>
            {d.momentum.week.map((w) => (
              <span key={w.date} data-on={w.on ? "1" : "0"} className="grid w-8 place-items-center gap-1 text-[10.5px] text-muted-foreground">
                <span className={`block size-6 rounded-[7px] border ${w.on ? "border-signal bg-signal/80" : w.future ? "border-dashed border-border" : "border-border"}`} />
                {language.code && language.code !== "en" ? new Date(w.date+"T12:00:00").toLocaleDateString(language.code,{weekday:"narrow"}) : w.day.slice(0, 2)}
              </span>
            ))}
          </div>
          <p className="mt-1.5 text-[12px] text-muted-foreground">{d.momentum.line}</p>
        </div>
      </div>
      {(d.checkin.due || said) && (
        <div data-testid="home-checkin" className="mt-4 border-t border-border pt-3">
          {said ? <p role="status" className="text-[13px] leading-[1.5]">{said}</p> : (
            <div className="flex flex-wrap items-center gap-2">
              <p className="mr-1 text-[13px] font-medium">{d.checkin.question}</p>
              {d.checkin.options.map((o) => <button key={o.id} type="button" onClick={() => answer(o.id)} className="rounded-full border border-border bg-background px-3 py-1.5 text-[12.5px] hover:border-signal hover:text-signal">{o.label}</button>)}
            </div>
          )}
        </div>
      )}
      {d.recap && (
        <div data-testid="home-recap" className="mt-4 border-t border-border pt-3">
          <div className="flex items-center justify-between gap-2"><p className={label}>{d.recap.title}</p><button type="button" onClick={() => dismiss(d.recap!.id)} aria-label="Hide last week's recap" className="tap-pad rounded-full p-1 text-muted-foreground hover:text-foreground"><X size={14} aria-hidden /></button></div>
          {d.recap.lines.map((l, i) => <p key={i} className="mt-1 break-words text-[13px] leading-[1.5] text-muted-foreground">{l}</p>)}
        </div>
      )}
      <p className="mt-4 text-[11.5px] text-muted-foreground">{d.note}</p>
    </section>
  );
}
