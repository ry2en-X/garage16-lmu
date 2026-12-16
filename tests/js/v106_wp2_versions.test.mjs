// V1.0.6 WP-2 — admin driver list: client version per driver and per PC (state in words and colour class),
// filter "only outdated", lock-out summary; a failing summary never hides the list. jsdom + mocked API.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="root"></div></body>`, { url: "http://localhost/admin", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.history = dom.window.history;
globalThis.location = dom.window.location;
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");

const { versionLabel, versionTag, isOutdated, driverVersionLines, lockoutSummary } = await import("../../web/js/pages/admin_versions.js");

// words, not colour alone
assert.equal(versionLabel("1.0.10", "current"), "1.0.10 · up to date");
assert.equal(versionLabel("1.0.9", "behind"), "1.0.9 · outdated");
assert.equal(versionLabel("1.0.1", "below_min"), "1.0.1 · below minimum");
assert.equal(versionLabel(null, "unknown"), "unknown");
assert.ok(versionTag("1.0.9", "behind").className.includes("tag--version-behind"));
assert.ok(versionTag("1.0.1", "below_min").className.includes("tag--version-min"));
assert.ok(versionTag("1.0.10", "current").className.includes("tag--valid"));
assert.ok(!versionTag(null, "unknown").className.includes("version-"));
assert.equal(isOutdated({ version_status: "behind" }), true);
assert.equal(isOutdated({ version_status: "below_min" }), true);
assert.equal(isOutdated({ version_status: "current" }), false);
assert.equal(isOutdated({ version_status: "unknown" }), false);

const lines = driverVersionLines({ client_version: null, version_status: "unknown", last_upload_at: null, devices: [] });
assert.equal(lines.length, 1);
assert.ok(lines[0].textContent.includes("none yet"));
const withPcs = driverVersionLines({ client_version: "1.0.9", version_status: "behind", last_upload_at: "2026-12-01T10:00:00", devices: [
  { name: "SIM-RIG", client_version: "1.0.10", version_status: "current", last_upload_at: "2026-12-01T10:00:00", last_used_at: "2026-12-02T10:00:00" },
  { name: "Laptop", client_version: null, version_status: "unknown", last_upload_at: null, last_used_at: null },
] });
assert.equal(withPcs.length, 2);
const text = withPcs[1].textContent;
assert.ok(text.includes("SIM-RIG") && text.includes("1.0.10 · up to date") && text.includes("last seen") && text.includes("Laptop"));
assert.equal(lockoutSummary(null), null);
const sum = lockoutSummary({ min_client_version: "1.0.2", latest_client_version: "1.0.10", locked_out_by_current_minimum: 1, locked_out_by_latest_as_minimum: 3, drivers_unknown: 2, drivers_total: 9 });
assert.ok(sum.textContent.includes("Current minimum 1.0.2: 1 driver(s)") && sum.textContent.includes("Latest version 1.0.10 as minimum: 3") && sum.textContent.includes("unknown: 2 of 9"));

// the page
const DRIVERS = [
  { driver_id: 1, display_name: "Neu", is_locked: false, total_laps: 4, llm_access: false, client_version: "1.0.10", version_status: "current", last_upload_at: "2026-12-01T10:00:00", devices: [] },
  { driver_id: 2, display_name: "Alt", is_locked: false, total_laps: 2, llm_access: false, client_version: "1.0.1", version_status: "below_min", last_upload_at: "2026-11-01T10:00:00",
    devices: [{ name: "Laptop", client_version: "1.0.1", version_status: "below_min", last_upload_at: "2026-11-01T10:00:00", last_used_at: "2026-11-02T10:00:00" }] },
];
let summaryFails = false;
const calls = [];
globalThis.fetch = async (url) => {
  const u = new URL(url, "http://localhost");
  calls.push(u.pathname + u.search);
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: "x", json: async () => body, text: async () => JSON.stringify(body) });
  if (u.pathname === "/api/v1/admin/reports") return json([]);
  if (u.pathname === "/api/v1/admin/drivers") return json(u.searchParams.get("outdated") === "true" ? DRIVERS.filter((d) => d.version_status !== "current") : DRIVERS);
  if (u.pathname === "/api/v1/admin/client-versions") return summaryFails ? json({ detail: "x" }, 500)
    : json({ min_client_version: "1.0.2", latest_client_version: "1.0.10", locked_out_by_current_minimum: 1, locked_out_by_latest_as_minimum: 1, drivers_unknown: 0, drivers_total: 2 });
  return json({}, 404);
};
dom.window.sessionStorage.setItem("lmu_garage_admin_token", "tok");
const { renderAdmin } = await import("../../web/js/pages/admin.js");
const root = document.getElementById("root");
await renderAdmin(root);
root.querySelector('[data-tab="Drivers"]').click();
const settle = () => new Promise((r) => setTimeout(r, 60));
await settle();
let page = root.textContent;
assert.ok(page.includes("Neu") && page.includes("Alt"));
assert.ok(page.includes("1.0.10 · up to date") && page.includes("1.0.1 · below minimum"), page.slice(0, 400));
assert.ok(page.includes("Laptop") && page.includes("Current minimum 1.0.2: 1 driver(s) locked out."));
assert.ok(root.querySelector(".tag--version-min"));

// filter "only outdated"
const box = root.querySelector("#adminDriverOutdated");
box.checked = true;
box.dispatchEvent(new dom.window.Event("change"));
await settle();
page = root.textContent;
assert.ok(!page.includes("Neu") && page.includes("Alt"));
assert.ok(calls.some((c) => c.includes("/admin/drivers") && c.includes("outdated=true")));

// a failing summary never hides the list
summaryFails = true;
box.checked = false;
box.dispatchEvent(new dom.window.Event("change"));
await settle();
page = root.textContent;
assert.ok(page.includes("Neu") && page.includes("Alt") && !page.includes("locked out."));
console.log("V106_WP2_VERSIONS-OK");
