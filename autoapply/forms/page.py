"""Everything done on the browser page: read fields, spot walls, fill, read back, find buttons."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from ..text import match_option

_EXTRACT_JS = (Path(__file__).with_name("extract.js")).read_text().split("\n", 3)[3]

OPTION_SEL = '[role="listbox"] [role="option"], [class*="menu" i] [class*="option" i]'


@dataclass
class Field:
    uid: str
    label: str
    type: str                      # text, long text, number, date, dropdown, multi-select, radio,
                                   # checkbox, checkbox (single), buttons, file, text (autocomplete)
    options: list[str] = field(default_factory=list)
    required: bool = False
    max_length: int | None = None
    combobox: bool = False
    group: str = ""                # e.g. "Work Experience 1" on Workday
    value: str = ""                # what the field holds now (e.g. Workday autofill)


@dataclass
class PlanItem:
    field: Field
    value: str = ""                # text / file path
    picks: list[str] | None = None # chosen option texts for choice fields
    template: str = ""             # answer with [[AI: ...]] slots
    qa_id: str = ""


# ------------------------------------------------------------------ reading
def extract_fields(page) -> list[Field]:
    raw = page.evaluate(_EXTRACT_JS)
    out: list[Field] = []
    for f in raw:
        fld = Field(uid=f["uid"], label=re.sub(r"\s+", " ", f["label"]).strip(), type=f["type"],
                    options=f.get("options") or [], required=bool(f.get("required")),
                    max_length=f.get("maxLength"), group=f.get("group") or "", value=f.get("value") or "")
        if fld.type == "combobox":
            fld.options = _combobox_options(page, fld.uid)
            fld.type = "dropdown" if fld.options else "text (autocomplete)"
            fld.combobox = True
        out.append(fld)
    return out


_OWN_OPTIONS_JS = r"""([uid, sel]) => {
  const el = document.querySelector(`[data-aa-uid="${uid}"]`);
  if (!el) return [];
  const inner = el.matches('input') ? el : (el.querySelector('input') || el);
  const id = inner.getAttribute('aria-controls') || inner.getAttribute('aria-owns')
          || el.getAttribute('aria-controls') || el.getAttribute('aria-owns');
  const root = id ? document.getElementById(id) : null;
  const shown = (n) => n.getClientRects().length > 0 && n.offsetWidth > 0 && n.offsetHeight > 0;
  // Only this box's own list. Without one, only options that are visible right now: a page often keeps other
  // hidden lists in the DOM (a phone-number country picker), and those are not this field's choices.
  let nodes = root ? [...root.querySelectorAll(sel)] : [...document.querySelectorAll(sel)].filter(shown);
  if (!nodes.length && !root) {
    // Nothing is showing: the list may be built in but hidden. Take the options that sit next to THIS box
    // (its own field wrapper, at most 3 levels up), never a list belonging to another field.
    for (let up = el.parentElement, i = 0; up && i < 3 && !nodes.length; up = up.parentElement, i++) {
      nodes = [...up.querySelectorAll(sel)];
    }
  }
  return nodes.map((n) => (n.innerText || n.textContent || '').trim());
}"""


def read_current_fields(page) -> list[Field]:
    """The fields on the open page with what is in them NOW (typed by you or by the pipeline). Unlike
    extract_fields it never clicks anything, so a form you are reviewing is left exactly as it is."""
    out: list[Field] = []
    for f in page.evaluate(_EXTRACT_JS):
        kind = "dropdown" if f["type"] == "combobox" else f["type"]
        value = f.get("value") or ""
        if f["type"] == "combobox" or kind in ("dropdown", "radio", "checkbox", "buttons"):
            try:
                value = page.evaluate(_READ_JS, {"uid": f["uid"], "type": kind}) or ""
            except Exception:
                pass
        out.append(Field(uid=f["uid"], label=re.sub(r"\s+", " ", f["label"]).strip(), type=kind,
                         options=f.get("options") or [], required=bool(f.get("required")),
                         max_length=f.get("maxLength"), group=f.get("group") or "", value=str(value)))
    return out


def _combobox_options(page, uid: str) -> list[str]:
    try:
        page.locator(f'[data-aa-uid="{uid}"]').first.click(timeout=3000)
        page.wait_for_timeout(400)
        texts = page.evaluate(_OWN_OPTIONS_JS, [uid, OPTION_SEL])
        page.keyboard.press("Escape")
        seen: list[str] = []
        for t in (x.strip() for x in texts):
            if t and t not in seen:
                seen.append(t)
        return seen[:200]
    except Exception:
        return []


# -------------------------------------------------------------------- walls
_WALL_JS = r"""() => {
  const vis = (el) => !!(el && el.getClientRects().length && el.offsetWidth > 30 && el.offsetHeight > 30);
  const frames = [...document.querySelectorAll('iframe')];
  const captcha = frames.some((f) => {
    const s = f.src || '';
    if (/recaptcha\/(api2|enterprise)\/anchor/.test(s) && !/size=invisible/.test(s)) return vis(f);
    if (/recaptcha\/(api2|enterprise)\/bframe/.test(s)) return vis(f) && f.offsetHeight > 150;
    if (/hcaptcha\.com|challenges\.cloudflare\.com|turnstile|arkoselabs|funcaptcha/.test(s)) return vis(f);
    return false;
  }) || [...document.querySelectorAll('.g-recaptcha:not([data-size="invisible"]), .h-captcha, .cf-turnstile')].some(vis);
  const body = (document.body.innerText || '').slice(0, 20000);
  const otpBox = !!document.querySelector('input[autocomplete="one-time-code"]');
  const otpText = /\b(enter|verify|type)\b.{0,40}\b(otp|one[- ]time (pass)?code|verification code|security code)\b/i.test(body);
  const phone = /\b(sms|text message|mobile|phone number ending|sent to \+?\d|sent to your phone)\b/i.test(body);
  const email = /\b(e-?mail|inbox)\b/i.test(body);
  const password = [...document.querySelectorAll('input[type="password"]')].some(vis);
  const signinText = /\b(sign in|log ?in|create (an )?account) (to|before you) (apply|continue)\b/i.test(body)
    || /\b(create an account or sign in|sign in or create an account|sign in or register|log in or sign up|sign in to your account)\b/i.test(body);
  // A sign-in pop-up over the job page (e.g. Microsoft Careers after Apply), or a page that offers only
  // social sign-in buttons ("Sign in using Google") and no application form.
  const label = (b) => ((b.innerText || '') + ' ' + (b.getAttribute('aria-label') || '')).replace(/\s+/g, ' ').trim();
  const shown = (el) => !!(el && el.getClientRects().length && el.offsetWidth > 0 && el.offsetHeight > 0);
  const socialBtn = [...document.querySelectorAll('button, a, [role="button"]')].filter(shown)
    .some((b) => /^(sign|log) ?(in|up) (using|with) google\b|^continue with google\b/i.test(label(b)));
  const dialogSignin = [...document.querySelectorAll('[role="dialog"], [aria-modal="true"], dialog[open]')].filter(shown)
    .some((d) => /\b(sign ?in|log ?in)\b/i.test((d.innerText || '').slice(0, 2000)) &&
                 /\b(google|microsoft|linkedin|create an account|password|e-?mail)\b/i.test(d.innerText || ''));
  const formInputs = [...document.querySelectorAll('input:not([type=hidden]):not([type=search]):not([type=checkbox]):not([type=radio]), textarea, select')]
    .filter(shown).length;
  const signin = signinText || dialogSignin || (socialBtn && formInputs < 3);
  // a code split over single-character boxes ("Enter verification code digit 1 of six")
  const digitBoxes = [...document.querySelectorAll('input')].filter((i) => shown(i) &&
    (i.maxLength === 1 || /\b(code )?digit \d+ of\b/i.test((i.getAttribute('aria-label') || '') + ' ' + (i.getAttribute('placeholder') || '')))).length >= 4;
  return { captcha, otp: otpBox || otpText || digitBoxes, phone, email, password, signin };
}"""


@dataclass
class Wall:
    kind: str      # CAPTCHA, PHONE_OTP, EMAIL_OTP, LOGIN
    detail: str


def detect_wall(page) -> Wall | None:
    w = page.evaluate(_WALL_JS)
    if w["captcha"]:
        return Wall("CAPTCHA", "Form shows a CAPTCHA puzzle")
    if w["otp"]:
        if w["phone"] and not w["email"]:
            return Wall("PHONE_OTP", "Portal sent a code to your phone (SMS)")
        return Wall("EMAIL_OTP", "Portal asks for a code sent by email")
    if w["password"] or w["signin"]:
        return Wall("LOGIN", "Portal needs a sign-in or an account before applying")
    return None


# --------------------------------------------------------------------- fill
def _loc(page, uid: str):
    return page.locator(f'[data-aa-uid="{uid}"]')


def _css(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _set_checked(el, want: bool) -> None:
    """Tick or untick a checkbox/radio. Some sites hide the real box off-screen and show a styled label:
    then clicking the box fails ('outside of the viewport'), so click its label, then the box via script."""
    try:
        el.check(force=True) if want else el.uncheck(force=True)
        return
    except Exception:
        pass
    for how in ("label", "script"):
        try:
            if el.is_checked() == want:
                return
            if how == "label":
                lab = el.locator("xpath=ancestor::label[1]")
                if lab.count() == 0:
                    el_id = el.get_attribute("id")
                    lab = el.page.locator(f'label[for="{_css(el_id)}"]') if el_id else lab
                lab.first.scroll_into_view_if_needed(timeout=3000)
                lab.first.click(timeout=3000)
            else:
                el.evaluate("e => e.click()")
        except Exception:
            continue
    if el.is_checked() != want:
        raise RuntimeError("could not change the checkbox")


def fill_field(page, item: PlanItem) -> None:
    f = item.field
    el = _loc(page, f.uid).first
    if f.type == "file":
        el.set_input_files(item.value)
    elif f.type in ("dropdown", "multi-select"):
        if f.combobox:
            _pick_combobox(page, f.uid, item.picks[0])
        else:
            el.select_option(label=item.picks if f.type == "multi-select" else item.picks[0])
    elif f.type == "text (autocomplete)":
        _pick_combobox(page, f.uid, item.value, autocomplete=True)
    elif f.type in ("radio", "checkbox", "buttons"):
        for p in item.picks:
            target = page.locator(f'[data-aa-uid="{f.uid}"][data-aa-opt="{_css(p)}"]').first
            if f.type == "buttons":
                target.click()
            else:
                _set_checked(target, True)
    elif f.type == "checkbox (single)":
        _set_checked(el, item.picks[0] == "Yes")
    else:
        if el.get_attribute("contenteditable") == "true":
            el.click()
            page.keyboard.insert_text(item.value)
        else:
            el.fill(str(item.value))
            try:
                got = el.input_value(timeout=1500)
            except Exception:
                got = None
            if got is not None and got.strip() != str(item.value).strip():
                # the page's script ignored the value set in one go (it listens for key presses): type it
                try:
                    el.click(timeout=3000)
                    page.keyboard.press("Meta+A" if sys.platform == "darwin" else "Control+A")
                    page.keyboard.press("Backspace")
                    page.keyboard.type(str(item.value), delay=35)
                except Exception:
                    pass
        try:
            el.blur()
        except Exception:
            pass


def _pick_combobox(page, uid: str, value: str, autocomplete: bool = False) -> None:
    el = _loc(page, uid).first
    el.click()
    tag = el.evaluate("n => n.tagName.toLowerCase()")
    if tag == "button":                         # Workday-style: a button that opens a list of options, no typing
        page.wait_for_timeout(700)
        opts = page.locator(OPTION_SEL)
        texts = [x.strip() for x in opts.all_inner_texts()]
        chosen = match_option(value, texts)
        if not chosen:
            page.keyboard.press("Escape")
            raise ValueError(f'No dropdown option matching "{value}"')
        opts.nth(texts.index(chosen)).click()
        return
    is_input = tag == "input"
    (el if is_input else el.locator("input").first).fill(str(value))
    page.wait_for_timeout(1200 if autocomplete else 500)
    opts = page.locator(OPTION_SEL)
    texts = [t.strip() for t in opts.all_inner_texts()]
    chosen = match_option(value, texts)
    if not chosen and autocomplete:
        chosen = next((t for t in texts if t.lower().startswith(str(value).lower())), None)
    if not chosen:
        page.keyboard.press("Escape")
        raise ValueError(f'No dropdown option matching "{value}"')
    opts.nth(texts.index(chosen)).click()


_READ_JS = r"""({uid, type}) => {
  const els = [...document.querySelectorAll(`[data-aa-uid="${uid}"]`)];
  const el = els[0];
  if (!el) return null;
  if (type === 'file') return el.files?.[0]?.name || '';
  if (el.tagName === 'SELECT') return [...el.selectedOptions].map((o) => o.text.trim()).join(' | ');
  if (type === 'radio' || type === 'checkbox') return els.filter((e) => e.checked).map((e) => e.getAttribute('data-aa-opt')).join(' | ');
  if (type === 'checkbox (single)') return el.checked ? 'Yes' : 'No';
  if (type === 'buttons') return els.filter((e) => e.getAttribute('aria-pressed') === 'true' || e.getAttribute('aria-checked') === 'true' || /selected|active|checked/i.test(e.className)).map((e) => e.getAttribute('data-aa-opt')).join(' | ');
  if (el.tagName === 'BUTTON') return (el.innerText || '').replace(/\s+/g, ' ').trim();   // Workday-style dropdown button
  const box = el.closest('[class*="container" i], [class*="select" i]') || el.parentElement;
  if (el.getAttribute('role') === 'combobox' || type === 'dropdown' || type === 'text (autocomplete)') {
    // react-select draws the chosen value in a sibling "single-value"/"multi-value" element: look for it in
    // the nearest ancestors before falling back to the (often empty) input container.
    const VAL = '[class*="single-value" i], [class*="singlevalue" i], [class*="multi-value" i], [class*="multivalue" i]';
    for (let up = el, i = 0; up && i < 6; up = up.parentElement, i++) {
      const vals = [...up.querySelectorAll(VAL)].map((v) => (v.innerText || '').trim()).filter(Boolean);
      if (vals.length) return vals.join(' | ');
    }
    return (box?.innerText || el.value || '').replace(/\s+/g, ' ').trim();
  }
  if (el.getAttribute('contenteditable') === 'true') return el.innerText.trim();
  return el.value;
}"""


def read_back(page, item: PlanItem) -> str | None:
    got = page.evaluate(_READ_JS, {"uid": item.field.uid, "type": item.field.type})
    if item.field.type == "file" and not got and item.value:
        name = Path(item.value).name              # the widget swapped its <input> for a "name.pdf x" chip
        try:
            if page.get_by_text(name, exact=False).count():
                return name
        except Exception:
            pass
    return got


def read_back_ok(item: PlanItem, got: str | None) -> bool:
    if got is None:
        return False
    _code = lambda s: re.sub(r"\s*\(?\+\d{1,4}\)?\s*$", "", str(s))        # "India (+91)" == "India"
    norm = lambda s: re.sub(r"\s+", " ", _code(s)).strip().lower()
    f = item.field
    if f.type == "file":
        return bool(got)
    if item.picks is not None:
        if f.type == "checkbox (single)":
            return norm(got) == norm(item.picks[0])
        code = re.fullmatch(r"\+\d{1,4}", str(got).lower().replace(" ", "").strip("()"))
        if code and len(item.picks) == 1 and str(item.picks[0]).lower().replace(" ", "").strip("()").endswith(code.group(0).strip("()")):
            return True                           # phone-code picker shows "+91" for the option "India+91"
        return all(norm(p) in norm(got) for p in item.picks)
    if f.type == "text (autocomplete)":
        return norm(item.value)[:10] in norm(got)
    want_d, got_d = re.sub(r"\D", "", str(item.value)), re.sub(r"\D", "", str(got))
    if len(want_d) >= 7 and want_d == got_d and not re.search(r"[A-Za-z]", f"{item.value}{got}"):
        return True                               # same number, different spacing or dashes
    return norm(got) == norm(item.value)


_ERRORS_JS = r"""() => {
  const vis = (el) => !!(el && el.getClientRects().length);
  const msgs = [...document.querySelectorAll('[role="alert"], .error, .errors, [class*="error" i], [data-automation-id*="error" i]')]
    .filter(vis).map((e) => (e.innerText || '').trim()).filter((t) => t && t.length < 200);
  const invalid = [...document.querySelectorAll('[aria-invalid="true"]')].filter(vis).length;
  return { msgs: [...new Set(msgs)].slice(0, 5), invalid };
}"""


def visible_errors(page) -> dict:
    return page.evaluate(_ERRORS_JS)


# ------------------------------------------------------------------ buttons
SUBMIT_SEL = ('[data-automation-id="pageFooterSubmitButton"], form button[type="submit"], form input[type="submit"], '
              'button:has-text("Submit application"), button:has-text("Submit Application"), button:has-text("Submit")')
NEXT_SEL = ('[data-automation-id="pageFooterNextButton"], button:has-text("Save and Continue"), '
            'button:has-text("Continue"), button:has-text("Next")')


def _last_visible(page, selector: str):
    loc = page.locator(selector)
    for i in range(loc.count() - 1, -1, -1):
        c = loc.nth(i)
        try:
            if c.is_visible():
                return c
        except Exception:
            pass
    return None


# A submit button says so. A form's generic submit button reading "Continue", "Next", "Sign in" or "Search"
# is not the application's final Submit (Indeed's "Create an account or sign in" page has exactly that).
_SUBMIT_TEXT = re.compile(r"submit|apply|send (my )?application|complete (my )?application|finish", re.I)
_NOT_SUBMIT = re.compile(r"continue|next|sign ?in|log ?in|sign ?up|register|search|subscribe|save (for|as) later|"
                         r"create (an )?account|create profile|join", re.I)


def find_submit(page):
    loc = page.locator(SUBMIT_SEL)
    for i in range(loc.count() - 1, -1, -1):
        c = loc.nth(i)
        try:
            if not c.is_visible():
                continue
            if (c.get_attribute("data-automation-id") or "") == "pageFooterSubmitButton":
                return c
            text = re.sub(r"\s+", " ", (c.inner_text(timeout=1000) or c.get_attribute("value") or "")).strip()
            if text and _SUBMIT_TEXT.search(text) and not _NOT_SUBMIT.search(text):
                return c
        except Exception:
            pass
    return None


def find_next(page):
    if find_submit(page):
        return None
    return _last_visible(page, NEXT_SEL)


_SUCCESS = re.compile(
    r"thank(s| you)[^.]{0,80}(appl|interest|submitt)|application (has been |was )?(submitted|received|sent)"
    r"|we('ve| have) received your application|successfully (applied|submitted)", re.I)


def wait_for_outcome(page, timeout_s: int = 25) -> dict:
    for _ in range(timeout_s):
        page.wait_for_timeout(1000)
        try:
            body = page.evaluate("() => document.body.innerText || ''")
        except Exception:
            continue
        if _SUCCESS.search(body):
            return {"ok": True}
        w = detect_wall(page)
        if w and w.kind == "CAPTCHA":
            return {"ok": False, "wall": w}
    return {"ok": False, "errors": visible_errors(page)}


COOKIE_SCOPE = ('[id*="cookie" i], [class*="cookie" i], [id*="consent" i], [class*="consent" i], '
                '#onetrust-banner-sdk, [aria-label*="cookie" i], [aria-label*="consent" i]')
COOKIE_BTN = re.compile(r"^(reject all( cookies)?|decline all( cookies)?|decline|reject|only necessary|necessary only|accept all cookies|"
                        r"accept all( cookies)?|accept cookies|accept|allow all( cookies)?|got it|i understand|ok)$", re.I)


def dismiss_cookies(page) -> bool:
    """Close a cookie banner so it does not cover the form. Prefers reject/decline; only buttons inside a
    cookie or consent container are ever clicked, never a consent checkbox of the application itself."""
    try:
        for scope in page.locator(COOKIE_SCOPE).all()[:6]:
            if not scope.is_visible():
                continue
            btns = [b for b in scope.locator("button, a[role=button], [role=button]").all() if b.is_visible()]
            texts = [re.sub(r"\s+", " ", (b.inner_text() or "")).strip() for b in btns]
            order = sorted(range(len(btns)), key=lambda i: 0 if re.match(r"(?i)(reject|decline|only necessary|necessary only)", texts[i]) else 1)
            for i in order:
                if COOKIE_BTN.match(texts[i]):
                    btns[i].click(timeout=3000)
                    page.wait_for_timeout(600)
                    return True
    except Exception:
        pass
    return False


APPLY_TEXT = re.compile(r"^(apply|apply now|apply for this job|apply for this position|apply to this job|apply online|"
                        r"apply here|apply on company (site|website)|start (your )?application|start applying|"
                        r"i'?m interested|i am interested|submit (your )?interest)\b", re.I)


def open_apply_if_needed(page) -> bool:
    """Click the job page's own Apply button. If it opens the form in a new tab, continue in this tab."""
    dismiss_cookies(page)
    cands = page.locator('[data-automation-id="adventureButton"], a, button, [role="button"], input[type="submit"], input[type="button"]')
    btn = None
    try:
        for i in range(min(cands.count(), 400)):
            c = cands.nth(i)
            try:
                text = re.sub(r"\s+", " ", (c.inner_text(timeout=500) or c.get_attribute("value") or "")).strip()
            except Exception:
                continue
            if (c.get_attribute("data-automation-id") == "adventureButton" or APPLY_TEXT.match(text)) and c.is_visible():
                btn = c
                break
    except Exception:
        btn = None
    for _attempt in range(10):                  # the page may still be drawing its buttons: keep looking, up to ~30 s
        if btn is not None:
            break
        page.wait_for_timeout(3000)
        try:
            for i in range(min(cands.count(), 400)):
                c = cands.nth(i)
                try:
                    text = re.sub(r"\s+", " ", (c.inner_text(timeout=500) or c.get_attribute("value") or "")).strip()
                except Exception:
                    continue
                if (c.get_attribute("data-automation-id") == "adventureButton" or APPLY_TEXT.match(text)) and c.is_visible():
                    btn = c
                    break
        except Exception:
            pass
    if btn is None:
        return False
    ctx = page.context
    before = list(ctx.pages)
    try:
        btn.click(timeout=5000)
    except Exception:
        return False
    page.wait_for_timeout(2500)
    new = [p for p in ctx.pages if p not in before]
    if new:                                     # the form opened in a new tab: bring it here
        url = new[-1].url
        try:
            new[-1].wait_for_load_state("domcontentloaded", timeout=15000)
            url = new[-1].url
        except Exception:
            pass
        for p in new:
            try:
                if len([x for x in ctx.pages if not x.is_closed()]) > 1:
                    p.close()
            except Exception:
                pass
        if url and url.startswith("http"):
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(1500)
    dismiss_cookies(page)
    return True


