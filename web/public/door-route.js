// Public door, before first paint: on any screen other than the landing (sign-in, sign-up, links with a token), mark <html class="door-app"> so the
// prerendered landing stays hidden until that screen renders. An external file, not inline: the site CSP is script-src 'self' (15 Nov fix:
// the inline copy was blocked, so /#/signup hydrated the landing markup as the sign-up screen and React logged #418/#423/#425).
(function(){var k=(location.hash.replace(/^#\/?/,"").split("?")[0]||"").toLowerCase();if(/^(signin|signup|join|reset|verify|request|terms|privacy|login|sign-in|register|invite|forgot|waitlist|signup\/verify|reset\/verify|auth\/reset\/verify)$/.test(k)||/[?&](token|invite|join)=/.test(location.search+location.hash))document.documentElement.className+=" door-app"})()
