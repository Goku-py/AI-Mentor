/* Runs before first paint. Kept external so the production CSP can stay
   script-src 'self' without hashes or 'unsafe-inline'. */
try {
  if (localStorage.getItem("darkMode") === "false") {
    document.documentElement.classList.add("light-mode");
  }
} catch (e) {
  /* private mode / storage blocked: keep the dark default */
}
