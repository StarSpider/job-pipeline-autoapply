"""`python -m autoapply doctor`: checks every setup step and says what is missing and how to fix it."""

from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .config import (BROWSER_PROFILE_DIR, OAUTH_CLIENT_FILE, PROJECT_DIR, TOKEN_FILE, load_state)

OK, BAD, WARN = "OK  ", "FIX ", "NOTE"


def _line(status: str, step: str, text: str, fix: str = "") -> bool:
    print(f"[{status}] {step:<5} {text}" + (f"\n             -> {fix}" if fix and status != OK else ""))
    return status != BAD


def check() -> int:
    ok = True
    print("Setup check (step numbers match SETUP.md)\n")

    # ---- step 2: Python and packages
    v = sys.version_info
    ok &= _line(OK if v >= (3, 11) else BAD, "2", f"Python {v.major}.{v.minor}", "brew install python@3.12, then recreate .venv")
    missing = [m for m in ("gspread", "googleapiclient", "google_auth_oauthlib", "playwright", "anthropic",
                           "fastapi", "uvicorn") if importlib.util.find_spec(m) is None]
    ok &= _line(OK if not missing else BAD, "2", "Python packages" + (f" missing: {', '.join(missing)}" if missing else ""),
                "source .venv/bin/activate && pip install -r requirements.txt")

    # ---- step 3: browsers
    chrome = Path("/Applications/Google Chrome.app").exists()
    _line(OK if chrome else WARN, "3", "Google Chrome installed" if chrome else "Google Chrome not found (bundled Chromium will be used)",
          "Install Chrome from google.com/chrome: Google sign-in works best in real Chrome")
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            exe = Path(p.chromium.executable_path)
        ok &= _line(OK if exe.exists() else BAD, "3", "Playwright Chromium (for tests)", "python -m playwright install chromium")
    except Exception:
        ok &= _line(BAD, "3", "Playwright not usable", "pip install -r requirements.txt && python -m playwright install chromium")

    # ---- step 4: LaTeX
    tex = shutil.which("pdflatex")
    if not tex:
        ok &= _line(BAD, "4", "pdflatex not found", "brew install --cask basictex, open a new terminal, then step 4's tlmgr line")
    else:
        tmpl = PROJECT_DIR / "templates" / "Resume_Template.tex"
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "t.tex").write_text(tmpl.read_text())
            r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "t.tex"], cwd=d,
                               capture_output=True, text=True, timeout=120)
            good = r.returncode == 0 and (Path(d) / "t.pdf").exists()
            err = next((l for l in r.stdout.splitlines() if l.startswith("!") or ".sty' not found" in l), "")
        ok &= _line(OK if good else BAD, "4", "Resume template compiles" if good else f"Template does not compile: {err}",
                    "sudo tlmgr install titlesec enumitem xcolor colortbl (add any package named in the error)")

    # ---- step 5: Anthropic key
    ok &= _line(OK if os.environ.get("ANTHROPIC_API_KEY") else BAD, "5", "ANTHROPIC_API_KEY set",
                "echo 'export ANTHROPIC_API_KEY=sk-ant-...' >> ~/.zshrc && source ~/.zshrc")

    # ---- steps 6-7: Google
    ok &= _line(OK if OAUTH_CLIENT_FILE.exists() else BAD, "6", "Google OAuth client file",
                f"Download the Desktop-app OAuth JSON and save it as {OAUTH_CLIENT_FILE}")
    state = load_state()
    ok &= _line(OK if TOKEN_FILE.exists() and state.get("sheet_id") else BAD, "7", "Google access approved and sheet created",
                "python -m autoapply setup")
    if TOKEN_FILE.exists() and state.get("sheet_id"):
        try:
            from . import google_auth
            from .config import SHEET_TITLE
            from .sheet.book import Book
            from .sheet.store import GoogleSheetStore
            book = Book(GoogleSheetStore(google_auth.spreadsheet(google_auth.credentials(interactive=False), SHEET_TITLE)))
            login = book.login()
            gaps = [k for k in ("gmail", "email", "password") if not login[k]]
            ok &= _line(OK if not gaps else BAD, "8", "Login tab" + (f" missing: {', '.join(gaps)}" if gaps else " filled"),
                        "Fill the Login tab in the Google Sheet")
            basics = ["First Name", "Last Name", "Email", "Phone", "Resume/CV"]
            q = {x["question"]: x for x in book.questions()}
            todo = [b for b in basics if q.get(b, {}).get("status") != "READY"]
            _line(OK if not todo else WARN, "8", "Common Q/A answers" + (f" still open: {', '.join(todo)}" if todo else " ready"),
                  "Answer them in the Q/A tab and set Status to READY")
            s = book.settings()
            _line(OK if s.linkedin_titles else WARN, "8", "LinkedIn search titles" + ("" if s.linkedin_titles else " empty"),
                  "Settings tab: LinkedIn search titles and locations")
            ok &= _line(OK if (s.career_ops_dir / "batch" / "batch-runner.sh").exists() else BAD, "10",
                        f"career-ops folder {s.career_ops_dir}", "Install career-ops (step 10) or fix Settings > career-ops folder")
            _line(OK, "8", f"Mode: {'SUBMIT' if s.submit else 'DRY RUN'}")
        except Exception as e:
            ok &= _line(BAD, "7", f"Cannot open the Google Sheet: {e}", "python -m autoapply setup")

    # ---- step 9: pipeline browser sign-ins
    signed = BROWSER_PROFILE_DIR.exists() and any(BROWSER_PROFILE_DIR.iterdir())
    ok &= _line(OK if signed else BAD, "9", "Pipeline Chrome profile (Google + LinkedIn sign-in)",
                "python -m autoapply browser-login")

    # ---- step 10: career-ops and its tools
    ok &= _line(OK if shutil.which("node") else BAD, "10", "Node.js (career-ops)", "brew install node")
    ok &= _line(OK if shutil.which("claude") else BAD, "10", "Claude Code CLI (career-ops scoring)",
                "curl -fsSL https://claude.ai/install.sh | bash")

    # ---- step 13: panel
    ok &= _line(OK if (PROJECT_DIR / "panel" / "dist" / "index.html").exists() else BAD, "13", "Control panel page built",
                "cd panel && npm install && npm run build")
    _line(OK if state.get("panel_pin") else WARN, "13", "Control panel PIN" + (" set" if state.get("panel_pin") else " not set yet"),
          "python -m autoapply panel --set-pin")

    print("\nAll required steps are done." if ok else "\nFix the [FIX] lines above, then run this check again.")
    return 0 if ok else 1
