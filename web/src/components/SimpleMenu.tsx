import { useChatLanguage } from "@/components/ChatLanguage";
/* t858u: the ONE menu of the simple layout. Everything that isn't the chat lives here, in plain words, so the chat screen itself stays empty.
   Only screens this role can open are listed (can()). Agentic features that aren't proven end to end yet are listed as "Coming soon" and can't
   be clicked from here (their #/routes still open if typed or linked, so nothing that worked before is broken). */
import * as React from "react";
import { BarChart3, Bot, Brain, ChevronRight, CreditCard, Gauge, Inbox, LayoutGrid, Library, LifeBuoy, LogOut, MonitorSmartphone, Palette, Phone, PhoneCall, PlugZap, Rocket, Search, Settings2, Users, Volume2, VolumeX, Workflow, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { Finder } from "@/components/shell";
import { searchScreens } from "@/lib/screens";
import { VIDEO_CALL } from "@/lib/videoCall";

type Item = { key: string; label: string; icon: LucideIcon; hint?: string; onClick?: () => void };
/** Agentic features not yet proven end to end on live (all-agentic run: goals don't finish their cycles, pause/resume 409, no speech engine on the server). */
export const COMING_SOON: { label: string; icon: LucideIcon; hint: string }[] = [
  { label: "Autopilot goals", icon: Workflow, hint: "Runs a goal on its own, start to finish" },
  { label: "Your computer", icon: MonitorSmartphone, hint: "The assistant works in a browser for you" },
  { label: "Phone line", icon: Phone, hint: "An AI line that answers your calls" },
];

/** The video call page speaks as MBang: programme members and the owner workspace only, never the sample or a demo (the server checks again). */
export function videoCallOk(me: { user: { demo: number }; tenant?: { programme?: boolean; sample: boolean } }) {
  return !me.user.demo && (!me.tenant || (!!me.tenant.programme && !me.tenant.sample));
}

export function SimpleMenu({ can, name, onLogout, place = "up", onLibrary, onSchedules, onAssistants, speak, className, videoCall }: {
  can: (k: string) => boolean; videoCall?: boolean; name: string; onLogout?: () => void; place?: "up" | "down";
  onLibrary?: () => void; onSchedules?: () => void; onAssistants?: () => void; speak?: { on: boolean; set: (v: boolean) => void }; className?: string;
}) {
  const language = useChatLanguage();
  const [open, setOpen] = React.useState(false);
  const [find, setFind] = React.useState(false);
  const box = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    addEventListener("mousedown", down); addEventListener("keydown", key);
    return () => { removeEventListener("mousedown", down); removeEventListener("keydown", key); };
  }, [open]);
  const nav = (k: string) => { setOpen(false); location.hash = `#/${k}`; };
  // QA audit D13: no row here sends a chat message.
  const work: Item[] = [
    { key: "_lib", label: "Everything I've made", icon: Library, onClick: () => { setOpen(false); if (onLibrary) onLibrary(); else location.hash = "#/agent?lib=1"; } },
    { key: "my-clients", label: "Clients", icon: Users, hint: "Who you work with, and the research on each" },   // 14 Dec: the menu had no Clients entry
    { key: "brand", label: "Brand kit", icon: Palette, hint: "Your colours, fonts, logo and photos" },
    { key: "memory", label: "Memory", icon: Brain, hint: "What is remembered about you: view, edit, delete" },   // upgrade round D   // upgrade round A
    { key: "queue", label: "Approvals", icon: Inbox, hint: "Drafts waiting for your OK" },
    // sweep 15 Dec: each opens its own view (the list, next run, pause / resume); it used to only put words in the chat box
    { key: "_sched", label: "Schedules and reports", icon: Gauge, hint: "What runs on a timer, and when", onClick: () => { setOpen(false); if (onSchedules) onSchedules(); else location.hash = "#/agent?sched=1"; } },
    { key: "_asst", label: "My assistants", icon: Bot, hint: "The helpers you made", onClick: () => { setOpen(false); if (onAssistants) onAssistants(); else location.hash = "#/agent?asst=1"; } },
  ];
  const account: Item[] = [
    // t990u: the working row (not greyed): opens /video-call, which has a video and a voice-only mode
    ...(videoCall ? [{ key: "_call", label: VIDEO_CALL.menu, icon: PhoneCall, hint: VIDEO_CALL.menuHint, onClick: () => { setOpen(false); location.assign(VIDEO_CALL.href); } }] : []),
    { key: "insights", label: "Members and usage", icon: BarChart3, hint: "Sign-ups, activity, costs, revenue" },   // owner only (can() is false for members)
    { key: "connections", label: "Connections", icon: PlugZap, hint: "Connect your apps in one click" },
    { key: "settings", label: "Settings", icon: Settings2 },
    { key: "setup", label: "Finish setup", icon: Rocket },
    { key: "credits", label: "Credits and plan", icon: CreditCard },
    { key: "help", label: "Help and guides", icon: LifeBuoy },
    { key: "start", label: "Quick start", icon: LayoutGrid, hint: "Six common jobs, one tap each" },
  ];
  const row = (i: Item) => (
    <button key={i.key} type="button" role="menuitem" onClick={i.onClick ?? (() => nav(i.key))}
      className="flex w-full items-center gap-3 rounded-[8px] px-3 py-2 text-left text-[13.5px] text-foreground hover:bg-muted focus-visible:bg-muted focus-visible:outline-none">
      <i.icon size={15} className="shrink-0 text-muted-foreground" aria-hidden />
      <span className="min-w-0 flex-1"><span className="block truncate">{language.t(i.label)}</span>{i.hint && language.t(i.label)===i.label && <span className="block truncate text-[11.5px] text-muted-foreground">{i.hint}</span>}</span>
    </button>
  );
  const ok = (i: Item) => i.key.startsWith("_") || can(i.key);
  return (
    <div ref={box} className={cn("relative", place === "down" && "flex items-center gap-1.5", className)}>
      {place === "down" && <SearchButton onClick={() => setFind(true)} />}
      <Finder open={find} onClose={() => setFind(false)} items={searchScreens().filter((x) => can(x.key))} go={(k) => { location.hash = `#/${k}`; }} />
      <button type="button" data-testid="simple-menu" aria-label={place === "down" ? "Menu" : undefined} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        className={cn("flex w-full items-center gap-2.5 rounded-[10px] px-3 py-2.5 text-left text-[13.5px] transition", "text-foreground hover:bg-muted", place === "down" && "max-sm:size-11 max-sm:justify-center max-sm:gap-0 max-sm:p-0", open && "bg-muted")}>
        <span className={cn("grid size-7 shrink-0 place-items-center rounded-full text-[12px] font-medium", "bg-foreground/[0.08]")}>{(name || "?").slice(0, 1).toUpperCase()}</span>
        <span className={cn("min-w-0 flex-1 truncate", place === "down" && "max-sm:sr-only")}>{place === "up" ? name : <span className="sr-only">{name}</span>}{place === "up" && <span className="block text-[11px] text-muted-foreground">Menu · settings · connections</span>}</span>
        {place === "up" ? <ChevronRight size={15} className={cn("shrink-0 text-muted-foreground transition", open && "-rotate-90")} aria-hidden /> : <span className="hidden text-[13px] sm:inline">Menu</span>}
      </button>
      {open && (
        <div role="menu" aria-label="Menu" className={cn("absolute z-50 max-h-[min(78vh,640px)] w-[300px] overflow-y-auto rounded-[14px] border border-border bg-card p-1.5 text-foreground shadow-[0_18px_48px_rgba(23,22,15,0.18)]",
          place === "up" ? "bottom-full left-0 mb-2" : "top-full right-0 mt-2")}>
          <button type="button" role="menuitem" onClick={() => { setOpen(false); setFind(true); }} data-testid="menu-search"
            className="mb-1 flex w-full items-center gap-3 rounded-[8px] border border-border px-3 py-2 text-left text-[13.5px] text-muted-foreground hover:bg-muted hover:text-foreground">
            <Search size={15} aria-hidden /> {language.t("Search screens, settings, connectors…")}
          </button>
          {work.filter(ok).map(row)}
          <div className="my-1.5 h-px bg-border" />
          {account.filter(ok).map(row)}
          {speak && (
            <button type="button" role="menuitemcheckbox" aria-checked={speak.on} onClick={() => speak.set(!speak.on)} className="flex w-full items-center gap-3 rounded-[8px] px-3 py-2 text-left text-[13.5px] hover:bg-muted">
              {speak.on ? <Volume2 size={15} className="text-signal" aria-hidden /> : <VolumeX size={15} className="text-muted-foreground" aria-hidden />}
              <span className="min-w-0 flex-1"><span className="block">Read replies aloud</span><span className="block text-[11.5px] text-muted-foreground">A standard voice, not a copy of anyone's</span></span>
              <span className="text-[11.5px] text-muted-foreground">{speak.on ? "On" : "Off"}</span>
            </button>
          )}
          <div className="my-1.5 h-px bg-border" />
          <details>
            <summary className="cursor-pointer rounded-lg px-3 py-2 text-xs text-muted-foreground hover:bg-muted">Roadmap</summary>
          {COMING_SOON.map((c) => (
            <div key={c.label} role="menuitem" aria-disabled="true" data-testid="coming-soon" className="flex items-center gap-3 rounded-[8px] px-3 py-2 text-[13.5px] text-muted-foreground">
              <c.icon size={15} className="shrink-0" aria-hidden />
              <span className="min-w-0 flex-1"><span className="block truncate">{c.label}</span><span className="block truncate text-[11.5px]">{c.hint}</span></span>
              <span className="shrink-0 rounded-full border border-border px-2 py-0.5 text-[10.5px]">Coming soon</span>
            </div>
          ))}
          </details>
          <div className="my-1.5 h-px bg-border" />
          {onLogout && <button type="button" role="menuitem" onClick={() => { setOpen(false); onLogout(); }} className="flex w-full items-center gap-3 rounded-[8px] px-3 py-2 text-left text-[13px] text-muted-foreground hover:bg-muted hover:text-foreground">
            <LogOut size={15} aria-hidden /> {language.t("Sign out")}
          </button>}
        </div>
      )}
    </div>
  );
}

