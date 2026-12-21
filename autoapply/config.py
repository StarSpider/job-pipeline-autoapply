"""Paths and constants shared by the whole pipeline."""

from __future__ import annotations

import json
import os
from pathlib import Path

# Project folder (job_pipeline/).
PROJECT_DIR = Path(__file__).resolve().parent.parent

# Private state lives outside the project folder so it is never shared or committed:
# Google OAuth client + token, the sheet/doc IDs, the browser profile.
STATE_DIR = Path(os.environ.get("JOB_PIPELINE_HOME", Path.home() / ".job_pipeline")).expanduser()

OAUTH_CLIENT_FILE = STATE_DIR / "google_oauth_client.json"   # downloaded from Google Cloud once
TOKEN_FILE = STATE_DIR / "google_token.json"                 # written after you approve access
STATE_FILE = STATE_DIR / "state.json"                        # sheet id, log doc ids, last Gmail check
BROWSER_ENGINE = (os.environ.get("AUTOAPPLY_BROWSER") or "chromium").lower()   # chromium (default) | firefox | chrome
BROWSER_ENGINE = "webkit" if BROWSER_ENGINE == "safari" else BROWSER_ENGINE
if BROWSER_ENGINE not in ("chromium", "firefox", "webkit", "chrome"):
    BROWSER_ENGINE = "chromium"            # empty or unknown value: Playwright's Chromium
BROWSER_PROFILE_DIR = STATE_DIR / ("browser-profile" if BROWSER_ENGINE == "chrome" else f"browser-profile-{BROWSER_ENGINE}")
# ^ the pipeline's own profile: separate from your everyday browser, and one per engine (they can't share one)

LOCAL_LOG_DIR = PROJECT_DIR / "logs"                          # every step is written here first
RESUMES_DIR = PROJECT_DIR / "resumes"
TEMPLATE_DIR = PROJECT_DIR / "templates"

# Least access that does the job:
#  - drive.file: create and edit ONLY the sheet and log docs this app made (not your other files)
#  - gmail.readonly: read emails; cannot send, delete or change anything
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/gmail.readonly",
]

SHEET_TITLE = "Job auto-apply"
LOG_DOC_TITLE = "Auto-apply logs {month}"          # one Google Doc per month, e.g. 2026-12
LOG_DOC_MAX_CHARS = 900_000                         # Google Docs stops near 1.02M characters


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True))
    tmp.replace(STATE_FILE)
