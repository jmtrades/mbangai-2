import * as React from "react";
import { api, fileToB64, runAgent, type Me, type RunDetail } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, useIsDemo } from "@/components/ui";
import { Field, Input, TextArea } from "@/components/form";
import { neutral } from "@/lib/scrub";

interface Bullet { text: string; cite: string }
interface Slide { segment: string; title: string; bullets: Bullet[]; library?: { title?: string; lines?: string; at?: string; quote?: string } | null }
interface Outline { title: string; slides: Slide[]; segments_missing: string[]; sentences: number; note: string; canva_brief: string; ai_slot: { reason: string; would_add: string } }

const SAMPLE = "Welcome everyone, by the end of this session you'll know exactly how to fill your calendar with calls.\nMost people think the answer is more content. The truth is the problem is your offer, not your reach.\nWhen I started, I struggled for a year posting every day and getting nothing back at all.\nHere's how the method works. Step one, pick one painful problem. Step two, write a promise with a timeframe. Step three, send fifty messages a day.\nThe coaching programme includes weekly calls and a review of every message you send.\nYou might be thinking you don't have time for fifty messages. It takes forty minutes.\nSo the next step is to book a call using the link below and we'll map it out together.";

export default function Deck({ me }: { me: Me; go: (k: string) => void }) {
  const pitch = useIsDemo();   // the sample note is for the pitch demo; the real owner starts blank
  const [title, setTitle] = React.useState(pitch ? "Workshop idea (DEMO)" : ""); const [text, setText] = React.useState(pitch ? SAMPLE : ""); const [audio, setAudio] = React.useState<File | null>(null);
  const [o, setO] = React.useState<Outline | null>(null); const [busy, setBusy] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  const [chain, setChain] = React.useState<RunDetail<unknown> | null>(null);
  const canChain = me.features.includes("chain");
  const build = async () => { setErr(undefined); setBusy(audio ? "Transcribing on this server…" : "Building…");
    try { setO(await api<Outline>("/api/deck/from-voice-note", audio ? { audio_b64: await fileToB64(audio), audio_name: audio.name, title } : { transcript: text, title })); } catch (e) { setErr(e); } finally { setBusy(""); } };
  const download = async () => { setErr(undefined); try {
    const r = await fetch("/api/deck/export.pptx", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ outline: o }) });
    if (!r.ok) throw new Error(`Export failed (${r.status})`);
    const url = URL.createObjectURL(await r.blob()); const a = document.createElement("a"); a.href = url; a.download = `${(o?.title || "deck").replace(/[^A-Za-z0-9_-]+/g, "-")}.pptx`; a.click(); URL.revokeObjectURL(url);
  } catch (e) { setErr(e); } };
  const toChain = async () => { setErr(undefined); setBusy("Running the webinar chain…"); try { setChain(await runAgent("/api/deck/to-webinar-chain", { outline: o }, setChain)); } catch (e) { setErr(e); } finally { setBusy(""); } };
  return (
    <>
      <PageHeader title="Voice note to deck" subtitle={<>Record or paste a voice note. It becomes a slide outline on the seven webinar segments: every bullet cites the line of your note it came from, and each segment shows the course passage behind it. Then send it to the webinar chain and a Canva brief. <Demo className="ml-1 align-middle" /></>} />
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <Card className="xl:sticky xl:top-6">
          <div className="grid gap-3">
            <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
            <Field label="Voice note transcript"><TextArea rows={10} value={text} onChange={(e) => setText(e.target.value)} disabled={!!audio} /></Field>
            <Field label="Or the voice note itself" hint="Transcribed on this server (local speech-to-text, no paid AI). Long notes take a few minutes."><input type="file" accept="audio/*,.mp3,.m4a,.wav,.ogg" onChange={(e) => setAudio(e.target.files?.[0] ?? null)} className="text-[12.5px]" /></Field>
            <div className="flex flex-wrap gap-2"><Button variant="primary" size="sm" onClick={build} disabled={!!busy || (!audio && text.trim().split(/\s+/).filter(Boolean).length < 40)} title={!audio && text.trim().split(/\s+/).filter(Boolean).length < 40 ? "Paste at least 40 words or upload a voice note" : undefined}>{busy || "Build the outline"}</Button>{o && canChain && <Button size="sm" onClick={toChain} disabled={!!busy}>Send to the webinar chain</Button>}{o && <Button size="sm" variant="ghost" onClick={download}>Download .pptx</Button>}</div>
            {err !== undefined && <ErrorBox error={err} />}
            {chain && <p className="text-[12.5px] text-muted-foreground">Webinar chain: {chain.status}. The slide script and the Canva brief are drafts in the approval queue.</p>}
          </div>
        </Card>
        {!o ? <Card><Empty title="No outline yet" hint={pitch ? "The DEMO note is pre-filled. Build the outline to see the slides." : "Upload a voice note (transcribed on this server) or paste what you said, then build the outline."} /></Card> : (
          <div className="grid gap-4">
            <Card>
              <CardHeader title={o.title} subtitle={`${o.slides.length} slides from ${o.sentences} sentences`} actions={<Demo />} />
              {o.segments_missing.length > 0 && <p className="mb-3 text-[12.5px] text-warn">Nothing in the note for: {o.segments_missing.join("; ")}. Fill these before designing.</p>}
              <ol className="grid gap-3">{o.slides.map((s, i) => (
                <li key={i} className="border-t border-rule py-3">
                  <div className="flex flex-wrap items-center justify-between gap-2"><p className="text-[13.5px] font-medium">Slide {i + 1}: {s.title}</p><Badge>{s.segment}</Badge></div>
                  <ul className="mt-1.5 grid list-disc gap-1 pl-5 text-[13px]">{s.bullets.map((b, k) => <li key={k}>{b.text} <span className="text-[11.5px] text-muted-foreground">({b.cite})</span></li>)}</ul>
                  {s.library && <p className="mt-1.5 text-[11.5px] text-muted-foreground">Course support: {neutral(s.library.title)}{s.library.at ? ` at ${s.library.at}` : s.library.lines ? `, lines ${s.library.lines}` : ""}</p>}
                </li>))}</ol>
            </Card>
            <Card>
              <CardHeader title="Canva brief" subtitle="Text only. Nothing is created in Canva or published." />
              <pre className="max-h-[360px] overflow-auto rounded-[12px] bg-[var(--color-bg-secondary)] p-3 text-[12px] whitespace-pre-wrap">{o.canva_brief}</pre>
            </Card>
            <p className="text-[12px] text-muted-foreground">Bullets are your own words. AI pass: {o.ai_slot.reason}. Would add: {o.ai_slot.would_add}</p>
          </div>)}
      </div>
    </>
  );
}