/** Launch 11 Dec: a visible Search (no shortcut to remember) that finds every screen, Settings and Connections included. */
export function SearchButton({ onClick, wide = false }: { onClick: () => void; wide?: boolean }) {
  return wide ? (
    <button type="button" onClick={onClick} data-testid="screen-search" aria-label="Search screens, settings and connectors"
      className="mb-1 flex w-full items-center gap-2.5 rounded-[10px] border border-border bg-background px-3 py-2 text-left text-[13.5px] text-muted-foreground hover:bg-muted hover:text-foreground">
      <Search size={15} aria-hidden /><span className="min-w-0 flex-1 truncate">Search screens, settings and connectors</span>
    </button>
  ) : (
    <button type="button" onClick={onClick} data-testid="screen-search" aria-label="Search screens, settings and connectors" title="Search screens, settings and connectors"
      className="inline-flex h-8 max-sm:size-11 max-sm:justify-center max-sm:px-0 shrink-0 items-center gap-1.5 rounded-full border border-border px-3 text-[12.5px] text-muted-foreground hover:bg-muted hover:text-foreground">
      <Search size={14} aria-hidden /><span className="hidden sm:inline">Search</span>
    </button>
  );
}

/** The Search button with its own finder, for places outside the menu (top of the chat rail). */
export function ScreenSearch({ can, wide = false }: { can: (k: string) => boolean; wide?: boolean }) {
  const [find, setFind] = React.useState(false);
  return (<>
    <SearchButton onClick={() => setFind(true)} wide={wide} />
    <Finder open={find} onClose={() => setFind(false)} items={searchScreens().filter((x) => can(x.key))} go={(k) => { location.hash = `#/${k}`; }} />
  </>);
}
