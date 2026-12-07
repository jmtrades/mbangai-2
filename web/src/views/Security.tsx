/* Master e3 / addendum c87a9f85: Settings -> Security at #/security. Two-factor sign-in with an authenticator app (TOTP) and ten
   one-time recovery codes. The setup key is shown once while setting up; recovery codes are shown once after the first code. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { Field, Input } from "@/components/form";

interface Status { enabled: boolean; pending: boolean; recovery_left: number }

export default function SecurityView({ me }: { me: Me; go?: (k: string) => void }) {
  const st = useAsync(() => api<Status>("/api/security/mfa"), []);
  const [setup, setSetup] = React.useState<{ secret: string; uri: string } | null>(null);
  const [code, setCode] = React.useState(""); const [codes, setCodes] = React.useState<string[]>([]);
  const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false); const [msg, setMsg] = React.useState("");
  const run = async (f: () => Promise<void>) => { setErr(undefined); setMsg(""); setBusy(true); try { await f(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  const start = () => run(async () => { setSetup(await api<{ secret: string; uri: string }>("/api/security/mfa/start", {})); setCodes([]); setCode(""); });
  const confirm = () => run(async () => { const r = await api<{ recovery_codes: string[] }>("/api/security/mfa/confirm", { code }); setCodes(r.recovery_codes); setSetup(null); setCode(""); st.reload(); });
  const off = () => run(async () => { await api("/api/security/mfa/disable", { code }); setCode(""); setMsg("Two-factor sign-in is off."); st.reload(); });
  if (st.error) return <ErrorBox error={st.error} />;
  if (!st.data) return <Skeleton className="h-48" />;
  const s = st.data;
  return (
    <>
      <PageHeader title="Security" subtitle={<>Protect {me.tenant ? "your workspace" : "this account"}: it can hold ad-account and CRM connections and spend permissions.</>}
        actions={<Badge tone={s.enabled ? "ok" : "warn"}>{s.enabled ? "Two-factor on" : "Two-factor off"}</Badge>} />
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}
      {msg && <p role="status" className="mb-3 text-[12.5px] text-ok">{msg}</p>}
      <Card data-testid="mfa-card">
        <CardHeader title="Two-factor sign-in" />
        {codes.length > 0 && (
          <div className="mb-4 rounded-[10px] border border-border p-3 text-[13px]" data-testid="mfa-recovery">
            <p className="font-medium">Your recovery codes</p>
            <p className="mt-1 text-muted-foreground">Each one works once if you lose your phone. Save them somewhere safe now: they won't be shown again.</p>
            <ul className="mt-2 grid grid-cols-2 gap-1 font-mono text-[13px]">{codes.map((c) => <li key={c}>{c}</li>)}</ul>
          </div>
        )}
        {!s.enabled && !setup && (
          <div className="grid gap-3 text-[13.5px]">
            <p>When it's on, signing in with your password also asks for a 6-digit code from an authenticator app on your phone.</p>
            <div><Button variant="primary" disabled={busy} onClick={start} data-testid="mfa-start">Turn on two-factor sign-in</Button></div>
          </div>
        )}
        {!s.enabled && setup && (
          <div className="grid gap-3 text-[13.5px]">
            <p>1. In your authenticator app, add an account and enter this setup key (or open the link on your phone):</p>
            <p className="rounded-[8px] bg-muted px-3 py-2 font-mono text-[14px] tracking-wider break-all" data-testid="mfa-secret">{setup.secret.replace(/(.{4})/g, "$1 ").trim()}</p>
            <a className="text-[12.5px] underline" href={setup.uri}>Open in authenticator app</a>
            <p>2. Type the 6-digit code it shows:</p>
            <Field label="Code"><Input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} aria-label="Authenticator code" /></Field>
            <div><Button variant="primary" disabled={busy || code.replace(/\D/g, "").length !== 6} onClick={confirm} data-testid="mfa-confirm">Confirm and turn on</Button></div>
          </div>
        )}
        {s.enabled && (
          <div className="grid gap-3 text-[13.5px]">
            <p>Two-factor sign-in is on. {s.recovery_left} recovery code{s.recovery_left === 1 ? "" : "s"} left.</p>
            <Field label="To turn it off, enter a current code or a recovery code"><Input autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} aria-label="Code to turn off" /></Field>
            <div><Button disabled={busy || !code.trim()} onClick={off} data-testid="mfa-disable">Turn off</Button></div>
          </div>
        )}
      </Card>
      <NameCard me={me} />
    </>
  );
}

/* c87 P2-5: the name the app greets you with. */
function NameCard({ me }: { me: Me }) {
  const [name, setName] = React.useState(me.user.display || ""); const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  const save = async () => { setErr(undefined); setMsg(""); try { const r = await api<{ greeting_name: string }>("/api/me/name", { name }); setMsg(`Saved. The app will greet you as ${r.greeting_name}.`); } catch (e) { setErr(e); } };
  return (
    <Card className="mt-4" data-testid="name-card">
      <CardHeader title="Your name" subtitle="Used in greetings and on drafts you sign." />
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}
      {msg && <p role="status" className="mb-3 text-[12.5px] text-ok">{msg}</p>}
      <div className="grid gap-3 text-[13.5px]">
        <Field label="Name"><Input value={name} maxLength={60} autoComplete="name" onChange={(e) => setName(e.target.value)} aria-label="Your name" /></Field>
        <div><Button disabled={!name.trim()} onClick={save}>Save name</Button></div>
      </div>
    </Card>
  );
}
