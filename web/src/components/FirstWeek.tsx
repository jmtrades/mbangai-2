/* J1: "credits per typical first week" at the current price book (owner only, GET /api/owner/credits/first-week). The mix of actions
   is an assumption and is labelled as one; prices come from the published price book. */
import { api } from "@/lib/api";
import { Card, CardHeader, ErrorBox, useAsync } from "@/components/ui";
import { fmt } from "@/lib/credits";

interface Row { action: string; count: number; credits_each: number; credits: number }
interface FW { version: string; rows: Row[]; total: number; free_monthly: number; welcome: number; weeks_on_free_monthly: number | null; weeks_on_welcome: number | null; label: string }

const NAME: Record<string, string> = { coach_answer: "Coach answers", chat_quick: "Quick replies", webinar_script: "Webinar script", ad_review: "Ad reviews",
  funnel_review: "Page reviews", vsl_script: "Video sales letter script", followup_message: "Follow-up messages", report_weekly: "Weekly report" };

export function FirstWeek() {
  const r = useAsync(() => api<FW>("/api/owner/credits/first-week"), []);
  const d = r.data;
  return (
    <Card>
      <CardHeader title="Credits per typical first week" subtitle={d ? `Price book ${d.version}. ${d.label[0].toUpperCase()}${d.label.slice(1)}.` : "At the current price book."} />
      {r.error !== undefined && <ErrorBox error={r.error} />}
      {d && <>
        <div className="max-w-full overflow-x-auto"><table className="w-full text-left text-[13px]"><thead className="text-muted-foreground"><tr><th className="py-2 font-medium">Action</th><th className="font-medium">How many</th><th className="font-medium">Each</th><th className="text-right font-medium">Credits</th></tr></thead>
          <tbody>{d.rows.map((x) => <tr key={x.action} className="border-t border-rule"><td className="py-2">{NAME[x.action] ?? x.action}</td><td>{x.count}</td><td>{fmt(x.credits_each)}</td><td className="text-right tabular-nums">{fmt(x.credits)}</td></tr>)}
            <tr className="border-t border-rule font-medium"><td className="py-2">Total</td><td /><td /><td className="text-right tabular-nums">{fmt(d.total)}</td></tr></tbody></table></div>
        <p className="mt-3 text-[13px] text-muted-foreground">Free monthly allowance {fmt(d.free_monthly)} credits covers about {d.weeks_on_free_monthly ?? "–"} of these weeks; with the {fmt(d.welcome)} welcome credits for invited members, about {d.weeks_on_welcome ?? "–"}.</p>
      </>}
    </Card>
  );
}
