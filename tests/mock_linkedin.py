"""Mock LinkedIn Jobs + Wellfound/Instahyre-style one-click pages (tests only)."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from tests.mock_portals import _page

CFG = {"base": "", "greenhouse": ""}


def _job(title, company, button, desc="We build payment rails for India."):
    return _page(title, f"""<div class="job-details-jobs-unified-top-card__job-title"><h1>{title}</h1></div>
<div class="job-details-jobs-unified-top-card__company-name"><a href="/company/x">{company}</a></div>
<div class="job-details-jobs-unified-top-card__primary-description-container">Bengaluru, Karnataka · 2 hours ago</div>
{button}<div id="job-details">About the job. {desc} Requisition ID: REQ-{abs(hash(title)) % 10000}</div>""")


class _H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, html):
        b = html.encode()
        self.send_response(200)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path.rstrip("/") == "/jobs":                       # Jobs home: sections with "Show all"
            return self._send(_page("Jobs | LinkedIn", """
                <section><h2>Jobs based on your preferences</h2><p>3 results</p>
                  <a href="/jobs/collections/top-picks/">Show all</a></section>
                <section><h2>Jobs where you're more likely to hear back</h2><p>2 results</p>
                  <a href="/jobs/collections/recommended/">Show all</a></section>
                <section><h2>Surprise picks</h2><a href="/jobs/collections/ai/">Show all</a></section>
                <section><h2>More jobs for you</h2>
                  <div data-view-name="job-search-job-card"
                       onclick="history.replaceState(0,0,'?currentJobId=107')">Job 107</div>
                  <div data-view-name="job-search-job-card"
                       onclick="history.replaceState(0,0,'?currentJobId=108')">Job 108</div>
                </section>"""))
        if u.path.startswith("/jobs/collections/top-picks"):    # ids in the markup
            cards = "".join(f'<li data-occludable-job-id="{i}"><a href="/jobs/view/{i}/">Job {i}</a></li>'
                            for i in (101, 102))
            return self._send(_page("Top job picks | LinkedIn", f"<ul>{cards}</ul>"))
        if u.path.startswith("/jobs/collections/rerender"):     # clicking re-renders the whole list
            cards = "".join(f'<div data-view-name="job-search-job-card" data-n="{i}">Job {i}</div>'
                            for i in (201, 202, 203, 204, 205))
            return self._send(_page("Rerender | LinkedIn", f"""<div id="list">{cards}</div>
                <script>
                  document.getElementById('list').addEventListener('click', e => {{
                    const card = e.target.closest('[data-view-name]');
                    if (!card) return;
                    const id = card.getAttribute('data-n');
                    history.replaceState(0, 0, '?currentJobId=' + id);
                    // LinkedIn rebuilds the list when the detail pane opens: every handle goes stale
                    document.getElementById('list').innerHTML = document.getElementById('list').innerHTML;
                  }});
                </script>"""))
        if u.path.startswith("/jobs/collections/recommended"):  # click-to-reveal, like current LinkedIn
            cards = "".join(
                f'<div data-view-name="job-search-job-card" class="bjx{i}" '
                f'onclick="history.replaceState(0,0,\'?currentJobId={i}\')">Job {i}</div>' for i in (103, 104))
            return self._send(_page("Recommended | LinkedIn", cards))
        if u.path.startswith("/jobs/collections/ai"):           # the AI-search redirect case
            return self._send(_page("Jobs | LinkedIn", "<p>You are now using AI-powered job search. Some filters...</p>"))
        if u.path.startswith("/jobs/search"):
            if q.get("keywords") == "Trigger":
                return self._send(_page("Security Verification | LinkedIn", "<p>Let's do a quick security check</p>"))
            if q.get("keywords") == "Guest":                  # signed-out teaser page
                return self._send(_page("Jobs | LinkedIn", "<p>Join now</p><p>Sign in to see who LinkedIn knows</p>"
                                                           '<ul><li data-job-id="101"><a href="/jobs/view/101/">Job 101</a></li></ul>'))
            if q.get("keywords") == "Cards":           # current LinkedIn: no ids in the DOM, click to open
                cards = "".join(
                    f'<div data-view-name="job-search-job-card" class="bjx{i}" '
                    f'onclick="history.replaceState(0,0,\'?keywords=Cards&currentJobId={i}\')">Job {i}</div>'
                    for i in (101, 102))
                return self._send(_page("Jobs | LinkedIn", cards))
            if q.get("keywords") == "Five":             # five click-to-reveal cards: all must be opened
                cards = "".join(
                    f'<div data-view-name="job-search-job-card" '
                    f'onclick="history.replaceState(0,0,\'?keywords=Five&currentJobId={i}\')">Job {i}</div>'
                    for i in (201, 202, 203, 204, 205))
                return self._send(_page("Jobs | LinkedIn", cards))
            if q.get("start"):
                return self._send(_page("Jobs", "<p>No more results</p>"))
            links = "".join(f'<li data-job-id="{i}"><a href="/jobs/view/{i}/">Job {i}</a></li>' for i in (101, 102, 103, 104))
            return self._send(_page("Jobs | LinkedIn", f"<ul>{links}</ul>"))
        if u.path.startswith("/jobs/view/101"):
            return self._send(_job("Backend Engineer", "Quick Hire Inc", '<button class="jobs-apply-button">Easy Apply</button>'))
        if u.path.startswith("/jobs/view/102"):
            target = CFG["greenhouse"] + "/greenhouse/acme?gh_jid=5551"
            red = f"{CFG['base']}/redir/redirect?url={quote(target, safe='')}"
            return self._send(_job("Senior Backend Engineer", "Acme Labs",
                                   f'<button class="jobs-apply-button" onclick="window.open(\'{red}\')">Apply</button>'))
        if u.path.startswith("/jobs/view/103"):
            red = f"{CFG['base']}/redir/redirect?url={quote('https://www.naukri.com/job-listings-sde-123', safe='')}"
            return self._send(_job("SDE II", "Jobsite Corp", f'<a class="jobs-apply-button" href="{red}" target="_blank">Apply</a>'))
        if u.path.startswith("/jobs/view/105"):        # "Apply on company website", same tab
            target = CFG["greenhouse"] + "/greenhouse/acme?gh_jid=5551"
            return self._send(_job("Staff Engineer", "Portal Co",
                                   f'<a href="{target}">Apply on company website</a>'))
        if u.path.startswith("/jobs/view/106"):        # a button whose text merely contains "Apply"
            return self._send(_job("Data Engineer", "Tricky Inc", '<button>Apply with your LinkedIn profile</button>'))
        if u.path.startswith("/jobs/view/20"):         # the five cards: plain Apply in a new tab
            n = u.path.split("/jobs/view/")[1].strip("/")
            target = CFG["greenhouse"] + f"/greenhouse/acme?gh_jid=55{n}"
            red = f"{CFG['base']}/redir/redirect?url={quote(target, safe='')}"
            return self._send(_job(f"Engineer {n}", f"Company {n}",
                                   f'<button onclick="window.open(\'{red}\')">Apply</button>'))
        if u.path.startswith("/jobs/view/104"):
            return self._send(_job("Platform Engineer", "Security Verification Systems",
                                   '<button class="jobs-apply-button">Easy Apply</button>',
                                   desc="You will build security verification tooling."))
        if u.path.startswith("/redir/redirect"):
            return self._send(_page("Leaving LinkedIn", "<p>Redirecting…</p>"))
        # ---- one-click sites
        if u.path.startswith("/wf/job"):
            return self._send(_page("Hiring Co - Backend (Wellfound)", """<button id="ap" onclick="document.getElementById('d').style.display=''">Apply</button>
<div id="d" role="dialog" style="display:none"><label for="note">Write a note to Hiring Co</label><textarea id="note" required></textarea>
<button onclick="document.body.innerHTML='<p>Application sent</p>'">Send application</button></div>"""))
        if u.path.startswith("/ih/job"):
            return self._send(_page("Hiring Co - SDE (Instahyre)", """<button onclick="document.body.innerHTML='<p>You\\'ve shown interest in this job</p>'">I'm Interested</button>"""))
        self._send("not found")


def start(greenhouse_base: str) -> str:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    CFG["base"] = f"http://127.0.0.1:{srv.server_address[1]}"
    CFG["greenhouse"] = greenhouse_base
    return CFG["base"]
