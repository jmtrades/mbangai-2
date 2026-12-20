// Public door, before first paint: on any screen other than the landing (sign-in, sign-up, links with a token), mark <html class="door-app"> so the
// prerendered landing stays hidden until that screen renders. An external file, not inline: the site CSP is script-src 'self' (15 Nov fix:
// the inline copy was blocked, so /#/signup hydrated the landing markup as the sign-up screen and React logged #418/#423/#425).
(function () {
  var root = document.documentElement;
  var key = (location.hash.replace(/^#\/?/, "").split("?")[0] || "").toLowerCase();
  var entry = /^(signin|signup|join|reset|verify|request|terms|privacy|login|sign-in|register|invite|forgot|waitlist|signup\/verify|reset\/verify|auth\/reset\/verify)$/.test(key);
  if (!entry && !/[?&](token|invite|join)=/.test(location.search + location.hash)) return;
  root.classList.add("door-app");
  // DOMContentLoaded waits for module scripts. This timer must work even if the module never loads.
  window.setTimeout(function recover() {
    if (!root.classList.contains("door-app")) return;
    var box = document.getElementById("door-start");
    if (!box) {
      if (document.readyState === "loading") window.setTimeout(recover, 500);
      return;
    }
    box.querySelector("p").textContent = "This page is taking longer than usual. Check your connection or reload to try again.";
    var button = box.querySelector("button");
    button.hidden = false;
    button.addEventListener("click", function () {
      if (root.classList.contains("door-app")) window.location.reload();
    });
  }, 8000);
})();
