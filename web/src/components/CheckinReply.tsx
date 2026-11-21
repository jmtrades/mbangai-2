/* B14: the AI accountability reply to the member's own weekly check-in. POST /api/journey/reply hands the check-in (numbers, targets,
   what's in the way) to the coach route: credits checked first, one charge per answer, the same guards as any coach answer. */
import * as React from "react";
import { runAgent, type RunDetail } from "@/lib/api";
import { creditsChanged } from "@/lib/credits";
import { Button, ErrorBox } from "@/components/ui";
import { Md } from "@/components/agent";

interface Out { answer?: string; cost_credits?: number; fallback?: boolean; fallback_label?: string }

export function CheckinReply({ disabled }: { disabled?: boolean }) {
  const [run, setRun] = React.useState<RunDetail<Out> | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<unknown>();
  const go = async () => {
    setBusy(true); setErr(undefined);
    try { setRun(await runAgent<Out>("/api/journey/reply", {})); creditsChanged(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const o = run?.output;
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="primary" onClick={go} disabled={busy || disabled}>{busy ? "Reading your week…" : o ? "Ask again" : "Get an AI reply on this week"}</Button>
        <span className="text-[12px] text-muted-foreground">Priced like a coach answer. Uses only the numbers you logged and your profile.</span>
      </div>
      {err !== undefined && <ErrorBox error={err} />}
      {o?.answer && (
        <div className="rounded-[12px] p-3 text-[13.5px] ring-1 ring-border">
          <p className="mb-1 text-[11.5px] font-medium text-muted-foreground">{o.fallback ? (o.fallback_label || "Built-in reply, no AI used") : "AI reply"}{typeof o.cost_credits === "number" ? ` · ${o.cost_credits} credits` : ""}</p>
          <Md text={o.answer} />
        </div>
      )}
    </div>
  );
}
