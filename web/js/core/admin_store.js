// admin_store.js — holds the shared operator admin token,
// completely separate from state.js's driver session store. Uses
// sessionStorage rather than localStorage on purpose: this is a
// high-privilege SHARED secret (server/api/v1/admin.py's single
// GARAGE16_ADMIN_TOKEN), not a per-driver credential — clearing it
// when the tab closes is the safer default for something this powerful.

const KEY = "lmu_garage_admin_token";

// V1.2.1.1: kept instead of a token when an appointed admin opened the admin area with his own account. It is no secret: the
// server looks at his browser session (server/api/v1/admin.py require_reviewer).
export const ADMIN_SESSION = "own account";

export const adminStore = {
  getToken() {
    try {
      return sessionStorage.getItem(KEY);
    } catch {
      return null;
    }
  },
  setToken(token) {
    try {
      sessionStorage.setItem(KEY, token);
    } catch {
      /* sessionStorage unavailable (e.g. private browsing) — admin UI just won't persist across reloads */
    }
  },
  clear() {
    try {
      sessionStorage.removeItem(KEY);
    } catch {
      /* nothing to do */
    }
  },
};
