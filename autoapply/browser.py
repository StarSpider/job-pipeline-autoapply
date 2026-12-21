"""The pipeline's own browser: your Mac's Google Chrome with a separate profile that keeps
its sign-ins (Google, LinkedIn, portals) between runs. Your everyday Chrome profile is untouched."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from .config import BROWSER_ENGINE, BROWSER_PROFILE_DIR
from .platform_compat import kill_browser_hint

CHROME_APP = Path("/Applications/Google Chrome.app")


@contextmanager
def pipeline_browser(headless: bool = False):
    from playwright.sync_api import sync_playwright

    BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        # Keep Playwright's default cookie store (--password-store=basic, --use-mock-keychain):
        # browser-login and every run must use the same one, or saved sign-ins look signed out.
        kwargs = dict(user_data_dir=str(BROWSER_PROFILE_DIR), headless=headless,
                      viewport={"width": 1280, "height": 900}, accept_downloads=False)
        if BROWSER_ENGINE == "chromium":
            # Playwright's own Chromium, started without the "automation" markers that make Google refuse
            # sign-in ("This browser or app may not be secure"). You still sign in yourself, by hand.
            try:
                ctx = p.chromium.launch_persistent_context(
                    ignore_default_args=["--enable-automation"],
                    args=["--disable-blink-features=AutomationControlled"], **kwargs)
            except Exception as e:
                raise RuntimeError(
                    "Could not start the pipeline's Chromium. If it says the browser is missing, run:  "
                    "python -m playwright install chromium   Otherwise the profile may be in use by another "
                    "window: quit it with  " + kill_browser_hint() + "  and try again.\n"
                    f"Chromium said: {e}") from e
        elif BROWSER_ENGINE in ("webkit", "safari"):
            # Playwright's WebKit build: the engine Safari is built on (not the Safari app itself).
            try:
                ctx = p.webkit.launch_persistent_context(**kwargs)
            except Exception as e:
                raise RuntimeError(
                    "Could not start the pipeline's WebKit. If it says the browser is missing, run:  "
                    "python -m playwright install webkit   Otherwise the profile may be in use by another "
                    f"window.\nWebKit said: {e}") from e
        elif BROWSER_ENGINE == "firefox":
            # Firefox (Playwright's build): Chrome 159 crashed the pipeline's runs on some pages.
            # Switch back with  AUTOAPPLY_BROWSER=chrome  in the Terminal before starting.
            try:
                ctx = p.firefox.launch_persistent_context(**kwargs)
            except Exception as e:
                raise RuntimeError(
                    "Could not start the pipeline's Firefox. If it says the browser is missing, run:  "
                    "python -m playwright install firefox   Otherwise the profile may be in use by another "
                    "window: quit it with  " + kill_browser_hint() + "  and try again.\n"
                    f"Firefox said: {e}") from e
        elif not CHROME_APP.exists():
            ctx = p.chromium.launch_persistent_context(**kwargs)                     # bundled Chromium
        else:
            try:
                ctx = p.chromium.launch_persistent_context(channel="chrome", **kwargs)   # real Chrome
            except Exception as e:
                raise RuntimeError(
                    "Could not start the pipeline's Chrome. Most often the profile is in use by another "
                    "window: quit it with  " + kill_browser_hint() + "  and try again.\n"
                    f"Chrome said: {e}") from e
        try:
            yield ctx
        finally:
            ctx.close()
