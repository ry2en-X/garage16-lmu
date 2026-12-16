// V1.0.6 WP-1 — every name a web/js module uses is declared or imported in it.
// Since V1.0.4 `navigate` was called in pages/admin.js without being imported: the whole admin page broke at
// runtime ("Weiter" after the token) and no test noticed, because lazy function bodies are not run on import.
// No parser dependency: a small tokenizer + binding collector. It is deliberately lenient (one set of bound
// names per file, shadowing not tracked), so it may miss a case but must never flag a correct file.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../web/js");

const KEYWORDS = new Set(`break case catch class const continue debugger default delete do else export extends false finally for
function if import in instanceof new null return super switch this throw true try typeof var void while with yield let static
async await of get set from as undefined NaN Infinity arguments`.split(/\s+/));
const GLOBALS = new Set(`window document console fetch localStorage sessionStorage navigator location history setTimeout clearTimeout
setInterval clearInterval requestAnimationFrame cancelAnimationFrame URL URLSearchParams Promise Map Set WeakMap WeakSet Array Object
JSON Math Number String Boolean Date Error TypeError RangeError Symbol RegExp Intl parseInt parseFloat isNaN isFinite Event CustomEvent
AbortController AbortSignal Blob File FileReader HTMLElement HTMLInputElement HTMLCanvasElement Node Element IntersectionObserver
ResizeObserver MutationObserver performance matchMedia getComputedStyle atob btoa TextEncoder TextDecoder FormData Headers Request
Response Uint8Array Uint16Array Int16Array Float32Array Float64Array Int32Array Uint32Array ArrayBuffer DataView structuredClone
queueMicrotask alert confirm prompt crypto WebSocket EventSource screen devicePixelRatio innerWidth innerHeight scrollTo scrollBy open
DOMParser XMLSerializer Image Path2D OffscreenCanvas globalThis navigator KeyboardEvent MouseEvent PointerEvent Reflect Proxy
encodeURIComponent decodeURIComponent encodeURI decodeURI escape unescape BigInt requestIdleCallback cancelIdleCallback
CSS ClipboardItem getSelection print postMessage addEventListener removeEventListener dispatchEvent self top parent
Notification BroadcastChannel Worker caches indexedDB DOMException ReadableStream CompressionStream DecompressionStream
SVGElement Document DocumentFragment NodeList Intl`.split(/\s+/));

function tokenize(src) {
  const toks = [];
  const n = src.length;
  let i = 0;
  const prevSig = () => toks[toks.length - 1];
  const regexOk = () => {
    const p = prevSig();
    if (!p) return true;
    if (p.t === "id") return ["return", "typeof", "case", "in", "of", "delete", "void", "throw", "yield", "await", "else"].includes(p.v);
    if (p.t === "num" || p.t === "str") return false;
    return ![")", "]", "}"].includes(p.v);
  };
  const stack = []; // template nesting: brace depth at which a `${` was opened
  let depth = 0;
  const readTemplate = () => { // after the opening ` or after the closing } of a ${...}
    while (i < n) {
      const c = src[i];
      if (c === "\\") { i += 2; continue; }
      if (c === "`") { i += 1; toks.push({ t: "str", v: "`" }); return; }
      if (c === "$" && src[i + 1] === "{") { i += 2; stack.push(depth); depth += 1; toks.push({ t: "p", v: "(" }); return; }
      i += 1;
    }
  };
  while (i < n) {
    const c = src[i];
    if (/\s/.test(c)) { i += 1; continue; }
    if (c === "/" && src[i + 1] === "/") { while (i < n && src[i] !== "\n") i += 1; continue; }
    if (c === "/" && src[i + 1] === "*") { i = src.indexOf("*/", i + 2); i = i < 0 ? n : i + 2; continue; }
    if (c === '"' || c === "'") {
      i += 1;
      while (i < n && src[i] !== c) i += src[i] === "\\" ? 2 : 1;
      i += 1; toks.push({ t: "str", v: c }); continue;
    }
    if (c === "`") { i += 1; readTemplate(); continue; }
    if (c === "/" && regexOk()) {
      i += 1; let cls = false;
      while (i < n && (src[i] !== "/" || cls)) { if (src[i] === "\\") i += 1; else if (src[i] === "[") cls = true; else if (src[i] === "]") cls = false; i += 1; }
      i += 1; while (/[a-z]/i.test(src[i] || "")) i += 1;
      toks.push({ t: "str", v: "/" }); continue;
    }
    if (/[A-Za-z_$]/.test(c) || c.charCodeAt(0) > 127) {
      let j = i + 1; while (j < n && (/[\w$]/.test(src[j]) || src.charCodeAt(j) > 127)) j += 1;
      toks.push({ t: "id", v: src.slice(i, j) }); i = j; continue;
    }
    if (/[0-9]/.test(c) || (c === "." && /[0-9]/.test(src[i + 1] || ""))) {
      let j = i + 1; while (j < n && /[\w.]/.test(src[j])) j += 1;
      toks.push({ t: "num", v: src.slice(i, j) }); i = j; continue;
    }
    if (c === "{") depth += 1;
    if (c === "}") {
      depth -= 1;
      if (stack.length && stack[stack.length - 1] === depth) { stack.pop(); i += 1; toks.push({ t: "p", v: ")" }); readTemplate(); continue; }
    }
    if (c === "." && src[i + 1] === "." && src[i + 2] === ".") { toks.push({ t: "p", v: "..." }); i += 3; continue; }
    if (c === "=" && src[i + 1] === ">") { toks.push({ t: "p", v: "=>" }); i += 2; continue; }
    if (c === "?" && src[i + 1] === "." && !/[0-9]/.test(src[i + 2] || "")) { toks.push({ t: "p", v: "." }); i += 2; continue; }
    toks.push({ t: "p", v: c }); i += 1;
  }
  return toks;
}

