"""Learn from what you type by hand.

`python -m autoapply learn URL` opens the form in the pipeline's browser. You fill each page yourself, press
Enter in the Terminal, and every answer you typed is read back from the page:
  - a question the Q/A tab has never seen is added as READY, so the next job fills it automatically;
  - a question that has a different answer in Q/A gets your value in its Suggested Answer column (nothing is
    overwritten: you decide);
  - sensitive questions (demographics, disability, veteran, salary...), passwords and files are never recorded.
"""

from __future__ import annotations

import re

from .match import is_sensitive

_EMPTY = re.compile(r"^\s*(|select\.*|select an? .*|please select.*|choose.*|--+|none)\s*$", re.I)
_SKIP_TYPES = {"file"}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def record_page(book, fields, seen_at: str) -> dict:
    """Read the fields you filled on the current page into the Q/A tab. Returns counts and what was learned."""
    out = {"new": [], "differs": [], "same": 0, "skipped": 0}
    for f in fields:
        val = (f.value or "").strip()
        if (f.type in _SKIP_TYPES or not (f.label or "").strip() or _EMPTY.match(val)
                or re.search(r"password|passcode|\botp\b|verification code", f.label, re.I)):
            out["skipped"] += 1
            continue
        if is_sensitive(f.label):
            out["skipped"] += 1
            continue
        hit = book.lookup(f.label)
        if not hit:
            entry = book.add_answered(f.label, f.type, f.options, val, seen_at,
                                      note="Learned from what you entered by hand. Correct it here if it is wrong.")
            out["new"].append((entry["id"], f.label, val))
            continue
        have = (hit.get("answer") or "").strip()
        if hit.get("status") != "READY" or not have:
            out["skipped"] += 1
            continue
        if _norm(have) == _norm(val) or _norm(val) in {_norm(x) for x in re.split(r"\s*\|\s*", have)} or "[[AI" in have:
            out["same"] += 1
            continue
        book.suggest(hit["target"]["id"], f"{val}   (you entered this at {seen_at}; replace Your Answer if it is better)")
        out["differs"].append((hit["target"]["id"], f.label, have, val))
    book.flush()
    return out


def learn_from_open_form(browser, book, seen_at: str) -> None:
    """After a review: read the form that is open now and save what you typed or changed into Q/A."""
    from . import page as P

    try:
        pages = [p for p in browser.pages if not p.is_closed() and p.url not in ("", "about:blank")]
        if not pages:
            return
        res = record_page(book, P.read_current_fields(pages[-1]), seen_at)
    except Exception as e:                       # learning is a bonus: never break the review
        print(f"(Could not learn from the form: {str(e)[:100]})")
        return
    for qid, label, val in res["new"]:
        print(f"  + {qid} learned: {label[:60]} = {val[:40]}")
    for qid, label, have, val in res["differs"]:
        print(f"  ~ {qid} {label[:50]}: Q/A has '{have[:30]}', the form had '{val[:30]}' (see Suggested Answer)")
    print(f"Learned from this form: {len(res['new'])} new, {len(res['differs'])} different from Q/A "
          f"(sensitive questions, files and empty fields are never recorded).")
