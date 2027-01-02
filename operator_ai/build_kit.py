"""build1: every funnel / tool build ends in real files.

The "kit" of a built site (sites.py funnel or tools_builder.py tool) is derived on demand from its site.json, so it is never stale after
"change the headline" and every builder (chat, Start/Ask, webinar, goals, autofunnel, office) gets it for free:

  static pages   index.html (first step) + friendly page files (vsl.html, apply.html, thank-you.html ...), assets/kit.js + assets/config.js
                 forms work offline (saved in the browser, then the next page) or post to the endpoint the member pastes in config.js
  docs           copy doc, launch SOP (grounded in the method layer, with citations for the owner's own workspace) and launch checklist,
                 each as .docx and .pdf
  README.md + manifest.json (sha256 of every file), all bundled as one zip
  live preview   /p/k<slug>/ (13-char token: never collides with agentpc's 16/18-char tokens), forms post to /p/k<slug>/submit
                 which stores the entry and captures the lead exactly like the hosted /s/<slug>/ pages.
"""
import hashlib, io, json, re, time, zipfile
from xml.sax.saxutils import escape as _x
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from . import sites, tenancy
from .auth import require as R

router = APIRouter()
TOK_RX = re.compile(r"^k([a-z0-9]{12})$")
FILE = {"optin": "index.html", "register": "index.html", "watch": "vsl.html", "replay": "replay.html", "apply": "apply.html", "confirm": "thank-you.html",
        "order": "order.html", "app": "index.html", "thanks": "thank-you.html"}
DOCS = [("copy-doc", "Copy doc"), ("launch-plan", "Launch plan"), ("launch-checklist", "Launch checklist")]
TOOL_DOCS = [("copy-doc", "How-to-use guide"), ("launch-plan", "Launch plan"), ("launch-checklist", "Launch checklist")]
KIT_JS = r"""/* Form handling for the downloaded pages. Works with no server: entries are kept in this browser and the visitor moves to the next
   page. To collect entries for real, paste your form endpoint (Zapier / Make / your CRM webhook) into assets/config.js. */
(function () {
  var cfg = window.KIT_CONFIG || {};
  document.addEventListener('submit', function (ev) {
    var f = ev.target; if (!f || f.tagName !== 'FORM' || window.KIT_LIVE) return;
    ev.preventDefault();
    if (f.checkValidity && !f.checkValidity()) { if (f.reportValidity) f.reportValidity(); return; }
    var next = f.getAttribute('data-next') || 'thank-you.html', data = {};
    var go = function () { location.href = next; };
    if (f.website && f.website.value) return go();   // bot trap
    new FormData(f).forEach(function (v, k) { if (k !== 'website') data[k] = String(v); });
    data.submitted_at = new Date().toISOString();
    try { var a = JSON.parse(localStorage.getItem('kit_entries') || '[]'); a.push(data); localStorage.setItem('kit_entries', JSON.stringify(a.slice(-200))); } catch (e) {}
    if (cfg.endpoint) {
      try { fetch(cfg.endpoint, { method: 'POST', mode: 'no-cors', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }).then(go, go); }
      catch (e) { go(); }
      return;
    }
    go();
  }, true);
})();
"""
CONFIG_JS = ("/* Paste the URL that should receive form entries (a Zapier / Make catch hook, your CRM or email tool's webhook).\n"
             "   Leave it empty and entries are kept in the visitor's browser only, so you can test the pages offline. */\n"
             "window.KIT_CONFIG = { endpoint: \"\" };\n")

def tok_for(slug): return "k" + slug
def is_tok(tok): return bool(TOK_RX.match(tok or ""))

# ---------------- names / pages ----------------
def names(m):
    out, used = {}, set()
    for i, p in enumerate(m["pages"]):
        n = "index.html" if i == 0 else FILE.get(p, f"{p}.html")
        if p == "watch" and i and (m.get("copy") or {}).get("landing") and not (m.get("copy") or {}).get("video"): n = "sales.html"
        if p == "apply" and (m.get("copy") or {}).get("booking"): n = "book.html"
        if n in used: n = f"{p}.html"
        used.add(n); out[p] = n
    return out

