import { useChatLanguage } from "@/components/ChatLanguage";
/* ux1: one short guided onboarding (every step in order, about 3 minutes). Answers save to the member's own profile on every step, so closing the
   tab loses nothing. Shown once: finished or skipped means it never appears again; everything stays editable on the Profile page. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { Button, ErrorBox } from "@/components/ui";
import { Field, Input, TextArea } from "@/components/form";
import { useDialog } from "@/lib/a11y";

interface OField { id: string; label: string; kind: "text" | "number" | "area" | "long" | "choice" | "multi"; required: boolean; hint: string; max: number; options?: { value: string; label: string }[] }
interface OSave { step: string; fields: string[] }
interface OStep { id: string; title: string; why: string; done: boolean; fields: OField[]; saves?: OSave[] }
export interface OnboardState { steps: OStep[]; gate?: OStep[]; answers: Record<string, string | number>; done: boolean; needed: boolean; banner?: boolean; next: string | null; note: string;
  key_missing?: { id: string; label: string }[]; thin?: boolean }

/* master I-5: the wizard covers the screen only until the business name and offer are saved. After that, "Finish Get started" is a small
   banner bottom-left, clear of the help button (launch L-D5); the full wizard auto-opens only on the home screen; Billing and Credits never show it. "Later" is remembered in localStorage. */
/** Retest 29b01706 item 9 (A22): an existing member reopens the same 7-step wizard, prefilled with what they saved, from Get started,
 *  Profile or Settings ("Open the setup wizard"), or by going to #/setup-wizard. Reopening changes nothing on the server until they save. */
export const WIZARD_HASH = /^#\/(setup-wizard|wizard)(?:[/?]|$)/;
export const HOME_HASH = /^#\/?$|^#\/(agent|start|home)(?:[/?]|$)/;      // only #/, #/agent, #/start, #/home
export const BILLING_OR_CREDITS = /^#\/(billing|credits)(?:[/?]|$)/;      // never auto-show the wizard or banner here
export const openSetupWizard = () => window.dispatchEvent(new Event("open-setup-wizard"));
export const canOpenSetupWizard = (me: Me) => !!me.tenant && !me.tenant.sample && !me.user.demo && me.features.includes("profile");
/* sweep: "Later" is remembered per account, so a second account on the same browser still gets its own Get started */
const laterKey = (me: Me) => "onboard_later:" + (me.user?.username ?? "");
const readLater = (k: string) => {
  try { if (localStorage.getItem(k) === "1") return true; } catch { /* private mode */ }
  try { return sessionStorage.getItem(k) === "1"; } catch { return false; }
};
const writeLater = (LATER_KEY: string, v: boolean) => {
  const x = v ? "1" : "0";
  try { localStorage.setItem(LATER_KEY, x); } catch { /* private mode */ }
  try { sessionStorage.setItem(LATER_KEY, x); } catch { /* private mode */ }
};

// Keep reminders inside the active scroll area, clear of forms and the chat composer.
const SetupNotice = React.createContext<React.ReactNode>(null);
export function SetupReminder() {
  const notice = React.useContext(SetupNotice);
  return notice ? <div className="mx-auto mb-5 w-full max-w-[780px]">{notice}</div> : null;
}

