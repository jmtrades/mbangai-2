/* Brand kit (upgrade round A): the look everything is designed in. Colours, fonts, feel, tone and niche, plus the member's own
   images (logo, headshot, photos, product images, screenshots, testimonials they really have, a brand guide). A handle or website
   fills it from public pages only; what the member types or uploads always wins. One kit for the member, one per client.
   Files are private to the signed-in member: the links below only open for them. Works on a phone: the file picker takes photos
   straight from the library, and every row wraps at 390px. */
import * as React from "react";
import { api, send, type Me } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, LoadingBlock, useAsync } from "@/components/ui";
import { Field, Input, Select, TextArea } from "@/components/form";

interface Asset { id: string; name: string; ext: string; role: string; role_name: string; url: string; source: string; w?: number; h?: number }
interface Kit {
  subject: string; name: string; handle: string; website: string; colours: Record<string, string>; fonts: Record<string, string>; vibe: string; tone: string;
  niche: string; offer: string; audience: string; themes: string[]; logo: string | null; photo: string | null;
  sources: { title: string; url: string }[]; origin: Record<string, string>; updated: number;
}
interface View {
  kit: Kit; assets: Asset[]; roles: { id: string; name: string }[]; vibes: string[]; ready: boolean;
  limits: { image_mb: number; file_mb: number; max_files: number }; found?: string[]; missing?: string[]; nothing?: boolean; ask?: string; limits_note?: string[];
}
interface ClientRow { id: string; name: string; status: string }

const COLOURS: [string, string][] = [["accent", "Main colour"], ["accent2", "Second colour"], ["ink", "Text colour"], ["paper", "Background"]];
const isHex = (v: string) => /^#[0-9a-fA-F]{6}$/.test(v);
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** One raw file to the kit. The server answers 400 with words to show (wrong type, too big, too small, damaged). */
async function uploadFile(f: File, role: string, client: string): Promise<Asset> {
  const q = `name=${encodeURIComponent(f.name)}&role=${encodeURIComponent(role)}${client ? `&client=${encodeURIComponent(client)}` : ""}`;
  let r: Response;
  try { r = await fetch(`${ASK_API}/brand/assets?${q}`, { method: "POST", credentials: "same-origin", headers: { "Content-Type": f.type || "application/octet-stream" }, body: f }); }
  catch { throw new Error("We couldn't reach the server, so that file wasn't saved. Try again in a few seconds."); }
  const j = (await r.json().catch(() => ({}))) as { asset?: Asset; detail?: string };
  if (!r.ok || !j.asset) throw new Error(typeof j.detail === "string" ? j.detail : "That file couldn't be saved. Try a PNG or JPG.");
  return j.asset;
}

import { useClientRoute } from "@/components/AdClient";
import { CreativeSets } from "@/components/CreativeSet";

export default function BrandKit(_: { me: Me; go: (k: string) => void }) {
  const [client, setClient] = useClientRoute("brand");
  return <BrandEditor key={client} client={client} setClient={setClient} />;
}