def _next_page(m, p):
    if m.get("kind") == "tool": return "thanks"
    if p == "optin" and "watch" in m["pages"]: return "watch"
    return "confirm"

def page_html(m, p, live=False):
    """One page as a standalone file. live=True: served at /p/k<slug>/ (the server stores the entry; no kit script needed)."""
    nm = names(m)
    if m.get("kind") == "tool":
        from . import tools_builder
        h = tools_builder.render(m, p)
        for q in m["pages"]: h = h.replace(f"/s/{{slug}}/{q}", nm[q])
        h = h.replace("/s/{slug}/submit", "submit")
    else:
        def act(x): return "submit" if x == "submit" else nm.get(x, "index.html")
        h = sites.finish(m, sites.render(m["kind"], p, m["copy"], act))
    nxt = nm.get(_next_page(m, p), "thank-you.html")
    h = re.sub(r"<form\b", f'<form data-next="{nxt}"', h)
    if not live:
        h = h.replace("</body>", '<script src="assets/config.js"></script><script src="assets/kit.js"></script></body>', 1)
        h = sites.unpreview(h, " · check every line before you publish")
    return h

# ---------------- docs ----------------
def _platform():
    from . import config
    return config.PRODUCT_BRAND   # platform name for kit chrome (README); the pages keep the member's own business name

def _brand_label():
    try:
        from . import office
        return office._brand()
    except Exception:
        from . import config
        return config.PRODUCT_BRAND   # addendum section 1: the product name, never a stale one

def _deliverable(m):
    did = m.get("deliverable_id")
    if not did: return None
    try:
        from . import mbang
        return mbang.deliverable(int(did))
    except Exception: return None

def _method(m):
    """Method-layer frameworks that apply to this build (neutral names and no course provenance for buyer workspaces)."""
    try:
        from . import mbang_method as MM
        buyer = MM.audience() == "buyer"
        c = m.get("copy") or {}
        text = " ".join(str(x) for x in (m.get("title"), c.get("headline"), c.get("sub"), (m.get("params") or {}).get("for")) if x)
        kind = "webinar" if m.get("kind") == "webinar" else "funnel" if m.get("kind") != "tool" else "kpis" if m.get("tool") in ("kpi", "custom") else "funnel"
        fws = MM.match(text + " " + kind + " funnel landing page", kind, 2)
        extra = [MM.get(x) for x in (("webinar", "show_rate") if m.get("kind") == "webinar" else ("vsl", "speed_to_lead") if m.get("kind") != "tool" else ("speed_to_lead",))]
        for fw in extra:
            if fw and fw not in fws: fws.append(fw)
        out = []
        for fw in fws[:3]:
            cites = [] if buyer else [f"{x['title']} ({'SOP' if x.get('kind') == 'sop' else 'lesson'}{', line ' + str(x['line']) if x.get('line') else ''})" for x in fw.get("cites", [])[:3]]
            item = {"id": fw["id"], "name": fw["neutral"] if buyer else fw["name"], "summary": fw["summary"], "first_move": fw["first_move"],
                    "sequence": list(fw.get("sequence") or [])[:6], "rules": list(fw.get("decision_rules") or [])[:4], "metrics": list(fw.get("metrics") or [])[:4], "cites": cites}
            if buyer: item = json.loads(MM._neutral(json.dumps(item)))
            out.append(item)
        return out
    except Exception as ex:
        print("build_kit method lookup failed:", type(ex).__name__)
        return []

def _sources(m):
    d = _deliverable(m)
    if not d or tenancy.is_client(): return []
    return [f"[{s.get('ref')}] {s.get('title')}" for s in (d.get("sources") or []) if isinstance(s, dict) and s.get("title")][:8]

def _fallback(m):
    return m.get("kind") != "tool" and not m.get("ai")

