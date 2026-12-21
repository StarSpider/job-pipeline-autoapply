"""Clears login walls and email codes so the form can be filled.

Order for a sign-in page:
  1. "Continue with Google" -> pick your Gmail ID in Google's account list.
  2. Otherwise log in with the portal email + shared password from the Login tab.
  3. If there is no account yet, create one (same email + password), then open the
     verification link from Gmail (read-only) and log in.
Email codes (OTP) are read from Gmail and typed in. Phone (SMS) codes never reach here:
the engine sends those jobs to Manual Apply.

Returns to the engine:
  True     wall cleared, carry on filling
  Outcome  stop with this result (e.g. WAITING on a new question on the sign-up form)
  False    could not clear it -> Manual Apply
"""

from __future__ import annotations

import re
import time
from urllib.parse import urlparse

from ..forms import page as P
from ..forms.engine import Outcome
from ..forms.plan import build_plan
from ..mail.gmail import Gmail, verification_code, verification_link
from ..sheet.book import Job
from ..sites import apply_url

GOOGLE_BTN = ('button:has-text("Continue with Google"), a:has-text("Continue with Google"), '
              'button:has-text("Sign in with Google"), a:has-text("Sign in with Google"), '
              'button:has-text("Log in with Google"), a:has-text("Log in with Google"), '
              'button:has-text("Sign in using Google"), a:has-text("Sign in using Google"), '
              'button:has-text("Sign up with Google"), a:has-text("Sign up with Google"), '
              '[aria-label*="Google" i][role="button"], [data-provider="google"]')
CREATE_LINK = ('a:has-text("Create Account"), button:has-text("Create Account"), a:has-text("Sign Up"), '
               'button:has-text("Sign Up"), a:has-text("Register"), button:has-text("Register"), '
               'a:has-text("Create Profile"), button:has-text("Create Profile"), a:has-text("Create an account"), '
               'button:has-text("Create an account"), a:has-text("New user"), a:has-text("Register now"), '
               '[data-automation-id="createAccountLink"]')
SUBMIT_BTN = ('[data-automation-id="signInSubmitButton"], [data-automation-id="createAccountSubmitButton"], '
              'button[type="submit"], input[type="submit"], button:has-text("Sign In"), button:has-text("Log In"), '
              'button:has-text("Create Account"), button:has-text("Register"), button:has-text("Verify"), '
              'button:has-text("Continue")')
ERROR_TEXT = re.compile(r"(?i)no account|not found|invalid|incorrect|wrong password|doesn.t exist|not registered|"
                        r"already (exists|registered|in use)|verify your email|not verified")


