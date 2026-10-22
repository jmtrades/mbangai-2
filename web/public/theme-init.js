// Applies the saved/OS colour theme before first paint (no flash). External file so the CSP needs no inline script.
try{var t=localStorage.getItem("theme")||"system";if(t==="dark"||(t==="system"&&matchMedia("(prefers-color-scheme: dark)").matches))document.documentElement.classList.add("dark")}catch(e){}