def _blocks(m, which):
    """Doc content as simple blocks: ("h1"|"h2"|"p"|"li"|"check"|"note", text)."""
    c = m.get("copy") or {}; nm = names(m); B = []; tool = m.get("kind") == "tool"; title = m["title"]
    lab = {p: sites.page_label(m, p) for p in m["pages"]}
    if _fallback(m): B.append(("note", "Built from your profile: edit the copy in your own words anytime, before or after it goes live."))
    if which == "copy-doc":
        if tool:
            from . import tools_builder as TB
            B += [("h1", f"{title}: how to use it"), ("p", f"A working {TB.KINDS.get(m.get('tool'), 'tool')} built in your workspace. Open index.html in any browser, or use the live link.")]
            sp = (m.get("params") or {}).get("spec") or {}
            if sp.get("inputs"): B += [("h2", "Inputs")] + [("li", f"{x['label']} (starts at {x.get('default', 0):g})") for x in sp["inputs"]]
            if sp.get("outputs"): B += [("h2", "What it works out")] + [("li", f"{x['label']} = {x['expr']}") for x in sp["outputs"]]
            if sp.get("columns"): B += [("h2", "Columns")] + [("li", str(x.get("label") or x)) for x in sp["columns"] if isinstance(x, dict)]
            p = m.get("params") or {}
            if p.get("items"): B += [("h2", "Checklist items")] + [("li", x) for x in p["items"]]
            B += [("h2", "Put it on your site"), ("li", "Upload the whole folder to any host (Netlify Drop, your website's file manager, GitHub Pages)."),
                  ("li", "Or embed it: <iframe src=\"https://your-site/tool/index.html\" style=\"width:100%;height:900px;border:0\"></iframe>"),
                  ("li", "Forms: paste your form endpoint into assets/config.js so entries reach your CRM. Until then they stay in the visitor's browser."),
                  ("h2", "Files"), *[("li", f"{n}: {lab[p]}") for p, n in nm.items()]]
            return B
        B += [("h1", f"{title}: page copy"), ("p", f"Every page in this funnel, in order: " + " → ".join(f"{lab[p]} ({nm[p]})" for p in m["pages"]) + "."),
              ("h2", "Brand and core message"), ("li", f"Brand: {c.get('brand', '')}"), ("li", f"Headline: {c.get('headline', '')}"), ("li", f"Sub-headline: {c.get('sub', '')}"),
              ("li", f"Button (CTA): {c.get('cta', '')}")]
        for p in m["pages"]:
            B.append(("h2", f"{lab[p]} · {nm[p]}"))
            if p == "optin": B += [("li", f"Headline: {c.get('optin_head') or c.get('headline')}"), ("li", f"Sub: {c.get('optin_sub') or c.get('sub')}"), ("li", f"Button: {c.get('optin_cta') or 'Get free access'}"), ("li", "Form: first name, email")]
            elif p in ("register", "watch"):
                B += [("li", f"Eyebrow: {c.get('eyebrow', '')}"), ("li", f"Headline: {c.get('headline', '')}"), ("li", f"Sub: {c.get('sub', '')}")]
                B += [("li", f"What you get: {x}") for x in c.get("bullets") or []] + [("li", f"Who it's for: {x}") for x in c.get("for_who") or []]
                B += [("li", f"How it works: {x}") for x in c.get("how") or []] + [("li", f"FAQ: {x['q']} / {x['a']}") for x in c.get("faq") or []]
                if p == "watch" and not ((c.get("landing") and not c.get("video"))): B.append(("li", "Video: paste your VSL link in the workspace (or replace the player box in vsl.html)."))
            elif p == "apply":
                B += [("li", f"Headline: {c.get('apply_head', '')}"), ("li", f"Sub: {c.get('apply_sub', '')}")] + [("li", f"Question: {q}") for q in (c.get("questions") or [])[:5]]
            elif p == "confirm": B += [("li", f"Next step: {x}") for x in c.get("steps") or []]
            elif p == "replay": B += [("li", f"Headline: {c.get('replay_head', '')}"), ("li", f"Sub: {c.get('replay_sub', '')}")]
        d = _deliverable(m)
        if d and d.get("markdown"):
            B.append(("h2", "The full build document"))
            for line in d["markdown"].splitlines():
                t = line.strip()
                if not t or t.startswith("---") or t.startswith("_AI-generated"): continue
                if t.startswith("#"): B.append(("h2" if t.startswith("##") else "h2", re.sub(r"^#+\s*", "", t)))
                elif re.match(r"^(?:[-*]|\d+[.)])\s+", t): B.append(("li", re.sub(r"^(?:[-*]|\d+[.)])\s+", "", t)))
                else: B.append(("p", t))
        return B
    meth = _method(m)
    if which == "launch-plan":
        B += [("h1", f"Launch plan: {title}"), ("p", "Owner: you. Run it in order; tick each step in the checklist. Nothing here sends anything or spends money on its own.")]
        steps = [("Check the copy", "Read every page against your offer. Remove anything you can't stand behind; no results, income figures or testimonials you can't evidence."),
                 ("Add your media", "Paste your video link (VSL or replay) in the workspace, or swap the player box in the HTML for your embed code."
                  if not tool else "Set the starting numbers or questions so they match your offer."),
                 ("Connect the forms", "Live link: entries already land in your workspace Leads and follow-up system. Own hosting: paste your form endpoint into assets/config.js."),
                 ("Publish", "Use the live link, or upload the folder to your host (Netlify Drop, your site's file manager) and point your domain at it."),
                 ("Test end to end", "Fill in every form yourself on a phone and a laptop. Check the entry arrives and the thank-you page loads."),
                 ("Send traffic", "Start with warm traffic (your list, your audience) before paid ads. Ads stay drafts until you approve them."),
                 ("Follow up fast", "Contact every new lead the same day; book the call or send the next step."),
                 ("Review the numbers weekly", "Track visits → opt-ins → applications/bookings → calls held → sales. Fix the biggest leak first, one change at a time.")]
        B.append(("h2", "Steps"))
        B += [("li", f"{i}. {a}: {b}") for i, (a, b) in enumerate(steps, 1)]
        if meth:
            B.append(("h2", "The method behind it"))
            for fw in meth:
                B += [("h2", fw["name"]), ("p", fw["summary"]), ("p", f"Do this first: {fw['first_move']}")]
                B += [("li", f"Step {i}: {s}") for i, s in enumerate(fw["sequence"], 1)] + [("li", f"Rule: {r}") for r in fw["rules"]]
                if fw["metrics"]: B.append(("p", "Track: " + ", ".join(fw["metrics"]) + "."))
                if fw["cites"]: B.append(("note", "Source: " + "; ".join(fw["cites"])))
        src = _sources(m)
        if src: B += [("h2", "Sources used for the build document")] + [("li", s) for s in src]
        return B
    if which == "launch-checklist":
        B += [("h1", f"Launch checklist: {title}"), ("h2", "Before launch")]
        B += [("check", x) for x in ["Every headline and claim checked against the offer (no invented results, prices or testimonials)",
                                      *[f"{sites.page_label(m, p)} ({names(m)[p]}) opens and looks right on mobile" for p in m["pages"]],
                                      "Video / media link added" if not tool else "Inputs and defaults match the offer",
                                      "Form entries arrive (live link: Leads page; own hosting: endpoint in assets/config.js)",
                                      "Thank-you page explains the next step", "Privacy policy / contact details linked on your own site"]]
        B += [("h2", "Launch day")] + [("check", x) for x in ["Shared with warm audience first", "Someone owns follow-up for new leads today", "Numbers sheet ready (visits, opt-ins, bookings, calls, sales)"]]
        B += [("h2", "First week")] + [("check", x) for x in ["Every lead contacted within the day", "Biggest drop-off found and one fix made", "Ads only after the funnel converts warm traffic"]]
        for fw in meth[:2]:
            if fw["metrics"]: B.append(("check", f"Tracking {', '.join(fw['metrics'][:3])} ({fw['name']})"))
        return B
    raise KeyError(which)