const isId = (tk) => tk && tk.t === "id";
const isP = (tk, v) => tk && tk.t === "p" && tk.v === v;

function matching(toks, open) { // index of the bracket closing toks[open]
  const pairs = { "(": ")", "[": "]", "{": "}" };
  const close = pairs[toks[open].v];
  let d = 0;
  for (let k = open; k < toks.length; k += 1) {
    if (toks[k].t !== "p") continue;
    if (toks[k].v === toks[open].v) d += 1;
    else if (toks[k].v === close) { d -= 1; if (d === 0) return k; }
  }
  return toks.length - 1;
}

export function undeclaredNames(src) {
  const toks = tokenize(src);
  const bound = new Set();
  const skip = new Set(); // token indexes that are binding sites / definition names / keys, not uses
  const bindPattern = (from, to) => { // identifiers bound by a destructuring pattern / parameter list in toks[from..to)
    for (let k = from; k < to; k += 1) {
      const tk = toks[k];
      if (!isId(tk) || KEYWORDS.has(tk.v)) continue;
      if (isP(toks[k - 1], ".")) continue;
      const next = toks[k + 1];
      const prev = toks[k - 1];
      if (isP(next, ":") && (isP(prev, "{") || isP(prev, ","))) { skip.add(k); continue; } // `key: target`
      if (isP(prev, "=") || (isP(prev, "(") && false)) continue;
      bound.add(tk.v); skip.add(k);
      // a default value `= expr` : skip to the next comma at depth 0 so `expr` is not taken for a binding
      if (isP(next, "=")) {
        let d = 0; let m = k + 2;
        for (; m < to; m += 1) {
          const q = toks[m];
          if (q.t === "p" && "([{".includes(q.v)) d += 1;
          else if (q.t === "p" && ")]}".includes(q.v)) d -= 1;
          else if (d === 0 && isP(q, ",")) break;
        }
        k = m - 1;
      }
    }
  };
  for (let k = 0; k < toks.length; k += 1) {
    const tk = toks[k];
    if (!isId(tk)) {
      if (isP(tk, "=>")) { // arrow: `x =>` or `(a, b) =>`
        if (isId(toks[k - 1])) { bound.add(toks[k - 1].v); skip.add(k - 1); }
        else if (isP(toks[k - 1], ")")) {
          let d = 0; let open = k - 1;
          for (; open >= 0; open -= 1) { if (isP(toks[open], ")")) d += 1; else if (isP(toks[open], "(")) { d -= 1; if (d === 0) break; } }
          bindPattern(open + 1, k - 1);
        }
      }
      continue;
    }
    const v = tk.v;
    if (v === "import" && !isP(toks[k + 1], "(") && !isP(toks[k + 1], ".")) {
      let m = k + 1;
      while (m < toks.length && !(isId(toks[m]) && toks[m].v === "from") && toks[m].t !== "str") m += 1;
      for (let q = k + 1; q < m; q += 1) {
        const x = toks[q];
        if (!isId(x)) continue;
        skip.add(q);
        if (x.v === "as" || x.v === "default") continue;
        if (isId(toks[q + 1]) && toks[q + 1].v === "as") continue;
        bound.add(x.v);
      }
      k = m; continue;
    }
    if ((v === "function" || v === "class") && isId(toks[k + 1] || toks[k + 1]) && !KEYWORDS.has(toks[k + 1].v || "")) {
      bound.add(toks[k + 1].v); skip.add(k + 1);
    } else if (v === "function" && isP(toks[k + 1], "*") && isId(toks[k + 2])) { bound.add(toks[k + 2].v); skip.add(k + 2); }
    if (v === "function") {
      let m = k + 1; while (m < toks.length && !isP(toks[m], "(")) m += 1;
      bindPattern(m + 1, matching(toks, m));
    }
    if (v === "catch" && isP(toks[k + 1], "(")) bindPattern(k + 2, matching(toks, k + 1));
    if ((v === "const" || v === "let" || v === "var") && !isP(toks[k - 1], ".")) {
      let m = k + 1;
      for (;;) {
        let e = m; let d = 0;
        for (; e < toks.length; e += 1) { // end of this pattern: `=` / `of` / `in` / `,` / `;` at depth 0
          const q = toks[e];
          if (q.t === "p" && "([{".includes(q.v)) d += 1;
          else if (q.t === "p" && ")]}".includes(q.v)) { if (d === 0) break; d -= 1; }
          else if (d === 0 && (isP(q, "=") || isP(q, ",") || isP(q, ";") || (isId(q) && (q.v === "of" || q.v === "in")))) break;
        }
        bindPattern(m, e);
        if (!isP(toks[e], "=")) break;
        d = 0; // skip the initialiser up to the next declarator comma
        for (e += 1; e < toks.length; e += 1) {
          const q = toks[e];
          if (q.t === "p" && "([{".includes(q.v)) d += 1;
          else if (q.t === "p" && ")]}".includes(q.v)) { if (d === 0) break; d -= 1; }
          else if (d === 0 && (isP(q, ";") || (isId(q) && q.v === "of"))) break;
          else if (d === 0 && isP(q, ",")) break;
          else if (d === 0 && isId(q) && ["const", "let", "var"].includes(q.v)) break;
        }
        if (isP(toks[e], ",")) { m = e + 1; continue; }
        break;
      }
    }
    // method definition `name(args) {`: a definition, its args are bindings
    if (v === "export" && isP(toks[k + 1], "{")) { // `export { a as b } [from "x"]`: names of this file or of another one
      const close = matching(toks, k + 1);
      const reexport = isId(toks[close + 1]) && toks[close + 1].v === "from";
      for (let q = k + 2; q < close; q += 1) {
        if (!isId(toks[q])) continue;
        if (reexport || (isId(toks[q - 1]) && toks[q - 1].v === "as")) skip.add(q);
      }
      k = close; continue;
    }
    if (isP(toks[k + 1], "(") && (!KEYWORDS.has(v) || ["get", "set", "async", "static"].includes(v)) || (["get", "set", "async", "static"].includes(v) && isId(toks[k + 1]) && isP(toks[k + 2], "("))) {
      const nameAt = isP(toks[k + 1], "(") ? k : k + 1;
      const close = matching(toks, nameAt + 1);
      if (isP(toks[close + 1], "{") && !["if", "for", "while", "switch", "catch", "function", "with"].includes(toks[nameAt].v)
        && !(isP(toks[nameAt - 1], ".") || isId(toks[nameAt - 1]) && ["new", "return", "typeof", "await", "else", "in", "of", "case", "throw", "void"].includes(toks[nameAt - 1].v) || isP(toks[nameAt - 1], "=>"))) {
        skip.add(nameAt); bindPattern(nameAt + 2, close);
      }
    }
  }
  const missing = new Set();
  for (let k = 0; k < toks.length; k += 1) {
    const tk = toks[k];
    if (!isId(tk) || skip.has(k)) continue;
    const v = tk.v;
    if (KEYWORDS.has(v) || GLOBALS.has(v) || bound.has(v)) continue;
    if (isP(toks[k - 1], ".")) continue;                                            // property access
    if (isP(toks[k + 1], ":") && (isP(toks[k - 1], "{") || isP(toks[k - 1], ","))) continue; // object key
    if (isP(toks[k + 1], ":") && isP(toks[k - 1], "?")) { missing.add(v); continue; }
    if (isP(toks[k + 1], ":") && !isP(toks[k - 1], "?") && isId(toks[k - 1]) && ["case", "default"].includes(toks[k - 1].v)) continue;
    if (isP(toks[k + 1], ":") && !toks[k - 1]) continue;
    if (isP(toks[k - 1], "}") && isP(toks[k + 1], ":")) continue;                   // label / key after a block
    if ((isP(toks[k + 1], ":") && (isP(toks[k - 1], ";") || isP(toks[k - 1], ")")))) continue; // label
    if (isP(toks[k + 1], "(") && ["get", "set"].includes(toks[k - 1] && toks[k - 1].v)) continue;
    missing.add(v);
  }
  return [...missing].sort();
}

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(path.join(dir, e.name)) : e.name.endsWith(".js") ? [path.join(dir, e.name)] : []));
}

// the checker itself: the V1.0.4 bug is found, a correct file is not flagged
assert.deepEqual(undeclaredNames(`import { api } from "./a.js";\nexport function go() { navigate("/admin"); api.x(); }`), ["navigate"]);
assert.deepEqual(undeclaredNames(`import { api, navigate } from "./a.js";\nexport function go() { navigate("/admin"); api.x(); }`), []);
assert.deepEqual(undeclaredNames("const t = (s) => s;\nconst { a, b: c } = o; const x = `${t(a)} ${c}`;\nclass K { m(p = 1) { return p + x; } }"), ["o"]);
assert.deepEqual(undeclaredNames("for (const [k, v] of Object.entries(z)) { out[k] = v; }"), ["out", "z"]);

const problems = [];
for (const file of walk(ROOT)) {
  const missing = undeclaredNames(fs.readFileSync(file, "utf8"));
  if (missing.length) problems.push(`${path.relative(ROOT, file)}: ${missing.join(", ")}`);
}
assert.deepEqual(problems, [], `names used but neither declared nor imported:\n${problems.join("\n")}`);

console.log("V106_WP1_IMPORTS-OK");
