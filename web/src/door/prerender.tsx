// Build-time only (scripts/prerender-door.mjs): renders the public landing to HTML so door.html paints the page before JavaScript.
// Never shipped to visitors; the client hydrates the same markup (src/door/main.tsx).
import { renderToString } from "react-dom/server";
import { Door } from "./Door";
export const render = () => renderToString(<Door />);