def docx_bytes(blocks, title):
    def run(t, bold=False, size=None, color=None):
        pr = ("<w:b/>" if bold else "") + (f'<w:color w:val="{color}"/>' if color else "") + (f'<w:sz w:val="{size}"/>' if size else "")
        return f'<w:r>{"<w:rPr>" + pr + "</w:rPr>" if pr else ""}<w:t xml:space="preserve">{_x(t)}</w:t></w:r>'
    def cell(t, w, head=False):
        shade = '<w:shd w:val="clear" w:color="auto" w:fill="EDEDED"/>' if head else ""
        return f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{shade}</w:tcPr><w:p><w:pPr><w:spacing w:after="40"/></w:pPr>{run(t, bold=head, size=20)}</w:p></w:tc>'
    def table(head, rows):
        w = 9638 // max(1, len(head))
        edge = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>' for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
        trs = "<w:tr><w:trPr><w:tblHeader/></w:trPr>" + "".join(cell(c, w, True) for c in head) + "</w:tr>" + "".join("<w:tr>" + "".join(cell(c, w) for c in r) + "</w:tr>" for r in rows)
        return (f'<w:tbl><w:tblPr><w:tblW w:w="{w * len(head)}" w:type="dxa"/><w:tblBorders>{edge}</w:tblBorders></w:tblPr><w:tblGrid>' + f'<w:gridCol w:w="{w}"/>' * len(head)
                + f"</w:tblGrid>{trs}</w:tbl><w:p/>")
    def code(t):
        mono = '<w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/><w:sz w:val="19"/></w:rPr>'
        body = "<w:br/>".join(f'<w:t xml:space="preserve">{_x(ln)}</w:t>' for ln in t.split("\n"))
        return f'<w:p><w:pPr><w:shd w:val="clear" w:color="auto" w:fill="F4F4F4"/></w:pPr><w:r>{mono}{body}</w:r></w:p>'
    ps = []
    for k, t in blocks:
        if k == "table": ps.append(table(*t)); continue
        if not isinstance(t, str): t = str(t)
        if k == "code": ps.append(code(t)); continue
        if k == "h1": ps.append(f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>{run(t)}</w:p>')
        elif k == "h2": ps.append(f'<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr>{run(t)}</w:p>')
        elif k in ("li", "check", "checked"):
            marker = getattr(t, "number", "") or {"li": "•", "check": "☐", "checked": "☑"}[k]
            left = 360 + getattr(t, "indent", 0) * 90
            ps.append(f'<w:p><w:pPr><w:pStyle w:val="ListParagraph"/><w:ind w:left="{left}" w:hanging="240"/></w:pPr>{run(marker + " " + t)}</w:p>')
        elif k == "note": ps.append(f'<w:p>{run(t, bold=True, size=18, color="7A5400")}</w:p>')
        else: ps.append(f"<w:p>{run(t)}</w:p>")
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>{"".join(ps)}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="709" w:footer="709" w:gutter="0"/></w:sectPr></w:body></w:document>'
    styles = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {W}>'
              '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault>'
              '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="160"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="36"/></w:rPr></w:style>'
              '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style>'
              '<w:style w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/><w:basedOn w:val="Normal"/></w:style></w:styles>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
          '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>')
    drels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{_x(title)}</dc:title><dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created></cp:coreProperties>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct); z.writestr("_rels/.rels", rels); z.writestr("word/_rels/document.xml.rels", drels)
        z.writestr("word/document.xml", doc); z.writestr("word/styles.xml", styles); z.writestr("docProps/core.xml", core)
    return buf.getvalue()