class WallHandler:
    def __init__(self, ctx, gmail: Gmail | None, *, google_hosts=("accounts.google.com",), email_wait_s: int = 300):
        self.ctx = ctx
        self.gmail = gmail
        self.google_hosts = google_hosts
        self.email_wait_s = email_wait_s
        self.creds = ctx.book.login()
        ctx.log.redact.add_secret(self.creds["password"])

    def log(self, msg: str, ok=None) -> None:
        self.ctx.log.step(msg, stage="Log in", ok=ok)

    # ------------------------------------------------------------------ entry
    def __call__(self, page, wall: P.Wall, job: Job):
        try:
            if wall.kind == "EMAIL_OTP":
                return self.email_code(page, job, since=time.time() - 120)
            if wall.kind == "LOGIN":
                return self.login(page, job)
        except Exception as e:
            self.log(f"Login step failed: {type(e).__name__}: {str(e).splitlines()[0][:200]}", ok=False)
        return False

    # ---------------------------------------------------------- google sign-in
    def _google_button(self, page):
        btn = page.locator(GOOGLE_BTN).first
        try:
            return btn if btn.is_visible(timeout=1000) else None
        except Exception:
            return None

    def google(self, page, job: Job):
        gmail_id = self.creds["gmail"]
        btn = self._google_button(page)
        if not btn or not gmail_id:
            return None                                       # not offered here (or no Gmail ID set)
        self.log("Signing in with Google")
        target = page
        try:
            with page.context.expect_page(timeout=4000) as popup:
                btn.click()
            target = popup.value
        except Exception:
            pass                                              # same-tab redirect
        target.wait_for_load_state("domcontentloaded")
        for _ in range(4):                                    # chooser -> (consent) -> back to site
            host = urlparse(target.url).hostname or ""
            if not any(h in host or h in target.url for h in self.google_hosts):
                break
            acct = target.locator(f'[data-email="{gmail_id}" i], [data-identifier="{gmail_id}" i], '
                                  f'div[role="link"]:has-text("{gmail_id}")').first
            if acct.count() and acct.is_visible():
                acct.click()
            elif target.locator('input[type="password"], input[type="email"]').first.is_visible():
                self.log("Google wants a password or a new sign-in: run `python -m autoapply browser-login` once", ok=False)
                return False
            else:
                cont = target.locator('button:has-text("Continue"), button:has-text("Allow")').first
                if cont.count() and cont.is_visible():
                    cont.click()                              # "share your name and email with <site>"
                else:
                    break
            try:
                target.wait_for_load_state("domcontentloaded", timeout=8000)
            except Exception:
                pass
            if target is not page and target.is_closed():
                break
            target.wait_for_timeout(1500)
        page.wait_for_timeout(2000)
        self.log(f"Signed in with Google as {gmail_id}", ok=True)
        return True

    # ------------------------------------------------------- password + create
    def _fill_credentials(self, page, confirm: bool) -> bool:
        email = page.locator('input[type="email"], input[autocomplete="username"], input[name*="email" i], '
                             'input[id*="email" i], input[name*="user" i]').first
        pws = page.locator('input[type="password"]')
        if not pws.count():
            return False
        # the email box that belongs to the password box: same form/section, nearest before it (a page can
        # have a "New applicant" email box and a separate "Returning user" email + password)
        pair = page.evaluate("""() => {
            const pw = [...document.querySelectorAll('input[type=password]')].find((e) => e.getClientRects().length);
            if (!pw) return null;
            const sel = 'input[type=email], input[autocomplete=username], input[name*=email i], input[id*=email i], input[name*=user i]';
            for (let a = pw.parentElement; a; a = a.parentElement) {
                const c = [...a.querySelectorAll(sel)].filter((e) => e.getClientRects().length &&
                    (e.compareDocumentPosition(pw) & Node.DOCUMENT_POSITION_FOLLOWING));
                if (c.length) { const e = c[c.length - 1]; e.setAttribute('data-aa-login', '1'); return true; }
            }
            return null; }""")
        if pair:
            page.locator('[data-aa-login="1"]').first.fill(self.creds["email"])
        elif email.count() and email.is_visible():
            email.fill(self.creds["email"])
        pws.nth(0).fill(self.creds["password"])
        if confirm and pws.count() > 1:
            pws.nth(1).fill(self.creds["password"])
        return True

    def _submit(self, page) -> None:
        # Prefer the button right after the password box (on a page with two forms, the sign-in form's own
        # button, e.g. CGI's "Apply" under "Returning user"), else the last visible sign-in/submit button.
        near = page.evaluate("""() => {
            const pw = [...document.querySelectorAll('input[type=password]')].find((e) => e.getClientRects().length);
            if (!pw) return false;
            const btns = [...document.querySelectorAll('button, input[type=submit], [role=button], a.button, a[class*=btn]')]
                .filter((b) => b.getClientRects().length && (pw.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)
                    && !/forgot|reset|show|hide|linkedin|google|apple|facebook/i.test(b.innerText || b.value || ''));
            for (let a = pw.parentElement; a; a = a.parentElement) {
                const b = btns.find((x) => a.contains(x));
                if (b) { b.setAttribute('data-aa-login-btn', '1'); return true; }
            }
            return false; }""")
        if near:
            page.locator('[data-aa-login-btn="1"]').first.click()
        else:
            btn = page.locator(SUBMIT_BTN)
            for i in range(btn.count() - 1, -1, -1):
                if btn.nth(i).is_visible():
                    btn.nth(i).click()
                    break
        try:
            page.wait_for_load_state("domcontentloaded", timeout=10000)
        except Exception:
            pass
        page.wait_for_timeout(1500)

    def _still_on_login(self, page) -> bool:
        return page.locator('input[type="password"]').first.is_visible() if page.locator('input[type="password"]').count() else False

    def login(self, page, job: Job):
        g = self.google(page, job)
        if g is not None:
            return self._back_to_form(page, job) if g else False
        if not (self.creds["email"] and self.creds["password"]):
            self.log("Login tab has no portal email/password", ok=False)
            return False

        if page.locator('input[type="password"]:visible').count() >= 2:     # password + "verify password": a sign-up page
            self.log("This is a create-account page; filling it in")
            return self.create_account(page, job)
        if self._fill_credentials(page, confirm=False):
            self.log(f"Logging in with portal email {self.creds['email']}")
            self._submit(page)
            if not self._still_on_login(page):
                self.log("Logged in", ok=True)
                return self._back_to_form(page, job)
            body = page.evaluate("() => document.body.innerText")
            if re.search(r"(?i)verify your email|not verified", body):
                return self._verify_then_login(page, job, since=time.time() - 3600)
            self.log("Login did not work; trying to create an account")
        return self.create_account(page, job)

    def create_account(self, page, job: Job):
        if page.locator('input[type="password"]:visible').count() < 2:    # not already on the sign-up form
            link = page.locator(CREATE_LINK).first
            if not (link.count() and link.is_visible()):
                self.log("No 'Create account' option found", ok=False)
                return False
            link.click()
            page.wait_for_timeout(1500)
        started = time.time()
        # Fill non-password fields (name, phone, terms box ...) from the Q/A tab like any form.
        fields = [f for f in P.extract_fields(page)
                  if not re.search(r"(?i)password|^e-?mail|email address|user ?name", f.label)]
        if fields:
            plan = build_plan(self.ctx.book, fields, job, model=self.ctx.settings.ai_match_model)
            if not plan.ready:
                self.ctx.book.flush()
                return Outcome("WAITING", "Sign-up form: " + " ; ".join(plan.problems), plan.waiting_on)
            for it in plan.items:
                P.fill_field(page, it)
        if not self._fill_credentials(page, confirm=True):
            self.log("Sign-up form has no password field", ok=False)
            return False
        self.log(f"Creating an account with {self.creds['email']}")
        self._submit(page)
        body = page.evaluate("() => document.body.innerText")
        if re.search(r"(?i)already (exists|registered|in use)", body):
            self.log("An account already exists but the shared password did not work", ok=False)
            return False
        if self._still_on_login(page) and not re.search(r"(?i)verif|check your (e-?mail|inbox)", body):
            self.log("Account creation was not accepted", ok=False)
            return False
        self.log("Account created", ok=True)
        if re.search(r"(?i)verif|check your (e-?mail|inbox)|confirm your", body):
            if P.detect_wall(page) and P.detect_wall(page).kind == "EMAIL_OTP":
                return self.email_code(page, job, since=started)
            return self._verify_then_login(page, job, since=started)
        return self._back_to_form(page, job)

    def _verify_then_login(self, page, job: Job, since: float):
        if not self.gmail:
            self.log("Email verification needed but Gmail is not connected", ok=False)
            return False
        self.log("Waiting for the verification email in Gmail")
        link = self.gmail.wait_for(since, verification_link, self.email_wait_s, hint=job.company.lower())
        if not link:
            self.log("No verification email arrived", ok=False)
            return False
        tab = page.context.new_page()
        try:
            tab.goto(link, wait_until="domcontentloaded")
            tab.wait_for_timeout(1500)
        finally:
            tab.close()
        self.log("Opened the verification link from Gmail", ok=True)
        page.goto(apply_url(job.url, job.site), wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        w = P.detect_wall(page)
        if w and w.kind == "LOGIN" and self._fill_credentials(page, confirm=False):
            self._submit(page)
            if self._still_on_login(page):
                self.log("Login after verification failed", ok=False)
                return False
            self.log("Logged in", ok=True)
        return self._back_to_form(page, job)

    # ------------------------------------------------------------ email codes
    def email_code(self, page, job: Job, since: float):
        if not self.gmail:
            self.log("Email code needed but Gmail is not connected", ok=False)
            return False
        self.log("Waiting for the email code in Gmail")
        code = self.gmail.wait_for(since, verification_code, self.email_wait_s, hint=job.company.lower())
        if not code:
            self.log("No code email arrived", ok=False)
            return False
        self.ctx.log.redact.add_secret(code)
        box = page.locator('input[autocomplete="one-time-code"], input[name*="otp" i], input[name*="code" i], '
                           'input[id*="otp" i], input[id*="code" i]')
        singles = page.locator('input[maxlength="1"]:visible, input[aria-label*="digit" i]:visible')
        if singles.count() >= len(code):                                 # one-character boxes (e.g. Oracle)
            box = singles
        if box.count() > 1 and box.count() >= len(code):               # one box per digit
            for i, ch in enumerate(code):
                box.nth(i).fill(ch)
        else:
            (box.first if box.count() else page.locator("input:visible").first).fill(code)
        self._submit(page)
        self.log(f"Typed the email code {code}", ok=True)              # logged as ****
        w = P.detect_wall(page)
        if w and w.kind == "EMAIL_OTP":
            self.log("Code was not accepted", ok=False)
            return False
        return True

    def _back_to_form(self, page, job: Job):
        """After logging in, make sure we are on the job's form again."""
        page.wait_for_timeout(1000)
        if P.detect_wall(page) or len(P.extract_fields(page)) < 2:
            page.goto(apply_url(job.url, job.site), wait_until="domcontentloaded")
            page.wait_for_timeout(1500)
        return True
