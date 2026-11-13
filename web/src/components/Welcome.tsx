/* ux1: one short guided onboarding (5 steps, about 3 minutes). Answers save to the member's own profile on every step, so closing the
   tab loses nothing. Shown once: finished or skipped means it never appears again; everything stays editable on the Profile page. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Button, ErrorBox } from "@/components/ui";
import { Field, Input, TextArea } from "@/components/form";
import { useDialog } from "@/lib/a11y";

interface OField { id: string; label: string; kind: "text" | "number" | "area" | "long" | "choice"; required: boolean; hint: string; max: number; options?: { value: string; label: string }[] }
interface OStep { id: string; title: string; why: string; done: boolean; fields: OField[] }
export interface OnboardState { steps: OStep[]; answers: Record<string, string | number>; done: boolean; needed: boolean; next: string | null; note: string }

export function OnboardGate({ me, children }: { me: Me; children: React.ReactNode }) {
  const [s, setS] = React.useState<OnboardState | null>(null);
  const eligible = !!me.tenant && !me.tenant.sample && !me.user.demo && me.features.includes("profile");
  React.useEffect(() => { if (eligible) api<OnboardState>("/api/tenant/onboard").then(setS, () => setS(null)); }, [eligible]);
  return <>{children}{s?.needed && <Welcome initial={s} onClose={() => setS({ ...s, needed: false })} />}</>;
}

export default function Welcome({ initial, onClose }: { initial: OnboardState; onClose: () => void }) {
  const [st, setSt] = React.useState(initial);
  const [i, setI] = React.useState(Math.max(0, initial.steps.findIndex((x) => x.id === (initial.next ?? initial.steps[0].id))));
  const [f, setF] = React.useState<Record<string, string>>(() => Object.fromEntries(Object.entries(initial.answers).map(([k, v]) => [k, v == null ? "" : String(v)])));
  const [err, setErr] = React.useState<unknown>();
  const [busy, setBusy] = React.useState(false);
  const step = st.steps[i]; const last = i === st.steps.length - 1;
  const first = React.useRef<HTMLInputElement | HTMLTextAreaElement | null>(null);
  React.useEffect(() => { first.current?.focus(); }, [i]);
  const post = (body: unknown) => api<OnboardState>("/api/tenant/onboard", body);
  const next = async () => {
    setErr(undefined); setBusy(true);
    try {
      const r = await post({ step: step.id, data: Object.fromEntries(step.fields.map((x) => [x.id, f[x.id] || (x.kind === "choice" ? x.options?.[0]?.value ?? "" : "")])) });
      setSt(r);
      if (last) { await post({ step: "done" }); onClose(); } else setI(i + 1);
    } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const skip = async () => { setBusy(true); try { await post({ step: "skip" }); } catch { /* closing anyway */ } setBusy(false); onClose(); };
  const box = React.useRef<HTMLDivElement>(null);
  // Escape = "skip for now" (answers so far are already saved); Tab stays inside the dialog. The step's first field takes focus itself.
  useDialog(box, () => { if (!busy) skip(); }, true, { autoFocus: false });
  return (
    <div ref={box} role="dialog" aria-modal="true" aria-labelledby="onb-title" tabIndex={-1} className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-background p-4 sm:items-center">
      <form className="w-full max-w-[560px] rounded-2xl border border-border bg-card p-5 sm:p-7" onSubmit={(e) => { e.preventDefault(); if (!busy) next(); }}>
        <div className="mb-5 flex items-center justify-between gap-3">
          <span className="text-[12px] font-medium text-muted-foreground">Step {i + 1} of {st.steps.length}</span>
          <div className="flex gap-1" aria-hidden>{st.steps.map((x, n) => <span key={x.id} className={`h-1 w-8 rounded-full ${n <= i ? "bg-primary" : "bg-border"}`} />)}</div>
        </div>
        <h2 id="onb-title" className="text-[22px] font-semibold tracking-[-0.01em]">{step.title}</h2>
        <p className="mt-1 text-[14px] text-muted-foreground">{step.why}</p>
        <div className="mt-5 grid gap-4">
          {step.fields.map((x, n) => {
            const common = { value: f[x.id] ?? "", maxLength: x.max, required: x.required, placeholder: x.hint && !x.hint.startsWith("Only") && !x.hint.startsWith("One") && !x.hint.startsWith("A post") ? x.hint : undefined,
              onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [x.id]: e.target.value }) };
            const hint = common.placeholder ? undefined : x.hint || undefined;
            return (
              <Field key={x.id} label={x.label + (x.required ? "" : " (optional)")} hint={hint}>
                {x.kind === "choice" && x.options
                  ? <div role="radiogroup" aria-label={x.label} className="grid gap-2">{x.options.map((o, k) => (
                      <label key={o.value} className="flex items-center gap-2 text-[14px]">
                        <input type="radio" name={x.id} value={o.value} checked={(f[x.id] || x.options![0].value) === o.value} onChange={() => setF({ ...f, [x.id]: o.value })}
                          ref={n === 0 && k === 0 ? (el: HTMLInputElement | null) => { first.current = el; } : undefined} />{o.label}</label>))}</div>
                  : x.kind === "area" || x.kind === "long"
                  ? <TextArea {...common} ref={n === 0 ? (el: HTMLTextAreaElement | null) => { first.current = el; } : undefined} rows={x.kind === "long" ? 6 : 3} />
                  : <Input {...common} ref={n === 0 ? (el: HTMLInputElement | null) => { first.current = el; } : undefined} inputMode={x.kind === "number" ? "decimal" : undefined} type={x.id === "website" ? "url" : "text"} />}
              </Field>
            );
          })}
        </div>
        {err ? <div className="mt-4"><ErrorBox error={err} /></div> : null}
        <p className="mt-4 text-[12px] text-muted-foreground">{st.note}</p>
        <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
          <Button type="button" variant="ghost" size="sm" onClick={skip} disabled={busy}>Finish later on Profile</Button>
          <div className="flex gap-2">
            {i > 0 && <Button type="button" onClick={() => setI(i - 1)} disabled={busy}>Back</Button>}
            <Button type="submit" variant="primary" disabled={busy}>{busy ? "Saving…" : last ? "Finish" : "Save and continue"}</Button>
          </div>
        </div>
      </form>
    </div>
  );
}
