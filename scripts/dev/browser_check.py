"""Every page in a real browser, on a desktop and a phone (V1.0.4): python -m scripts.dev.browser_check --out shots

Builds the demo database (scripts/dev/demo_data.py), starts the API and the website (serve_web.py) on
it, opens every page with Chromium (Playwright) at 1440×900 and 390×844 and fails when a page

  * logs a JavaScript error or an uncaught exception,
  * is wider than the screen (something sticks out sideways — a phone would scroll left and right),
  * shows an error box (.notice--error),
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
    ("download", "/download"), ("setup", "/setup"), ("discord", "/discord"), ("legal", "/impressum"), ("driver", "/driver/alex-weber"),
    ("dashboard", "/dashboard"), ("teams", "/teams"), ("laptime", "/analysis/1/vs/2"), ("stints", "/stints/lap/14"),
    ("account", "/account"), ("not-found", "/gibt-es-nicht"),
    ("training", "/training/circuit-de-la-sarthe/ferrari-499p"),   # V1.0.5: the training history
]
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
            for size_name, viewport in SIZES.items():
                ctx = browser.new_context(viewport=viewport, is_mobile=size_name == "phone")
                ctx.add_init_script(f"localStorage.setItem('lmu_garage_session', {json.dumps(session)});"
                                    "localStorage.setItem('garage16_language', 'en');")
                page = ctx.new_page()
                errors: list = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                # a 404 is expected (the not-found page asks for itself); every other console error counts
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "404" not in m.text else None)
                for name, path in PAGES:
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
                    if errors:
                        problems.append(f"{size_name} {path}: JavaScript errors {errors[:3]}")
                    if found["overflow"] > 2:
                        problems.append(f"{size_name} {path}: {found['overflow']} px wider than the screen")
                    if found["errorBox"]:
                        problems.append(f"{size_name} {path}: error shown: {found['errorBox']}")
                    if size_name == "desktop" and "gradient" not in found["menuColumn"]:
                        problems.append(f"{size_name} {path}: the menu column is not painted below the menu")
                ctx.close()
            browser.close()
    finally:
        api.terminate()
        web.terminate()
    for line in problems:
        print("PROBLEM:", line)
    print(f"{len(PAGES) * len(SIZES)} page views, {len(problems)} problems; screenshots in {out}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