export function OnboardGate({ me, children }: { me: Me; children: React.ReactNode }) {
  const language = useChatLanguage();
  const [s, setS] = React.useState<OnboardState | null>(null);
  const [hold, setHold] = React.useState(false);
  const [open, setOpen] = React.useState(false);
  const [reopen, setReopen] = React.useState(() => WIZARD_HASH.test(location.hash));   // read at first render: the router then forwards the hash to #/setup
  const [hash, setHash] = React.useState(() => location.hash || "#/");
  /* "Later" is remembered in localStorage so it survives a new visit, not just this tab */
  const [hide, setHideState] = React.useState(() => readLater(laterKey(me)));
  const setHide = (v: boolean) => { writeLater(laterKey(me), v); setHideState(v); };
  /* 14 Dec: a finished setup that is still missing key facts gets its own small reminder, with its own "Later" */
  const thinKey = "onboard_thin_later:" + (me.user?.username ?? "");
  const [thinHide, setThinHideState] = React.useState(() => readLater(thinKey));
  const setThinHide = (v: boolean) => { writeLater(thinKey, v); setThinHideState(v); };
  const eligible = canOpenSetupWizard(me);
  const home = HOME_HASH.test(hash);
  const money = BILLING_OR_CREDITS.test(hash);
  React.useEffect(() => {
    if (!eligible) return;
    let stop = false, tries = 0, timer = 0;
    const load = () => {
      api<OnboardState>("/api/tenant/onboard").then((r) => {
        if (stop) return;
        setS(r);
        if (reopen) setOpen(true);
      }, () => {
        if (stop) return;
        // A just-paid member can land here before the first onboard read succeeds. Retry, then give up.
        if (tries++ < 4) timer = window.setTimeout(load, 400 * tries);
        else setS(null);
      });
    };
    load();
    return () => { stop = true; window.clearTimeout(timer); };
  }, [eligible]);   // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => {
    if (!eligible) return;
    const show = () => { api<OnboardState>("/api/tenant/onboard").then((r) => { setS(r); setReopen(true); setOpen(true); }, () => undefined); };
    const onHash = () => {
      const h = location.hash || "#/";
      setHash(h);
      if (WIZARD_HASH.test(h)) show();
      else if (BILLING_OR_CREDITS.test(h)) { setOpen(false); setReopen(false); }
    };
    window.addEventListener("open-setup-wizard", show); window.addEventListener("hashchange", onHash);
    return () => { window.removeEventListener("open-setup-wizard", show); window.removeEventListener("hashchange", onHash); };
  }, [eligible]);
  const left = s ? s.steps.filter((x) => !x.done).length : 0;
  const auto = !!(s?.needed && !hide && home && !money);
  React.useEffect(() => { if (auto) setHold(true); }, [auto]);
  const showWelcome = !!(s && !money && (auto || (hold && !hide) || open || WIZARD_HASH.test(hash)));
  const showBanner = !!(s && (s.banner || s.needed) && !showWelcome && !open && !hide && !money && left > 0);
  const km = s?.key_missing ?? [];
  const showThin = !!(s && s.thin && km.length > 0 && !showBanner && !showWelcome && !open && !thinHide && !money);
  const notice = showThin || showBanner ? (
    <div role="status" className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border border-border bg-card px-3 py-2 text-[13px]"
      data-testid={showThin ? "onboard-thin" : "onboard-banner"}>
      <span className="min-w-0 grow basis-full break-words sm:basis-48">
        {language.code && language.code!=="en" ? language.t("Personalize your work") : showThin ? <>Add {km.length === 1 ? "one detail" : `${km.length} details`} to personalize your work<span className="hidden sm:inline"> ({km.map((x) => x.label.toLowerCase()).join(", ")})</span>.</>
          : <>Complete your business profile in {left} short step{left === 1 ? "" : "s"}.</>}
      </span>
      <Button size="sm" onClick={() => { setReopen(false); setOpen(true); }}>{showThin ? language.t("Add details") : language.t("Finish setup")}</Button>
      <button type="button" className="min-h-11 px-2 text-muted-foreground hover:text-foreground" onClick={() => showThin ? setThinHide(true) : setHide(true)} aria-label={language.code && language.code !== "en" ? language.t("Later") : "Later, hide for now"}>{language.t("Later")}</button>
    </div>
  ) : null;
  return <><SetupNotice.Provider value={notice}>{children}</SetupNotice.Provider>{showWelcome && <Welcome canAddClient={["owner", "coach"].includes(me.user.role)} key={reopen ? "reopen" : "first"} initial={s!} reopen={reopen && open} onClose={() => { setHold(false); setHide(true); setOpen(false); setReopen(false); if (!reopen) setS({ ...s!, needed: false, banner: false });
      api<OnboardState>("/api/tenant/onboard").then((r) => setS(reopen ? r : { ...r, needed: false, banner: false }), () => undefined); }} />}</>;
}

