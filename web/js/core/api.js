// api.js — thin wrapper around the LMU Garage backend (server/api/v1/*).
//
// The API base URL comes from window.GARAGE16_API_BASE_URL, set by
// config.js (loaded before this module — see index.html). Two cases:
//   - Not set at all (config.js missing, e.g. running api.js directly
//     without the rest of the page during dev): falls back to
//     http://localhost:8000, the local dev server.
//   - Explicitly set (including to "" for same-origin deployments, where
//     Caddy serves both the web/ files and the API on one domain via
//     path-based routing — see docker/Caddyfile): that value is used
//     as-is. `""` must NOT fall through to the dev default here — a
//     naive `window.X || default` would treat an intentional empty
//     string the same as "unset", which is exactly wrong for the
//     same-origin production case.
import { ADMIN_SESSION } from "./admin_store.js";
import { store } from "./state.js";

import { t } from "./i18n.js";
import { telemetryErrorText } from "./lap_mark.js";
// GARAGE16_API_BASE_URL; config.js files of older deployments still set GARAGE16_API_BASE_URL
const configured = typeof window.GARAGE16_API_BASE_URL === "string" ? window.GARAGE16_API_BASE_URL : window.GARAGE16_API_BASE_URL;
export const API_BASE_URL = typeof configured === "string" ? configured : "http://localhost:8000";

// V1.0.5 WP-H: a file of web/ under the release folder this page was loaded from (/v/<version>/...),
// which is cached for a year. The folder is read from the page's own config.js <script>; without one
// (tests, a page drawn on its own) the plain path is returned.
export function assetUrl(path) {
  const clean = String(path).replace(/^\/+/, "");
  if (typeof document !== "undefined") {
    for (const node of document.querySelectorAll("script[src]")) {
      const found = /^(?:https?:\/\/[^/]+)?(\/v\/[^/]+)\//.exec(node.getAttribute("src") || "");
      if (found) return `${found[1]}/${clean}`;
    }
  }
  return `/${clean}`;
}

class ApiError extends Error {
  constructor(message, status, { code, lapId } = {}) {
    super(message);
    this.status = status;
    // V1.1: which recording cannot be used, and why (server/analysis/lap_access.py)
    this.code = code || null;
    this.lapId = lapId || null;
  }
}

// V1.2.1: what went wrong on the server's side, in the visitor's words. The server's own texts for these are English
// and for its operator, a gateway in between only says "Bad Gateway". null: the server's text says it better.
function failureText(status, code, requestId) {
  if (code === "MAINTENANCE") return t("A backup is running on the server. Please try again in a few minutes.");
  if (code === "BUSY") return t("The server is busy right now. Please try again in a moment.");
  if (status === 429) return t("Too many requests in a short time. Please wait a moment and try again.");
  if (code) return null;
  if (status === 502 || status === 503 || status === 504 || status >= 520) return t("The server is not available right now. Please try again in a few minutes.");
  if (status >= 500) {
    return requestId ? t("Something went wrong on the server. Please try again. If it stays like this, tell the admin this number: {0}", [requestId])
      : t("Something went wrong on the server. Please try again.");
  }
  return null;
}

function queryString(params) {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params || {})) {
    if (Array.isArray(value)) value.forEach((v) => { if (v !== undefined && v !== null && v !== "") qs.append(key, v); });
    else if (value !== undefined && value !== null && value !== "") qs.append(key, value);
  }
  return qs.toString();
}

// V1.0.5 WP-H: GET cache. (1) Identical GETs running at the same time share ONE request (a page
// and the footer asking for the same thing). (2) Public catalog answers (/public/catalog/*: venues,
// class options, cars, ...) are kept for 60 s. (3) Any POST/PUT/PATCH/DELETE and every sign-out empty
// the cache; personal answers (auth: true) are shared while running only, never kept.
const CATALOG_TTL_MS = 60_000;
const PUBLIC_CATALOG = /\/api\/v1\/public\/(catalog\/|reference-times)/;
const inflight = new Map();   // key -> Promise of the parsed answer
const kept = new Map();       // key -> { at, data } (public catalog only)
let generation = 0;           // bumped by clearApiCache(): an answer from before it is not kept

export function clearApiCache() {
  generation += 1;
  inflight.clear();
  kept.clear();
}

// signing in or out: nothing personal may survive in the cache
store.subscribe(() => clearApiCache());

const copy = (data) => (data !== null && typeof data === "object" && typeof structuredClone === "function" ? structuredClone(data) : data);

function cacheKey(url, auth) {
  if (!auth) return `P ${url}`;
  const session = store.getSession();
  return `A ${session?.authToken ? `t:${session.authToken}` : `c:${session?.driverId ?? ""}`} ${url}`;
}