function BrandEditor({ client, setClient }: { client: string; setClient: (id: string) => void }) {
  const q = client ? `?client=${encodeURIComponent(client)}` : "";
  const view = useAsync(() => api<View>(`${ASK_API}/brand${q}`), [client]);
  const clients = useAsync(() => api<{ clients: ClientRow[] }>(`${ASK_API}/clients`).catch(() => ({ clients: [] as ClientRow[] })), []);
  const [kit, setKit] = React.useState<Kit | null>(null);
  const [target, setTarget] = React.useState(""); const [busy, setBusy] = React.useState(""); const [note, setNote] = React.useState("");
  const [err, setErr] = React.useState<unknown>(); const [role, setRole] = React.useState("photo");
  const [upErrs, setUpErrs] = React.useState<string[]>([]);
  const file = React.useRef<HTMLInputElement>(null);
  React.useEffect(() => { if (view.data) setKit(view.data.kit); }, [view.data]);
  React.useEffect(() => { setNote(""); setErr(undefined); setUpErrs([]); }, [client]);
  if (view.error) return <><PageHeader title="Brand kit" /><ErrorBox error={view.error} onRetry={view.reload} /></>;
  if (!view.data || !kit) return <><PageHeader title="Brand kit" /><LoadingBlock label="Loading your brand kit…" /></>;
  const v = view.data;
  const set = (patch: Partial<Kit>) => setKit({ ...kit, ...patch });
  const fromPublic = (f: string) => kit.origin?.[f] === "public";

  const research = async () => {
    setErr(undefined); setNote(""); setBusy("research");
    try {
      const r = await api<View>(`${ASK_API}/brand/research${q}`, { target });
      if (r.nothing) setNote(r.ask || "No public page could be read for that. Add your colours and the feel you want below.");
      else setNote(`Saved from the public pages: ${(r.found || []).join(", ")}.${r.missing?.length ? ` Not found: ${r.missing.join(", ")}. Add ${r.missing.length === 1 ? "it" : "them"} below.` : ""}`);
      setTarget(""); view.reload();
    } catch (e) { setErr(e); } finally { setBusy(""); }
  };
  const invalid = (value?: string) => !!value?.trim() && !/^#?(?:[0-9a-f]{3}|[0-9a-f]{6})$/i.test(value.trim()) && !CSS.supports("color",value);
  const save = async () => {
    if (Object.values(kit.colours || {}).some(invalid)) { setNote(""); setErr(new Error("Check the highlighted colours.")); return; }
    setErr(undefined); setNote(""); setBusy("save");
    try {
      await send("PATCH", `${ASK_API}/brand${q}`, { name: kit.name, handle: kit.handle, website: kit.website, colours: kit.colours, fonts: kit.fonts, vibe: kit.vibe, tone: kit.tone,
        niche: kit.niche, offer: kit.offer, audience: kit.audience, themes: kit.themes });
      setNote("Saved. Everything designed for you from now on uses this."); view.reload();
    } catch (e) { setErr(e); } finally { setBusy(""); }
  };
  const pick = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy("upload"); setUpErrs([]); setNote(""); const bad: string[] = []; let ok = 0;
    for (const f of Array.from(files).slice(0, 12)) {
      try { await uploadFile(f, role, client); ok++; } catch (e) { bad.push(`${f.name}: ${(e as Error).message}`); }
    }
    if (file.current) file.current.value = "";
    setUpErrs(bad); if (ok) setNote(`${ok} file${ok === 1 ? "" : "s"} added.`); setBusy(""); view.reload();
  };
  const remove = async (a: Asset) => {
    if (!window.confirm(`Remove ${a.name} from this brand kit?`)) return;
    try { await send("DELETE", `${ASK_API}/brand/assets/${a.id}`); view.reload(); } catch (e) { setErr(e); }
  };
  const reRole = async (a: Asset, r: string) => {
    try { await send("PATCH", `${ASK_API}/brand/assets/${a.id}`, { role: r }); view.reload(); } catch (e) { setErr(e); }
  };
  const active = clients.data?.clients.filter((c) => c.status !== "removed") ?? [];

  return (
    <>
      <PageHeader title="Brand kit" subtitle={<>The look everything is designed in: your colours, fonts, logo and photos. Decks, pages and ads use it automatically, and your own uploads always come first. <Demo className="ml-1 align-middle" /></>} />
      {active.length > 0 && (
        <div className="mb-4 max-w-sm">
          <Field label="Whose brand">
            <Select data-testid="brand-subject" disabled={!!busy} value={client} onChange={(e) => setClient(e.target.value)}>
              <option value="">My brand</option>
              {active.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </Select>
          </Field>
        </div>
      )}
      {note && <p role="status" data-testid="brand-note" className="mb-3 text-[12.5px] text-ok">{note}</p>}
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}

      <Card className="mb-4">
        <CardHeader title="Fill it from a public page" />
        <p className="mb-3 text-[12.5px] text-muted-foreground">Enter an Instagram handle or a website. Colours, fonts, the profile photo, logo and niche are read from the public pages only. Nothing is signed into and nothing is posted.</p>
        <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
          <Field label="Instagram handle or website"><Input data-testid="brand-target" value={target} onChange={(e) => setTarget(e.target.value)} placeholder="@yourbrand or yourbrand.com" autoCapitalize="none" autoCorrect="off" /></Field>
          <Button data-testid="brand-research" variant="primary" onClick={research} disabled={target.trim().length < 2 || !!busy}>{busy === "research" ? "Reading the public pages…" : "Build brand kit"}</Button>
        </div>
        {kit.sources?.length > 0 && (
          <p className="mt-3 break-words text-[12px] text-muted-foreground">Read from: {kit.sources.map((s, i) => <React.Fragment key={s.url}>{i > 0 && ", "}<a className="underline" href={s.url} target="_blank" rel="noreferrer noopener">{s.title || s.url}</a></React.Fragment>)}</p>
        )}
      </Card>

      <div className="grid min-w-0 grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="min-w-0">
          <CardHeader title="Colours and fonts" />
          <div className="grid grid-cols-2 gap-3">
            {COLOURS.map(([k, label]) => (
              <Field key={k} label={label}>
                <div className="flex min-w-0 items-center gap-2">
                  <input type="color" aria-label={`${label} picker`} data-testid={`brand-colour-${k}`} value={isHex(kit.colours?.[k] || "") ? kit.colours[k] : "#ffffff"}
                    onChange={(e) => set({ colours: { ...kit.colours, [k]: e.target.value } })} className="h-9 w-10 shrink-0 cursor-pointer rounded-[6px] border border-border bg-transparent p-0.5" />
                  <Input aria-invalid={invalid(kit.colours?.[k])} value={kit.colours?.[k] || ""} onChange={(e) => set({ colours: { ...kit.colours, [k]: e.target.value } })} placeholder="#000000" className="min-w-0" autoCapitalize="none" />
                </div>
                {invalid(kit.colours?.[k]) && <span role="alert" className="text-xs text-warn">Enter a colour such as #1D385A.</span>}
              </Field>
            ))}
          </div>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <Field label="Heading font"><Input value={kit.fonts?.heading || ""} onChange={(e) => set({ fonts: { ...kit.fonts, heading: e.target.value } })} placeholder="e.g. Playfair Display" /></Field>
            <Field label="Body font"><Input value={kit.fonts?.body || ""} onChange={(e) => set({ fonts: { ...kit.fonts, body: e.target.value } })} placeholder="e.g. Inter" /></Field>
          </div>
          <div className="mt-3">
            <Field label="Feel">
              <Select data-testid="brand-vibe" value={kit.vibe || ""} onChange={(e) => set({ vibe: e.target.value })}>
                <option value="">Choose for me from my niche</option>
                {v.vibes.map((x) => <option key={x} value={x}>{cap(x)}</option>)}
              </Select>
            </Field>
          </div>
          {(fromPublic("colours.accent") || fromPublic("fonts.heading")) && <p className="mt-2 text-[12px] text-muted-foreground">Read from your public pages. Change anything and your version is kept.</p>}
        </Card>

        <Card className="min-w-0">
          <CardHeader title="Voice and business" />
          <div className="grid gap-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Brand name"><Input value={kit.name || ""} onChange={(e) => set({ name: e.target.value })} /></Field>
              <Field label="Niche"><Input data-testid="brand-niche" value={kit.niche || ""} onChange={(e) => set({ niche: e.target.value })} placeholder="e.g. online yoga for desk workers" /></Field>
            </div>
            <Field label="Tone of voice"><Input value={kit.tone || ""} onChange={(e) => set({ tone: e.target.value })} placeholder="e.g. warm, direct, a bit dry" /></Field>
            <Field label="What you sell"><TextArea rows={2} value={kit.offer || ""} onChange={(e) => set({ offer: e.target.value })} /></Field>
            <Field label="Who it's for"><TextArea rows={2} value={kit.audience || ""} onChange={(e) => set({ audience: e.target.value })} /></Field>
            <Field label="Content themes (one per line)"><TextArea rows={3} value={(kit.themes || []).join("\n")} onChange={(e) => set({ themes: e.target.value.split("\n") })} /></Field>
          </div>
        </Card>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button data-testid="brand-save" variant="primary" onClick={save} disabled={!!busy}>{busy === "save" ? "Saving…" : "Save brand kit"}</Button>
        {!v.ready && <span className="text-[12.5px] text-muted-foreground">Nothing saved yet. Add a colour, a logo or a photo and your designs stop looking generic.</span>}
      </div>

      <Card className="mt-4">
        <CardHeader title="Your photos and files" />
        <p className="mb-3 text-[12.5px] text-muted-foreground">Logos, headshots, photos, product images, screenshots and testimonials you really have. PNG, JPG or WebP up to {v.limits.image_mb} MB each, or a PDF brand guide. Only you can open these.</p>
        <p className="mb-3 text-[13px]">For creative sets and motion previews, choose three different photos at least 600 px on each side. Label the opening shot “Product image”, the action “Process detail” and the wider view “Setting”. You can change these labels below.</p>
        <div className="grid gap-3 sm:grid-cols-[minmax(0,220px)_auto] sm:items-end">
          <Field label="What are you adding?">
            <Select data-testid="brand-role" value={role} onChange={(e) => setRole(e.target.value)}>{v.roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</Select>
          </Field>
          <div>
            <input ref={file} data-testid="brand-file" type="file" multiple hidden aria-label="Choose brand files" id="brand-file-input"
              accept={role === "brand_file" ? "application/pdf" : "image/png,image/jpeg,image/webp"} onChange={(e) => pick(e.target.files)} />
            <Button onClick={() => file.current?.click()} disabled={!!busy}>{busy === "upload" ? "Adding…" : "Choose files"}</Button>
          </div>
        </div>
        {upErrs.length > 0 && <ul role="alert" data-testid="brand-upload-errors" className="mt-3 list-disc space-y-1 pl-5 text-[12.5px] text-bad">{upErrs.map((x) => <li key={x} className="break-words">{x}</li>)}</ul>}
        {v.assets.length === 0 ? <p className="mt-4 text-[13px] text-muted-foreground">No files yet. Add your logo and two or three photos to start.</p> : (
          <ul data-testid="brand-assets" className="mt-4 grid min-w-0 grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
            {v.assets.map((a, index) => (
              <li key={a.id} className="min-w-0 rounded-[10px] border border-border p-2">
                {a.ext === "pdf"
                  ? <a href={a.url} target="_blank" rel="noreferrer" className="grid aspect-square place-items-center rounded-[8px] bg-muted text-[12px] text-muted-foreground">PDF</a>
                  : <a href={a.url} target="_blank" rel="noreferrer"><img src={a.url} alt={a.name} loading={index < 4 ? "eager" : "lazy"} width={240} height={240} className="aspect-square h-auto w-full rounded-[8px] bg-muted object-contain" /></a>}
                <p className="mt-1.5 truncate text-[12px]" title={a.name}>{a.name}</p>
                <div className="mt-1 flex flex-wrap items-center gap-1.5">
                  {(a.id === kit.logo || a.id === kit.photo) && <Badge tone="ok">{a.id === kit.logo ? "Main logo" : "Main photo"}</Badge>}
                  {a.source === "public" && <Badge>From your public page</Badge>}
                </div>
                {a.ext !== "pdf" && (
                  <Select aria-label={`What ${a.name} is`} className="mt-1.5" value={a.role} onChange={(e) => reRole(a, e.target.value)}>
                    {v.roles.filter((r) => r.id !== "brand_file").map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                  </Select>
                )}
                <Button size="sm" variant="ghost" className="mt-1.5 w-full" onClick={() => remove(a)}>Remove</Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <CreativeSets client={client} />
    </>
  );
}