ATS_HOSTS = re.compile(r"greenhouse\.io|lever\.co|ashbyhq\.com|smartrecruiters|workable")


def unwrap_embedded_form(page) -> bool:
    """A company page that embeds its ATS form in an iframe: open the iframe's page directly.
    Never on the ATS's own page (Lever, Greenhouse... use iframes for other things), and only for a
    visible, form-sized frame on a page that has no form of its own."""
    if ATS_HOSTS.search(page.url or ""):
        return False
    src = page.evaluate("""() => {
        const own = [...document.querySelectorAll('input:not([type=hidden]), textarea, select')]
            .filter((e) => e.getClientRects().length).length;
        if (own >= 3) return null;
        const f = [...document.querySelectorAll('iframe')].find((x) =>
            /greenhouse\\.io|lever\\.co|ashbyhq\\.com|smartrecruiters|workable/.test(x.src)
            && !/captcha|analytics|pixel|tracking/i.test(x.src)
            && x.getClientRects().length && x.offsetHeight > 200 && x.offsetWidth > 200);
        return f ? f.src : null; }""")
    if src:
        page.goto(src, wait_until="domcontentloaded")
        return True
    return False


def page_signature(page) -> str:
    """URL + the visible field labels: unchanged after Next means the form did not move on."""
    try:
        labels = page.evaluate("""() => [...document.querySelectorAll('input:not([type=hidden]), textarea, select')]
            .filter((e) => e.getClientRects().length).map((e) => e.name || e.id || e.type).join('|')""")
    except Exception:
        labels = ""
    return f"{page.url}#{labels}"