async function request(path, options = {}) {
  const { method = "GET", params, auth = false, adminToken } = options;
  if (method !== "GET") {
    // a change: whatever was read before may be stale now
    clearApiCache();
    try {
      return await send(path, options);
    } finally {
      clearApiCache();
    }
  }
  if (adminToken) return send(path, options);   // admin reads: always fresh
  let url = path;
  if (params) {
    const qs = queryString(params);
    if (qs) url += `?${qs}`;
  }
  const key = cacheKey(url, auth);
  const isCatalog = !auth && PUBLIC_CATALOG.test(path);
  if (isCatalog) {
    const hit = kept.get(key);
    if (hit && Date.now() - hit.at < CATALOG_TTL_MS) return copy(hit.data);
    kept.delete(key);
  }
  let running = inflight.get(key);
  if (!running) {
    const started = generation;
    running = send(path, options).then((data) => {
      if (isCatalog && started === generation) kept.set(key, { at: Date.now(), data });
      return data;
    });
    inflight.set(key, running);
    const forget = () => { if (inflight.get(key) === running) inflight.delete(key); };
    running.then(forget, forget);
  }
  return running.then(copy);
}

// V1.2.1.1: requests of the lap analysis also go out without a sign-in: the server answers a visitor for the two laps of the
// sample analysis (server/analysis/sample.py) and refuses every other lap
const OR_GUEST = "or guest";

