#!/usr/bin/env python3
"""Find the real job board of each company in a candidate list.

Tries each company's name as a slug on the job boards career-ops can read
(Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee) and keeps the
ones that answer with real postings. Writes a TSV you can paste into a sheet.

    python3 tools/find_boards.py candidates.tsv -o boards.tsv
    python3 tools/find_boards.py candidates.tsv --only "India fintech"

Only the Python standard library, no API keys, no AI, nothing is written
anywhere except the output file.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TIMEOUT = 8
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 board-finder"

# the user's target roles, so each board reports how many openings actually fit.
TITLES = [
    "backend", "java", "spring", "microservice", "platform engineer",
    "payments", "fraud", "software engineer", "sde", "software development engineer",
]
INDIA = [
    "india", "bengaluru", "bangalore", "hyderabad", "pune", "gurugram", "gurgaon",
    "noida", "mumbai", "chennai", "delhi", "kolkata", "ahmedabad", "remote",
]

_DROP = re.compile(
    r"\b(private|pvt|limited|ltd|inc|llc|corp|corporation|company|global tech|"
    r"technologies|technology|labs|group|holdings|india|in india|software)\b", re.I)


def slugs(name: str) -> list[str]:
    """Slugs worth trying for a company name, most likely first."""
    name = re.sub(r"\(.*?\)", " ", name)
    plain = re.sub(r"[^a-z0-9 ]+", " ", name.lower())
    trimmed = _DROP.sub(" ", plain)
    out: list[str] = []
    for base in (plain, trimmed):
        words = base.split()
        if not words:
            continue
        joined = "".join(words)
        out += [joined, "-".join(words)]
        for tail in ("inc", "india", "hq", "tech"):
            out.append(joined + tail)
        out.append(words[0])
        if len(words) > 1:
            out.append("".join(w[0] for w in words))
    seen: set[str] = set()
    return [s for s in out if len(s) > 2 and not (s in seen or seen.add(s))]


def get(url: str) -> object | None:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            if r.status != 200:
                return None
            return json.loads(r.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError,
            TimeoutError, ValueError, OSError):
        return None


def _rows(obj, *keys):
    for k in keys:
        if isinstance(obj, dict) and isinstance(obj.get(k), list):
            return obj[k]
    return obj if isinstance(obj, list) else []


# Each probe returns (board_url, [(title, location), ...]) or None.
def greenhouse(slug):
    d = get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=false")
    jobs = _rows(d, "jobs")
    if not jobs:
        return None
    return (f"https://job-boards.greenhouse.io/{slug}",
            [(j.get("title", ""), (j.get("location") or {}).get("name", "")) for j in jobs])


def lever(slug):
    d = get(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    jobs = _rows(d)
    if not jobs:
        return None
    return (f"https://jobs.lever.co/{slug}",
            [(j.get("text", ""), (j.get("categories") or {}).get("location", "") or "") for j in jobs])


def ashby(slug):
    d = get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    jobs = _rows(d, "jobs")
    if not jobs:
        return None
    return (f"https://jobs.ashbyhq.com/{slug}",
            [(j.get("title", ""), j.get("location", "") or "") for j in jobs])


def smartrecruiters(slug):
    d = get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100")
    jobs = _rows(d, "content")
    if not jobs:
        return None
    locs = []
    for j in jobs:
        lo = j.get("location") or {}
        locs.append((j.get("name", ""), " ".join(str(lo.get(k, "")) for k in ("city", "region", "country"))))
    return (f"https://careers.smartrecruiters.com/{slug}", locs)


def workable(slug):
    d = get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true")
    jobs = _rows(d, "jobs")
    if not jobs:
        return None
    return (f"https://apply.workable.com/{slug}",
            [(j.get("title", ""), j.get("location", "") or j.get("city", "") or "") for j in jobs])


def recruitee(slug):
    d = get(f"https://{slug}.recruitee.com/api/offers/")
    jobs = _rows(d, "offers")
    if not jobs:
        return None
    return (f"https://{slug}.recruitee.com",
            [(j.get("title", ""), j.get("location", "") or "") for j in jobs])


def bamboohr(slug):
    d = get(f"https://{slug}.bamboohr.com/careers/list")
    jobs = _rows(d, "result")
    if not jobs:
        return None
    locs = []
    for j in jobs:
        lo = j.get("location") or {}
        locs.append((j.get("jobOpeningName", ""), " ".join(str(lo.get(k, "")) for k in ("city", "state", "country"))))
    return (f"https://{slug}.bamboohr.com/careers", locs)


def pinpoint(slug):
    d = get(f"https://{slug}.pinpointhq.com/postings.json")
    jobs = _rows(d, "data")
    if not jobs:
        return None
    out = []
    for j in jobs:
        a = j.get("attributes") or j
        lo = a.get("location") or {}
        name = lo.get("name", "") if isinstance(lo, dict) else str(lo)
        out.append((a.get("title", ""), name))
    return (f"https://{slug}.pinpointhq.com", out)


ATS = [("greenhouse", greenhouse), ("lever", lever), ("ashby", ashby),
       ("smartrecruiters", smartrecruiters), ("workable", workable), ("bamboohr", bamboohr),
       ("recruitee", recruitee), ("pinpoint", pinpoint)]
BY_NAME = dict(ATS)


def hits(jobs, words):
    return sum(1 for t, l in jobs if any(w in f"{t} {l}".lower() for w in words))


def probe(row: dict) -> dict:
    name = row["company"]
    out = dict(row, ats="", slug="", board_url="", open_jobs="", india_jobs="", matching_jobs="", status="not found")

    tries: list[tuple[str, str]] = []
    hint = (row.get("hint") or "").strip()
    if ":" in hint:
        a, s = hint.split(":", 1)
        if a in BY_NAME:
            tries.append((a, s))
    for s in slugs(name):
        tries += [(a, s) for a, _ in ATS]

    for ats, slug in tries:
        try:
            found = BY_NAME[ats](slug)
        except Exception:
            found = None
        if found:
            url, jobs = found
            out.update(ats=ats, slug=slug, board_url=url, open_jobs=len(jobs),
                       india_jobs=hits(jobs, INDIA), matching_jobs=hits(jobs, TITLES),
                       status="found" if len(slug) > 4 or " " not in name else "check name")
            return out
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("candidates", help="TSV with columns: category, company, city, hint")
    p.add_argument("-o", "--out", default="boards.tsv")
    p.add_argument("--only", default="", help="only this category")
    p.add_argument("--workers", type=int, default=20)
    a = p.parse_args()

    with open(a.candidates, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if r.get("company")]
    if a.only:
        rows = [r for r in rows if r.get("category") == a.only]
    if not rows:
        print("no companies to check", file=sys.stderr)
        return 1

    print(f"checking {len(rows)} companies on 8 job boards; this takes a few minutes")
    done = 0
    results = []
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        for r in pool.map(probe, rows):
            results.append(r)
            done += 1
            if r["board_url"]:
                note = f"{r['ats']}  {r['open_jobs']} jobs, {r['matching_jobs']} matching your roles"
            else:
                note = "no board found"
            print(f"  [{done}/{len(rows)}] {r['company']}: {note}", flush=True)

    cols = ["category", "company", "city", "ats", "slug", "board_url", "open_jobs",
            "india_jobs", "matching_jobs", "status"]
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(results)
    found = sum(1 for r in results if r["board_url"])
    print(f"\n{found} of {len(results)} companies have a readable board -> {Path(a.out).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