def pdf_bytes(blocks, title, cta=True):
    from . import pdfout
    blocks = [(k, tuple([pdfout.plain(c) for c in t[0]] if i == 0 else [[pdfout.plain(c) for c in r] for r in t[1]] for i in (0, 1)) if k == "table" else t if hasattr(t, "number") else pdfout.plain(t)) for k, t in blocks]
    title = pdfout.plain(title)
    # addendum-1 item 7: the first paragraph is the header line only when it is short; a long intro is a normal wrapped paragraph
    # (it used to be cut at 110 characters and still ran past the right margin)
    sub = next((t for k, t in blocks if k == "p"), "")
    if len(sub) > 110 or pdfout._w(sub, 10.5) > 2 * (pdfout.W - 2 * pdfout.M): sub = ""
    d = pdfout.Doc(next((t for k, t in blocks if k == "h1"), title)[:160], sub, _brand_label())
    lis = []
    def flush():
        if lis: d.bullets(list(lis)); lis.clear()
    first_p = True
    for k, t in blocks:
        if k in ("li", "check", "checked"):
            marker = getattr(t, "number", "") or {"check": "[ ]", "checked": "[x]"}.get(k)
            indent = getattr(t, "indent", 0)
            if marker or indent:
                flush()
                d.p((marker or "•") + " " + t, indent=indent * 5)
            else:
                lis.append(str(t))
            continue
        flush()
        if k == "h1": continue
        if k == "h2": d.h(t)
        elif k == "note": d.note(t)
        elif k == "table": d.grid(*t)
        elif k == "code": d.code(t)
        elif k == "p":
            if first_p and t[:110] == sub: first_p = False; continue
            d.p(t)
    flush()
    if cta:
        from . import cta_dest
        d.cta("Book a call", cta_dest.pdf_uri())
    return d.bytes()

