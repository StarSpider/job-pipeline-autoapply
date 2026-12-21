"""Jobs rejected for good (too senior, Easy Apply, ...): never opened or scored again.

Kept on this Mac in data/rejected.json (job ids + normalised URLs) and mirrored to the
sheet's Rejected tab so you can see why.
"""

from __future__ import annotations

import json
from pathlib import Path

from .config import PROJECT_DIR
from .jobid import normalize_url

REJECTED = PROJECT_DIR / "data" / "rejected.json"


def load(path: Path | None = None) -> dict:
    path = path or REJECTED
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else {"ids": [], "urls": []}
    except Exception:
        return {"ids": [], "urls": []}


def has_id(job_id: str, path: Path | None = None) -> bool:
    return bool(job_id) and job_id in load(path)["ids"]


def contains(job, path: Path | None = None) -> bool:
    d = load(path)
    return (job.job_id and job.job_id in d["ids"]) or (job.url and normalize_url(job.url) in d["urls"])


def add(job, reason: str, book=None, path: Path | None = None) -> None:
    """Record a rejected job locally, and in the Rejected tab when a sheet is given."""
    path = path or REJECTED
    d = load(path)
    if job.job_id and job.job_id not in d["ids"]:
        d["ids"].append(job.job_id)
    u = normalize_url(job.url) if job.url else ""
    if u and u not in d["urls"]:
        d["urls"].append(u)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(d, indent=1))
    if book is not None:
        book.record_rejected(job, reason)
