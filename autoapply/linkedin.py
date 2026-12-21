"""LinkedIn, using the pipeline's Chrome profile (already signed in with browser-login).

LinkedIn only routes: it says which jobs exist and where to apply. Nothing is judged here and no
job description is read from it - the JD comes from the company's own page, through career-ops.
Every job found is opened (never filtered by title or company), and its Apply button decides:
  - exactly "Easy Apply"                      -> Rejected tab + data/rejected.json, never again
  - "Apply" / "Apply on company website"      -> followed to the company's page; that URL is queued
Only the company name is taken, for the log and the Rejected tab.
Every LinkedIn page load is followed by the pause from Settings (default 30 s).
Any LinkedIn warning, security check or sign-out stops the whole run and sends a Mac notification.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, parse_qsl, quote_plus, unquote, urlencode, urljoin, urlparse, urlunparse

from .notify import notify

POSTED = {"past 24 hours": "r86400", "past week": "r604800", "past month": "r2592000"}
LEVEL = {"internship": "1", "entry level": "2", "associate": "3", "mid-senior level": "4", "director": "5", "executive": "6"}

# Phrases from LinkedIn's own warning screens (not words a job title could contain).
WARNING = re.compile(r"(?i)let.s do a quick security check|complete (this|the) security check|unusual activity|"
                     r"verify (that )?you.re (a )?human|we.ve restricted|temporarily restricted|"
                     r"your account (has been|is) restricted|too many requests|commercial use limit")
WARNING_URL = re.compile(r"/checkpoint/|/authwall|/uas/login|/login\b|/challenge", re.I)

# Current LinkedIn renders result cards with obfuscated class names and no job id in the DOM:
# the id appears in the URL (currentJobId) only once a card is opened.
# Dec 2026 list pages: each card is <div role="button" componentkey="job-card-component-ref-<job id>">
# (class names are obfuscated; the componentkey carries the job id, so no clicking is needed).
CARD = ('[componentkey^="job-card-component-ref-"][role="button"], [data-view-name="job-search-job-card"], '
        '[data-occludable-job-id], .job-card-container')
JOB_ID_IN_URL = re.compile(r"currentJobId=(\d+)")
_AGE = re.compile(r"(\d+)\s*(minute|min|hour|hr|day|week|month|year)s?\s+ago|\b(just now|today|yesterday)\b", re.I)
_UNIT_H = {"minute": 1 / 60, "min": 1 / 60, "hour": 1, "hr": 1, "day": 24, "week": 168, "month": 720, "year": 8760}


def age_hours(text: str) -> float | None:
    """'Posted 5 hours ago' -> 5, '1 day ago' -> 24, 'Reposted 2 weeks ago' -> 336; None when no age is shown."""
    m = _AGE.search(text or "")
    if not m:
        return None
    if m.group(3):
        return {"just now": 0, "today": 0, "yesterday": 24}[m.group(3).lower()]
    return int(m.group(1)) * _UNIT_H[m.group(2).lower()]
# LinkedIn moved search behind an "AI-powered job search" page that renders no cards on a
# direct URL load; its own job lists (Top job picks for you, ...) still do.
AI_SEARCH = re.compile(r"(?i)AI-powered job search|describe the job you.re looking for|"
                      r"tell us what kind of job")

# The guest (signed-out) search page: a teaser list plus a join/sign-in banner, no "Me" menu.
GUEST_BANNER = re.compile(r"(?i)\bjoin now\b|new to linkedin\?|sign in to (see|view)|by clicking continue to join")


class LinkedInStop(Exception):
    """Raised on any LinkedIn warning: the run must stop."""


@dataclass
class LinkedInJob:
    linkedin_id: str
    company: str                 # for the log line and the Rejected tab only
    linkedin_url: str
    easy_apply: bool
    external_url: str
    age_h: float | None = None   # hours since it was posted, when LinkedIn shows it
    too_old: bool = False


class LinkedIn:
    def __init__(self, browser_context, log, *, pause_s: float = 30, base: str = "https://www.linkedin.com",
                 list_pages: int = 0,            # 0 = every page of each list
                 sleep=time.sleep, max_pages: int = 3, max_age_h: float = 0):
        self.max_age_h = max_age_h      # 0 = no limit; else jobs posted this many hours ago or more are not opened
        self.card_age: dict[str, float | None] = {}
        self.ctx = browser_context
        self.log = log
        self.pause_s = pause_s
        self.base = base.rstrip("/")
        self.sleep = sleep
        self.max_pages = max_pages
        self.list_pages = list_pages
        self.page = None

    # ----------------------------------------------------------------- pacing
    def _open(self, url: str):
        if self.page is None or self.page.is_closed():
            self.page = self.ctx.new_page()
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
        except Exception:
            # a failed navigation leaves the page unusable: drop it so the next search gets a fresh one
            try:
                self.page.close()
            except Exception:
                pass
            self.page = None
            raise
        self.page.wait_for_timeout(2500)
        self._check_warning()
        return self.page

    def _pause(self) -> None:
        if self.pause_s:
            self.sleep(self.pause_s)

    def _check_warning(self) -> None:
        p = self.page
        # Only the page title and the top of the page: a job description that mentions
        # "security verification" further down must not stop the run.
        body = p.evaluate("() => document.title + ' ' + (document.body && document.body.innerText || '').slice(0, 600)")
        if WARNING_URL.search(urlparse(p.url).path) or WARNING.search(body):
            why = "LinkedIn shows a warning or security check" if WARNING.search(body) else "LinkedIn signed out"
            self.log.alert("linkedin", f"{why}: run stopped. Open the pipeline's Chrome and check LinkedIn.")
            notify("LinkedIn: run stopped", f"{why}. Open the pipeline's Chrome and check LinkedIn.")
            raise LinkedInStop(why)

    def _check_signed_in(self) -> None:
        """Guest search page: results are a teaser, so stop instead of silently scanning nothing."""
        p = self.page
        try:                                  # the session cookie, not DOM classes: LinkedIn obfuscates those
            if any(c.get("name") == "li_at" for c in self.ctx.cookies()):
                return
        except Exception:
            pass
        text = p.evaluate("() => document.title + ' ' + (document.body && document.body.innerText || '').slice(0, 1500)")
        if GUEST_BANNER.search(text):
            why = "LinkedIn is not signed in in the pipeline's profile: run the browser-login step"
            self.log.alert("linkedin", f"{why}: run stopped.")
            notify("LinkedIn: run stopped", why)
            raise LinkedInStop(why)

    # ----------------------------------------------------------------- search
    def with_age_filter(self, url: str) -> str:
        """A LinkedIn search URL limited to the last max_age_h hours (LinkedIn's own f_TPR=r<seconds> filter)."""
        if not self.max_age_h or not url:
            return url
        u = urlparse(url)
        q = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k != "f_TPR"]
        q.append(("f_TPR", f"r{int(self.max_age_h * 3600)}"))
        return urlunparse(u._replace(query=urlencode(q)))

    def search_url(self, title: str, location: str, posted: str, level: str, start: int = 0) -> str:
        q = f"{self.base}/jobs/search/?keywords={quote_plus(title)}&location={quote_plus(location)}"
        if POSTED.get(posted.strip().lower()):
            q += f"&f_TPR={POSTED[posted.strip().lower()]}"
        if LEVEL.get(level.strip().lower()):
            q += f"&f_E={LEVEL[level.strip().lower()]}"
        return q + (f"&start={start}" if start else "")

    def _ids_on_page(self, page) -> list[str]:
        """Job ids from a results page: links and data-job-id first, then the cards themselves."""
        try:                                  # the result list renders a few seconds after the page
            page.wait_for_selector(CARD, timeout=15000)
        except Exception:
            pass
        self._scroll_list(page)
        found = page.evaluate(r"""() => [...new Set([...document.querySelectorAll(
                '[componentkey^="job-card-component-ref-"], a[href*="/jobs/view/"], [data-job-id], [data-occludable-job-id]')]
            .map(a => ((a.getAttribute('componentkey') || '').match(/^job-card-component-ref-(\d+)$/) || [])[1]
                      || a.getAttribute('data-job-id') || a.getAttribute('data-occludable-job-id')
                      || ((a.getAttribute('href') || '').match(/\/jobs\/view\/(\d+)/) || [])[1])
            .filter(Boolean))]""")
        try:                                   # "Posted 5 hours ago" on each card: no need to open old jobs
            ages = page.evaluate(r"""() => Object.fromEntries([...document.querySelectorAll('[componentkey^="job-card-component-ref-"][role="button"], [data-job-id], [data-occludable-job-id]')]
                .map((c) => [((c.getAttribute('componentkey') || '').match(/(\d+)$/) || [])[1]
                             || c.getAttribute('data-job-id') || c.getAttribute('data-occludable-job-id'), c.innerText || ''])
                .filter((x) => x[0]))""")
            for jid, text in (ages or {}).items():
                self.card_age[str(jid)] = age_hours(text)
        except Exception:
            pass
        cards = page.locator(CARD)
        n = cards.count()
        if not n or len(found) >= n:
            return found
        # Cards carry no id: open each one and read currentJobId from the URL. No page loads, so
        # this costs nothing against LinkedIn's rate limits. Opening a card re-renders the list, so
        # each card is resolved again by index: element handles taken up front all go stale after
        # the first click, which is why only one job per page used to be found.
        misses = 0
        for i in range(n):
            try:
                card = cards.nth(i)
                card.scroll_into_view_if_needed(timeout=3000)
                card.click(timeout=4000)
                page.wait_for_timeout(2500)       # the detail pane and the URL update after a moment
                m = JOB_ID_IN_URL.search(page.url)
                if m and m.group(1) not in found:
                    found.append(m.group(1))
                    misses = 0
                else:
                    misses += 1
            except Exception as e:
                self.log.step(f"Card {i + 1}/{n} did not open: {str(e).splitlines()[0][:120]}",
                              stage="Find jobs", ok=False)
                misses += 1
            if misses >= 5:                       # the list stopped responding: take what we have
                break
            n = max(n, cards.count())             # more cards load as the list is walked
        return found

    @staticmethod
    def _abs(url: str) -> str:
        """A URL pasted from the address bar often has no scheme; Page.goto rejects those."""
        if not url or url.startswith(("http://", "https://")):
            return url
        u = url.lstrip("/")
        if u.startswith("linkedin.com"):
            u = "www." + u
        return "https://" + u

    @staticmethod
    def classic_search_url(url: str) -> str:
        """/jobs/search-results/?... -> the classic /jobs/search/?..., keeping the real filters."""
        u = urlparse(url)
        q = parse_qs(u.query)
        keep = {k: v[0] for k, v in q.items()
                if k == "keywords" or k == "geoId" or k.startswith("f_")}
        if not keep:
            return url
        return f"{u.scheme}://{u.netloc}/jobs/search/?" + urlencode(keep)

    def collect_ids(self, title: str, location: str, posted: str, level: str, url: str = "") -> list[str]:
        url = self._abs(url)
        ids: list[str] = []
        for n in range(self.max_pages):
            page_url = url or self.with_age_filter(self.search_url(title, location, posted, level, start=25 * n))
            if url and n:
                page_url = url + ("&" if "?" in url else "?") + f"start={25 * n}"
            self.log.step(f"LinkedIn search: {title or url} / {location} (page {n + 1})", stage="Find jobs")
            page = self._open(page_url)
            self._check_signed_in()
            for _ in range(4):                                    # results load as you scroll
                page.mouse.wheel(0, 4000)
                page.wait_for_timeout(700)
            found = self._ids_on_page(page)
            if not found and url:
                classic = self.classic_search_url(page_url)
                if classic != page_url:                           # no cards: try the classic search page
                    self.log.step("No job cards on that URL; trying the classic search page", stage="Find jobs")
                    self._pause()
                    page = self._open(classic)
                    self._check_signed_in()
                    found = self._ids_on_page(page)
            if not found and self._on_ai_search(page):
                self.log.step(f"{page_url}: LinkedIn's AI-powered search page shows no job cards (skipped)",
                              stage="Find jobs", ok=False)
                break
            new = [i for i in found if i not in ids]
            ids += new
            self.log.step(f"Found {len(new)} new job links on this page", stage="Find jobs")
            self._pause()
            if len(found) < 10:
                break
        return ids

    # -------------------------------------------------------------- job pages
    def read_job(self, job_id: str) -> LinkedInJob:
        """Open a job and read only what routing needs: the company name and the Apply button."""
        url = f"{self.base}/jobs/view/{job_id}/"
        page = self._open(url)
        info = page.evaluate(r"""() => {
          const clean = s => (s || '').replace(/\s+/g, ' ').trim();
          const companyEl = document.querySelector('[data-view-name="job-details-company-name"],'
                                                 + ' a[href*="/company/"]');
          const btns = [...document.querySelectorAll('button, a')].filter(b => b.offsetParent !== null);
          const label = b => clean((b.innerText || '') + ' ' + (b.getAttribute('aria-label') || ''));
          // Exact text only: "Easy Apply" is the Easy Apply button; "Apply", "Apply now" and
          // "Apply on company website" all go to the company's own site.
          const easy = btns.some(b => /^easy apply\b/i.test(clean(b.innerText)) || /^easy apply\b/i.test(label(b)));
          const applyBtn = btns.find(b => /^apply( now| on company website)?$/i.test(clean(b.innerText)));
          const top = (document.querySelector('main') || document.body).innerText.slice(0, 3000);
          return {
            age: top,
            company: clean(companyEl ? companyEl.innerText : ''),
            easy,
            applyText: applyBtn ? clean(applyBtn.innerText) : '',
          };
        }""")
        job = LinkedInJob(job_id, info["company"].split("\n")[0], url, bool(info["easy"]), "")
        if self.card_age.get(str(job_id)) is None:
            self.card_age[str(job_id)] = age_hours(info.get("age", ""))
        job.age_h = self.card_age.get(str(job_id))
        if self.too_old(job_id):                  # the card showed no age, the job page does
            self.log.step(f"Job {job_id} ({job.company}): posted {job.age_h:g} hours ago, older than "
                          f"{self.max_age_h:g} hours: not followed", stage="Find jobs")
            job.too_old = True
            self._pause()
            return job
        if job.easy_apply:
            self.log.step(f"Job {job_id} ({job.company}): Easy Apply -> skipped", stage="Find jobs")
        else:
            if info["applyText"]:
                job.external_url = self._external_link(page)
            self.log.step(f"Job {job_id} ({job.company}): {info['applyText'] or 'no Apply button'} -> "
                          f"{job.external_url or 'no company URL'}", stage="Find jobs")
        self._pause()
        return job

    def _external_link(self, page) -> str:
        btn = page.get_by_role("button", name=re.compile(r"^apply( now| on company website)?$", re.I)).or_(
            page.get_by_role("link", name=re.compile(r"^apply( now| on company website)?$", re.I))).first
        try:        # a plain link ("Apply on company website") navigates this tab when clicked,
            href = btn.get_attribute("href", timeout=3000) or ""   # so read it before clicking
            if href and not href.startswith("#"):
                return _unwrap_redirect(urljoin(page.url, href))
        except Exception:
            pass
        for attempt in range(2):
            try:
                with self.ctx.expect_page(timeout=8000) as newp:
                    btn.click()
                tab = newp.value
                tab.wait_for_load_state("domcontentloaded", timeout=20000)
                tab.wait_for_timeout(1500)
                url = tab.url
                tab.close()
                return _unwrap_redirect(url)
            except Exception:
                # LinkedIn sometimes asks "share your profile?" first; press Continue and try again
                cont = page.locator('button:has-text("Continue"), button:has-text("Continue applying")').first
                if attempt == 0 and cont.count() and cont.is_visible():
                    cont.click()
                    continue
                href = btn.get_attribute("href") if btn.count() else ""
                return _unwrap_redirect(href or "")
        return ""

    # ------------------------------------------------------------ LinkedIn's own job lists
    def _scroll_list(self, page) -> None:
        """Scroll the results panel (or the window) until no new cards appear."""
        last = -1
        for _ in range(8):
            n = len(page.query_selector_all(CARD))
            if n == last:
                return
            last = n
            page.evaluate(r"""() => {
                const pane = [...document.querySelectorAll('div,ul')]
                    .filter(e => e.scrollHeight > e.clientHeight + 200 && e.clientHeight > 300)[0];
                if (pane) pane.scrollTop = pane.scrollHeight; else window.scrollBy(0, 4000);
            }""")
            page.wait_for_timeout(900)

    def _on_ai_search(self, page) -> bool:
        """LinkedIn's AI-powered search page, recognised by its own prompt box (not by URL:
        a list's "Show all" lands on /jobs/search-results/ with ordinary cards)."""
        try:
            return bool(AI_SEARCH.search(page.evaluate(
                "() => (document.body && document.body.innerText || '').slice(0, 1200)")))
        except Exception:
            return False

    def _show_all(self, page, name: str) -> bool:
        """Find the named section on the Jobs home page and follow its "Show all"."""
        href = page.evaluate(r"""name => {
            const norm = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
            const want = norm(name);
            const head = [...document.querySelectorAll('h1,h2,h3,h4,span,div,a')]
                .find(e => norm(e.textContent).startsWith(want) && norm(e.textContent).length < want.length + 40);
            if (!head) return null;
            for (let e = head; e && e !== document.body; e = e.parentElement) {
                const a = [...e.querySelectorAll('a,button')].find(x => norm(x.textContent).startsWith('show all'));
                if (a) { a.setAttribute('data-autoapply-showall', '1'); return a.getAttribute('href') || ''; }
            }
            return null;
        }""", name)
        if href is None:
            return False
        if href:
            self._open(urljoin(self.base, href))
        else:
            page.click('[data-autoapply-showall="1"]')
            page.wait_for_timeout(2500)
            self._check_warning()
        return True

    def _next_page(self, page) -> bool:
        btn = page.locator('button[aria-label*="Next"], a[aria-label*="Next"], button:has-text("Next")').first
        try:
            if btn.count() and btn.is_enabled():
                btn.click()
                page.wait_for_timeout(2500)
                self._check_warning()
                return True
        except Exception:
            pass
        return False

    def collect_list_ids(self, name: str, want: int = 0, is_new=None) -> list[str]:
        """Job ids from one of LinkedIn's own lists, e.g. "Jobs based on your preferences".

        want: stop once this many ids are new (is_new(job_id) is True) instead of walking every
        page - opening 15 jobs is the run's budget, so there is no point reading page 7.
        """
        new_count = (lambda ids: sum(1 for i in ids if is_new(i))) if is_new else len
        page = self._open(f"{self.base}/jobs/")
        self._check_signed_in()
        self._pause()
        if not self._show_all(page, name):
            if "more jobs" in name.lower():
                # "More jobs for you" sits at the end of the Jobs page with no "Show all":
                # scroll it until no more cards load and take the ids from there.
                ids = self._ids_on_page(page)
                self.log.step(f'List "{name}": found {len(ids)} jobs ({new_count(ids)} new) on the Jobs page, '
                              f"1 page read", stage="Find jobs")
                self._pause()
                return ids
            self.log.step(f'List "{name}": not on the Jobs home page (skipped)', stage="Find jobs", ok=False)
            return []
        ids: list[str] = []
        # With an age limit most cards on later pages are old: don't walk a long list page after page.
        pages = self.list_pages or (5 if self.max_age_h else 1000)
        for n in range(pages):
            page = self.page
            if self._on_ai_search(page) and not self._ids_on_page(page):
                self.log.step(f'List "{name}": redirected to AI-powered search (skipped)', stage="Find jobs", ok=False)
                break
            found = [i for i in self._ids_on_page(page) if i not in ids]
            ids += found
            old = sum(1 for i in found if self.too_old(i))
            self.log.step(f'List "{name}": found {len(found)} jobs on page {n + 1} '
                          f"({new_count(ids)} new so far"
                          + (f"; {old} posted {self.max_age_h:g}+ hours ago, not opened" if old else "") + ")",
                          stage="Find jobs")
            if want and new_count(ids) >= want:
                self.log.step(f'List "{name}": enough new jobs for this run; '
                              f"{n + 1} page(s) read", stage="Find jobs")
                break
            self._pause()
            if not self._next_page(page):
                self.log.step(f'List "{name}": last page; {n + 1} page(s) read', stage="Find jobs")
                break
        return ids

    def too_old(self, jid: str) -> bool:
        age = self.card_age.get(str(jid))
        return bool(self.max_age_h) and age is not None and age >= self.max_age_h

    def scan_lists(self, names: list[str], known_ids: set[str], want: int = 0, is_rejected=None):
        """Yield LinkedInJob for every new job in LinkedIn's own job lists.

        want is the run's budget of jobs to open (Settings > Max LinkedIn jobs to open per run):
        collection stops as soon as that many new ids are in hand, across all the lists together.
        """
        seen: set[str] = set()

        def is_new(jid: str) -> bool:
            return (jid not in seen and f"LI-{jid}" not in known_ids and not self.too_old(jid)
                    and not (is_rejected and is_rejected(f"LI-{jid}")))

        for name in names:
            if want and len(seen) >= want:
                self.log.step(f'{len(seen)} new jobs found already; list "{name}" is left for the next run',
                              stage="Find jobs")
                break
            try:
                ids = self.collect_list_ids(name, want=max(0, want - len(seen)) if want else 0, is_new=is_new)
            except LinkedInStop:
                raise
            except Exception as e:
                self.log.step(f'List "{name}" failed: {e}', stage="Find jobs", ok=False)
                continue
            for jid in ids:
                if not is_new(jid):
                    continue
                if want and len(seen) >= want:
                    break
                seen.add(jid)
                yield self.read_job(jid)

    def scan(self, titles: list[str], locations: list[str], posted: str, level: str, known_ids: set[str],
             urls: list[str] | None = None):
        """Yield LinkedInJob for every new job. Ready-made search URLs (Settings) replace title x location."""
        seen: set[str] = set()
        urls = [self.with_age_filter(u) for u in (urls or [])]
        searches = [("", "", u) for u in urls] or [(t, l, "") for t in titles for l in (locations or [""])]
        for title, loc, url in searches:
            try:
                ids = self.collect_ids(title, loc, posted, level, url=url)
            except LinkedInStop:
                raise                                  # a warning or sign-out must still stop the run
            except Exception as e:
                self.log.step(f"LinkedIn search {title or url!r} failed: {e}", stage="Find jobs", ok=False)
                continue
            for jid in ids:
                if jid in seen or f"LI-{jid}" in known_ids:
                    continue
                seen.add(jid)
                yield self.read_job(jid)


def _unwrap_redirect(url: str) -> str:
    """LinkedIn wraps outside links (…/redir/redirect?url=…); return the real destination."""
    try:
        u = urlparse(url)
        qs = parse_qs(u.query)
        for k in ("url", "redirect", "dest"):
            if ("linkedin.com" in (u.hostname or "") or "/redir/" in u.path) and qs.get(k):
                return unquote(qs[k][0])
        # Job-ad trackers (Recruitics, Appcast, ...) carry the real posting in a parameter:
        # jsv3.recruitics.com/redirect?...&rx_url=https://jobs.thermofisher.com/...
        if re.search(r"redirect|click|track|/r/|/go/", (u.hostname or "") + u.path, re.I):
            for k in ("rx_url", "url", "u", "target", "dest", "destination", "redirect", "redirect_url", "goto"):
                v = unquote(qs.get(k, [""])[0])
                if v.startswith("http"):
                    return v
    except Exception:
        pass
    return url
