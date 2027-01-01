"""Every page in a real browser, on a desktop and a phone (V1.0.4): python -m scripts.dev.browser_check --out shots

Builds the demo database (scripts/dev/demo_data.py), starts the API and the website (serve_web.py) on
it, opens every page with Chromium (Playwright) at 1440×900 and 390×844 and fails when a page

  * logs a JavaScript error or an uncaught exception,
  * is wider than the screen (something sticks out sideways — a phone would scroll left and right),
  * shows an error box (.notice--error),
  * V1.0.7, in the light theme too: has text that is hard to read (contrast below 3 : 1),
  * leaves the menu column unpainted below the menu (V1.0.4 fix: the column keeps the menu's colour).

A screenshot of every page and size goes to --out (CI keeps them as an artifact), so a layout mistake
can be seen without running anything. Needs: pip install playwright && playwright install chromium.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGES = [
    ("start", "/"), ("leaderboard", "/leaderboard/circuit-de-la-sarthe/hypercar"), ("circuits", "/circuits"),
    ("download", "/download"), ("setup", "/setup"), ("discord", "/discord"), ("whats-new", "/whats-new"), ("legal", "/impressum"), ("driver", "/driver/alex-weber"), ("drivers", "/drivers"),
    ("dashboard", "/dashboard"), ("teams", "/teams"), ("laptime", "/analysis/1/vs/2"), ("stints", "/stints/lap/14"), ("team-races", "/team-races"), ("team-race", "/team-races/1"),
    ("account", "/account"), ("not-found", "/gibt-es-nicht"),
    ("training", "/training/circuit-de-la-sarthe/ferrari-499p"),   # V1.0.5: the training history
]
# V1.2.1.1: what somebody without an account sees
GUEST_PAGES = [("guest-start", "/"), ("guest-sample", "/analysis/1/vs/2"), ("guest-other-lap", "/analysis/3")]
THEMES = ("dark", "light")
# Every visible text against the first opaque background behind it (WCAG contrast). A text over a picture or a canvas
# cannot be judged this way and is left out.
CONTRAST = """() => {
  const rgba = (c) => { const m = c.match(/[\\d.]+/g).map(Number); return [m[0], m[1], m[2], m[3] === undefined ? 1 : m[3]]; };
  const over = (a, b) => [0, 1, 2].map((k) => a[k] * a[3] + b[k] * (1 - a[3])).concat(1);
  const light = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const out = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const text = walker.currentNode.textContent.trim(); const node = walker.currentNode.parentElement;
    if (!text || !node || !node.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) || node.closest("option, script, style, [disabled]")) continue;
    if (!node.getClientRects().length) continue;
    const svg = node.closest("svg"); const layers = [];
    let color = rgba(getComputedStyle(node)[svg ? "fill" : "color"].startsWith("rgb") ? getComputedStyle(node)[svg ? "fill" : "color"] : "rgb(0,0,0)");
    let at = svg || node; let picture = false;
    for (; at; at = at.parentElement) {
      const s = getComputedStyle(at); const bg = rgba(s.backgroundColor);
      if (s.backgroundImage !== "none" && !at.classList.contains("frame")) { picture = true; break; }
      if (bg[3] > 0) layers.push(bg);
      if (bg[3] === 1) break;
    }
    if (picture) continue;
    let back = layers.length && layers.at(-1)[3] === 1 ? layers.pop() : rgba(getComputedStyle(document.body).backgroundColor);
    while (layers.length) back = over(layers.pop(), back);
    const [a, b] = [light(over(color, back)), light(back)];
    const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    if (ratio < 3) out.push(`${ratio.toFixed(1)} "${text.slice(0, 30)}" .${node.getAttribute("class") || node.tagName}`);
  }
  return [...new Set(out)];
}"""
SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}


def _wait(url: str, seconds: float = 60) -> None:
    end = time.time() + seconds
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=2)   # noqa: S310  # nosec B310 — localhost
            return
        except Exception:   # noqa: BLE001
            time.sleep(0.5)
    raise SystemExit(f"not reachable: {url}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="browser-shots")
    parser.add_argument("--chrome", default=None, help="Chromium/Chrome binary (default: Playwright's)")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="garage16_browser_"))
    env = dict(os.environ, GARAGE16_DB_URL=f"sqlite:///{work}/demo.db", GARAGE16_STORAGE_DIR=str(work / "storage"),
               GARAGE16_ENV="development", GARAGE16_ADMIN_TOKEN="demo-admin", GARAGE16_NEW_DRIVER_REVIEW_LAPS="0")
    demo = subprocess.run([sys.executable, "-m", "scripts.dev.demo_data", "--db", str(work / "demo.db"),
                           "--storage", str(work / "storage")], cwd=ROOT, env=env, capture_output=True, text=True)
    if demo.returncode:
        print(demo.stdout[-2000:], demo.stderr[-2000:])
        return 2
    token = next(line.split("token ")[1].strip() for line in demo.stdout.splitlines() if "Alex Weber" in line)
    api = subprocess.Popen([sys.executable, "-m", "uvicorn", "server.main:app", "--port", "8765"], cwd=ROOT, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    web = subprocess.Popen([sys.executable, "-m", "scripts.dev.serve_web", "--port", "5765", "--api", "http://127.0.0.1:8765"],
                           cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    problems = []
    try:
        _wait("http://127.0.0.1:8765/health")
        _wait("http://127.0.0.1:5765/robots.txt")
        from playwright.sync_api import sync_playwright

        session = json.dumps({"driverId": 1, "displayName": "Alex Weber", "authToken": token})
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=args.chrome) if args.chrome else p.chromium.launch()
            for theme, size, viewport in [(theme, size, SIZES[size]) for theme in THEMES for size in SIZES]:
                size_name = size if theme == "dark" else f"{size}-{theme}"
                for guest, pages in ((False, PAGES), (True, GUEST_PAGES)):
                    ctx = browser.new_context(viewport=viewport, is_mobile=size == "phone")
                    ctx.add_init_script(("" if guest else f"localStorage.setItem('lmu_garage_session', {json.dumps(session)});") +
                                        "localStorage.setItem('garage16_language', 'en');"
                                        "localStorage.setItem('garage16_seen_version', '9999');"   # no "New in Garage16" window
                                        f"localStorage.setItem('garage16_theme', '{theme}');")
                    page = ctx.new_page()
                    errors: list = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    # a 404 is expected (the not-found page asks for itself); every other console error counts
                    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "404" not in m.text else None)
                    for name, path in pages:
                        errors.clear()
                        page.goto(f"http://127.0.0.1:5765{path}")
                        page.wait_for_load_state("networkidle")
                        time.sleep(1.0)
                        page.screenshot(path=str(out / f"{size_name}-{name}.png"), full_page=True)
                        found = page.evaluate("""() => ({
                            overflow: document.documentElement.scrollWidth - window.innerWidth,
                            errorBox: [...document.querySelectorAll('#app .notice--error')].map(n => n.textContent.trim()).slice(0, 2),
                            menuColumn: getComputedStyle(document.querySelector('.frame')).backgroundImage,
                        })""")
                        faint = page.evaluate(CONTRAST)
                        if faint:
                            problems.append(f"{size_name} {path}: hard to read: {faint[:6]}")
                        if errors:
                            problems.append(f"{size_name} {path}: JavaScript errors {errors[:3]}")
                        if found["overflow"] > 2:
                            problems.append(f"{size_name} {path}: {found['overflow']} px wider than the screen")
                        if found["errorBox"]:
                            problems.append(f"{size_name} {path}: error shown: {found['errorBox']}")
                        if size == "desktop" and "gradient" not in found["menuColumn"]:
                            problems.append(f"{size_name} {path}: the menu column is not painted below the menu")
                    ctx.close()
            browser.close()
    finally:
        api.terminate()
        web.terminate()
    for line in problems:
        print("PROBLEM:", line)
    print(f"{(len(PAGES) + len(GUEST_PAGES)) * len(SIZES) * len(THEMES)} page views, {len(problems)} problems; screenshots in {out}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
