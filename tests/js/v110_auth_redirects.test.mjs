// V1.1 C2: the Cloudflare Pages function passes the redirects and cookies of a sign-in on unchanged. A real server on
// 127.0.0.1 stands for the NAS, so fetch() does what it does with a real answer.
import assert from "node:assert/strict";
import http from "node:http";
import { onRequest } from "../../web/functions/_middleware.js";

const LOCATION = "https://accounts.google.com/o/oauth2/v2/auth?redirect_uri=https%3A%2F%2Fgarage16.de%2Fapi%2Fv1%2Fauth%2Fgoogle%2Fcallback&state=a-b_c";
const COOKIES = [
  "garage16_session=s1; HttpOnly; Max-Age=2592000; Path=/; SameSite=lax; Secure",
  'garage16_sign_in=""; expires=Thu, 24 Dec 2026 10:00:00 GMT; HttpOnly; Max-Age=0; Path=/api/v1/auth; SameSite=lax; Secure',
];
const seen = [];
const nas = http.createServer((req, res) => {
  seen.push({ url: req.url, headers: req.headers });
  res.writeHead(303, [["Location", LOCATION], ["Set-Cookie", COOKIES[0]], ["Set-Cookie", COOKIES[1]], ["Cache-Control", "no-store"]].flat());
  res.end();
});
await new Promise((done) => nas.listen(0, "127.0.0.1", done));
const env = { GARAGE16_API_ORIGIN: `http://127.0.0.1:${nas.address().port}`, GARAGE16_EDGE_KEY: "edge" };
const next = () => { throw new Error("a sign-in address is not a page"); };

try {
  // the browser navigates here: Accept is text/html, and still it is the API
  const path = "/api/v1/auth/steam/callback?state=x&openid.claimed_id=https%3A%2F%2Fsteamcommunity.com%2Fopenid%2Fid%2F76561198000000001&openid.sig=a%2Bb%3D";
  const answer = await onRequest({ env, next, request: new Request(`https://garage16.de${path}`, {
    headers: { Accept: "text/html", Cookie: "garage16_sign_in=c1; garage16_session=s0", "CF-Connecting-IP": "203.0.113.7" } }) });
  assert.equal(answer.status, 303, "the redirect goes to the browser, the function does not follow it");
  assert.equal(answer.headers.get("location"), LOCATION);
  assert.deepEqual(answer.headers.getSetCookie(), COOKIES, "every cookie on its own, none joined or lost");
  assert.equal(answer.headers.get("cache-control"), "no-store");
  assert.equal(seen.length, 1, "asked once: a code counts only once");
  assert.equal(seen[0].url, path, "the address exactly as the service wrote it (Steam signed it)");
  assert.equal(seen[0].headers.cookie, "garage16_sign_in=c1; garage16_session=s0");
  assert.equal(seen[0].headers["x-forwarded-host"], "garage16.de");
  assert.equal(seen[0].headers["x-garage16-client-ip"], "203.0.113.7");
  console.log("ok - redirects and cookies of a sign-in pass the Pages function unchanged");
} finally {
  nas.close();
}
console.log("V110_AUTH_REDIRECTS-OK");