def doc_bytes(m, name, fmt):
    if name not in {n for n, _ in DOCS} or fmt not in ("docx", "pdf"): raise KeyError(name)
    bl = _blocks(m, name)
    return docx_bytes(bl, m["title"]) if fmt == "docx" else pdf_bytes(bl, m["title"])

# ---------------- the bundle ----------------
def files(m):
    """[(path, bytes)] for the whole kit, manifest last."""
    nm = names(m); out = [(nm[p], page_html(m, p).encode()) for p in m["pages"]]
    out += [("assets/kit.js", KIT_JS.encode()), ("assets/config.js", CONFIG_JS.encode())]
    for n, _ in DOCS:
        out += [(f"docs/{n}.docx", doc_bytes(m, n, "docx")), (f"docs/{n}.pdf", doc_bytes(m, n, "pdf"))]
    lab = {p: sites.page_label(m, p) for p in m["pages"]}
    readme = [f"# {m['title']}", "", ("**Note:** this copy was built from your business profile. Edit it anytime, before or after it goes live.\n" if _fallback(m) else ""),
              f"Built with {_platform()} in your workspace. The pages carry your business name, not ours. Nothing here has been published, emailed or sent anywhere.", "", "## Pages", ""]
    readme += [f"- `{nm[p]}`: {lab[p]}" for p in m["pages"]]
    readme += ["", "## Use it", "", "1. Open `index.html` in a browser to click through every page (works offline).",
               "2. Forms: paste your form endpoint (Zapier / Make / CRM webhook) into `assets/config.js`. Until then entries stay in the visitor's browser and they move to the next page.",
               "3. Publish: drag the whole folder onto Netlify Drop, or upload it to your host. Or use the live link in your workspace, where entries land in your Leads.",
               "", "## Docs", "", "- `docs/copy-doc` (.docx / .pdf): " + ("how to use and embed the tool" if m.get("kind") == "tool" else "every line of copy, page by page, plus the full build document"),
               "- `docs/launch-plan` (.docx / .pdf): the launch steps and the method behind them", "- `docs/launch-checklist` (.docx / .pdf): tick-box checklist", "",
               "`manifest.json` lists every file with its SHA-256 so you can check nothing was changed."]
    out.append(("README.md", "\n".join(readme).encode()))
    man = {"title": m["title"], "kind": m.get("tool") and f"tool:{m['tool']}" or m["kind"], "slug": m["slug"], "built": m.get("created"), "exported": time.time(),
           "version": len(m.get("versions") or []) + 1, "fallback": _fallback(m), "pages": [{"key": p, "label": lab[p], "file": nm[p]} for p in m["pages"]],
           "files": [{"path": p, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()} for p, b in out]}
    out.append(("manifest.json", json.dumps(man, indent=2).encode()))
    return out

