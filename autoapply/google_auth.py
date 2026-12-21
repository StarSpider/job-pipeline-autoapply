"""Google sign-in for the pipeline (one-time approval in your browser).

Permissions asked for (and nothing more):
  drive.file      create and edit only the sheet and log docs this app made
  gmail.readonly  read emails (verification links/codes, employer replies)
"""

from __future__ import annotations

from .config import GOOGLE_SCOPES, OAUTH_CLIENT_FILE, STATE_DIR, TOKEN_FILE, load_state, save_state


def credentials(interactive: bool = True):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), GOOGLE_SCOPES)
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    else:
        if not interactive:
            raise RuntimeError("Google access not set up yet. Run: python -m autoapply setup")
        if not OAUTH_CLIENT_FILE.exists():
            raise FileNotFoundError(
                f"Missing {OAUTH_CLIENT_FILE}. Download the OAuth client JSON from Google Cloud "
                "(see SETUP.md, step 3) and save it there.")
        flow = InstalledAppFlow.from_client_secrets_file(str(OAUTH_CLIENT_FILE), GOOGLE_SCOPES)
        creds = flow.run_local_server(port=0, prompt="consent")
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(creds.to_json())
    TOKEN_FILE.chmod(0o600)
    return creds


def spreadsheet(creds, title: str):
    """Open the pipeline's sheet, creating it the first time."""
    import gspread

    gc = gspread.authorize(creds)
    state = load_state()
    if state.get("sheet_id"):
        return gc.open_by_key(state["sheet_id"])
    ss = gc.create(title)
    state["sheet_id"] = ss.id
    save_state(state)
    try:
        ss.del_worksheet(ss.sheet1) if len(ss.worksheets()) > 1 else None
    except Exception:
        pass
    return ss


def docs_service(creds):
    from googleapiclient.discovery import build

    return build("docs", "v1", credentials=creds, cache_discovery=False)


def gmail_service(creds):
    from googleapiclient.discovery import build

    return build("gmail", "v1", credentials=creds, cache_discovery=False)
