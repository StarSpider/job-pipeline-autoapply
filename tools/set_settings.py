"""Change values on the Settings tab from the Terminal.

    python tools/set_settings.py                        # the changes agreed on 16 Dec (see AGREED)
    python tools/set_settings.py "Setting name" value   # any one setting

Adds any missing Settings rows first (e.g. "Max LinkedIn job age (hours)"). Stop the panel and any run first.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from autoapply import google_auth                     # noqa: E402
from autoapply.config import SHEET_TITLE              # noqa: E402
from autoapply.sheet import schema as S               # noqa: E402
from autoapply.sheet.book import Book                 # noqa: E402
from autoapply.sheet.store import GoogleSheetStore    # noqa: E402

AGREED = {
    "Max LinkedIn jobs to open per run": "25",
    "Max LinkedIn job age (hours)": "48",
    "Max submissions per run": "100",
    "career-ops portal scan": "YES",
    "AI model": "claude-sonnet-5-5",
    "AI model for form questions": "claude-haiku-5-5",
    "AI helps with stuck forms": "YES",
}


def main() -> None:
    changes = {sys.argv[1]: sys.argv[2]} if len(sys.argv) == 3 else AGREED
    creds = google_auth.credentials(interactive=True)
    store = GoogleSheetStore(google_auth.spreadsheet(creds, SHEET_TITLE))
    book = Book(store)
    book.setup()                                       # adds missing rows, keeps existing values
    rows = store.rows(S.SETTINGS.name, refresh=True)
    for name, value in changes.items():
        i = next((k for k, r in enumerate(rows) if r["Setting"] == name), None)
        if i is None:
            print(f'No Settings row called "{name}"; nothing changed for it')
            continue
        old = rows[i]["Value"]
        store.update(S.SETTINGS.name, i + 2, {"Value": value})
        print(f'{name}: {old or "(empty)"} -> {value}')
    store.flush()
    s = book.settings()
    print(f"Now: LinkedIn {s.max_linkedin_jobs} jobs per run, posted less than {s.linkedin_max_age_h:g} hours ago; "
          f"max {s.max_submissions} submissions per run; career-ops portal scan {'YES' if s.careerops_scan else 'NO'}; "
          f"AI model {s.ai_model}, form questions {s.ai_match_model}")


if __name__ == "__main__":
    main()
