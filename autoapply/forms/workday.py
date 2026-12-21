"""Workday: use "Autofill with Resume", then correct My Experience from your resume.

Workday's resume parser often gets titles, dates or company names wrong. Every field inside a
"Work Experience N" or "Education N" group is checked against the matching entry of your master
resume (templates/Resume_Template.tex) and overwritten when different; each correction is logged.
Fields with no resume equivalent fall through to the Q/A tab as usual.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..resume.template import tex_to_plain
from .page import Field, PlanItem

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


@dataclass
class Experience:
    company: str
    title: str
    start: str      # "Jan 2023"
    end: str        # "Present" or "Oct 2022"
    location: str
    description: str


@dataclass
class Education:
    degree: str
    field: str
    school: str
    start: str
    end: str
    grade: str


def history(template: Path) -> tuple[list[Experience], list[Education]]:
    tex = template.read_text()
    exps = []
    for m in re.finditer(r"\\roleX\{([^{}]*)\}\{([^{}]*)\}\{([^{}]*)\}\{([^{}]*)\}\{[^{}]*\}\s*\{[^{}]*\}\s*"
                         r"\\begin\{itemize\}(?:\[[^\]]*\])?(.*?)\\end\{itemize\}", tex, re.S):
        start, _, end = tex_to_plain(m.group(3)).partition("–")
        bullets = [re.sub(r"\*\*", "", tex_to_plain(re.sub(r"\\lb\{([^{}]*)\}", r"\1:", b)))
                   for b in re.findall(r"\\item\s+(.*?)(?=\n\s*\\item|\s*$)", m.group(5), re.S)]
        exps.append(Experience(tex_to_plain(m.group(1)), tex_to_plain(m.group(2)), start.strip(), end.strip(),
                               tex_to_plain(m.group(4)), "\n".join(f"• {b}" for b in bullets)))
    edus = []
    for m in re.finditer(r"\\edu\{([^{}]*)\}\{([^{}]*)\}\{([^{}]*)\}\{([^{}]*)\}", tex):
        deg, _, fld = tex_to_plain(m.group(1)).partition(",")
        start, _, end = tex_to_plain(m.group(3)).partition("–")
        edus.append(Education(deg.strip(), fld.strip(), tex_to_plain(m.group(2)), start.strip(), end.strip(),
                              tex_to_plain(m.group(4)).replace("CGPA:", "").strip()))
    return exps, edus


def _mm_yyyy(s: str) -> str:
    m = re.match(r"([A-Za-z]{3})[a-z]*\s+(\d{4})", s.strip())
    if m and m.group(1).lower() in MONTHS:
        return f"{MONTHS.index(m.group(1).lower()) + 1:02d}/{m.group(2)}"
    return re.sub(r"\D", "", s)[:4]


def cv_value(field: Field, exps: list[Experience], edus: list[Education]) -> str | None:
    g = re.match(r"(?i)\s*(work experience|experience|education)\s*(\d+)", field.group or "")
    if not g:
        return None
    n = int(g.group(2)) - 1
    label = field.label.lower()
    if g.group(1).lower() != "education":
        if n >= len(exps):
            return None
        e = exps[n]
        if "title" in label:
            return e.title
        if "company" in label or "employer" in label:
            return e.company
        if "location" in label:
            return e.location
        if "currently work" in label:
            return "Yes" if e.end.lower() == "present" else "No"
        if label.startswith("from") or "start" in label:
            return _mm_yyyy(e.start)
        if label.startswith("to") or "end date" in label:
            return None if e.end.lower() == "present" else _mm_yyyy(e.end)
        if "description" in label:
            return e.description
        return None
    if n >= len(edus):
        return None
    d = edus[n]
    if "school" in label or "university" in label or "institution" in label:
        return d.school
    if "degree" in label:
        return d.degree
    if "field of study" in label or "major" in label:
        return d.field
    if "gpa" in label or "overall result" in label or "grade" in label:
        return d.grade
    if label.startswith("from") or "start" in label:
        return d.start
    if label.startswith("to") or "end" in label:
        return d.end
    return None


def cv_item(field: Field, exps, edus, log) -> PlanItem | None:
    """A plan item for a Work Experience / Education field, or None to fall back to the Q/A tab."""
    want = cv_value(field, exps, edus)
    if want is None:
        return None
    if field.type == "checkbox (single)":
        item = PlanItem(field, picks=[want], qa_id="resume")
    elif field.type in ("dropdown", "radio"):
        from ..text import match_option
        pick = match_option(want, field.options) or next(
            (o for o in field.options if o.lower().startswith(want.lower()[:4])), None)
        if not pick:
            return None
        item = PlanItem(field, picks=[pick], qa_id="resume")
    else:
        item = PlanItem(field, value=want, qa_id="resume")
    shown = (field.value or "").strip()
    target = item.picks[0] if item.picks else want
    if shown and shown.lower() != str(target).lower():
        log.step(f'Workday autofill corrected: {field.group} "{field.label}": "{shown[:60]}" -> "{str(target)[:60]}"',
                 stage="Fill")
    return item


def autofill_with_resume(page, resume_pdf: str, log) -> bool:
    btn = page.locator('[data-automation-id="autofillWithResume"], a:has-text("Autofill with Resume"), '
                       'button:has-text("Autofill with Resume")').first
    try:
        if not (btn.count() and btn.is_visible()):
            return False
    except Exception:
        return False
    btn.click()
    page.wait_for_timeout(1500)
    if resume_pdf and Path(resume_pdf).exists():
        files = page.locator('input[type="file"]')
        try:
            files.first.wait_for(state="attached", timeout=15000)
        except Exception:
            # No upload box: Workday moved on to "Create Account / Sign In" first. Hand the page back to the
            # main loop, which sees the sign-in form and deals with it, then comes back here.
            log.step("Workday: no resume upload yet (sign-in or create-account page first)", stage="Log in")
            return True
        files.first.set_input_files(resume_pdf)
        page.wait_for_timeout(2500)
        log.step(f"Workday: Autofill with Resume using {Path(resume_pdf).name}", stage="Fill")
    nxt = page.locator('[data-automation-id="pageFooterNextButton"], button:has-text("Continue"), button:has-text("Next")').first
    if nxt.count() and nxt.is_visible():
        nxt.click()
        page.wait_for_timeout(2000)
    return True


_SECTION_JS = r"""(title) => {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  document.querySelectorAll('[data-aa-add]').forEach((e) => e.removeAttribute('data-aa-add'));
  const head = [...document.querySelectorAll('h1,h2,h3,h4,h5,[role="heading"]')]
    .find((h) => norm(h.innerText).toLowerCase() === title.toLowerCase() && h.getClientRects().length);
  if (!head) return null;
  for (let a = head.parentElement; a; a = a.parentElement) {
    const btns = [...a.querySelectorAll('button')].filter((b) => b.getClientRects().length);
    const add = btns.find((b) => /^add( another)?$/i.test(norm(b.innerText)) && (head.compareDocumentPosition(b) & 4));
    if (!add) continue;
    const dels = btns.filter((b) => /^delete$/i.test(norm(b.innerText)) && (head.compareDocumentPosition(b) & 4)
                                   && (b.compareDocumentPosition(add) & 4)).length;
    add.setAttribute('data-aa-add', '1');
    return { count: dels };
  }
  return null;
}"""


def ensure_sections(page, exps, edus, log) -> int:
    """On Workday's "My Experience" page the Work Experience and Education boxes appear only after "Add" is
    pressed once per job / school. Press it until there is one box for each entry in the resume. Returns how
    many boxes were added."""
    added = 0
    for title, want in (("Work Experience", len(exps)), ("Education", len(edus))):
        for _ in range(min(want, 10)):
            info = page.evaluate(_SECTION_JS, title)
            if not info or info["count"] >= want:
                break
            page.locator('[data-aa-add="1"]').first.click(timeout=4000)
            page.wait_for_timeout(1200)
            added += 1
            log.step(f"Workday: added a {title} entry ({info['count'] + 1} of {want})", stage="Fill")
    return added
