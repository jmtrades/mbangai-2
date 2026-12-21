import * as React from "react";
import { setOwnerVoice } from "@/lib/brand";
import { api, ApiError, endWorkspaceRequests, sessionSignal, type Me } from "@/lib/api";
import { OWNER_DOOR, ASK_FEATURE } from "@/lib/brand";
import { clearWorkspaceQueries, Skeleton, BrandMark, Button, DemoContext, ErrorBox, NEUTRAL_BRAND, OWNER_BRAND, WorkspaceContext, NeutralContext, StaffSourcesContext } from "@/components/ui";
import { OnboardGate, SetupReminder } from "@/components/Welcome";
import { OfflineBanner, ScreenBoundary } from "@/components/Resilience";
import { CheckCircle2 } from "lucide-react";
import { OwnerHelpDock, StatusBanner, SupportDock, showsSupport } from "@/components/support";
import { Finder, MobileUser, Sidebar, QuickTheme, ThemeSwitch, TopBar, UserBlock, useFinderHotkey, useTheme } from "@/components/shell";
// After a new build is deployed, an open tab still points at the old chunk names: reload once (instead of a blank screen) to pick up the new build.
export const CHUNK_RELOAD_GUARD_MS = 5 * 60 * 1000;
function lazyR<T extends React.ComponentType<any>>(f: () => Promise<{ default: T }>) {   // eslint-disable-line @typescript-eslint/no-explicit-any
  // t985u: a chunk request that never answers left "Loading your dashboard…" up forever. After 25 seconds treat it like a failed load.
  const timed = () => Promise.race([f(), new Promise<{ default: T }>((_, no) => setTimeout(() => no(new Error("This page took too long to load. Check your connection and try again.")), 25000))]);
  return React.lazy(() => timed().catch((e) => {
    const k = "opai-chunk-reload", last = Number(sessionStorage.getItem(k) || 0);
    // 15 Dec sweep: the guard was 30 s, the time limit above is 25 s, so on a slow connection the second failure landed after the guard
    // and the page reloaded again, for ever ("Loading your dashboard…" with nothing under it). One reload in 5 minutes, then the error card.
    if (Date.now() - last > CHUNK_RELOAD_GUARD_MS) { sessionStorage.setItem(k, String(Date.now())); window.location.reload(); return new Promise<{ default: T }>(() => {}); }
    throw e;
  }));
}

const CommandCentre = lazyR(() => import("@/views/CommandCentre"));
const SupportQueue = lazyR(() => import("@/views/SupportQueue"));
const Coach = lazyR(() => import("@/views/Coach"));
const Queue = lazyR(() => import("@/views/Queue"));
const Diagnostic = lazyR(() => import("@/views/Diagnostic"));
const ChainView = lazyR(() => import("@/views/Chain"));
const Coaching = lazyR(() => import("@/views/Coaching"));
const Students = lazyR(() => import("@/views/Students"));
const Leads = lazyR(() => import("@/views/Leads"));
const Actions = lazyR(() => import("@/views/Actions"));
import Settings, { preloadSettings } from "@/views/Settings";
const MyChannels = lazyR(() => import("@/views/MyChannels"));
const SecurityView = lazyR(() => import("@/views/Security"));
const AutopilotView = lazyR(() => import("@/views/Autopilot"));
const DayOne = lazyR(() => import("@/views/DayOne"));
const Reviewer = lazyR(() => import("@/views/Reviewer"));
const Critique = lazyR(() => import("@/views/Critique"));
const Sales = lazyR(() => import("@/views/Sales"));
const Accountability = lazyR(() => import("@/views/Accountability"));
const Onboarding = lazyR(() => import("@/views/Onboarding"));
const Checkin = lazyR(() => import("@/views/Checkin"));
const WebinarOps = lazyR(() => import("@/views/WebinarOps"));
const AdsOps = lazyR(() => import("@/views/AdsOps"));
const Fulfilment = lazyR(() => import("@/views/Fulfilment"));
const Evals = lazyR(() => import("@/views/Evals"));
const Audit = lazyR(() => import("@/views/Audit"));
const Chat = lazyR(() => import("@/views/Chat"));
const TodayView = lazyR(() => import("@/views/Office").then((m) => ({ default: m.Today })));
const UsageView = lazyR(() => import("@/views/Office").then((m) => ({ default: m.Usage })));
const PlaybooksView = lazyR(() => import("@/views/Office").then((m) => ({ default: m.Playbooks })));
// Start the requested screen's code while the session loads. Data still waits for access checks.
if (typeof window !== "undefined" && window.location.hash.split("?")[0] === "#/rules") {
  void import("@/views/Office").catch(() => {});
}
const ApprovalRules = lazyR(() => import("@/views/Office").then((m) => ({ default: m.Rules })));
const PipelineView = lazyR(() => import("@/views/Office").then((m) => ({ default: m.Pipeline })));
const FinanceView = lazyR(() => import("@/views/Office").then((m) => ({ default: m.Finance })));
const WorkspaceDataView = lazyR(() => import("@/views/Office").then((m) => ({ default: m.WorkspaceData })));
const ToolsView = lazyR(() => import("@/views/Office").then((m) => ({ default: m.Tools })));
const BoardPackView = lazyR(() => import("@/views/Office").then((m) => ({ default: m.BoardPack })));
const DirectoryView = lazyR(() => import("@/views/Office").then((m) => ({ default: m.Directory })));
const ProfileView = lazyR(() => import("@/views/Profile"));
const MyClients = lazyR(() => import("@/views/MyClients"));
const Memory = lazyR(() => import("@/views/Memory"));   // upgrade round D
const BrandKit = lazyR(() => import("@/views/BrandKit"));   // upgrade round A: the look everything is designed in   // P9 #15
const Workers = lazyR(() => import("@/views/Workers"));
const Calls = lazyR(() => import("@/views/Calls"));
const Deck = lazyR(() => import("@/views/Deck"));
const Channels = lazyR(() => import("@/views/Channels"));
const Console = lazyR(() => import("@/views/Console"));
const Live = lazyR(() => import("@/views/Live"));
const Beyond = lazyR(() => import("@/views/Beyond"));
const Home = lazyR(() => import("@/views/Home"));
const Builder = lazyR(() => import("@/views/Builder"));
const Studio = lazyR(() => import("@/views/Studio"));
const Scorecard = lazyR(() => import("@/views/Scorecard"));
const VoiceAgent = lazyR(() => import("@/views/VoiceAgent"));
const Inbox = lazyR(() => import("@/views/Inbox"));
const Workspace = lazyR(() => import("@/views/Workspace"));
const KbImport = lazyR(() => import("@/views/KbImport"));
const Crm = lazyR(() => import("@/views/Crm"));
const Setup = lazyR(() => import("@/views/Setup"));
const Knowledge = lazyR(() => import("@/views/Knowledge"));
const Team = lazyR(() => import("@/views/Team"));
const Billing = lazyR(() => import("@/views/Billing"));
const Help = lazyR(() => import("@/views/Help"));
const Credits = lazyR(() => import("@/views/Credits"));
const OwnerCredits = lazyR(() => import("@/views/OwnerCredits"));
const Members = lazyR(() => import("@/views/Members"));
const OwnerSetup = lazyR(() => import("@/views/OwnerWorkspace").then((m) => ({ default: m.OwnerSetup })));
const OwnerTeam = lazyR(() => import("@/views/OwnerWorkspace").then((m) => ({ default: m.OwnerTeam })));
const OwnerPlan = lazyR(() => import("@/views/OwnerWorkspace").then((m) => ({ default: m.OwnerPlan })));
/** #/ask used to be a second chat. It now forwards to the one AI chat, carrying any question with it. */
function AskRedirect() {
  React.useEffect(() => { const q = new URLSearchParams(location.hash.split("?")[1] ?? "").get("q"); location.replace(`#/agent${q ? `?ask=${encodeURIComponent(q)}` : ""}`); }, []);
  return null;
}
const Capabilities = lazyR(() => import("@/views/Capabilities"));
const Deliverables = lazyR(() => import("@/views/Deliverables"));
const Start = lazyR(() => import("@/views/Start"));
const Watch = lazyR(() => import("@/views/Watch"));
const Goals = lazyR(() => import("@/views/Goals"));
const Computer = lazyR(() => import("@/views/Computer"));
import AgentScreen from "@/views/Agent";
// api_ops screens (docs/API_OPS_CONTRACT.md): each calls only /api/ops routes; tests/test_web_ops_screens.py checks them against api_ops.py
const OpsMoney = lazyR(() => import("@/views/OpsMoney"));
const OpsTeam = lazyR(() => import("@/views/OpsTeam"));
const OpsClients = lazyR(() => import("@/views/OpsClients"));
const OpsGrowth = lazyR(() => import("@/views/OpsGrowth"));
const OpsMine = lazyR(() => import("@/views/OpsMine"));
const Practice = lazyR(() => import("@/views/Practice"));   // B9: objection role-play, drills, feedback, rehearsal, openers
const OpsMigration = lazyR(() => import("@/views/OpsMigration"));
const Flows = lazyR(() => import("@/views/Flows"));   // automation flows (operator_ai/api_flows.py)
const GoalRuns = lazyR(() => import("@/views/GoalRuns"));   // closed-loop goals (operator_ai/goal_engine.py)
const OwnerInsights = lazyR(() => import("@/views/OwnerInsights"));   // owner-analytics: members and usage (owner only)
import { BuyerDoor, PublicDoc, type DoorTab } from "@/components/buyer";
import { AI_DISCLOSURE } from "@/lib/docs";
import { OAuthReturn } from "@/components/OAuthReturn";
import { CostConfirmHost, CreditsBanner, CreditsChip } from "@/components/credits";
import { setCreditsAllowed, useCredits } from "@/lib/credits";
import { VslFunnelsScreen } from "@/components/VslFunnelCard";
import { WebinarsScreen } from "@/components/WebinarRunCard";
import { setCurrency } from "@/lib/currency";
import { ConnectionsView } from "@/views/ConnectionsView";
import { SimpleMenu, videoCallOk } from "@/components/SimpleMenu";
import { useSimpleLayout } from "@/lib/layout";
import { setSearchScreens, SCREEN_KEYWORDS } from "@/lib/screens";
import { ArrowLeft } from "lucide-react";

