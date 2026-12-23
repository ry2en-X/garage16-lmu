// theme_boot.js — dark or light, decided before anything is painted (V1.0.7). A plain script in <head>, before the
// stylesheet: as a module it would run too late and a light page would flash dark first.
// The choice ("dark" | "light" | "auto") is made in the menu (js/core/theme.js) and kept in this browser; without one
// the website stays dark. It holds until the page is loaded again, because charts are drawn in its colours.
(function () {
  var choice = null;
  try { choice = localStorage.getItem("garage16_theme"); } catch (e) { /* storage is blocked: dark */ }
  var light = choice === "light"
    || (choice === "auto" && typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: light)").matches);
  if (!light) return;
  document.documentElement.setAttribute("data-theme", "light");
  document.querySelectorAll('meta[name="theme-color"]').forEach(function (m) { m.setAttribute("content", "#F1F3F4"); });
})();
