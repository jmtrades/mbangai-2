import * as React from "react";
import { createPortal } from "react-dom";
import { ArrowDown, ArrowUp, Check, ChevronRight, Eye, ImagePlus, LayoutTemplate, Loader2, Monitor, PanelLeft, Plus, RotateCcw, Smartphone, Trash2, X } from "lucide-react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { useDialog } from "@/lib/a11y";
import { cn } from "@/lib/utils";

type Line = "bullets" | "how" | "for_who";
type TextKey = "brand" | "headline" | "cta" | "sub" | "eyebrow" | "apply_head" | "alt" | "note" | "note_title";
type Model = Record<TextKey,string> & Record<Line,string[]> & {
  structure:Record<string,string>; headingFace:string; bodyFace:string;
  revision: string; responses: string[]; layout: string; order: string[]; font: string; mode: string; accent: string; button: string;
  photo: string; focus: number; faq: {q: string; a:string}[];
};
type Choices = Record<string,string>;
type Config = {model: Model; faces: Choices; hasCalculator:boolean; openings:Choices; treatments:Choices; orders: Record<string,string[]>; live: boolean; photos: string[]; layouts: Choices; fonts: Choices; buttons: Choices};
type Preview = {html: string; revision: string};
const sections: Choices = {offer:"What’s included", method:"How it works", audience:"Who it’s for", faq:"Questions", note:"Your section"};
const stories: Choices = {
  freeform:"Compose the opening, section styles and visitor journey independently.",
  atlas:"Lead with a full-height photograph and a scrolling story.",
  agenda:"Open with a programme, then show each step and the time commitment.",
  desk:"Put an interactive example ahead of the offer.",
  letter:"Write to one reader. Close with a single invitation.",
  selector:"Let visitors choose the situation that fits them."
};
const lineKeys: Record<Line,string> = {bullets:"What’s included",how:"How it works",for_who:"Who it’s for"};
const control = "mt-1.5 block w-full min-w-0 rounded-lg border border-border bg-background px-3 py-2.5 text-[16px] text-foreground md:text-[14px]";
const button = "inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-border px-3 py-2 text-[13px] font-medium hover:bg-muted disabled:opacity-50";
const active = cn(button,"bg-foreground text-background hover:bg-foreground/90");
const icon = "inline-flex size-10 shrink-0 items-center justify-center rounded-lg hover:bg-muted disabled:opacity-30";
const hint = "text-[12.5px] leading-relaxed text-muted-foreground";
function Choice({title, value, choices, set}: {title:string; value:string; choices:Choices; set:(v:string)=>void}) {
  return <label className="block">{title}<select className={control} value={value} onChange={e => set(e.target.value)}>
    {Object.entries(choices).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
  </select></label>;
}
function Lines({name, lines, set}: {name:string; lines:string[]; set:(s:string[])=>void}) {
  return <fieldset className="min-w-0 space-y-2">
    <legend className="mb-1 font-semibold">{name}</legend>
    {lines.map((s,i) => <div key={i} className="flex items-center">
      <textarea aria-label={name + " " + (i+1)} rows={2} className={control} maxLength={260} value={s}
        onChange={e => set(lines.map((v,j) => i === j ? e.target.value : v))}/>
      <button type="button" aria-label={"Remove " + name + " " + (i+1)} className={icon} disabled={lines.length === 1}
        onClick={() => set(lines.filter((_,j) => i !== j))}><Trash2 size={15}/></button>
    </div>)}
    {lines.length < 8 && <button type="button" className={button} onClick={() => set([...lines,""])}><Plus size={15}/> Add line</button>}
  </fieldset>;
}
function Studio({slug, onClose, onSave}: {slug:string; onClose:()=>void; onSave:()=>void}) {
  const endpoint = ASK_API + "/sites/" + encodeURIComponent(slug) + "/visual";
  const [data,setData] = React.useState<Config>();
  const [model,set] = React.useState<Model>();
  const [preview,setPreview] = React.useState<Preview>();
  const [loading,setLoading] = React.useState(true);
  const [tab,section] = React.useState<"Style"|"Content"|"Sections"|"Photo">("Style");
  const [phone,setPhone] = React.useState(false);
  const [show,setShow] = React.useState(false);
  const [error,setError] = React.useState("");
  const [message,tell] = React.useState("");
  const [images,pick] = React.useState<string[]>();
  const [imageError,issue] = React.useState(false);
  const [busy,lock] = React.useState(false);
  const [decision,ask] = React.useState<"discard"|"publish"|"">("");
  const box = React.useRef<HTMLDivElement>(null);
  const change = React.useRef(0);
  const dirty = !!model && JSON.stringify(model) !== JSON.stringify(data?.model);
  const close = () => { if (!busy) { if(decision) ask(""); else if(dirty) ask("discard"); else onClose(); } };
  useDialog(box, close);
  const load = React.useCallback(() => {
    setError("");
    api<Config>(endpoint).then(d => {setData(d); set(d.model);}).catch(e => {setError(e.message); setLoading(false);});
  },[endpoint]);
  React.useEffect(load,[load]);
  React.useEffect(() => {
    if (!model) return;
    const incomplete = model.order.includes("note") && (!model.note_title.trim() || !model.note.trim())
      ? "Add a heading and text, or hide your new section."
      : model.faq.some(pair=>!pair.q.trim()||!pair.a.trim()) ? "Finish each question and answer, or remove the pair."
      : (Object.keys(lineKeys) as Line[]).some(k=>!model[k].length||model[k].some(line=>!line.trim())) ? "Finish each list item, or remove the empty line."
      : model.layout === "selector" && model.responses.some(x=>!x.trim()) ? "Complete each reply or remove the empty line."
      : !model.sub.trim() ? "Add a page description."
      : !model.headline.trim() || !model.brand.trim() || !model.cta.trim() ? "Add a brand, headline and button label." : "";
    if (incomplete) { setLoading(false); setError(incomplete); return; }
    let current = true;
    const key = change.current;
    const t = window.setTimeout(async () => {
      try {
        const next = await api<Preview>(endpoint + "/preview", model);
        if (current && key === change.current) { setPreview(next); setError(""); }
      } catch(e) {
        if(current && key === change.current) setError(e instanceof Error ? e.message : "Check your page details.");
      } finally { if(current && key === change.current) setLoading(false); }
    }, 320);
    return () => {current = false; window.clearTimeout(t);};
  },[endpoint,model]);
  const patch = (p:Partial<Model>) => {
    change.current++; setLoading(true); setError(""); tell(""); ask(""); set(m => m ? {...m,...p} : m);
  };
  async function save() {
    if (!model || !preview || loading || busy || error || !dirty) return;
    if (data?.live && decision !== "publish") { ask("publish"); return; }
    lock(true);ask("");
    try {
      const result = await api<{pending?:boolean; message?:string}>(endpoint,{model, preview: preview.revision, confirm: decision === "publish"});
      if (!result.pending) {
        tell(data?.live ? "Live page updated." : "Draft saved. The previous version is in page history.");
        load();onSave();
      } else {
        tell(result.message || "Sent for approval. The live page is unchanged.");
        load();
      }
    } catch(e) {setError(e instanceof Error ? e.message : "Could not save your page.");}
    finally {lock(false);}
  }
  async function browse() {
    issue(false);
    try {
      const gallery = await api<{images:string[]}>(endpoint+"/images");
      pick(gallery.images);
    } catch { issue(true); }
  }
  const source = (name:string) => ASK_API+"/creatives/"+encodeURIComponent(name);
  async function upload(selected:File|string) {
    if (!model || !data) return;
    lock(true);
    try {
      let file: Blob;
      if (typeof selected==="string") {
        const original = await fetch(source(selected), {credentials:"same-origin",redirect:"error"});
        if (!original.ok) throw new Error("That image is no longer available. Refresh the list.");
        file=await original.blob();
      } else file=selected;
      if(file.size > 6000000) throw new Error("Choose a JPEG, PNG or WebP under 6 MB.");
      const r = await fetch(endpoint+"/photo", {method:"POST", credentials:"same-origin", headers:{"Content-Type":file.type}, body:file});
      const reply = await r.json();
      if (!r.ok || !reply.photo) throw new Error(reply.detail || "The upload failed. Choose a different image.");
      setData({...data,photos:[reply.photo,...data.photos.filter(x=>x!==reply.photo)]});
      patch({photo:reply.photo,layout:stories[model.layout] ? model.layout : "atlas"});
    } catch(e) {setError(e instanceof Error ? e.message : "Could not upload that photo.");}
    finally {lock(false);}
  }
  function field(k:TextKey, name:string, rows=1, maxLength=160) {
    if(!model) return null;
    const props = {"aria-label":name, className:control, maxLength, value:model[k] ?? "", onChange:(e:React.ChangeEvent<HTMLInputElement|HTMLTextAreaElement>) => patch({[k]:e.target.value})};
    return <label className="block">{name}{rows===1 ? <input {...props}/> : <textarea rows={rows} {...props}/>}</label>;
  }
  function chooseLayout(layout:string) {
    if(!model || !data || model.layout===layout) return;
    const original = data.orders[model.layout] ?? data.orders.letter;
    const defaults = JSON.stringify(original) === JSON.stringify(model.order);
    patch({layout,order:defaults && data.orders[layout] ? data.orders[layout] : model.order});
  }
  const custom = !!model && !!stories[model.layout];
  return createPortal(<div ref={box} role="dialog" aria-modal="true" aria-label="Page editor" tabIndex={-1}
    className="fixed inset-0 z-[200] flex h-[100dvh] min-w-0 flex-col bg-background text-[14px] text-foreground">
    <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-3 py-2 sm:px-5">
      <div className="flex items-center gap-1">
        <button type="button" aria-label="Close editor" className={icon} onClick={close}><X size={19}/></button>
        <b className="hidden sm:block">Page editor</b>
        <span className={cn("ml-1 text-[12px]",data?.live?"text-signal":"text-muted-foreground")}>{data?.live?"Live":"Draft"}</span>
      </div>
      <div className="hidden gap-1 rounded-xl bg-muted p-1 md:flex">
        {[false,true].map(mode => <button key={String(mode)} type="button" aria-pressed={mode===phone}
          className={cn(icon, mode===phone && "bg-background shadow-sm")} aria-label={mode?"Phone preview":"Desktop preview"} onClick={()=>setPhone(mode)}>
          {mode?<Smartphone size={17}/>:<Monitor size={17}/>}</button>)}
      </div>
      <div className="flex items-center gap-1.5">
        <button type="button" className={cn(button,"md:hidden")} onClick={()=>setShow(!show)}>{show?<PanelLeft size={15}/>:<Eye size={15}/>}{show?"Edit":"Preview"}</button>
        <button type="button" className={active} disabled={!dirty||busy||loading||!!error||!!decision} onClick={save}>
          {busy?<Loader2 size={15} className="animate-spin"/>:<Check size={15}/>}{data?.live?"Review":"Save"}</button>
      </div>
    </header>
    {decision && <div role="alert" className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-muted px-4 py-3">
      <p>{decision==="publish"?"Apply this exact preview to your live link and any connected domain? Owner approval is required.":"Discard the changes since your last save?"}</p>
      <div className="flex gap-2"><button className={button} type="button" onClick={()=>ask("")}>Cancel</button>
        <button className={active} type="button" onClick={decision==="publish"?save:onClose}>{decision==="publish"?"Confirm update":"Discard changes"}</button></div>
    </div>}
    {(error||message) && <div role={error?"alert":"status"} className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted px-5 py-2">
      {error||message}{error && !dirty && <button type="button" className={button} onClick={load}>Reload</button>}
    </div>}
    <div className="flex min-h-0 flex-1">
      <div className={cn("w-full min-w-0 flex-col border-r border-border md:flex md:w-[352px] lg:w-[388px]",show?"hidden":"flex")}>
        <div className="flex shrink-0 justify-around border-b border-border px-1">
          {(["Style","Content","Sections","Photo"] as const).map(k=><button key={k} type="button" aria-pressed={tab===k} className={cn("min-h-12 border-b-2 px-1.5 text-[13px]",k===tab?"border-foreground font-semibold":"border-transparent text-muted-foreground")} onClick={()=>section(k)}>{k}</button>)}
        </div>
        {data && model && <fieldset disabled={busy} className="min-h-0 min-w-0 flex-1 space-y-5 overflow-y-auto overscroll-contain px-5 py-5" key={tab}>
          {tab==="Style" && <>
            <div className="space-y-2"><span className="font-semibold">Page structure</span>
              {Object.entries(stories).map(([key,desc])=><button key={key} type="button" aria-pressed={model.layout===key}
                className={cn("flex w-full items-center gap-2 rounded-xl border p-3 text-left",model.layout===key?"border-foreground bg-muted":"border-border hover:bg-muted")}
                onClick={()=>chooseLayout(key)}><span className="flex-1"><strong className="block text-[14px] font-semibold">{data.layouts[key]}</strong><span className={hint}>{desc}</span></span>
                {model.layout===key?<Check size={17}/>:<ChevronRight size={15}/>}</button>)}
            </div>
            <Choice title="All layouts" value={model.layout} choices={data.layouts} set={chooseLayout}/>
            {model.layout==="freeform" && <div className="grid gap-3 rounded-xl border border-border p-3">
              <button className={button} type="button" onClick={()=>{
                const seed = Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,"0")).join("");
                patch({structure:{...model.structure,seed}});
              }}>Try a new arrangement</button>
              <p className={hint}>Keep your words, photo, section order and pinned choices. Preview each change before saving.</p>
              <Choice title="Opening" value={model.structure.opening} choices={{auto:"Automatic",...data.openings}}
                set={opening=>patch({structure:{...model.structure,opening}})}/>
              {data.hasCalculator && <Choice title="Visitor calculator" value={model.structure.tool} choices={{auto:"Automatic",on:"Include",off:"Hide"}}
                set={tool=>patch({structure:{...model.structure,tool}})}/>}
              {model.order.filter(key=>["offer","method","audience"].includes(key)).map(key=>
                <Choice key={key} title={sections[key]} value={model.structure[key]} choices={{auto:"Automatic",...data.treatments}}
                  set={style=>patch({structure:{...model.structure,[key]:style}})}/>)}
            </div>}
            <Choice title="Heading and body fonts" value={model.font} choices={data.fonts} set={font=>patch({font,headingFace:"",bodyFace:""})}/>
            <div className="grid grid-cols-2 gap-2">
              <Choice title="Headings" value={model.headingFace} choices={{"":"Use pair",...data.faces}} set={headingFace=>patch({headingFace})}/>
              <Choice title="Body text" value={model.bodyFace} choices={{"":"Use pair",...data.faces}} set={bodyFace=>patch({bodyFace})}/>
            </div>
            <Choice title="Background" value={model.mode} choices={{light:"Light",tinted:"Tinted",dark:"Dark"}} set={mode=>patch({mode})}/>
            <label className="flex min-h-12 items-center justify-between gap-3">Accent colour
              <span className="flex items-center gap-2 font-mono text-[13px]">{model.accent}<input type="color" className="h-10 w-14 cursor-pointer" value={model.accent} onChange={e=>patch({accent:e.target.value})}/></span>
            </label>
            <Choice title="Action button" value={model.button} choices={data.buttons} set={v=>patch({button:v})}/>
            <p className={hint}>Colours are adjusted for readable contrast. Changes apply only to this funnel.</p>
          </>}
          {tab==="Content" && <>
            {field("brand","Brand",1,48)}{field("eyebrow","Intro line",2,120)}{field("headline","Headline",3)}
            {field("sub","Description",4,240)}{field("cta","Button label",1,80)}{field("apply_head","Closing headline",2)}
            {(Object.keys(lineKeys) as Line[]).map(k=><Lines key={k} name={lineKeys[k]} lines={model[k]} set={lines=>patch({[k]:lines})}/>)}
            {model.layout==="selector" && <Lines name="Replies to audience choices, in order" lines={model.responses} set={lines=>patch({responses:lines})}/>}
            <span className="block font-semibold">Questions and answers</span>
            {model.faq.map((pair,i)=><div key={i} className="space-y-2 rounded-xl border border-border p-3">
              {(["q","a"] as const).map(k=><textarea key={k} aria-label={(k==="q"?"Question ":"Answer ")+(i+1)} rows={k==="q"?2:3} className={control}
                value={pair[k]} maxLength={k==="q"?160:500} onChange={e=>patch({faq:model.faq.map((v,j)=> i===j?{...v,[k]:e.target.value}:v)})}/>)}
              <button type="button" className={button} onClick={()=>patch({faq:model.faq.filter((_,j)=>j!==i)})}>Remove question</button>
            </div>)}
            {model.faq.length<8 && <button type="button" className={button} onClick={()=>patch({faq:[...model.faq,{q:"",a:""}]})}>Add question</button>}
          </>}
          {tab==="Sections" && (!custom?<p>Choose a photo essay, interactive demo, open letter, programme or guided path in Style to arrange individual sections.</p>:<>
            <p className={hint}>Move sections with the arrows. Removing a section hides it without deleting its text.</p>
            {model.layout==="selector" && <p className={hint}>The audience choices always open this page. Edit the paths and replies in Content.</p>}
            {model.order.filter(k=>k!=="audience" || model.layout!=="selector").map((k,i,order)=><div key={k} className="flex items-center rounded-xl border border-border py-1 pl-3">
              <b className="min-w-0 flex-1 text-[13px] font-medium">{sections[k]}</b>
              {[-1,1].map(offset=><button type="button" key={offset} className={icon} disabled={i+offset<0||i+offset>=order.length}
                aria-label={"Move "+sections[k]+(offset<0?" up":" down")} onClick={()=>{const next=[...model.order];const from=next.indexOf(k);const to=next.indexOf(order[i+offset]);next.splice(from,1);next.splice(to,0,k);patch({order:next});}}>
                {offset<0?<ArrowUp size={15}/>:<ArrowDown size={15}/>}</button>)}
              <button type="button" className={icon} aria-label={"Hide "+sections[k]} disabled={order.length===1}
                onClick={()=>patch({order:model.order.filter(x=>x!==k)})}><X size={15}/></button>
            </div>)}
            <div className="flex flex-wrap gap-2">{Object.keys(sections).filter(k=>!model.order.includes(k) && (k!=="audience" || model.layout!=="selector")).map(k=>
              <button key={k} type="button" className={button} onClick={()=>patch({order:[...model.order,k]})}><Plus size={14}/>{sections[k]}</button>)}</div>
            {model.order.includes("note") && <>{field("note_title","Section heading",2,90)}{field("note","Section text",7,700)}</>}
          </>)}
          {tab==="Photo" && <>
            <p className={hint}>Use a photo you have rights to publish. Uploading adds it to this page’s library. Only the selected photo appears on a published page.</p>
            <label className={cn(button,"w-full cursor-pointer py-5")}><ImagePlus size={20}/>Upload photo
              <input className="sr-only" type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>{const file=e.target.files?.[0];if(file)void upload(file);e.target.value="";}}/>
            </label>
            <p className={hint}>JPEG, PNG or WebP up to 6 MB. Use a photo essay for full-height photography.</p>
            <button type="button" className={button} onClick={browse}>{images?"Refresh generated images":"Choose a generated image"}</button>
            {imageError && <p role="alert">Couldn’t load images. Try again or upload a photo.</p>}
            {images && (!images.length ? <p className={hint}>No compatible images found for this page. Create an image for this client in chat or upload one here.</p> :
              <div className="grid grid-cols-3 gap-2">{images.map((name,i)=>
                <button type="button" key={name} className="grid aspect-square overflow-hidden rounded-lg border border-border hover:ring-2 hover:ring-foreground"
                  onClick={()=>upload(name)} aria-label={"Use generated image " + (i+1)}>
                  <img className="h-full w-full object-cover" loading="lazy" src={source(name)} alt=""/>
                </button>)}</div>)}
            {data.photos.length>0 && <Choice title="Page library" choices={{"":"No photo",...Object.fromEntries(data.photos.map((key,i)=>[key,"Photo "+(data.photos.length-i)]))}}
             value={model.photo} set={photo=>patch({photo,layout:custom?model.layout:"atlas"})}/>}
            {model.photo && <>
              {field("alt","Describe this image for screen readers",2,160)}
              {model.layout==="atlas" && <label className="block">Vertical focal point · {model.focus}%
                <input type="range" className="mt-3 w-full" value={model.focus} onChange={e=>patch({focus:Number(e.target.value)})}/></label>}
              {!custom && <p className={hint}>This layout is text only. Pick a photo essay to use the selected image.</p>}
            </>}
          </>}
          <button type="button" className={button} disabled={!dirty} onClick={()=>patch(data.model)}><RotateCcw size={15}/>Reset to saved version</button>
        </fieldset>}
      </div>
      <div className={cn("relative min-w-0 flex-1 flex-col items-center bg-muted md:flex md:p-4",show?"flex":"hidden")} aria-busy={loading}>
        {loading && <p role="status" className="absolute right-4 top-4 z-10 flex items-center gap-2 rounded-lg bg-background px-3 py-2 shadow"><Loader2 className="animate-spin" size={15}/>Updating preview</p>}
        {preview && <iframe className={cn("h-full min-h-0 w-full border border-border bg-white shadow-sm",phone&&"max-w-[390px] rounded-[24px]")} title="Page design preview"
          sandbox="allow-scripts" referrerPolicy="no-referrer" srcDoc={preview.html}/>}
      </div>
    </div>
  </div>,document.body);
}

export function PageComposer({slug,onSave}: {slug:string;onSave?:()=>void}) {
  const [open,setOpen]=React.useState(false);
  const [changed,mark]=React.useState(false);
  return <>
    <button type="button" className={button} onClick={()=>setOpen(true)}><LayoutTemplate size={15}/>Edit design</button>
    {open && <Studio slug={slug} onClose={()=>setOpen(false)} onSave={()=>{mark(true);onSave?.();}}/>}
    {changed && !open && <a className="text-[13px] font-semibold underline" href={"/s/"+slug+"/watch"} target="_blank" rel="noreferrer">Open saved page</a>}
  </>;
}
