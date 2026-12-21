"""Job IDs and URL normalisation, used by the duplicate check.

Job ID = the company's own requisition/posting ID when we can see one,
otherwise an ID built from the site and the posting number (or a short hash).
"""

from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qs, urlparse, urlunparse

_REQ_IN_TEXT = re.compile(
    r"\b(?:job\s*id|requisition(?:\s*id)?|req(?:uisition)?\s*(?:id|no\.?|number|#)|posting\s*id|job\s*code)"
    r"\s*[:#]?\s*([A-Z]{0,5}[-_]?\d[\w-]{2,20})",
    re.I,
)

# RippleHire and some SPA boards keep the job id in the #fragment: usource.ripplehire.com/
# candidate/?token=...#detail/job/67671. Dropping it makes every job on the board look like one job.
_ID_IN_FRAGMENT = re.compile(r"(?:job|jobs|posting|position)[/-](\d+)", re.I)

_ID_PARAMS = ("gh_jid", "jobid", "job_id", "jobId", "reqid", "req_id", "requisitionid", "id", "jid", "currentJobId")


def normalize_url(url: str) -> str:
    """Same posting -> same string: lower-case host, no tracking params, no /apply suffix."""
    try:
        u = urlparse(url.strip())
    except ValueError:
        return url.strip().lower()
    keep = {k: v for k, v in parse_qs(u.query).items() if k in _ID_PARAMS}
    query = "&".join(f"{k}={v[0]}" for k, v in sorted(keep.items()))
    path = re.sub(r"/(apply|application)/?$", "", u.path).rstrip("/")
    frag = _ID_IN_FRAGMENT.search(u.fragment or "")
    return urlunparse(("https", u.netloc.lower().removeprefix("www."), path, "", query,
                       f"job/{frag.group(1)}" if frag else ""))


def job_id_from(url: str, page_text: str = "") -> str:
    m = _REQ_IN_TEXT.search(page_text or "")
    if m:
        return m.group(1).upper()
    u = urlparse(url)
    host, path, qs = u.netloc.lower(), u.path, parse_qs(u.query)
    if (frag := _ID_IN_FRAGMENT.search(u.fragment or "")):
        return f"{host.split('.')[-2].upper()[:4]}-{frag.group(1)}"
    if "gh_jid" in qs:
        return f"GH-{qs['gh_jid'][0]}"
    if "greenhouse.io" in host and (m := re.search(r"/jobs/(\d+)", path)):
        return f"GH-{m.group(1)}"
    if "lever.co" in host and (m := re.search(r"/([0-9a-f-]{36})", path)):
        return f"LV-{m.group(1)[:8]}"
    if "ashbyhq.com" in host and (m := re.search(r"/([0-9a-f-]{36})", path)):
        return f"AS-{m.group(1)[:8]}"
    if "myworkdayjobs.com" in host and (m := re.search(r"_(R-?\d+|JR-?\d+|\d{5,})", path, re.I)):
        return f"WD-{m.group(1).upper()}"
    if "smartrecruiters.com" in host and (m := re.search(r"/(\d{9,})", path)):
        return f"SR-{m.group(1)}"
    if "linkedin.com" in host:
        m = re.search(r"/jobs/view/(\d+)", path) or (re.match(r"(\d+)", qs.get("currentJobId", [""])[0]))
        if m:
            return f"LI-{m.group(1)}"
    for p in _ID_PARAMS:
        if p in qs and qs[p][0]:
            return f"{host.split('.')[-2].upper()[:4]}-{qs[p][0]}"
    return "X-" + hashlib.sha1(normalize_url(url).encode()).hexdigest()[:10]


def req_core(job_id: str) -> str:
    """The posting number inside a Job ID, whatever the site prefix: WD-179075, 179075 and R-179075 -> 179075.
    Used with the company name to spot one posting reached through two sites (Workday and the careers site)."""
    if (job_id or "").upper().startswith("X-"):        # a hash, not a posting number
        return ""
    m = re.findall(r"\d{5,}", job_id or "")
    return m[-1] if m else ""


def company_key(company: str) -> str:
    """First word of the company name: "Vanguard India" and "Vanguard" -> "vanguard"."""
    w = re.findall(r"[a-z0-9]+", (company or "").lower())
    return w[0] if w else ""
