from . import output_dir
from urllib.parse import urlsplit
import json, os
from playwright.sync_api import sync_playwright, expect

root = output_dir
page_url = os.environ["DEMO_ORIGIN"] + "/preview/"
header = """<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1.0" />
<script type="module">import { injectIntoGlobalHook } from "/preview/@react-refresh"; injectIntoGlobalHook(window); window.$RefreshReg$=()=>{}; window.$RefreshSig$=()=>x=>x;</script>
<script type="module" src="/preview/@vite/client"></script></head><body><main id="root"></main></body></html>"""


def run(p, width):
    counts = []
    errors = []
    patches = []
    b = p.chromium.launch(args=["--disable-dev-shm-usage"])
    ctx = b.new_context(
        viewport={"width": width, "height": 844 if width == 390 else 980}
    )
    tab = ctx.new_page()
    tab.set_default_timeout(9000)
    tab.on("pageerror", lambda e: errors.append(str(e)[:105]))

    def handle(r):
        path = urlsplit(r.request.url).path
        if path == "/preview/demo":
            return r.fulfill(content_type="text/html", body=header)
        if not r.request.url.startswith(os.environ["DEMO_ORIGIN"] + "/"):
            return r.abort()
        if not path.startswith("/api/"):
            return r.continue_()
        if r.request.method == "PATCH":
            patches.append(path)
        data = {
            "brand": {
                "kit": {"colours": {}, "fonts": {}, "tone": ""},
                "limits": dict(image_mb=10, file_mb=10, max_files=25),
                "assets": [],
                "roles": [],
                "vibes": [],
            },
            "clients": {"clients": []},
            "profile": {"filled": 3, "total": 5, "data": {}},
            "kb": [],
            "connectors": [],
            "ai-health": {"llm": "available", "ai": {"label": "Available"}},
            "deliverables": {"items": []},
            "autonomy": {"defaults": False, "credits_cap": 5},
        }
        return r.fulfill(json=data.get(path.split("/")[-1], {}))

    tab.route("**/*", handle)
    tab.goto(page_url + "demo")
    tab.evaluate("""async () => {
      const path='/preview/node_modules/.vite/deps/'
      const [mod] = await Promise.all([import('/preview/src/components/agent.tsx'),import('/preview/src/index.css')])
      const reactUrl=performance.getEntriesByType("resource").map(x=>x.name).find(x=>x.includes('/deps/react.js?'))
      const R=window.R=(await import(reactUrl??path+'react.js')).default
      const {default:DOM}=await import(path+'react-dom_client.js'+(reactUrl?.slice(reactUrl.indexOf('?'))??''))
      const root=window.root=DOM.createRoot(document.querySelector('main'))
      const {ThreadItem,CopyBtn}=await import('/preview/src/components/AgentPlus.tsx')
      const {ActionNotice}=await import('/preview/src/components/ActionNotice.tsx')
      const {LiveBar}=await import('/preview/src/components/SiteCard.tsx')
      const el=R.createElement
      Object.defineProperty(navigator,"clipboard",{configurable:true,value:{writeText:async()=>{throw new Error("denied")}}})
      function Demo(){
        const [t,set]=R.useState({id:1,title:"Demo cup store",status:"idle"})
        return el('div',{},el(ActionNotice),el('h1',{},t.title),el(ThreadItem,{t,active:true,ago:'now',onOpen(){},onChanged:title=>set({...t,title}),onDeleted(){},folders:[]}),el(LiveBar,{url:'/demo',live:false,kind:'tool'}),el(CopyBtn,{text:'Demo'}),el(mod.Md,{text:'   ### Ad ideas\\n\\n1. *One*\\n2. '+String.fromCharCode(96)+'two'+String.fromCharCode(96)+'\\n\\n'+String.fromCharCode(96).repeat(3)+'js\\nlet x = 4;\\n'+String.fromCharCode(96).repeat(3)}))
      }
      root.render(el(Demo))
    }""")
    try:
        assert tab.evaluate("""async () => {
            const {assistantProse,draftText} = await import('/preview/src/lib/scrub.ts')
            return assistantProse('[OpenAI website](https://openai.com)')==='[the service website](https://openai.com)' &&
                draftText('_Built-in version (no AI used, no credits)._ Facts','Built-in version (no AI used, no credits)')==='Facts'
        }""")
        counts.append("neutral_labels_working_destinations")
        for query in ["h3", "ol li em", "ol li code", "pre code"]:
            expect(tab.locator(query).first).to_be_visible()
            counts.append(query)
        expect(tab.get_by_text("Your tool is in preview")).to_be_visible()
        counts.append("preview")
        tab.get_by_role("button", name="Copy", exact=True).click()
        expect(tab.get_by_role("alert")).to_contain_text("Couldn't copy")
        counts.append("copy_denied")
        tab.get_by_role("button", name="Demo cup store", exact=True).dblclick()
        tab.locator("input").first.fill("Demo ceramic cups")
        tab.locator("input").first.press("Enter")
        expect(tab.locator("h1")).to_have_text("Demo ceramic cups")
        expect(tab.get_by_role("button", name="Demo ceramic cups")).to_be_visible()
        assert len(patches) == 1
        counts.append("rename_once")
        tab.screenshot(path=root / f"components-{width}.png")
        for view in ["BrandKit", "OwnerWorkspace"]:
            tab.evaluate(
                """async view=>{const mod=await import('/preview/src/views/'+view+'.tsx')
            root.render(R.createElement(mod.default??mod.OwnerSetup,{me:{},go(){}}))}""",
                view,
            )
            if view == "BrandKit":
                field = tab.get_by_placeholder("#000000").first
                field.fill("not-a-colour")
                expect(field).to_have_attribute("aria-invalid", "true")
                expect(
                    tab.get_by_text("Enter a colour such as #1D385A.")
                ).to_be_visible()
                counts.append("bad_colour")
            else:
                expect(tab.get_by_text("3 of 7 done")).to_be_visible()
                counts.append("setup_count")
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            tab.screenshot(path=root / f"{view}-{width}.png")
        assert not errors
    finally:
        print(width, counts, len(errors), flush=True)
        b.close()
    return counts


if __name__ == "__main__":
    with sync_playwright() as p:
        data = {w: run(p, w) for w in (390, 1440)}
    (root / "ui.json").write_text(json.dumps(data))
