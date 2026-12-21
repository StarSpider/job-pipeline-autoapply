"""Mock portal that needs an account, a fake Google account chooser, an email-code page,
and a fake Gmail inbox that the portal 'sends' emails into. Tests only."""

from __future__ import annotations

import base64
import random
import threading
import time
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from tests.mock_portals import _page

ACCOUNTS: dict[str, dict] = {}       # email -> {"pw":..., "verified": bool}
SUBMISSIONS: list[str] = []


class FakeGmail:
    """Enough of the Gmail API for Gmail.search/get."""

    def __init__(self):
        self.msgs: list[dict] = []

    def add(self, sender: str, subject: str, text: str = "", html: str = "", when: float | None = None):
        when = when or time.time()
        parts = []
        if text:
            parts.append({"mimeType": "text/plain", "body": {"data": base64.urlsafe_b64encode(text.encode()).decode()}})
        if html:
            parts.append({"mimeType": "text/html", "body": {"data": base64.urlsafe_b64encode(html.encode()).decode()}})
        self.msgs.append({"id": f"m{len(self.msgs) + 1}", "internalDate": str(int(when * 1000)), "payload": {
            "mimeType": "multipart/alternative", "parts": parts,
            "headers": [{"name": "From", "value": sender}, {"name": "Subject", "value": subject},
                        {"name": "Date", "value": formatdate(when)}]}})

    # API surface
    def users(self):
        return self

    def messages(self):
        return self

    def list(self, userId, q, maxResults=25):
        after = 0
        for tok in q.split():
            if tok.startswith("after:"):
                after = int(tok[6:])
        hits = [{"id": m["id"]} for m in self.msgs if int(m["internalDate"]) / 1000 >= after]
        return _Exec({"messages": hits[-maxResults:]})

    def get(self, userId, id, format="full"):
        return _Exec(next(m for m in self.msgs if m["id"] == id))


class _Exec:
    def __init__(self, v):
        self.v = v

    def execute(self):
        return self.v


INBOX = FakeGmail()
BASE = {"url": ""}


def _apply_form(action: str) -> str:
    return f"""<form method="post" action="{action}" enctype="multipart/form-data">
 <div class="f"><label for="fn">First Name *</label><input id="fn" name="first_name" required></div>
 <div class="f"><label for="em">Email *</label><input id="em" name="email" required></div>
 <div class="f"><label for="cv">Resume/CV *</label><input id="cv" name="resume" type="file" required></div>
 <button type="submit">Submit Application</button></form>"""


