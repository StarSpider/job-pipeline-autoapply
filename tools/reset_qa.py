"""Clear the Q/A tab and start it again with a fresh set of questions.

    python tools/reset_qa.py

1. Saves every current Q/A row to backup/qa-<date-time>.csv (your old answers are kept there).
2. Clears all Q/A rows (the header stays).
3. Adds the starting questions (name, email, phone, resume, ...) and the sensitive questions
   (pay, notice, sponsorship, relatives at the company, consent, ...), all marked NEEDS ANSWER,
   except Resume/CV, which is always the resume built for each job.
Stop the panel and any run first: a run writes to the Q/A tab.
"""

from __future__ import annotations

import csv
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from autoapply import google_auth                     # noqa: E402
from autoapply.config import SHEET_TITLE              # noqa: E402
from autoapply.sheet import schema as S               # noqa: E402
from autoapply.sheet.book import Book                 # noqa: E402
from autoapply.sheet.store import GoogleSheetStore    # noqa: E402


def main() -> None:
    creds = google_auth.credentials(interactive=True)
    store = GoogleSheetStore(google_auth.spreadsheet(creds, SHEET_TITLE))
    store.ensure_tab(S.QA)                             # header incl. "Also Asked As"
    ws = store._ws(S.QA.name)
    values = ws.get_all_values()

    backup = ROOT / "backup" / f"qa-{datetime.now():%Y-%m-%d_%H-%M-%S}.csv"
    backup.parent.mkdir(parents=True, exist_ok=True)
    with backup.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(values)
    print(f"Saved {max(0, len(values) - 1)} old Q/A rows to {backup}")

    ws.batch_clear([f"A2:ZZ{max(len(values), 2) + 10}"])
    store.tables.pop(S.QA.name, None)
    print("Cleared the Q/A tab")

    book = Book(store)
    for i, item in enumerate(S.SEED_QUESTIONS, start=1):
        q, ftype, options, answer, notes = (*item, "", "", "")[:5]
        store.append(S.QA.name, {
            "ID": f"Q{i:03d}", "Question": q, "Field Type": ftype, "Options Seen": options,
            "Your Answer": answer, "Status": "READY" if answer else "NEEDS ANSWER",
            "Times Seen": 0, "Notes": notes,
        })
    store.flush()
    added = book.ensure_sensitive_questions()
    store.flush()
    total = len(book.questions(refresh=True))
    print(f"Added {len(S.SEED_QUESTIONS)} starting questions and {added} sensitive questions ({total} in all).")
    print("Open the Q/A tab, fill Your Answer and set Status to READY (or LEAVE BLANK).")


if __name__ == "__main__":
    main()