export interface Screen { key: string; label: string; feature: string; group: string; el: React.ComponentType<{ me: Me; go: (k: string) => void }> }
export const SCREENS: Screen[] = [
  { key: "agent", label: "AI chat", feature: ASK_FEATURE, group: "Start", el: AgentScreen },   // the chat-first main screen (full-bleed, outside the Shell)
  { key: "start", label: "Quick start", feature: ASK_FEATURE, group: "Start", el: Start },   // QA audit D24: it is six common jobs, not every tool   // ui-search-fixes: the old job-picker; the chat is home now
  { key: "today", label: "Today", feature: "office", group: "Start", el: TodayView },
  { key: "watch", label: "Watch it work", feature: ASK_FEATURE, group: "Start", el: Watch },
  { key: "coach", label: "Coach", feature: "coach", group: "Start", el: Coach },
  { key: "ask", label: "Ask anything", feature: ASK_FEATURE, group: "Ask", el: AskRedirect },   // old route: forwards to the AI chat (one front door)
  { key: "computer", label: "Your computer", feature: "computer", group: "Ask", el: Computer },   // agentpc-v1: the member's own sandboxed computer
  { key: "capabilities", label: "What it can do", feature: ASK_FEATURE, group: "Ask", el: Capabilities },
  { key: "tools", label: "Tools", feature: "office", group: "Ask", el: ToolsView },
  { key: "playbooks", label: "Playbooks", feature: "office", group: "Ask", el: PlaybooksView },
  { key: "deliverables", label: "Deliverables", feature: ASK_FEATURE, group: "Ask", el: Deliverables },
  { key: "diagnostic", label: "Bottleneck diagnostic", feature: "diagnostic", group: "Ask", el: Diagnostic },
  { key: "home", label: "My week", feature: "home", group: "Overview", el: Home },
  { key: "command", label: "Command centre", feature: "dashboard", group: "Overview", el: CommandCentre },
  { key: "goal-engine", label: "Goals", feature: "goals", group: "Overview", el: GoalRuns },
  { key: "live", label: "Live (owner)", feature: "live", group: "Overview", el: Live },
  { key: "dayone", label: "Day one", feature: "handover", group: "Overview", el: DayOne },
  { key: "lab", label: "Growth lab", feature: "beyond", group: "Overview", el: Beyond },
  { key: "builder", label: "AI departments", feature: "builder", group: "Overview", el: Builder },
  { key: "workspace", label: "Agent workspace", feature: "workspace", group: "Overview", el: Workspace },
  { key: "goals", label: "Goals and swarms", feature: "ads", group: "Overview", el: Goals },
  { key: "profile", label: "Business profile", feature: "profile", group: "Strategy", el: ProfileView },
  { key: "my-clients", label: "My clients", feature: "profile", group: "Strategy", el: MyClients },
  { key: "memory", label: "Memory", feature: "profile", group: "Strategy", el: Memory },   // upgrade round D: what is remembered, to view, edit and delete
  { key: "brand", label: "Brand kit", feature: "profile", group: "Strategy", el: BrandKit },   // upgrade round A   // P9 #15: build for a client
  { key: "workers", label: "Skills and workers", feature: "workers", group: "Strategy", el: Workers },
  { key: "my-practice", label: "My practice", feature: "ops_member", group: "Strategy", el: OpsMine },
  { key: "practice-calls", label: "Practice calls", feature: "practice", group: "Strategy", el: Practice },
  { key: "team-ops", label: "Hiring and team", feature: "ops_lead", group: "Strategy", el: OpsTeam },
  { key: "leads", label: "Leads", feature: "leads", group: "Get clients", el: Leads },
  { key: "sales", label: "Sales", feature: "sales", group: "Get clients", el: Sales },
  { key: "voice", label: "AI voice agent", feature: "voice_agent", group: "Get clients", el: VoiceAgent },
  { key: "calls", label: "Call review", feature: "calls", group: "Get clients", el: Calls },
  { key: "critique", label: "Self-critique", feature: "critique", group: "Get clients", el: Critique },
  { key: "pipeline", label: "Pipeline", feature: "office", group: "Get clients", el: PipelineView },
  { key: "flows", label: "Automations", feature: "flows", group: "Get clients", el: Flows },
  { key: "crm", label: "CRM", feature: "crm_ghl", group: "Get clients", el: Crm },
  { key: "deck", label: "Voice note to deck", feature: "deck", group: "Get clients", el: Deck },
  { key: "studio", label: "Studio", feature: "studio", group: "Marketing", el: Studio },
  { key: "ads", label: "Ads ops", feature: "ads", group: "Marketing", el: AdsOps },
  { key: "funnels", label: "VSL funnels", feature: ASK_FEATURE, group: "Marketing", el: VslFunnelsScreen },
  { key: "webinars", label: "Webinars", feature: ASK_FEATURE, group: "Marketing", el: WebinarsScreen },
  { key: "webinar", label: "Webinar ops", feature: "webinar", group: "Marketing", el: WebinarOps },
  { key: "chain", label: "Webinar chain", feature: "chain", group: "Marketing", el: ChainView },
  { key: "reviewer", label: "Work reviewer", feature: "review", group: "Marketing", el: Reviewer },
  { key: "growth-kit", label: "Leads, referrals, content", feature: "ops_member", group: "Marketing", el: OpsGrowth },
  { key: "chat", label: "Chat", feature: "chat", group: "Deliver", el: Chat },
  { key: "onboarding", label: "Client onboarding", feature: "onboarding", group: "Deliver", el: Onboarding },
  { key: "fulfilment", label: "Client fulfilment", feature: "fulfilment", group: "Deliver", el: Fulfilment },
  { key: "students", label: "Students", feature: "students", group: "Deliver", el: Students },
  { key: "coaching", label: "Coaching", feature: "coaching", group: "Deliver", el: Coaching },
  { key: "accountability", label: "Accountability", feature: "accountability", group: "Deliver", el: Accountability },
  { key: "checkin", label: "Weekly check-in", feature: "checkin", group: "Deliver", el: Checkin },
  { key: "client-ops", label: "Client operations", feature: "ops_lead", group: "Deliver", el: OpsClients },
  { key: "rules", label: "Approval rules", feature: "office_admin", group: "Control", el: ApprovalRules },
  { key: "queue", label: "Approval queue", feature: "queue", group: "Control", el: Queue },
  { key: "money-ops", label: "Revenue and refunds", feature: "ops_lead", group: "Control", el: OpsMoney },
  { key: "migration", label: "Migration and community", feature: "ops_owner", group: "Control", el: OpsMigration },
  { key: "inbox", label: "Inbox", feature: "inbox", group: "Control", el: Inbox },
  { key: "channels", label: "Channels", feature: "channels", group: "Control", el: Channels },
  { key: "my-channels", label: "Channels", feature: "chat", group: "Workspace", el: MyChannels },   // master d3: a member's own channel links
  { key: "actions", label: "Actions", feature: "actions", group: "Control", el: Actions },
  { key: "scorecard", label: "Go-live scorecard", feature: "scorecard", group: "Control", el: Scorecard },
  { key: "console", label: "Owner console", feature: "console", group: "Control", el: Console },
  { key: "kbimport", label: "Knowledge import", feature: "kb_import", group: "Control", el: KbImport },
  { key: "evals", label: "Quality checks", feature: "evals", group: "Control", el: Evals },
  { key: "audit", label: "Audit log", feature: "audit", group: "Control", el: Audit },
  { key: "connections", label: "Connections", feature: "settings", group: "Control", el: ConnectionsView },   // K-1: one page for every connection
  { key: "settings", label: "Settings", feature: "settings", group: "Control", el: Settings },
  { key: "autopilot", label: "Autopilot", feature: "operator", group: "Workspace", el: AutopilotView },   // addendum c87a9f85 OB-3: what Autopilot is running and why
  { key: "security", label: "Security", feature: "security", group: "Workspace", el: SecurityView },   // master e3: two-factor sign-in
  { key: "setup", label: "Get started", feature: "setup", group: "Workspace", el: Setup },
  { key: "knowledge", label: "Your knowledge", feature: "knowledge", group: "Workspace", el: Knowledge },
  { key: "team", label: "Team", feature: "team", group: "Workspace", el: Team },
  { key: "billing", label: "Plan and billing", feature: "billing", group: "Workspace", el: Billing },
  { key: "credits", label: "Credits", feature: "usage", group: "Workspace", el: Credits },
  { key: "usage", label: "Usage", feature: "office", group: "Workspace", el: UsageView },
  { key: "board", label: "Board pack", feature: "office", group: "Workspace", el: BoardPackView },
  { key: "directory", label: "Team directory", feature: "office", group: "Workspace", el: DirectoryView },
  { key: "finance", label: "Finance", feature: "office_admin", group: "Workspace", el: FinanceView },
  { key: "data", label: "Workspace data", feature: "office_admin", group: "Workspace", el: WorkspaceDataView },
  { key: "help", label: "Help", feature: "help", group: "Workspace", el: Help },
];
/** The Workspace pages read /api/tenant/* and only exist inside a client workspace. On the owner's own instance the same entries
 *  open owner versions instead of falling back to Home. */