class _H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, html: str, cookie: str = "", location: str = ""):
        b = html.encode()
        self.send_response(302 if location else 200)
        self.send_header("content-type", "text/html; charset=utf-8")
        if cookie:
            self.send_header("Set-Cookie", cookie + "; Path=/")
        if location:
            self.send_header("Location", location)
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _user(self) -> str:
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "sess":
                return v
        return ""

    def _form(self) -> dict:
        n = int(self.headers.get("content-length", 0))
        raw = self.rfile.read(n).decode("utf-8", "replace")
        if "multipart" in (self.headers.get("content-type") or ""):
            SUBMISSIONS.append(raw)
            return {}
        return {k: v[0] for k, v in parse_qs(raw).items()}

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        # ---- portal needing an account (Workday-like)
        if u.path.startswith("/acct/job"):
            if self._user() and ACCOUNTS.get(self._user(), {}).get("verified"):
                return self._send(_page("Delta Corp - SDE", _apply_form("/acct/submit")))
            return self._send(_page("Delta Corp Careers", """<p>Sign in to apply</p>
<form method="post" action="/acct/login"><label for="e">Email Address</label><input id="e" type="email" name="email">
<label for="p">Password</label><input id="p" type="password" name="pw"><button type="submit">Sign In</button></form>
<a href="/acct/create">Create Account</a>"""))
        if u.path == "/acct/create":
            return self._send(_page("Create Account", """<form method="post" action="/acct/create">
<div class="f"><label for="e">Email Address</label><input id="e" type="email" name="email"></div>
<div class="f"><label for="p1">Password</label><input id="p1" type="password" name="pw"></div>
<div class="f"><label for="p2">Verify New Password</label><input id="p2" type="password" name="pw2"></div>
<div class="f"><label><input type="checkbox" name="terms" id="t" required> I agree to the Delta Corp candidate privacy terms *</label></div>
<button type="submit">Create Account</button></form>"""))
        if u.path == "/acct/verify":
            for e, a in ACCOUNTS.items():
                if a.get("token") == q.get("token"):
                    a["verified"] = True
            return self._send(_page("Verified", "<p>Your email is verified. You can sign in now.</p>"))
        # ---- portal with Google sign-in
        if u.path.startswith("/gsite/job"):
            if self._user():
                return self._send(_page("Echo Labs - SDE", _apply_form("/gsite/submit")))
            return self._send(_page("Echo Labs Careers", '<p>Sign in to apply</p><button onclick="location.href=\'/google/chooser\'">'
                                    'Continue with Google</button><label>Password</label><input type="password">'))
        if u.path == "/google/chooser":
            return self._send(_page("Choose an account", '<div role="link" data-email="jane.doe@example.com" '
                                    'onclick="location.href=\'/google/consent\'">Jane · jane.doe@example.com</div>'
                                    '<div role="link" data-email="other@gmail.com">other@gmail.com</div>'))
        if u.path == "/google/consent":
            return self._send(_page("Sign in to Echo Labs", '<p>Google will share your name and email with Echo Labs</p>'
                                    '<button onclick="location.href=\'/google/done\'">Continue</button>'))
        if u.path == "/google/done":
            return self._send("", cookie="sess=jane.doe@example.com", location="/gsite/job/1")
        # ---- email code page
        if u.path.startswith("/otp/job"):
            if self._user() == "otp-ok":
                return self._send(_page("Foxtrot - SDE", _apply_form("/otp/submit")))
            code = f"{random.randint(100000, 999999)}"
            ACCOUNTS["otp"] = {"code": code}
            INBOX.add("Foxtrot Careers <no-reply@foxtrot.example>", "Your Foxtrot verification code",
                      text=f"Hi, your verification code is {code}. It expires in 10 minutes.")
            return self._send(_page("Verify", '<p>We emailed a verification code to your inbox. Enter the verification code.</p>'
                                    '<form method="post" action="/otp/check"><input name="code" autocomplete="one-time-code">'
                                    '<button type="submit">Verify</button></form>'))
        self._send("not found")

    def do_POST(self):
        u = urlparse(self.path)
        f = self._form()
        if u.path == "/acct/login":
            a = ACCOUNTS.get(f.get("email", ""))
            if not a or a["pw"] != f.get("pw"):
                return self._send(_page("Delta Corp Careers", """<p class="err">No account found for that email</p>
<form method="post" action="/acct/login"><label for="e">Email Address</label><input id="e" type="email" name="email">
<label for="p">Password</label><input id="p" type="password" name="pw"><button type="submit">Sign In</button></form>
<a href="/acct/create">Create Account</a>"""))
            if not a["verified"]:
                return self._send(_page("Delta", "<p>Please verify your email first.</p>"))
            return self._send("", cookie=f"sess={f['email']}", location="/acct/job/1")
        if u.path == "/acct/create":
            if not f.get("terms") or f.get("pw") != f.get("pw2"):
                return self._send(_page("Error", "<p>Form incomplete</p>"))
            token = f"t{random.randint(1000, 9999)}"
            ACCOUNTS[f["email"]] = {"pw": f["pw"], "verified": False, "token": token}
            INBOX.add("Delta Corp Talent <no-reply@myworkday.example>", "Verify your Delta Corp candidate account",
                      html=f'<p>Welcome!</p><a href="{BASE["url"]}/acct/verify?token={token}">Verify Email</a>'
                           '<a href="https://example.com/unsubscribe">Unsubscribe</a>')
            return self._send(_page("Check your email", "<p>Account created. Check your email to verify your account.</p>"))
        if u.path == "/otp/check":
            if f.get("code") == ACCOUNTS.get("otp", {}).get("code"):
                return self._send("", cookie="sess=otp-ok", location="/otp/job/1")
            return self._send(_page("Verify", "<p>Wrong code. Enter the verification code we emailed.</p><input autocomplete='one-time-code'>"))
        # applications
        return self._send(_page("Thanks", "<p>Thank you for applying! Your application has been received.</p>"))


def start() -> str:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    BASE["url"] = f"http://127.0.0.1:{srv.server_address[1]}"
    return BASE["url"]
