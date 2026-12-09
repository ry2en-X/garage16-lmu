// main.js — the website's entry point (index.html loads only this): starts the router
// (core/router.js), which draws the page for the address and loads every page module on demand.
//
// V1.0.5: the German texts (core/i18n/de.js) are loaded here, BEFORE the router and its modules are
// (they call t() while loading) — only for German visitors; English never fetches the file.
import { getLanguage, initLanguage } from "./core/i18n.js";

if (getLanguage() === "de" && typeof document !== "undefined") {
  // fetch the router's modules while the German texts come in (they are only run afterwards)
  const preload = document.createElement("link");
  preload.rel = "modulepreload";
  preload.href = new URL("./core/router.js", import.meta.url).href;
  document.head.appendChild(preload);
}
await initLanguage();
const { startRouter } = await import("./core/router.js");
startRouter();