async function send(path, { method = "GET", params, body, auth = false, adminToken, headers: extraHeaders, ownUnauthorized } = {}) {
  let url = `${API_BASE_URL}${path}`;
  if (params) {
    const qs = queryString(params);
    if (qs) url += `?${qs}`;
  }

  const headers = { "Content-Type": "application/json", ...extraHeaders };
  if (auth) {
    const session = store.getSession();
    if (session?.authToken) {
      // Legacy path: a pasted-in desktop-client auth_token driving the
      // web app directly (see state.js). Explicit header, as before.
      headers.Authorization = `Bearer ${session.authToken}`;
    } else if (!session?.viaCookie && auth !== OR_GUEST) {
      // Neither a bearer token nor a cookie session — genuinely signed out.
      throw new ApiError(t("Not signed in."), 401);
    }
    // else: cookie session — no header to add, the browser
    // attaches the HttpOnly session cookie automatically as long as
    // `credentials: "include"` is set below.
  }
  if (adminToken === ADMIN_SESSION) {
    headers["X-Admin-Session"] = "1";      // V1.2.1.1: an appointed admin; his browser session says who he is
  } else if (adminToken) {
    // V0.7.2 admin UI: a completely separate credential domain from
    // driver auth (see server/api/v1/admin.py) — never mixed with the
    // Authorization header/cookie above, and never causes
    // store.signOut() below (that would sign out this browser's driver
    // session, which has nothing to do with the admin token being wrong).
    headers["X-Admin-Token"] = adminToken;
  }

  let res;
  try {
    res = await fetch(url, {
      method,
      headers,
      credentials: "include",
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (err) {
    console.warn(`Garage16: no answer from ${API_BASE_URL || "this site"} (${err.message})`);      // for whoever runs the server
    throw new ApiError(t("The server cannot be reached. Please check your connection and try again."), 0);
  }

  // A wrong password is a 401, too, and ends no session. ownUnauthorized: true = no 401 of this request is about the
  // session (signing in); "wrong_password" = that answer is not, any other 401 is.
  let answer;
  if (res.status === 401 && ownUnauthorized) answer = (await res.json().catch(() => null)) || {};
  const mine = answer && (ownUnauthorized === true || answer.code === ownUnauthorized);
  if (res.status === 401 && !adminToken && !mine) {
    clearApiCache();
    store.signOut();
    throw new ApiError(t("Session expired — sign in again."), 401);
  }

  if (!res.ok) {
    let detail = "";
    let extra = {};
    let requestId = (res.headers && res.headers.get && res.headers.get("X-Request-ID")) || "";
    try {
      const data = answer || await res.json();
      detail = data.detail || detail;
      requestId = data.request_id || requestId;
      if (!data.code && detail && typeof detail.code === "string") extra.code = detail.code;
      extra = { code: typeof data.code === "string" ? data.code : extra.code || null, lapId: data.lap_id };
      // FastAPI's validation errors are a list of {msg, ...}
      if (Array.isArray(detail)) detail = detail.map((d) => (d && d.msg) || String(d)).join("; ");
      // Some answers are {code, message} (maintenance, desktop sign-in rules)
      else if (detail && typeof detail === "object") detail = detail.message || detail.code || res.statusText;
    } catch {
      /* body wasn't JSON */
    }
    throw new ApiError(telemetryErrorText(extra.code) || failureText(res.status, extra.code, requestId) || detail || t("The request failed (error {0}).", [res.status]), res.status, extra);
  }

  if (res.status === 204) return null;
  return res.json();
}

// V1.0.5: driver profiles that came along with a /driver/<name> lookup (driverBySlug(..., "profile")),
// handed to the page's driverProfile() call once
const primedProfiles = new Map();

export const api = {
  registerDriver(displayName, registrationSecret) {
    // accounts.py takes display_name as a query param, not a JSON body.
    // registrationSecret is only required if the backend has
    // GARAGE16_REGISTRATION_SECRET set (see server/core/config.py) — omit it
    // otherwise.
    const headers = registrationSecret ? { "X-Registration-Secret": registrationSecret } : undefined;
    return request("/api/v1/accounts/register", {
      method: "POST",
      params: { display_name: displayName },
      headers,
    });
  },

  // V1.1.2: these three need the current password, or a sign-in in this browser a moment ago
  rotateToken(currentPassword) {
    return request("/api/v1/accounts/rotate-token", { method: "POST", auth: true, body: { current_password: currentPassword } });
  },

  rotateSecret(currentPassword) {
    return request("/api/v1/accounts/rotate-secret", { method: "POST", auth: true, body: { current_password: currentPassword } });
  },

  revokeSession() {
    return request("/api/v1/accounts/revoke", { method: "POST", auth: true });
  },

  // Self-service DSGVO/GDPR export (Art. 15/20) — server/api/v1/accounts.py
  // has had this endpoint since before V0.6.8; it was just never linked
  // from the UI until now.
  exportMyData() {
    return request("/api/v1/accounts/me/export", { auth: true });
  },

  // Self-service full account deletion (driver, laps, telemetry files,
  // team memberships, Discord link — see accounts.py's docstring for the
  // exact cascade). Same story as exportMyData: backend existed, UI didn't.
  deleteMyAccount(currentPassword) {
    return request("/api/v1/accounts/me", { method: "DELETE", auth: true, body: { current_password: currentPassword } });
  },

  // --- V0.6.9: email/password ---

  setPassword({ email, newPassword, currentPassword }) {
    return request("/api/v1/accounts/set-password", {
      method: "POST",
      auth: true,
      ownUnauthorized: "wrong_password",
      body: { email, new_password: newPassword, current_password: currentPassword || undefined },
    });
  },

  // The one-step sign-up form (name, email, password, terms, minimum age).
  // Answers {status: "check_email"} for every address (no hint whether it already had an
  // account) and does NOT sign the browser in — confirm the email, then sign in.
  // registrationSecret only if the server is not open.
  signup({ displayName, email, password, acceptTerms, confirmMinAge, registrationSecret }) {
    const headers = registrationSecret ? { "X-Registration-Secret": registrationSecret } : undefined;
    return request("/api/v1/accounts/signup", {
      method: "POST",
      headers,
      body: { display_name: displayName, email, password, accept_terms: !!acceptTerms, confirm_min_age: !!confirmMinAge },
    });
  },

  // Accept the current terms (accounts from before V1.0, or after the texts changed)
  acceptTerms() {
    return request("/api/v1/accounts/accept-terms", { method: "POST", auth: true, body: { accept_terms: true, confirm_min_age: true } });
  },

  // The PCs connected with this account (desktop client), and disconnecting one
  myDevices() {
    return request("/api/v1/accounts/devices", { auth: true });
  },

  revokeDevice(deviceId) {
    return request(`/api/v1/accounts/devices/${deviceId}`, { method: "DELETE", auth: true });
  },

  // V1.0.4: the LLM interface — may I, my keys (server/api/v1/llm.py)
  myLlm() {
    return request("/api/v1/accounts/llm", { auth: true });
  },

  createLlmKey(name) {
    return request("/api/v1/accounts/llm/keys", { method: "POST", auth: true, body: { name } });
  },

  revokeLlmKey(keyId) {
    return request(`/api/v1/accounts/llm/keys/${keyId}`, { method: "DELETE", auth: true });
  },

  // Operator details, minimum age and registration mode for the legal pages
  // Readable links — the driver / team a /driver/<name> or /team/<name> address names
  // V1.0.5: include="profile" brings the whole profile along — kept for the driver page's own call
  // (driverProfile below), so /driver/<name> needs one request instead of two in a row
  async driverBySlug(slug, include) {
    const found = await request(`/api/v1/public/drivers/by-slug/${encodeURIComponent(slug)}`, { params: { include } });
    if (found && found.profile) primedProfiles.set(String(found.driver_id), found.profile);
    return found;
  },

  teamBySlug(slug) {
    return request(`/api/v1/public/teams/by-slug/${encodeURIComponent(slug)}`);
  },

  legal() {
    return request("/api/v1/public/legal");
  },

  login(email, password) {
    return request("/api/v1/accounts/login", { method: "POST", ownUnauthorized: true, body: { email, password } });
  },

  // --- V1.1 C2: Google, Discord, Steam and the client's sign-in in the browser ---

  authProviders() {
    return request("/api/v1/auth/providers");
  },

  authPending() {
    return request("/api/v1/auth/pending");
  },

  authPendingSignup({ displayName, email, acceptTerms, confirmMinAge, registrationSecret }) {
    const headers = registrationSecret ? { "X-Registration-Secret": registrationSecret } : undefined;
    return request("/api/v1/auth/pending/signup", {
      method: "POST",
      headers,
      body: { display_name: displayName, email: email || undefined, accept_terms: !!acceptTerms, confirm_min_age: !!confirmMinAge },
    });
  },

  authPendingSendCode() {
    return request("/api/v1/auth/pending/send-code", { method: "POST", body: {} });
  },

  authPendingCode(code) {
    return request("/api/v1/auth/pending/code", { method: "POST", body: { code } });
  },

  authPendingLink() {
    return request("/api/v1/auth/pending/link", { method: "POST", auth: true, body: {} });
  },

  authPendingLeave() {
    return request("/api/v1/auth/pending", { method: "DELETE" });
  },

  identities() {
    return request("/api/v1/auth/identities", { auth: true });
  },

  linkProvider(provider, currentPassword) {
    return request(`/api/v1/auth/${encodeURIComponent(provider)}/link`, {
      method: "POST", auth: true, ownUnauthorized: "wrong_password", body: { current_password: currentPassword || undefined },
    });
  },

  unlinkProvider(provider, currentPassword) {
    return request(`/api/v1/auth/${encodeURIComponent(provider)}/link`, {
      method: "DELETE", auth: true, ownUnauthorized: "wrong_password", body: { current_password: currentPassword || undefined },
    });
  },

  reauthProvider(provider, returnTo) {
    return request(`/api/v1/auth/${encodeURIComponent(provider)}/reauth`, { method: "POST", auth: true, body: { return_to: returnTo } });
  },

  clientLookup(code) {
    return request("/api/v1/auth/client/lookup", { method: "POST", auth: true, body: { code } });
  },

  clientDecide(code, approve) {
    return request(`/api/v1/auth/client/${approve ? "approve" : "deny"}`, { method: "POST", auth: true, body: { code } });
  },

  // whoami() for a browser that came back from a service: it has the cookie, the store does not know it yet
  cookieWhoami() {
    return request("/api/v1/accounts/me");
  },

  logout() {
    return request("/api/v1/accounts/logout", { method: "POST" });
  },

  logoutAllDevices() {
    return request("/api/v1/accounts/logout-all", { method: "POST", auth: true });
  },

  mySessions() {
    return request("/api/v1/accounts/sessions", { auth: true });
  },

  revokeSessionById(sessionId) {
    return request(`/api/v1/accounts/sessions/${sessionId}`, { method: "DELETE", auth: true });
  },

  changePassword(currentPassword, newPassword) {
    return request("/api/v1/accounts/change-password", {
      method: "POST",
      auth: true,
      ownUnauthorized: "wrong_password",
      body: { current_password: currentPassword, new_password: newPassword },
    });
  },

  requestPasswordReset(email) {
    return request("/api/v1/accounts/password-reset/request", { method: "POST", body: { email } });
  },

  confirmPasswordReset(token, newPassword, endAllAccess = false) {
    return request("/api/v1/accounts/password-reset/confirm", {
      method: "POST",
      body: { token, new_password: newPassword, end_all_access: endAllAccess },
    });
  },

  // V1.0.5 WP-E: `filters` = { days, teamId } — only laps of the last N days / only that team's drivers
  classLeaderboard(trackName, carClass, limit = 20, filters = {}) {
    return request(`/api/v1/public/leaderboards/class/${encodeURIComponent(trackName)}/${encodeURIComponent(carClass)}`, {
      params: { limit, days: filters.days, team_id: filters.teamId },
    });
  },

  carLeaderboard(trackName, carModel, limit = 20, filters = {}) {
    return request(`/api/v1/public/leaderboards/car/${encodeURIComponent(trackName)}/${encodeURIComponent(carModel)}`, {
      params: { limit, days: filters.days, team_id: filters.teamId },
    });
  },

  // V1.0.5 WP-E: the combination the leaderboard opens with (most drivers, then laps, in the last 30 days)
  defaultLeaderboard(days = 30) {
    return request("/api/v1/public/leaderboards/default", { params: { days } });
  },

  // Real track/class/car names, discovered from actual uploads — see
  // server/api/v1/leaderboard.py's catalog endpoints. No manual list to
  // maintain: a new car/track appears the moment someone's first lap on
  // it lands.
  // Every track grouped by venue with all layouts (searchable), and
  // every class incl. ones nobody has driven yet. See server/catalog/catalog.py.
  catalogVenues(q) {
    return request("/api/v1/public/catalog/venues", { params: { q } });
  },

  catalogClassOptions(trackName) {
    return request("/api/v1/public/catalog/class-options", { params: { track_name: trackName } });
  },

  // V1.1: the reference times of Ohne Speed for one track (LMU's track string, layout included)
  referenceTimesOfTracks(trackNames) {
    return request("/api/v1/public/reference-times/tracks", { params: { track_name: trackNames } });
  },
  referenceTimes(trackName) {
    return request("/api/v1/public/reference-times", { params: { track_name: trackName } });
  },

  catalogTracks() {
    return request("/api/v1/public/catalog/tracks");
  },

  catalogClasses(trackName) {
    return request("/api/v1/public/catalog/classes", { params: { track_name: trackName } });
  },

  catalogCars(trackName, carClass) {
    return request("/api/v1/public/catalog/cars", { params: { track_name: trackName, car_class: carClass } });
  },

  // V1.0.6: offset pages on (newest upload first); carModel filters by car model; exact = trackName is an
  // exact track name, not a search
  myLaps({ trackName, carName, carModel, exact, limit = 100, offset, validity } = {}) {
    return request("/api/v1/laps", {
      auth: true,
      params: { track_name: trackName, car_name: carName, car_model: carModel, exact: exact ? "true" : undefined, limit, offset: offset || undefined, validity },
    });
  },

  // V1.0.6: everything you have driven — [{track_name, car_model, session_type, laps}] — for the filters of the lap list
  myLapFacets() {
    return request("/api/v1/laps/facets", { auth: true });
  },

  myTeams() {
    return request("/api/v1/teams/mine", { auth: true });
  },

  createTeam(name) {
    return request("/api/v1/teams", { method: "POST", auth: true, body: { name } });
  },

  joinTeam(inviteCode) {
    return request("/api/v1/teams/join", { method: "POST", auth: true, body: { invite_code: inviteCode } });
  },

  newInviteCode(teamId) {
    return request(`/api/v1/teams/${teamId}/invite-code`, { method: "POST", auth: true });
  },

  teamDetail(teamId) {
    return request(`/api/v1/teams/${teamId}`, { auth: true });
  },

  updateTeam(teamId, fields) {
    return request(`/api/v1/teams/${teamId}`, { method: "PATCH", auth: true, body: fields });
  },

  deleteTeam(teamId) {
    return request(`/api/v1/teams/${teamId}`, { method: "DELETE", auth: true });
  },

  teamMembers(teamId) {
    return request(`/api/v1/teams/${teamId}/members`, { auth: true });
  },

  removeTeamMember(teamId, driverId) {
    return request(`/api/v1/teams/${teamId}/members/${driverId}`, { method: "DELETE", auth: true });
  },

  changeTeamMemberRole(teamId, driverId, role) {
    return request(`/api/v1/teams/${teamId}/members/${driverId}/role`, { method: "POST", auth: true, body: { role } });
  },

  transferTeamOwnership(teamId, newOwnerDriverId) {
    return request(`/api/v1/teams/${teamId}/transfer-ownership`, {
      method: "POST", auth: true, body: { new_owner_driver_id: newOwnerDriverId },
    });
  },

  teamClassLeaderboard(teamId, trackName, carClass, limit = 20) {
    return request(`/api/v1/teams/${teamId}/leaderboard/class/${encodeURIComponent(trackName)}/${encodeURIComponent(carClass)}`, {
      auth: true, params: { limit },
    });
  },

  teamCarLeaderboard(teamId, trackName, carModel, limit = 20) {
    return request(`/api/v1/teams/${teamId}/leaderboard/car/${encodeURIComponent(trackName)}/${encodeURIComponent(carModel)}`, {
      auth: true, params: { limit },
    });
  },

  teamStats(teamId, window = "all") {
    return request(`/api/v1/teams/${teamId}/stats`, { auth: true, params: { window } });
  },

  // --- V0.7.2 §9.2: real team invitations ---

  // V1.0.9: signed-in drivers; q empty: who drove last (core/driver_search.js)
  searchDrivers(q, { limit, offset } = {}) {
    return request("/api/v1/drivers/search", { auth: true, params: { q, limit, offset: offset || undefined } });
  },

  lookupDriverByName(displayName) {
    return request("/api/v1/drivers/lookup", { auth: true, params: { display_name: displayName } });
  },

  createTeamInvitation(teamId, invitedDriverId) {
    return request(`/api/v1/teams/${teamId}/invitations`, {
      method: "POST", auth: true, body: { invited_driver_id: invitedDriverId },
    });
  },

  teamInvitations(teamId) {
    return request(`/api/v1/teams/${teamId}/invitations`, { auth: true });
  },

  revokeTeamInvitation(teamId, invitationId) {
    return request(`/api/v1/teams/${teamId}/invitations/${invitationId}/revoke`, { method: "POST", auth: true });
  },

  resendTeamInvitation(teamId, invitationId) {
    return request(`/api/v1/teams/${teamId}/invitations/${invitationId}/resend`, { method: "POST", auth: true });
  },

  myInvitations() {
    return request("/api/v1/invitations/mine", { auth: true });
  },

  // V1.0.5 WP-E: include="progress" adds the progress overview to the same answer (one request for the driver page)
  driverProfile(driverId, include) {
    const primed = include === "progress" ? primedProfiles.get(String(driverId)) : undefined;
    if (primed) {
      primedProfiles.delete(String(driverId));   // used once: the next visit asks the server again
      return Promise.resolve(primed);
    }
    return request(`/api/v1/public/drivers/${driverId}`, { params: { include } });
  },

  // V1.0.3: best lap per day for one track + car model (no arguments: the most recently driven one)
  driverProgress(driverId, track, carModel) {
    const q = track ? `?track=${encodeURIComponent(track)}&car_model=${encodeURIComponent(carModel)}` : "";
    return request(`/api/v1/public/drivers/${driverId}/progress${q}`);
  },

  whoami() {
    return request("/api/v1/accounts/me", { auth: true });
  },

  updateDisplayName(displayName) {
    return request("/api/v1/accounts/me", { method: "PATCH", auth: true, body: { display_name: displayName } });
  },

  resendVerificationEmail() {
    return request("/api/v1/accounts/verify-email/resend", { method: "POST", auth: true });
  },

  confirmEmailVerification(token) {
    return request("/api/v1/accounts/verify-email/confirm", { method: "POST", body: { token } });
  },

  acceptInvitation(invitationId) {
    return request(`/api/v1/invitations/${invitationId}/accept`, { method: "POST", auth: true });
  },

  declineInvitation(invitationId) {
    return request(`/api/v1/invitations/${invitationId}/decline`, { method: "POST", auth: true });
  },

  teamRecords(teamId) {
    return request(`/api/v1/teams/${teamId}/records`, { auth: true });
  },

  teamActivity(teamId, limit = 30) {
    return request(`/api/v1/teams/${teamId}/activity`, { auth: true, params: { limit } });
  },

  // Discord account link — status, one-time link code, unlink.
  // (The old POST /teams/discord-link-code path still exists server-side
  // as a deprecated alias; nothing here uses it any more.)
  discordStatus() {
    return request("/api/v1/accounts/discord", { auth: true });
  },

  createDiscordLinkCode() {
    return request("/api/v1/accounts/discord/link-code", { method: "POST", auth: true });
  },

  unlinkDiscord() {
    return request("/api/v1/accounts/discord", { method: "DELETE", auth: true });
  },

  // --- V0.7.2 §15: admin UI (separate credential domain, see admin_store.js) ---

  // V1.2.1.1: an appointed admin opens the admin area with his own account, and closes it
  adminOpen(currentPassword) {
    return request("/api/v1/admin/session", { method: "POST", auth: true, body: { current_password: currentPassword || null }, ownUnauthorized: "wrong_password" });
  },

  adminClose() {
    return request("/api/v1/admin/session", { method: "DELETE", auth: true });
  },

  adminAppoint(adminToken, driverId, enabled) {
    return request(`/api/v1/admin/drivers/${driverId}/admin`, { method: "PUT", adminToken, body: { enabled } });
  },

  adminSample(adminToken) {
    return request("/api/v1/admin/sample", { adminToken });
  },

  adminSetSample(adminToken, laps) {
    return request("/api/v1/admin/sample", { method: "PUT", adminToken, body: { laps } });
  },

  adminListReports(adminToken, unresolvedOnly = true) {
    return request("/api/v1/admin/reports", { adminToken, params: { unresolved_only: unresolvedOnly } });
  },

  adminResolveReport(adminToken, reportId, resolution) {
    return request(`/api/v1/admin/reports/${reportId}/resolve`, { method: "POST", adminToken, params: { resolution } });
  },

  adminGetLap(adminToken, lapId) {
    return request(`/api/v1/admin/laps/${lapId}`, { adminToken });
  },

  adminInvalidateLap(adminToken, lapId, reason) {
    return request(`/api/v1/admin/laps/${lapId}/invalidate`, { method: "PATCH", adminToken, body: { reason } });
  },

  // V1.0.9: what is weak about the admin access itself ({ token_problem: "short" | null, min_length })
  adminAccess(adminToken) {
    return request("/api/v1/admin/access", { adminToken });
  },

  // V1.0.4: LLM interface — mode (off | selected | all) and who is selected
  adminLlm(adminToken) {
    return request("/api/v1/admin/llm", { adminToken });
  },

  adminSetLlmMode(adminToken, mode) {
    return request("/api/v1/admin/llm", { method: "PUT", adminToken, body: { mode } });
  },

  adminSetDriverLlm(adminToken, driverId, enabled) {
    return request(`/api/v1/admin/drivers/${driverId}/llm`, { method: "PUT", adminToken, body: { enabled } });
  },

  adminListDrivers(adminToken, search, { outdated = false } = {}) {
    return request("/api/v1/admin/drivers", { adminToken, params: { search, limit: 200, outdated: outdated ? "true" : undefined } });
  },

  // V1.0.6 WP-2: how many drivers a higher minimum client version would lock out
  adminClientVersions(adminToken) {
    return request("/api/v1/admin/client-versions", { adminToken });
  },

  adminLockDriver(adminToken, driverId, reason) {
    return request(`/api/v1/admin/drivers/${driverId}/lock`, { method: "POST", adminToken, body: { reason } });
  },

  // Track-limits review queue and what the server learned about car models
  adminReviewQueue(adminToken, status = "pending") {
    return request("/api/v1/admin/review", { adminToken, params: { status } });
  },

  adminReviewLap(adminToken, lapId, decision, note) {
    return request(`/api/v1/admin/laps/${lapId}/review`, { method: "POST", adminToken, body: { decision, note } });
  },

  // V1.0.5: review in bulk, the map of a place, the automatic release
  adminReviewGroups(adminToken) {
    return request("/api/v1/admin/review/groups", { adminToken });
  },

  adminReviewBatch(adminToken, lapIds, decision, note) {
    return request("/api/v1/admin/review/batch", { method: "POST", adminToken, body: { lap_ids: lapIds, decision, note } });
  },

  // V1.1: waiting laps that left the track and are no best
  adminReviewCleanup(adminToken) {
    return request("/api/v1/admin/review/cleanup", { adminToken });
  },

  adminReviewCleanupApply(adminToken, lapIds) {
    return request("/api/v1/admin/review/cleanup", { method: "POST", adminToken, body: { lap_ids: lapIds } });
  },

  adminReviewOutline(adminToken, trackName) {
    return request("/api/v1/admin/review/outline", { adminToken, params: { track_name: trackName } });
  },

  adminSetOwnRules(adminToken, enabled) {
    return request("/api/v1/admin/review/own-rules", { method: "PUT", adminToken, body: { enabled } });
  },

  adminSetAutoRelease(adminToken, enabled, days) {
    return request("/api/v1/admin/review/auto-release", { method: "PUT", adminToken, body: { enabled, days } });
  },

  // Upload outcomes and the database/file consistency
  adminOperations(adminToken, hours = 24, { clientVersion, requestId } = {}) {
    return request("/api/v1/admin/operations", { adminToken, params: { hours, client_version: clientVersion || undefined, request_id: requestId || undefined } });
  },

  adminConsistency(adminToken, deep = false) {
    return request("/api/v1/admin/consistency", { adminToken, params: { deep: deep ? "true" : undefined } });
  },

  // Integrity of the stored originals and the audit log
  adminIntegrity(adminToken) {
    return request("/api/v1/admin/integrity", { adminToken });
  },

  adminVerifyLapIntegrity(adminToken, lapId, release = false, note = undefined) {
    return request(`/api/v1/admin/laps/${lapId}/integrity`, { method: "POST", adminToken, params: { release: release ? "true" : undefined, note } });
  },

  adminAudit(adminToken, { lapId, kind, requestId, limit = 100 } = {}) {
    return request("/api/v1/admin/audit", { adminToken, params: { lap_id: lapId || undefined, kind: kind || undefined, request_id: requestId || undefined, limit } });
  },

  adminAuditVerify(adminToken) {
    return request("/api/v1/admin/audit/verify", { adminToken });
  },

  adminCarIdentity(adminToken) {
    return request("/api/v1/admin/car-identity", { adminToken });
  },

  // The track-limits rules with their tier and effect on this server
  adminTrackLimitsRules(adminToken) {
    return request("/api/v1/admin/track-limits/rules", { adminToken });
  },

  adminUnlockDriver(adminToken, driverId) {
    return request(`/api/v1/admin/drivers/${driverId}/unlock`, { method: "POST", adminToken });
  },

  // The desktop app's analysis window turns the session it got from the
  // desktop client into the usual HttpOnly cookie (see app_bridge.js)
  activateAppSession(sessionToken) {
    return request("/api/v1/accounts/app-session/activate", { method: "POST", body: { session_token: sessionToken } });
  },
  // V1.0.4: figures, track records, server version and footer links (server/api/v1/page_content.py)
  publicStats() {
    return request("/api/v1/public/stats");
  },

  health() {
    return request("/api/v1/health");
  },

  recentActivity(limit = 15) {
    return request("/api/v1/public/activity", { params: { limit } });
  },

  // ---- Lap analysis — server/api/v1/analysis.py
  analysisChannels() {
    return request("/api/v1/public/analysis/channels");
  },

  // Two laps (or one, without lapB) on a common distance grid. `channels` is an
  // array of catalog keys; `step` is the grid spacing in metres.
  // `maxPoints` bounds the points per series (server-side downsampling);
  // `start`/`end` (metres) ask for just one stretch of track.
  // `extra` = up to two more lap ids drawn over Lap 1 / Lap 2 (sides "c", "d").
  // V1.0.5: `include` = ["health", "events", "corner_history"] adds those answers to the response
  // (`included`) — one request instead of four.
  analysisCompare({ lapA, lapB, channels, step, maxPoints, start, end, extra, include }) {
    return request("/api/v1/analysis/compare", {
      auth: OR_GUEST,
      params: {
        lap_a: lapA, lap_b: lapB, channels: channels ? channels.join(",") : undefined, step, max_points: maxPoints, start, end,
        extra: extra && extra.length ? extra.join(",") : undefined,
        include: include && include.length ? include.join(",") : undefined,
      },
    });
  },

  // The driven lines of a stretch in high resolution (zoomed track map)
  analysisLine({ lapA, lapB, extra, start, end, step }) {
    return request("/api/v1/analysis/line", {
      auth: OR_GUEST,
      params: { lap_a: lapA, lap_b: lapB, extra: extra && extra.length ? extra.join(",") : undefined, start, end, step },
    });
  },

  // Asphalt, edges and kerbs of the layout, in the map's coordinates
  analysisTrackSurface({ lapA, lapB, extra }) {
    return request("/api/v1/analysis/track-surface", {
      auth: OR_GUEST,
      params: { lap_a: lapA, lap_b: lapB, extra: extra && extra.length ? extra.join(",") : undefined },
    });
  },

  analysisCornerHistory(lapId, limit = 10) {
    return request("/api/v1/analysis/corner-history", { auth: OR_GUEST, params: { lap_id: lapId, limit } });
  },

  analysisLapSectors(lapId) {
    return request("/api/v1/analysis/lap-sectors", { auth: OR_GUEST, params: { lap_id: lapId } });
  },

  // The lap to compare lapId with: kind = "wr" (Garage16 Best) | "team_best" | "my_best".
  analysisReference({ kind, lapId, scope }) {
    return request("/api/v1/analysis/reference", { auth: true, params: { kind, lap_id: lapId, scope } });
  },

  // "You vs ..." in one call; without `track` the track of my most recent lap.
  analysisQuick({ mode, track, carModel, scope }) {
    return request("/api/v1/analysis/quick", { auth: true, params: { mode, track_name: track, car_model: carModel, scope } });
  },

  // How trustworthy the lap's recording is (server/analysis/telemetry_health.py)
  analysisLapHealth(lapId) {
    return request(`/api/v1/laps/${encodeURIComponent(lapId)}/health`, { auth: OR_GUEST });
  },

  analysisLap(lapId) {
    return request(`/api/v1/laps/${encodeURIComponent(lapId)}/analysis`, { auth: OR_GUEST });
  },

  analysisDriverLaps(driverId, { trackName, carModel, limit = 50, offset, validity } = {}) {
    return request(`/api/v1/drivers/${encodeURIComponent(driverId)}/laps`, {
      auth: true,
      params: { track_name: trackName, car_model: carModel, limit, offset: offset || undefined, validity },
    });
  },

  analysisCircuits(q) {
    return request("/api/v1/public/circuits", { params: { q } });
  },

  // ---- V0.9.3 — histograms, lap events, theoretical best, sessions
  analysisDistribution({ lapA, lapB, channels, bins, lo, hi, knee }) {
    return request("/api/v1/analysis/distribution", {
      auth: OR_GUEST,
      params: { lap_a: lapA, lap_b: lapB, channels: (channels || []).join(","), bins, lo, hi, knee },
    });
  },

  analysisEvents({ lapA, lapB }) {
    return request("/api/v1/analysis/events", { auth: OR_GUEST, params: { lap_a: lapA, lap_b: lapB } });
  },

  // V1.2.1.1: the two laps a visitor may open, { a: null, b: null } = none
  analysisSample() {
    return request("/api/v1/public/sample");
  },

  // ---- V1.2.1.1 — team races (server/api/v1/team_races.py)
  teamRaces({ lapId } = {}) {
    return request("/api/v1/team-races", { auth: true, params: { lap_id: lapId } });
  },

  teamRace(id) {
    return request(`/api/v1/team-races/${encodeURIComponent(id)}`, { auth: true });
  },

  teamRaceMake({ lapId, teamId, name }) {
    return request("/api/v1/team-races", { method: "POST", auth: true, body: { lap_id: lapId, team_id: teamId || null, name } });
  },

  teamRaceJoin(id, lapId) {
    return request(`/api/v1/team-races/${encodeURIComponent(id)}/parts`, { method: "POST", auth: true, body: { lap_id: lapId } });
  },

  teamRaceConfirm(id, partId) {
    return request(`/api/v1/team-races/${encodeURIComponent(id)}/parts/${encodeURIComponent(partId)}/confirm`, { method: "POST", auth: true });
  },

  teamRaceRemove(id, partId) {
    return request(`/api/v1/team-races/${encodeURIComponent(id)}/parts/${encodeURIComponent(partId)}`, { method: "DELETE", auth: true });
  },

  teamRaceDelete(id) {
    return request(`/api/v1/team-races/${encodeURIComponent(id)}`, { method: "DELETE", auth: true });
  },

  analysisTheoreticalBest({ trackName, carModel, driverId }) {
    return request("/api/v1/analysis/theoretical-best", {
      auth: true, params: { track_name: trackName, car_model: carModel, driver_id: driverId },
    });
  },

  analysisSessions({ trackName, carModel, limit } = {}) {
    return request("/api/v1/analysis/sessions", { auth: true, params: { track_name: trackName, car_model: carModel, limit } });
  },

  // ---- V1.0.5 — dashboard sessions + session report (server/api/v1/dashboard.py)
  dashboardSessions({ limit = 10, offset = 0, validity } = {}) {
    return request("/api/v1/dashboard/sessions", { auth: true, params: { limit, offset, validity } });
  },

  shareSessionReport(keyLapId) {
    return request("/api/v1/dashboard/session-report/share", { method: "POST", auth: true, body: { key_lap_id: keyLapId } });
  },

  // ---- V0.9.4 — Stint Analyzer (server/api/v1/stints.py)
  // V1.0.6: sessionKind = practice | qualifying | race (a filter in the database); beforeId = the
  // next_before_id of the answer before (the next older block); facets = also list what was driven
  stintSessions({ driverId, trackName, carModel, limit, sessionKind, beforeId, facets, untilDay, validity } = {}) {
    return request("/api/v1/stints/sessions", {
      auth: true,
      params: { driver_id: driverId, track_name: trackName, car_model: carModel, limit, session_kind: sessionKind, before_id: beforeId, facets: facets ? "true" : undefined, until_day: untilDay, validity },
    });
  },

  // V1.0.5: include = "rule_sets,compare,team,note" brings what the page needs in the same answer
  stintSession(lapId, { include } = {}) {
    return request("/api/v1/stints/session", { auth: true, params: { lap_id: lapId, include } });
  },

  stintDrivers({ trackName, carModel }) {
    return request("/api/v1/stints/drivers", { auth: true, params: { track_name: trackName, car_model: carModel } });
  },

  stintRuleSets(trackName) {
    return request("/api/v1/stints/rule-sets", { auth: true, params: { track_name: trackName } });
  },

  adminRuleSets(adminToken) {
    return request("/api/v1/admin/rule-sets", { adminToken });
  },

  adminSaveRuleSet(adminToken, ruleSet, id) {
    return id
      ? request(`/api/v1/admin/rule-sets/${id}`, { method: "PUT", adminToken, body: ruleSet })
      : request("/api/v1/admin/rule-sets", { method: "POST", adminToken, body: ruleSet });
  },

  adminDeleteRuleSet(adminToken, id) {
    return request(`/api/v1/admin/rule-sets/${id}`, { method: "DELETE", adminToken });
  },

  // V1.0.5: outline + my best lap of several layouts in one answer (server/api/v1/circuits.py)
  circuitCards(trackNames) {
    return request("/api/v1/circuits/cards", { auth: true, params: { track_name: trackNames } });
  },

  analysisOutline(trackName) {
    return request("/api/v1/circuits/outline", { auth: true, params: { track_name: trackName } });
  },
};

export { ApiError };
export { request as apiRequest };   // V1.0.5 WP-G: for core/training_api.js