def zip_bytes(m, *, legacy=False):
    root = (re.sub(r"[^a-z0-9]+", "-", m["title"].lower()).strip("-")[:50] or "build")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p, b in files(m):
            z.writestr(f"{root}/{p}", b)
            if legacy and p == "docs/launch-plan.pdf":
                z.writestr(f"{root}/docs/launch-sop.pdf", b)
    return buf.getvalue()

def summary(m):
    """The kit block added to sites.public()."""
    s = m["slug"]; base = f"/api/assistant/sites/{s}"
    login = False
    if m.get("kind") == "tool":
        try:
            from . import app_logins; login = app_logins.on(m)
        except Exception: login = False
    return {"preview": None if login else f"/p/{tok_for(s)}/", "zip": f"{base}/launch-kit.zip", "fallback": _fallback(m),
            "files": [names(m)[p] for p in m["pages"]] + ["assets/kit.js", "assets/config.js", "README.md", "manifest.json"],
            "docs": [{"key": n, "label": lab, "docx": f"{base}/doc/{n}.docx", "pdf": f"{base}/doc/{n}.pdf"} for n, lab in (TOOL_DOCS if m.get("kind") == "tool" else DOCS)]}

# ---------------- routes ----------------
def _fn(m): return re.sub(r"[^a-z0-9]+", "-", m["title"].lower()).strip("-")[:50] or "build"

@router.get("/api/mbang/sites/{slug}/kit.zip")
def legacy_kit(slug: str, u=Depends(R("mbang"))):
    from . import member_face
    return _kit_zip(slug, u, legacy=u.get("role") == "owner" and not member_face.for_member(u))


@router.get("/api/mbang/sites/{slug}/launch-kit.zip")
def kit_zip(slug: str, u=Depends(R("mbang"))):
    return _kit_zip(slug, u)


