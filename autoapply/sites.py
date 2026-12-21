"""Which site a job link belongs to, whether it may be opened, and where its form lives."""

from __future__ import annotations

import re
from urllib.parse import urlparse

_KNOWN = [
    ("greenhouse", r"greenhouse\.io$"), ("lever", r"lever\.co$"), ("ashby", r"ashbyhq\.com$"),
    ("workday", r"myworkdayjobs\.com$|myworkdaysite\.com$|workday\.com$"),
    ("smartrecruiters", r"smartrecruiters\.com$"), ("keka", r"keka\.com$"), ("zoho", r"zohorecruit\."),
    ("darwinbox", r"darwinbox\."), ("icims", r"icims\.com$"), ("successfactors", r"successfactors\."),
    ("taleo", r"taleo\.net$"), ("instahyre", r"instahyre\.com$"), ("wellfound", r"wellfound\.com$|angel\.co$"),
    ("linkedin", r"linkedin\.com$"), ("naukri", r"naukri\.com$"),
    ("oraclehcm", r"^[a-z0-9-]+\.fa\.(?:[a-z0-9-]+\.)?(?:ocs\.)?oraclecloud\d*\.com$"),
    ("njoyn", r"(^|\.)njoyn\.com$"),
]

# Job boards whose links are never used: a job whose apply link is on one of these is ignored (not scored,
# not opened, not put on the Manual Apply tab).
IGNORED_HOSTS = ("hirist.com", "hirist.tech", "indeed.com")

# Portals that always need an account made by hand (or crash the automated browser): the job goes straight to
# Manual Apply with its link, without spending anything on scoring or a resume.
MANUAL_ONLY = {
    "oraclehcm": "Oracle Recruiting Cloud needs a hand-made account and crashes the automated browser: "
                 "apply with the link",
    "njoyn": "This portal needs an account made by hand before applying: apply with the link",
}


def is_ignored(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in IGNORED_HOSTS)


def site_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for name, pat in _KNOWN:
        if re.search(pat, host):
            return name
    return "company site"


def is_blocked(url: str, never_open: list[str]) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in never_open)


def apply_url(url: str, site: str) -> str:
    """Lever and Ashby keep the form on a sub-page; everything else opens as given."""
    u = urlparse(url)
    path = u.path.rstrip("/")
    if site == "lever" and not path.endswith("/apply"):
        path += "/apply"
    elif site == "ashby" and not path.endswith("/application"):
        path += "/application"
    else:
        return url
    return u._replace(path=path).geturl()
