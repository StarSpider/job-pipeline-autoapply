"""Does an Oracle Recruiting Cloud job page survive the Apply click in each browser?

Run it yourself (opens real browser windows one after another; creates NO account; type nothing in them):

    cd ~/Desktop/job_pipeline && source .venv/bin/activate
    python tools/oracle_browser_test.py "https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/job/354352/"

Browsers tried: real Chrome, Playwright's own Chromium, Firefox, WebKit (Safari's engine). Install missing ones once:
    python -m playwright install chromium firefox webkit
"""
from __future__ import annotations

import sys

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else \
    "https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/job/354352/"
APPLY = ["button:has-text('Apply')", "a:has-text('Apply')", "[aria-label*='Apply' i]"]


def what_is_on(page) -> str:
    try:
        body = (page.inner_text("body", timeout=5000) or "").lower()
    except Exception as e:
        return f"cannot read page ({type(e).__name__})"
    found = [w for w in ("create account", "sign in", "sign up", "email address", "password",
                         "verification code", "first name", "resume") if w in body]
    return ", ".join(found) or f"no form words (page text {len(body)} chars)"


def try_browser(label, launch) -> None:
    print(f"\n=== {label}", flush=True)
    browser = None
    try:
        browser = launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        crashed = []
        page.on("crash", lambda *_: crashed.append(True))
        page.goto(URL, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(6000)
        print("  job page opened:", page.title()[:70], "| shows:", what_is_on(page), flush=True)
        clicked = False
        for sel in APPLY:
            try:
                page.locator(sel).first.click(timeout=4000)
                clicked = True
                break
            except Exception:
                continue
        print("  clicked Apply:", clicked, flush=True)
        page.wait_for_timeout(8000)
        if crashed or page.is_closed():
            print("  RESULT: CRASHED after Apply", flush=True)
        else:
            print("  RESULT: LOADED after Apply | shows:", what_is_on(page), "|", page.url[:90], flush=True)
    except Exception as e:
        msg = str(e).splitlines()[0][:200]
        dead = any(k in msg.lower() for k in ("closed", "crash", "disconnected"))
        print("  RESULT:", "CRASHED/CLOSED" if dead else "ERROR", "-", msg, flush=True)
    finally:
        try:
            if browser:
                browser.close()
        except Exception:
            pass


with sync_playwright() as p:
    try_browser("Google Chrome (what the pipeline uses)", lambda: p.chromium.launch(channel="chrome", headless=False))
    try_browser("Chromium (Playwright's own)", lambda: p.chromium.launch(headless=False))
    try_browser("Firefox", lambda: p.firefox.launch(headless=False))
    try_browser("WebKit (Safari's engine)", lambda: p.webkit.launch(headless=False))
print("\nDone. Paste everything above back to Claude.")