export default function Welcome({ initial, onClose, reopen = false, canAddClient = false }: { canAddClient?: boolean; initial: OnboardState; onClose: () => void; reopen?: boolean }) {
  const [st, setSt] = React.useState(initial);
  const view = !reopen && initial.gate && initial.gate.length ? initial.gate : st.steps;
  // reopened by an existing member: start at step 1 so every step can be checked; saved answers are already filled in
  const [i, setI] = React.useState(reopen ? 0 : 0);
  const [f, setF] = React.useState<Record<string, string>>(() => Object.fromEntries(Object.entries(initial.answers).map(([k, v]) => [k, v == null ? "" : String(v)])));
  const [err, setErr] = React.useState<unknown>();
  const [busy, setBusy] = React.useState(false);
  const step = view[Math.min(i, view.length - 1)]; const last = i >= view.length - 1;
  const first = React.useRef<HTMLInputElement | HTMLTextAreaElement | null>(null);
  React.useEffect(() => { first.current?.focus(); }, [i]);
  const [creator, setCreator] = React.useState("");
  const [website, setWebsite] = React.useState("");
  const [research, setResearch] = React.useState(true);
  const [added, setAdded] = React.useState("");
  const post = (body: unknown) => api<OnboardState>("/api/tenant/onboard", body);
  const next = async () => {
    setErr(undefined); setBusy(true);
    try {
      const saves = step.saves?.length ? step.saves : [{ step: step.id, fields: step.fields.map((x) => x.id) }];
      let r = st;
      for (const sv of saves) {
        const data = Object.fromEntries(sv.fields.map((id) => [id, f[id] || ""]));
        r = await post({ step: sv.step, data });
      }
      if (step.id === "business" && creator.trim()) {
        const saved = await api<{client: {name: string}}>(`${ASK_API}/clients`, {
          name: creator.trim(), website: website.trim() || undefined, research,
        });
        setAdded(saved.client.name); setCreator(""); setWebsite("");
      }
      setSt(r); window.dispatchEvent(new Event("profile-saved"));
      if (!reopen && initial.gate?.length) {
        if (last) { await post({ step: "done" }); window.dispatchEvent(new Event("profile-saved")); onClose(); }
        else setI(i + 1);
      } else {
      // A22: move by step id, not by position: the saved state's step list can differ (e.g. the owner-only limits step), which used to
      // skip steps and close the wizard early
      const nextId = st.steps[i + 1]?.id; const j = nextId ? r.steps.findIndex((x) => x.id === nextId) : -1;
      if (last || j < 0) { await post({ step: "done" }); window.dispatchEvent(new Event("profile-saved")); onClose(); } else setI(j);
      }
    } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  // reopened: closing keeps everything as it was (no "skip" is recorded over a finished setup); each saved step is already kept
  const skip = async () => { if (reopen) { onClose(); return; } setBusy(true); try { await post({ step: "skip" }); } catch { /* closing anyway */ } setBusy(false); onClose(); };
  const box = React.useRef<HTMLDivElement>(null);
  // Escape = "skip for now" (answers so far are already saved); Tab stays inside the dialog. The step's first field takes focus itself.
  useDialog(box, () => { if (!busy) skip(); }, true, { autoFocus: false });
  return (
    <div ref={box} role="dialog" aria-modal="true" aria-labelledby="onb-title" tabIndex={-1} className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-background p-4">
      <form className="my-auto w-full max-w-[560px] rounded-2xl border border-border bg-card p-5 sm:p-7" onSubmit={(e) => { e.preventDefault(); if (!busy) next(); }}>
        <div className="mb-5 flex items-center justify-between gap-3">
          <span className="text-[12px] font-medium text-muted-foreground">Step {i + 1} of {view.length}</span>
          <div className="flex gap-1" aria-hidden>{view.map((x, n) => <span key={x.id} className={`h-1 w-8 rounded-full ${n <= i ? "bg-primary" : "bg-border"}`} />)}</div>
        </div>
        {added && <p role="status" className="mb-3 text-sm text-ok">{added} is saved in My clients. Pick them in Ask to start a project.</p>}
        <h2 id="onb-title" className="text-[22px] font-semibold tracking-[-0.01em]">{step.title}</h2>
        <p className="mt-1 text-[14px] text-muted-foreground">{step.why}</p>
        <div className="mt-5 grid gap-4">
          {step.fields.map((x, n) => {
            const common = { value: f[x.id] ?? "", maxLength: x.max, required: x.required, placeholder: x.hint && !x.hint.startsWith("Only") && !x.hint.startsWith("One") && !x.hint.startsWith("A post") ? x.hint : undefined,
              onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [x.id]: e.target.value }) };
            const hint = common.placeholder ? undefined : x.hint || undefined;
            return (
              <Field key={x.id} label={x.label + (x.required ? "" : " (optional)")} hint={hint}>
                {x.kind === "multi" && x.options
                  ? <div role="group" aria-label={x.label} className="flex flex-wrap gap-3">{x.options.map((o) => {
                      const picked = String(f[x.id] || "").split(",").map((v) => v.trim()).filter(Boolean);
                      const on = picked.includes(o.value);
                      return (
                        <label key={o.value} className="flex items-center gap-2 text-[14px]">
                          <input type="checkbox" checked={on} onChange={() => setF({ ...f, [x.id]: (on ? picked.filter((v) => v !== o.value) : [...picked, o.value]).join(",") })} />{o.label}</label>);
                    })}</div>
                  : x.kind === "choice" && x.options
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
          {canAddClient && step.id === "business" && <fieldset className="grid gap-3 rounded-xl border border-border p-4">
            <legend className="px-1 text-sm font-semibold">Working with a creator?</legend>
            <Field label="Creator or client name (optional)" hint="Saved separately from your business. Add more later in My clients.">
              <Input value={creator} maxLength={80} placeholder="Creator or business name" onChange={(e) => setCreator(e.target.value)} />
            </Field>
            {creator.trim() && <>
              <Field label="Their website or public profile (optional)" hint="A link helps distinguish people with the same name.">
                <Input value={website} maxLength={300} placeholder="https://" onChange={(e) => setWebsite(e.target.value)} />
              </Field>
              <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={research} onChange={(e) => setResearch(e.target.checked)} />
                Research their public pages when I save. I’ll review the findings in My clients.</label>
            </>}
          </fieldset>}
        </div>
        {err ? <div className="mt-4"><ErrorBox error={err} /></div> : null}
        <p className="mt-4 text-[12px] text-muted-foreground">{st.note}</p>
        <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
          <Button type="button" variant="ghost" size="sm" onClick={skip} disabled={busy}>{reopen ? "Close" : "Skip for now"}</Button>
          <div className="flex gap-2">
            {i > 0 && <Button type="button" onClick={() => setI(i - 1)} disabled={busy}>Back</Button>}
            <Button type="submit" variant="primary" disabled={busy}>{busy ? "Saving…" : last ? "Finish" : "Save and continue"}</Button>
          </div>
        </div>
      </form>
    </div>
  );
}
