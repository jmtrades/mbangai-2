export const n = (x: number | undefined | null) => (Number(x) || 0).toLocaleString("en-GB");
// "1 draft", "2 drafts", "1 enquiry", "3 enquiries": a count with the right form of the noun, never "draft(s)"
export const count = (x: number | string | undefined | null, one: string, many?: string) => {
  const v = Number(x) || 0;
  const pl = many ?? (/[^aeiou]y$/i.test(one) ? one.slice(0, -1) + "ies" : /(?:s|x|z|ch|sh)$/i.test(one) ? one + "es" : one + "s");
  return `${v.toLocaleString("en-GB")} ${v === 1 ? one : pl}`;
};
export const pct = (x: number, dp = 0) => `${(x * 100).toFixed(dp)}%`;
/** Unix seconds -> "21 Oct, 11:20" in the viewer's zone (box and team are on UK time). */
export const when = (ts: number) => new Date(ts * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
/** QA audit D16: ONE "today" for every screen, in the viewer's own zone: "Monday 7 December". Today and Command both use it (Today used
 *  the server's UK date, so a member in another zone saw two different days on two screens). */
export const todayLabel = (d: Date = new Date()) => d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
/** The server's greeting is worded for UK time; the part of the day is re-worded for the viewer's own clock. The name is kept. */
export const localGreeting = (g: string, d: Date = new Date()) => {
  const h = d.getHours(); const part = h < 5 ? "Hello" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  return g.replace(/^(?:Hello|Good (?:morning|afternoon|evening))\b/, part);
};
export const ago = (ts: number) => {
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 90) return "just now"; if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`; return `${Math.round(s / 86400)} d ago`;
};
/** Cut a goal or prompt preview on a word boundary. Never "call t". */
export const clipWords = (text: string, n: number): string => {
  const t = String(text || "").replace(/\s+/g, " ").trim();
  if (t.length <= n) return t;
  const room = Math.max(1, n - 1);
  const head = t.slice(0, room + 1);
  const sp = head.lastIndexOf(" ");
  let cut = (sp > 0 ? head.slice(0, sp) : t.slice(0, room)).replace(/[\s,;:–—\-]+$/u, "");
  while (cut.split("(").length > cut.split(")").length) cut = cut.slice(0, cut.lastIndexOf("(")).trimEnd();
  return cut + "…";
};
/** A value shown to a member. Objects become their label. Never the default "[object Object]". */
export function plain(v: unknown): string {
  if (v == null || typeof v === "boolean") return "";
  if (typeof v === "string" || typeof v === "number" || typeof v === "bigint") return String(v);
  if (Array.isArray(v)) return v.map(plain).filter(Boolean).join(", ");
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    if (o.kind === "plan") return `plan v${plain(o.version) || "?"}`;
    for (const k of ["subject", "why", "label", "text", "name"] as const) {
      const s = o[k];
      if (typeof s === "string" && s.trim() && s !== "[object Object]") return s.trim();
    }
    return [o.kind, o.card, o.step].map(plain).filter((s) => s && s !== "[object Object]").join(" ");
  }
  return "";
}
export const titleCase = (s: string) => s.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
const productAgent = "MBang AI";
export const AGENT: Record<string, string> = {
  [productAgent.toLowerCase().replace(/ /g, "_")]: productAgent,
  coach: "Student Coach", reviewer: "Work Reviewer", sales: "Sales Agent", webinar_ops: "Webinar Ops", ads_ops: "Ads Ops",
  onboarding: "Onboarding", accountability: "Accountability", checkin: "Weekly Check-in", fulfilment: "Client Fulfilment",
  demo: "Demo run", webinar_chain: "Webinar Chain", diagnostic: "Diagnostic", actions: "Actions",
};
export const agentName = (a: string) => AGENT[a] ?? titleCase(a);