const OWNER_WS: Screen[] = [
  { key: "setup", label: "Get started", feature: "settings", group: "Workspace", el: OwnerSetup },
  { key: "knowledge", label: "Your knowledge", feature: "kb_import", group: "Workspace", el: KbImport },
  { key: "team", label: "Team", feature: "settings", group: "Workspace", el: OwnerTeam },
  { key: "billing", label: "Plan and billing", feature: "settings", group: "Workspace", el: OwnerPlan },
  { key: "help", label: "Help", feature: "settings", group: "Workspace", el: Help },
  { key: "support", label: "Support queue", feature: "usage_admin", group: "Control", el: SupportQueue },   // attribution-v1: one queue (support.py)
  { key: "client-credits", label: "Client credits", feature: "usage_admin", group: "Control", el: OwnerCredits },
  { key: "members", label: "Members", feature: "settings", group: "Control", el: Members },
  { key: "insights", label: "Members and usage", feature: "usage_admin", group: "Overview", el: OwnerInsights },   // owner-analytics (owner_analytics.py)
];

function useHash() {
  const [h, set] = React.useState(() => location.hash.replace(/^#\/?/, "").split("?")[0]);
  React.useEffect(() => { const on = () => set(location.hash.replace(/^#\/?/, "").split("?")[0]); addEventListener("hashchange", on); return () => removeEventListener("hashchange", on); }, []);
  return h;
}

const VALUE = [
  ["Straight answers, in your terms", "Ask MBang AI anything about strategy, offers, ads, funnels, sales or daily execution and get a practical answer built around your business."],
  ["Drafts, never sends", "Outreach, ads, funnels, webinars and client work arrive as drafts with a review. Nothing leaves without your approval."],
  ["One place to run the programme", "Students, leads, calls and delivery on one screen, with the bottleneck called out each week."],
] as const;

/** Signed out inside the app bundle. On the public door (/api/door) go back to "/", where the proxy serves the separate public
 *  bundle, so the app code is never what a signed-out visitor keeps looking at. Guarded against a redirect loop. */
function SignedOut({ onDone, ended }: { onDone: () => void; ended?: boolean }) {
  const [local, setLocal] = React.useState(false);
  React.useEffect(() => {
    fetch("/api/door", { credentials: "same-origin" }).then((r) => (r.ok ? r.json() : null)).then((j) => {
      const last = Number(sessionStorage.getItem("door-bounce") || 0);
      if (j && j.public && Date.now() - last > 8000) {
        sessionStorage.setItem("door-bounce", String(Date.now()));
        if (ended) { sessionStorage.setItem("session-ended", "1"); location.replace("/#/signin"); }   // sweep t981u: the sign-in form says why it appeared
        else location.replace("/");
      }
      else setLocal(true);
    }, () => setLocal(true));
  }, []);
  return local ? <SignIn onDone={onDone} ended={ended} /> : <div className="h-dvh bg-background" />;
}
function SignIn({ onDone, ended }: { onDone: () => void; ended?: boolean }) {
  const [err] = React.useState<unknown>();   // launch v2 CP-01: the role switcher and its sign-in route are deleted
  // Public front door (operator_ai/public_proxy.py answers /api/door): the pitch demo and the classic UI are not reachable there, so
  // their controls are hidden. Hidden until the check returns, so the public page never flashes them.
  const [door, setDoor] = React.useState<"public" | "local" | undefined>(undefined);
  React.useEffect(() => { fetch("/api/door", { credentials: "same-origin" }).then((r) => (r.ok ? r.json() : null)).then((j) => setDoor(j && j.public ? "public" : "local"), () => setDoor("local")); }, []);
  React.useEffect(() => { if (door) document.title = `Sign in · ${OWNER_BRAND}`; }, [door]);
  const hash = useHash();
  const DOOR_TABS: DoorTab[] = ["signin", "signup", "join", "request", "sample", "reset"];
  const tab: DoorTab = (DOOR_TABS as string[]).includes(hash) ? (hash as DoorTab) : (new URLSearchParams(location.search).get("invite") && !hash ? "signup" : "signin");
  const setTab = (t: DoorTab) => { location.hash = t === "signin" ? "/" : `/${t}`; };
  if (hash === "help" || hash === "terms" || hash === "privacy") return <PublicDoc page={hash} />;
  return (
    <main className="grid min-h-screen bg-background lg:grid-cols-[minmax(0,1.1fr)_minmax(480px,1fr)]">
      <DoorPanel owner={door === "local"} />
      <div className="flex flex-col justify-center px-6 py-12 sm:px-14 lg:px-20">
        <div className="page-enter w-full max-w-[400px]">
          <p className="flex items-center gap-2.5 text-[15px] font-semibold tracking-[-0.02em]"><BrandMark size={28} letter="M" />{OWNER_BRAND}</p>
          <h1 className="mt-12 font-display text-[52px] leading-[1]">{tab === "signup" ? "Create your workspace" : tab === "join" ? "Join your team" : tab === "request" ? "Request access" : tab === "sample" ? "Explore a sample" : tab === "reset" ? "Reset password" : "Sign in"}</h1>
          <p className="mt-3 text-[15px] leading-[1.45] text-muted-foreground">{door === "local" ? "Owner account: opens your workspace on your real data." : "Sign in to your workspace. Owners, coaches, setters and students all sign in here."}</p>
          {ended && tab === "signin" && <p role="status" data-testid="session-ended" className="mt-4 border-l-2 border-warn py-1 pl-4 text-[13.5px]">Your session ended, so you were signed out. Sign in again to carry on; anything you saved is still here.</p>}
          {door === "public" ? <BuyerDoor onDone={onDone} tab={tab} setTab={setTab} /> : null}
          {(door !== "public" || tab === "signin") && <OwnerSignIn onDone={onDone} />}
          {door === "public" && tab === "signin" && <button type="button" className="mt-3 text-left text-[12.5px] text-muted-foreground underline-offset-2 hover:text-foreground hover:underline" onClick={() => setTab("reset")}>Forgot password?</button>}
          <ul className="mt-12 grid gap-5 border-t border-rule pt-8">
            {VALUE.map(([t, b]) => (
              <li key={t} className="grid grid-cols-[18px_1fr] gap-x-3"><CheckCircle2 size={15} strokeWidth={1.8} className="mt-0.5 text-signal" aria-hidden /><div><p className="text-[13px] font-medium">{t}</p><p className="mt-0.5 text-[12.5px] leading-[1.5] text-muted-foreground">{b}</p></div></li>
            ))}
          </ul>
          {err !== undefined && <div className="mt-4"><ErrorBox error={err} /></div>}
          <div className="mt-6 flex items-center justify-between text-[12px] text-muted-foreground">{<span className="flex gap-3"><a className="underline-offset-2 hover:text-foreground hover:underline" href="#/help">Help</a><a className="underline-offset-2 hover:text-foreground hover:underline" href="/terms">Terms</a><a className="underline-offset-2 hover:text-foreground hover:underline" href="/privacy">Privacy</a><a className="underline-offset-2 hover:text-foreground hover:underline" href="/ai-disclaimer">AI disclaimer</a></span>}<ThemeSwitch /></div>
          {door === "public" && <p className="mt-4 text-[11.5px] leading-[1.5] text-muted-foreground">{AI_DISCLOSURE}</p>}
        </div>
      </div>
    </main>
  );
}

/** Left half of the sign-in page: ink panel with the brand line set in the display serif. Decorative, hidden from screen readers. */
function DoorPanel({ owner }: { owner: boolean }) {
  const lines = owner
    ? { kicker: OWNER_DOOR.kicker, big: <>{OWNER_DOOR.lead} <em className="text-signal">{OWNER_DOOR.accent}</em><br />{OWNER_DOOR.tail}</>, foot: OWNER_DOOR.foot }
    : { kicker: `${NEUTRAL_BRAND} · AI for coaching businesses`, big: <>Run the whole programme from <em className="text-signal">one quiet</em> screen.</>, foot: "Answers from your own material. It's an AI assistant, not a person. Drafts, never sends." };
  return (
    <div aria-hidden className="relative overflow-hidden bg-sidebar text-sidebar-foreground">
      <div className="pointer-events-none absolute -right-24 -bottom-40 h-[520px] w-[520px] rounded-full border border-white/[0.06]" />
      <div className="pointer-events-none absolute -right-8 -bottom-24 h-[340px] w-[340px] rounded-full border border-white/[0.08]" />
      <div className="relative flex h-full flex-col justify-between gap-10 px-6 py-8 sm:px-14 lg:px-16 lg:py-14">
        <p className="eyebrow !text-sidebar-muted flex items-center gap-2"><span className="h-1.5 w-1.5 rounded-full bg-signal" />{lines.kicker}</p>
        <p className="font-display max-w-[14ch] text-[40px] leading-[1.02] text-balance sm:text-[56px] lg:text-[72px]">{lines.big}</p>
        <p className="hidden max-w-[44ch] text-[14px] leading-[1.6] text-sidebar-muted lg:block">{lines.foot}</p>
      </div>
    </div>
  );
}

function OwnerSignIn({ onDone }: { onDone: () => void }) {
  const [u, setU] = React.useState(""); const [p, setP] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  const [code, setCode] = React.useState(""); const [ask, setAsk] = React.useState(false);   // master e3: the second factor
  const go = async (e: React.FormEvent) => { e.preventDefault(); try { await api("/api/auth/login", { username: u, password: p, ...(ask ? { code } : {}) }); onDone(); }
    catch (x) { if (String((x as Error)?.message ?? x).includes("6-digit code")) setAsk(true); setErr(x); } };
  return (
    <form onSubmit={go} className="mt-6 grid gap-2.5">
      <input aria-label="Username" autoComplete="username" className="h-12 rounded-[10px] bg-card px-4 text-[15px] ring-1 ring-[color-mix(in_oklab,var(--foreground)_14%,transparent)] outline-none transition-shadow focus:ring-2 focus:ring-ring" value={u} onChange={(e) => setU(e.target.value)} placeholder="Username" />
      <input aria-label="Password" type="password" autoComplete="current-password" className="h-12 rounded-[10px] bg-card px-4 text-[15px] ring-1 ring-[color-mix(in_oklab,var(--foreground)_14%,transparent)] outline-none transition-shadow focus:ring-2 focus:ring-ring" value={p} onChange={(e) => setP(e.target.value)} placeholder="Password" />
      {ask && <input aria-label="Authenticator code" inputMode="numeric" autoComplete="one-time-code" placeholder="6-digit code or recovery code" className="h-12 rounded-[10px] bg-card px-4 text-[15px] ring-1 ring-[color-mix(in_oklab,var(--foreground)_14%,transparent)] outline-none focus:ring-2 focus:ring-ring" value={code} onChange={(e) => setCode(e.target.value)} />}
      <Button type="submit" variant="primary" className="mt-1 h-12 text-[15px]">Sign in</Button>
      {err !== undefined && <ErrorBox error={err} />}
    </form>
  );
}

const HUBS = [
  ["Home & chat", "agent start today watch coach ask home command chat dayone diagnostic help support"],
  ["Funnels & sites", "builder funnels webinars webinar deck chain growth-kit"],
  ["Ads & creatives", "ads studio critique reviewer lab"],
  ["Leads & CRM", "leads sales voice calls pipeline crm inbox channels my-channels my-practice practice-calls"],
  ["Clients & fulfilment", "my-clients onboarding fulfilment students coaching accountability checkin client-ops board directory"],
  ["Campaigns & automation", "goals goal-engine computer live flows workers autopilot rules actions playbooks capabilities tools"],
  ["Deliverables & library", "deliverables knowledge workspace"],
  ["Brand & business", "brand profile memory scorecard insights"],
  ["Approvals", "queue approvals"],
  ["Settings & connections", ""],
] as const;
const hub = (key: string) => HUBS.find(([, keys]) => keys.split(" ").includes(key))?.[0] ?? HUBS[9][0];
const byHub = (a: {group:string}, b: {group:string}) => HUBS.findIndex(([g])=>g===a.group) - HUBS.findIndex(([g])=>g===b.group);

export default function App() {
  const [me, setMe] = React.useState<Me | null | undefined>(undefined);
  const [err, setErr] = React.useState<unknown>();
  const bootstrap = React.useRef<AbortController | null>(null);
  const load = React.useCallback(() => {
    bootstrap.current?.abort();
    const current = new AbortController();
    bootstrap.current = current;
    setErr(undefined);
    const deadline = setTimeout(() => { current.abort(); setErr(new Error("Loading your workspace took too long. Please try again.")); }, 8000);
    return api<Me>("/api/me", undefined, undefined, current.signal).then(m => {
      if (current.signal.aborted) return;
      setCurrency(m?.currency);
      if (m?.user && /^#\/settings(?:[/?]|$)/.test(location.hash) && m.features?.includes("settings")) {
        preloadSettings(m);
      }
      setMe(m?.user ? { ...m, features: (m.features || []).map(f => f === "assistant" ? ASK_FEATURE : f) } : null);
    }, e => {
      if (current.signal.aborted) return;
      if (e instanceof ApiError && e.status === 401) setMe(null);
      else setErr(e);
    }).finally(() => clearTimeout(deadline));
  }, []);
  React.useLayoutEffect(() => { void load(); return () => bootstrap.current?.abort(); }, [load]);
  const [ended, setEnded] = React.useState(false);   // sweep t981u: the sign-in screen says why it appeared
  const signedIn = React.useRef(false); signedIn.current = !!me;
  React.useEffect(() => sessionSignal.sub(() => { if (signedIn.current) setEnded(true); }), []);
  React.useEffect(() => sessionSignal.sub(() => setMe((m) => (m ? null : m))), []);   // audit fix: session died mid-use -> sign-in screen
  React.useLayoutEffect(() => { setCreditsAllowed(!!me?.features?.includes("usage")); }, [me]);   // P2-8: no GET /api/credits for a role without "usage" (no 403)
  const full = useHash();
  // fix prompt v2 I-12: "#/settings/autonomy" opens Settings at its Autonomy section (a sub-path is an anchor on the screen, never a dead end)
  const [hash, sub] = full.includes("/") ? [full.split("/")[0], full.split("/").slice(1).join("/")] : [full, ""];
  React.useEffect(() => { if (!sub) return; const t = window.setTimeout(() => document.getElementById(sub)?.scrollIntoView({ block: "start" }), 400); return () => window.clearTimeout(t); }, [sub, me]);
  if (err) return <main className="p-8"><ErrorBox error={err} onRetry={load} /></main>;
  if (me === undefined) return <main role="status" aria-busy="true" className="mx-auto grid max-w-3xl gap-5 px-5 py-16">
    <span className="sr-only">Loading your workspace…</span><Skeleton className="h-8 w-40" /><Skeleton className="h-28" /><Skeleton className="h-10 w-2/3" />
  </main>;
  if (me === null) return <SignedOut onDone={() => { setEnded(false); load(); }} ended={ended} />;
  const base = SCREENS.filter((s) => me.features.includes(s.feature) && (s.key !== "credits" || !!me.tenant) && !(me.tenant && MEMBER_HIDDEN.includes(s.key)) && !(s.key === "my-channels" && !me.tenant && me.features.includes("channels")));   // d3: the owner keeps the simulator screen
  // Members reads every real member workspace (/api/buyers/overview is the real owner account only), so a practice/demo owner never gets a menu item that can only show "Owner account only"
  const allowed = me.tenant ? base : [...base, ...OWNER_WS.filter((o) => me.features.includes(o.feature) && !base.some((b) => b.key === o.key) && !(o.key === "members" && me.user.demo))];
  // t858u: everyone lands on the one chat; setup and the rest open from its menu.
  // ui-search-fixes (2 Dec live check): the classic layout and a stale "classic" choice in the browser landed signed-in members on the old
  // job-picker (#/start). The one chat (#/agent) is now the landing page in both layouts; #/start stays one tap away as "Quick start".
  const first = allowed.some((s) => s.key === "agent") ? allowed.find((s) => s.key === "agent")
    : me.tenant && me.features.includes("setup") ? allowed.find((s) => s.key === "setup") : me.tenant && me.user.role === "student" ? allowed.find((s) => s.key === "home") : undefined;
  // fix3 #2: an unknown or role-hidden hash used to land silently on Get started (members) or the first screen, with the address bar
  // still showing the asked-for screen. Now: known aliases forward to the real screen; anything else goes to the AI chat, which does the job.
  const has = (k: string) => allowed.some((s) => s.key === k.split("?")[0]);
  // t210u: no dead end. An unknown hash with no clear alias opens the AI chat with the request filled in and run ("do it for me here").
  const legal = hash && !has(hash) ? LEGAL_PAGES[hash.toLowerCase()] : undefined;   // QA audit D39: "#/terms" opens the Terms page, not Help
  const alias = hash && !has(hash) && !legal ? aliasFor(hash, has) : undefined;   // launch v2 CP-10: an unknown link never starts a chat thread ("I tried to open X")
  const missing = !!hash && !has(hash) && !alias && !legal;
  const cur = allowed.find((s) => s.key === hash) ?? (missing ? notHere(hash) : undefined) ?? first ?? allowed[0];
  const go = (k: string) => { location.hash = `/${k}`; };
  const logout = async () => {
    setCreditsAllowed(false);
    endWorkspaceRequests();
    clearWorkspaceQueries();
    await api("/api/auth/logout", {}).catch(() => null);
    try { if ("caches" in window) for (const k of await caches.keys()) await caches.delete(k); } catch { /* no cache API */ }
    location.replace("/");   // the public door bundle (the proxy serves it to anyone signed out); the local door shows SignIn
  };
  setSearchScreens(allowed.filter((s) => s.key !== "ask").map((s) => ({ key: s.key, label: s.label, group: hub(s.key), kw: SCREEN_KEYWORDS[s.key] })));   // launch 11 Dec: visible Search
  const neutral = !!me.tenant && !me.tenant.programme;   // t216u: programme members (community code) see MBang AI; buyers stay neutral
  const staffSources = !me.tenant && (me.user.role === "owner" || me.user.role === "coach");
  setOwnerVoice(!neutral);
  return (
    <DemoContext.Provider value={!!me.user.demo || !!me.tenant?.sample}><WorkspaceContext.Provider value={!!me.tenant}><StaffSourcesContext.Provider value={staffSources}><NeutralContext.Provider value={neutral}>
    <OAuthReturn />
    <OfflineBanner />
    <CostConfirmHost />{/* mounted here, not in the Shell: the chat screen is outside the Shell and its live-web cost dialog never opened */}
    {alias && <Forward to={alias} />}
    {legal && <ForwardPage to={legal} />}
    <OnboardGate me={me}>
    {cur?.key === "agent"
      ? <ScreenBoundary name="AI chat" full><React.Suspense fallback={<div className="h-dvh bg-background" />}><AgentScreen me={me} go={go} logout={logout} can={has} /></React.Suspense></ScreenBoundary>
      : <Shell me={me} allowed={allowed} cur={cur} go={go} logout={logout} />}
    {showsSupport(me) ? <>{cur?.key === "agent" && <StatusBanner floating />}<SupportDock page={cur?.key} /></> : !me.user.demo && <OwnerHelpDock />}
    </OnboardGate>
    </NeutralContext.Provider></StaffSourcesContext.Provider></WorkspaceContext.Provider></DemoContext.Provider>
  );
}

/** F-149: platform tools a member workspace never sees (simulators, the owner console, go-live scorecard, quality checks, migration).
 *  screens.py reads this list too, so the headless sweep follows it. */
export const MEMBER_HIDDEN = ["channels", "scorecard", "console", "evals", "migration", "voice"];   // B11: the voice agent is unfinished (provider voice not live)
/** Old, guessed or chat-made hashes that mean a real screen. Tried in order; the first one this role can open wins. */
const ALIASES: Record<string, string[]> = {
  connectors: ["connections", "settings"], connect: ["connections", "settings"],   // K-1 (was the channel simulator / Get started)
  clients: ["my-clients", "client-ops"], client: ["my-clients", "client-ops"], "my-client": ["my-clients"],   // 14 Dec: "#/clients" said "That page doesn't exist"
  creatives: ["studio", "ads"], creative: ["studio", "ads"], billing: ["credits"], wallet: ["credits"],
  funnels: ["agent?lib"], funnel: ["agent?lib"], "my-funnels": ["agent?lib"], pages: ["agent?lib"], "landing-pages": ["agent?lib"], landing: ["agent?lib"],
  sites: ["agent?lib"], site: ["agent?lib"], library: ["agent?lib"], builds: ["agent?lib"],
  emails: ["deliverables"], email: ["deliverables"], scripts: ["deliverables"], vsl: ["deliverables"], docs: ["deliverables"], documents: ["deliverables"], work: ["deliverables", "agent?lib"], "your-work": ["deliverables", "agent?lib"], "my-work": ["deliverables", "agent?lib"],
  analytics: ["insights"], signups: ["insights"], "members-usage": ["insights"],
  owner: ["insights", "console", "start"], "owner-console": ["insights", "console", "start"], "owner-dashboard": ["insights", "console", "start"],
  approvals: ["queue"], approval: ["queue"], "practice-plan": ["my-practice"], roleplay: ["practice-calls"], "role-play": ["practice-calls"], drills: ["practice-calls"], "thinking-time": ["my-practice"], refunds: ["money-ops", "my-practice"],
  "rev-share": ["money-ops"], experiments: ["money-ops"], ecommerce: ["money-ops"], hiring: ["team-ops"], "lead-magnets": ["growth-kit"], referrals: ["growth-kit"],
  "content-calendar": ["growth-kit"], retention: ["client-ops"], lifecycle: ["client-ops"], reporting: ["client-ops"], dashboard: ["agent", "start"], tools: ["tools", "start"], home: ["today", "start"], scorecard: ["setup", "settings"],
  "2fa": ["security"], operator: ["autopilot"], "weekly-report": ["autopilot"], mfa: ["security"], "two-factor": ["security"], password: ["security"],
  domains: ["settings"], domain: ["settings"], integrations: ["connections", "settings"], integration: ["connections", "settings"], account: ["settings"],
  signup: ["agent", "start"], login: ["agent", "start"], signin: ["agent", "start"], "sign-in": ["agent", "start"], "sign-up": ["agent", "start"],
  join: ["agent", "start"], register: ["agent", "start"], reset: ["agent", "start"], request: ["agent", "start"], sample: ["agent", "start"], welcome: ["agent", "start"],   // ui-search-fixes: a door link while signed in opens the chat chats: ["agent"], new: ["agent"], ads_ops: ["ads"], webinars: ["webinar"],
  console: ["settings"], evals: ["settings"], migration: ["settings"],
  memory: ["memory", "settings"], plan: ["billing", "credits"], pricing: ["billing", "credits"], kb: ["knowledge"], kbimport: ["knowledge"], students: ["students", "accountability"],
  // fix prompt v2 / launch I-12: the hashes the audit found dead, and every nav_intent TARGET, land on a real screen for every role
  followups: ["queue"], "follow-ups": ["queue"], "get-started": ["setup", "start"], setup: ["setup", "start"],
  "setup-wizard": ["setup", "profile", "start"], wizard: ["setup", "profile", "start"],   // item 9: OnboardGate opens the 7-step wizard over it
  fulfillment: ["fulfilment", "client-ops"], fulfilment: ["fulfilment", "client-ops"],
  // D11: the owner's Client credits never falls through to another screen; in a member workspace it is their own Credits page
  "client-credits": ["client-credits", "credits", "billing"], "clients-credits": ["client-credits", "credits"], "member-credits": ["client-credits", "credits"], "owner-credits": ["client-credits", "credits"],
  reports: ["client-ops", "deliverables"], report: ["client-ops", "deliverables"], booking: ["calls", "sales", "crm", "leads"], bookings: ["calls", "sales", "crm", "leads"],
  notifications: ["inbox", "queue"], "watch-it-work": ["watch", "start"], more: ["start", "today"], beyond: ["start", "today"], autonomy: ["settings", "rules"],
  usage: ["usage", "credits"], credits: ["credits", "billing"], goals: ["goals", "goal-engine"], reviewer: ["reviewer", "critique"], review: ["reviewer", "critique", "agent"], reviews: ["reviewer", "critique", "agent"], coach: ["coach", "agent"],
  pipeline: ["pipeline", "crm", "leads"], crm: ["crm", "leads"], calls: ["calls", "sales"], sales: ["sales", "calls"], checkin: ["checkin", "accountability"],
  coaching: ["coaching", "coach"], onboarding: ["onboarding", "setup"], diagnostic: ["diagnostic", "agent"], profile: ["profile", "settings"],
  team: ["team", "team-ops", "settings"], inbox: ["inbox", "queue"], channels: ["channels", "my-channels", "settings"], audit: ["audit", "settings"], today: ["today", "start"],
  help: ["help", "support"], leads: ["leads", "crm"], ads: ["ads", "studio"], webinar: ["webinar", "webinars"], studio: ["studio", "ads"], accountability: ["accountability", "students"],
  queue: ["queue"], deliverables: ["deliverables", "agent?lib"], knowledge: ["knowledge", "kbimport"], settings: ["settings"], start: ["start", "today", "agent"], agent: ["agent"],
};
const LAST = ["start", "today", "agent"];   // a known destination this role lacks still opens a real screen, never "Choose where to go"
function aliasFor(h: string, has: (k: string) => boolean) { const k = h.toLowerCase(); return (ALIASES[k] ?? []).find(has) ?? (k in ALIASES ? LAST.find(has) : undefined); }
/** "#/some-unknown-screen" -> "#/agent?ask=…": the chat says there is no such screen and links the nearest real ones. It never builds. */
export function askFor(h: string) {
  const thing = decodeURIComponent(h.split("?")[0]).replace(/[-_/+.]+/g, " ").replace(/[^\p{L}\p{N} '&]/gu, "").trim().slice(0, 60);
  if (!thing) return undefined;
  // Round on 53d72055, C-8: the pre-filled ask is a navigation question. It used to say "build it now", and the chat built a content
  // calendar from a mistyped link. The server answers any "I tried to open ..." with navigation help only; building takes the member's own words.
  const ask = `I tried to open '${thing}', which has no screen of its own. Where do I find it?`;
  return `agent?ask=${encodeURIComponent(ask)}`;
}
function Forward({ to }: { to: string }) { React.useEffect(() => { location.replace(`#/${to}`); }, [to]); return null; }
/** QA audit D39: the legal pages are real pages outside the app. A signed-in "#/terms" or "#/privacy" opens that page (it used to land on Help). */
export const LEGAL_PAGES: Record<string, string> = { terms: "/terms", privacy: "/privacy", cookies: "/cookies", dpa: "/dpa", "acceptable-use": "/acceptable-use",
  "ai-disclaimer": "/ai-disclaimer", subprocessors: "/subprocessors", "data-deletion": "/data-deletion", refunds: "/refunds", support: "/support" };
function ForwardPage({ to }: { to: string }) { React.useEffect(() => { location.replace(to); }, [to]); return null; }
function notHere(h: string): Screen {
  // C13 (248be6d9 retest): a hash that is no screen at all says so plainly; a real screen this role can't open keeps the "another place" copy
  const scr = SCREENS.find((s) => s.key === h.split("?")[0]); const real = !!scr;   // QA audit D25: name the screen by its label, never by its raw key
  return { key: "__missing", label: real ? "Choose where to go" : "Page not found", feature: "", group: "", el: ({ go }) => (
    <div role="alert" className="max-w-[56ch]">
      <h1 className="font-display text-[34px] leading-tight">{real ? "Let's get you there another way" : "That page doesn't exist"}</h1>
      <p className="mt-3 text-[14px] text-muted-foreground">{scr ? <>{scr.label} isn't part of this workspace. Pick where you want to go and I'll take it from there.</> : "The link may be old or mistyped. Quick start has the most common jobs, and the menu lists every screen you can open."}</p>
      <div className="mt-6 flex flex-wrap gap-2"><Button variant="primary" onClick={() => go("start")}>Quick start</Button><Button onClick={() => go("agent")}>AI chat</Button><Button onClick={() => history.back()}>Go back</Button></div>
    </div>) };
}

function Shell({ me, allowed, cur, go, logout }: { me: Me; allowed: Screen[]; cur?: Screen; go: (k: string) => void; logout: () => void }) {
  const [find, setFind] = React.useState(false);
  const [simple] = useSimpleLayout();
  useFinderHotkey(setFind);
  useTheme();
  const brand = me.tenant && !me.tenant.programme ? NEUTRAL_BRAND : OWNER_BRAND;   // both are the product name, "MBang AI" (lib/brand.ts)
  const metered = !!me.tenant && !me.tenant.sample && me.features.includes("usage");
  const cr = useCredits(metered);
  React.useEffect(() => { document.title = cur ? `${cur.label} · ${brand}` : brand; window.scrollTo({ top: 0 }); }, [cur, brand]);
  const page = (
        <main data-console={cur && (cur.feature === "usage_admin" || ["console", "insights", "client-credits", "members", "team"].includes(cur.key)) ? "" : undefined}
          className="mx-auto w-full max-w-[1200px] px-4 pt-5 sm:px-6 sm:pt-8 pb-16 lg:px-14 lg:pt-14 lg:pb-24">
          <SetupReminder />
          {me.view_as && <div role="note" data-testid="view-as-banner" className="mb-6 flex flex-wrap items-center gap-3 border-l-2 border-warn py-1 pl-4 text-[13px]"><span className="font-medium text-warn">Viewing as {me.view_as.name} (read-only).</span><span className="text-muted-foreground">Nothing can be changed from here.</span><button type="button" className="underline" onClick={async () => { await fetch("/api/owner/view-as/end", { method: "POST", credentials: "same-origin" }); location.hash = "#/members"; location.reload(); }}>End view</button></div>}
          {me.tenant?.sample && <div role="note" className="mb-8 border-l-2 border-warn py-1 pl-4 text-[13px]"><span className="font-medium text-warn">EXAMPLE DATA.</span> <span className="text-muted-foreground">This is a shared sample workspace for a made-up business. Every person, lead and number here is fictional; other visitors can see what you type. Settings, knowledge and team are read-only.</span></div>}
          {showsSupport(me) && <StatusBanner />}
          {metered && cur?.key !== "credits" && <CreditsBanner credits={cr.credits} signal={cr.signal} onTopUp={() => go("credits")} />}
          {cur ? <React.Suspense fallback={<div role="status" aria-busy className="grid gap-4"><p className="text-[14px] font-medium">Loading your dashboard…</p><div className="h-10 w-1/3 animate-pulse rounded-[10px] bg-muted" /><div className="h-52 animate-pulse rounded-[16px] bg-muted" /></div>}><div key={cur.key} className="page-enter"><ScreenBoundary key={cur.key} name={cur.label}><cur.el me={me} go={go} /></ScreenBoundary></div></React.Suspense> : <ErrorBox error="No screens for this role yet. Open Help AI or the menu for what you can do here." />}
          {me.tenant && <p className="mt-16 border-t border-rule pt-5 text-[11.5px] leading-[1.5] text-muted-foreground">{AI_DISCLOSURE} <a className="tap-pad underline" href="#/help">Help</a></p>}
        </main>
  );
  if (simple) return (   // t858u: no second sidebar. A slim bar: back to the chat, this page's name, and the same one menu.
    <div className="min-h-screen bg-background" data-testid="simple-shell">
      <header className="sticky top-0 z-30 flex h-14 items-center gap-1 border-b border-border/60 bg-background/90 px-1 sm:gap-3 sm:px-4 backdrop-blur lg:px-8">
        <a href="#/agent" aria-label="Back to chat" className="max-[380px]:mr-auto inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center gap-2 rounded-full px-2.5 py-1.5 text-[13px] text-muted-foreground hover:bg-muted hover:text-foreground"><ArrowLeft size={15} aria-hidden /> <span className="max-[480px]:sr-only">Back to chat</span><span className="hidden max-[380px]:inline" aria-hidden>Chat</span></a>
        <p className="min-w-0 flex-1 text-[13px] font-medium leading-tight max-[380px]:sr-only truncate sm:text-[13.5px]" title={cur?.label}>{cur?.label}</p>
        <QuickTheme />
        {metered && <CreditsChip credits={cr.credits} onOpen={() => go("credits")} />}
        <SimpleMenu can={(k) => allowed.some((s) => s.key === k)} videoCall={videoCallOk(me)} name={me.user.display || me.user.username} onLogout={logout} place="down" className="w-auto" />
      </header>
      <div className="relative isolate min-w-0">{page}</div>
      <Finder open={find} onClose={() => setFind(false)} items={allowed.filter((s) => s.key !== "ask").map((s) => ({ ...s, group: hub(s.key), kw: SCREEN_KEYWORDS[s.key] })).sort(byHub)} go={go} />
    </div>
  );
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[256px_minmax(0,1fr)]">
      <Sidebar items={allowed.filter((s) => s.key !== "ask")} cur={cur?.key} onFind={() => setFind(true)}
        brand={<div className="flex items-center gap-3"><BrandMark size={30} /><div><p className="text-[15px] font-semibold tracking-[-0.02em] text-sidebar-foreground">{brand}</p><p className="text-[12px] text-sidebar-muted">{me.tenant ? me.tenant.name : "Coaching operations"}</p></div></div>}
        footer={<UserBlock name={me.user.display} demo={!!me.user.demo} onLogout={logout} />} mobile={<MobileUser demo={!!me.user.demo} onLogout={logout} />} />
      <div className="relative isolate min-w-0 bg-background">
        <TopBar group={cur?.group} label={cur?.label} onFind={() => setFind(true)} ask={me.features.includes(ASK_FEATURE) && cur?.key !== "ask"}
          extra={metered ? <CreditsChip credits={cr.credits} onOpen={() => go("credits")} /> : undefined} />
        {page}
      </div>
      <Finder open={find} onClose={() => setFind(false)} items={allowed.filter((s) => s.key !== "ask").map((s) => ({ ...s, group: hub(s.key), kw: SCREEN_KEYWORDS[s.key] })).sort(byHub)} go={go} />
    </div>
  );
}
