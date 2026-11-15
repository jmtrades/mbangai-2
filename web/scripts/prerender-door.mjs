// Landing v2 (15 Nov 2026): after `vite build` and `vite build --ssr src/door/prerender.tsx --outDir dist-ssr`, put the rendered
// landing into dist/door.html (between the prerender markers), preload the one Latin font file the door uses, and delete dist-ssr.
// The served page then shows the headline without waiting for JavaScript; src/door/main.tsx hydrates it.
import { readFileSync, writeFileSync, readdirSync, rmSync, existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
const web = fileURLToPath(new URL("..", import.meta.url));
const ssrDir = join(web, "dist-ssr"), doorHtml = join(web, "dist", "door.html");
const entry = readdirSync(ssrDir).find((f) => /^prerender\.m?js$/.test(f));
if (!entry) { console.error("prerender-door: dist-ssr/prerender.js missing"); process.exit(1); }
const { render } = await import(pathToFileURL(join(ssrDir, entry)).href);
const html = render();
if (!/<h1[\s>]/.test(html)) { console.error("prerender-door: the rendered landing has no h1"); process.exit(1); }
let page = readFileSync(doorHtml, "utf8");
const rx = /<div id="root">\s*<!--prerender-->[\s\S]*?<!--\/prerender-->\s*<\/div>/;
if (!rx.test(page)) { console.error("prerender-door: prerender markers missing from door.html"); process.exit(1); }
page = page.replace(rx, () => `<div id="root" data-prerendered="home">${html}</div>`);
const font = readdirSync(join(web, "dist", "assets")).find((f) => /^geist-latin-wght-normal-[\w-]+\.woff2$/.test(f));
if (font && !page.includes(font)) page = page.replace("</title>", `</title>\n    <link rel="preload" href="/preview/assets/${font}" as="font" type="font/woff2" crossorigin />`);
writeFileSync(doorHtml, page);
if (existsSync(ssrDir)) rmSync(ssrDir, { recursive: true, force: true });
console.log(`prerender-door: landing prerendered (${Math.round(html.length / 1024)} KB)${font ? ", font preloaded" : ""}`);
