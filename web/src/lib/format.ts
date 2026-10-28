export const n = (x: number | undefined | null) => (Number(x) || 0).toLocaleString("en-GB");
export const pct = (x: number, dp = 0) => `${(x * 100).toFixed(dp)}%`;
/** Unix seconds -> "21 Oct, 11:20" in the viewer's zone (box and team are on UK time). */
export const when = (ts: number) => new Date(ts * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
export const ago = (ts: number) => {
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 90) return "just now"; if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`; return `${Math.round(s / 86400)} d ago`;
};
export const titleCase = (s: string) => s.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
export const AGENT: Record<string, string> = {
  coach: "Student Coach", reviewer: "Work Reviewer", sales: "Sales Agent", webinar_ops: "Webinar Ops", ads_ops: "Ads Ops",
  onboarding: "Onboarding", accountability: "Accountability", checkin: "Weekly Check-in", fulfilment: "Client Fulfilment",
  demo: "Demo run", webinar_chain: "Webinar Chain", diagnostic: "Diagnostic", actions: "Actions",
};
export const agentName = (a: string) => AGENT[a] ?? titleCase(a);