def _kit_zip(slug, u, legacy=False):
    m = sites._own(slug, u)
    if m.get("kind") == "vslf":   # NEW candidate (1b crawl): a VSL funnel has its own pack (/api/mbang/vslfunnel/{slug}/download.zip); this route 500'd
        raise HTTPException(404, "This funnel has its own download on its card.")
    return Response(zip_bytes(m, legacy=legacy), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{_fn(m)}-build-pack.zip"', "Cache-Control": "no-store"})

@router.get("/api/mbang/sites/{slug}/doc/{name}")
def kit_doc(slug: str, name: str, u=Depends(R("mbang"))):
    m = sites._own(slug, u)
    mm = re.fullmatch(r"([a-z-]+)\.(docx|pdf)", name or "")
    if not mm: raise HTTPException(404, "not found")
    key = "launch-plan" if mm.group(1) == "launch-sop" else mm.group(1)
    try: b = doc_bytes(m, key, mm.group(2))
    except KeyError: raise HTTPException(404, "not found")
    mt = "application/pdf" if mm.group(2) == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return Response(b, media_type=mt, headers={"Content-Disposition": f'attachment; filename="{_fn(m)}-{key}.{mm.group(2)}"', "Cache-Control": "no-store"})

def _live_meta(slug):
    m = sites._meta(slug)
    if m.get("archived"): raise HTTPException(404, "Not found")
    return m

async def serve(tok, rel, request: Request):
    """/p/k<slug>/<file>: the kit's pages, live. Fix 13 Nov (P2): never a 500. A page that fails to render is logged (errors.jsonl,
    with a ref) and the visitor gets an honest 200 page, noindex."""
    try: return await _serve(tok, rel, request)
    except HTTPException as he:
        if he.status_code != 404: raise
        # fix prompt v2 P2: a missing, offline or private kit gets one honest noindex page (the same words for all three, so nothing can
        # be enumerated), never a bare 404 shell
        return HTMLResponse("<!doctype html><html><head><meta charset=utf-8><meta name=robots content=\"noindex, nofollow\"><title>Not available</title></head>"
                            "<body style='font-family:system-ui;padding:40px;max-width:640px'><h1 style='font-size:20px'>This page isn't available</h1>"
                            "<p>It may have been taken offline, still be a private draft, or the link may be wrong. If it's yours, sign in and open it "
                            "from your Library.</p></body></html>", status_code=404, headers={"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "no-store"})
    except Exception as exc:
        import json as _j, secrets as _s, traceback as _tb
        ref = _s.token_hex(4)
        try:
            from . import config as _c
            fr = _tb.extract_tb(exc.__traceback__)[-1:] if exc.__traceback__ else []
            p = _c.DATA_DIR / "logs" / "errors.jsonl"; p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "a") as f:
                f.write(_j.dumps({"ts": time.time(), "ref": ref, "method": request.method, "path": request.url.path[:200], "who": "kit-preview",
                                  "type": type(exc).__name__, "msg": str(exc)[:300], "at": f"{fr[0].filename.rsplit('/', 1)[-1].rsplit(chr(92), 1)[-1]}:{fr[0].lineno}" if fr else ""}) + "\n")
        except Exception: pass
        return HTMLResponse("<!doctype html><html><head><meta charset=utf-8><meta name=robots content=noindex><title>Preview</title></head>"
                            "<body style='font-family:system-ui;padding:40px;max-width:640px'><p>This preview couldn't be shown just now. "
                            f"Its owner can rebuild or republish it from the Sites page. (ref {ref})</p></body></html>",
                            status_code=200, headers={"X-Robots-Tag": "noindex"})

async def _serve(tok, rel, request: Request):
    slug = TOK_RX.match(tok).group(1)
    m = _live_meta(slug); sites.draft_gate(m, request)   # launch v2 CP-01: kit previews of a draft need the owner's login
    if m.get("kind") == "tool":
        from . import app_logins
        if app_logins.on(m): return RedirectResponse(f"/s/{slug}/", status_code=303)   # a sign-in app is only ever served behind its login
    rel = (rel or "").strip("/") or "index.html"
    if request.method == "POST" and rel == "submit": return await _submit(m, request)
    if request.method not in ("GET", "HEAD"): raise HTTPException(405, "method not allowed")
    hdr = dict(sites._HDR)
    if m.get("kind") == "tool":
        from . import tools_builder
        hdr["Content-Security-Policy"] = tools_builder.TOOL_CSP
    else: hdr["Content-Security-Policy"] = hdr["Content-Security-Policy"].replace("form-action 'self'", "form-action 'self'")
    if rel == "assets/kit.js": return Response(KIT_JS, media_type="text/javascript", headers=hdr)
    if rel == "assets/config.js": return Response(CONFIG_JS, media_type="text/javascript", headers=hdr)
    inv = {v: k for k, v in names(m).items()}
    if rel.endswith("/index.html"): rel = "index.html"
    page = inv.get(rel) or inv.get(rel + ".html")
    if not page: raise HTTPException(404, "Not found")
    return HTMLResponse(page_html(m, page, live=True), headers=hdr)

async def _submit(m, request):
    r = await sites.site_submit(m["slug"], request)
    loc = r.headers.get("location", "")
    mm = re.match(rf"^/s/{m['slug']}/([a-z]+)(\?.*)?$", loc)
    if mm and mm.group(1) in names(m):
        return RedirectResponse(f"/p/{tok_for(m['slug'])}/{names(m)[mm.group(1)]}{mm.group(2) or ''}", status_code=303)
    return r
