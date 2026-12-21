"""When a form fails, keep what the pipeline saw, so the cause can be fixed once for every company.

Written to <project>/failures/<date>/<company>-<job>-<tag>.json (+ .html). Stays on your Mac: nothing is uploaded.
Typed values and anything in a password field are removed from the saved page; answers in the JSON are
cut to 80 characters.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

# Outcomes that are expected walls, not form problems: no snapshot.
_EXPECTED = re.compile(r"captcha|phone|sms|otp|verification code|sign.?in|log.?in|account|password|stopped by you", re.I)

_JS = """() => {
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
                       return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const buttons = [...document.querySelectorAll('button, [role=button], input[type=submit], input[type=button], a[href]')]
    .filter(vis).slice(0, 60).map(e => ({tag: e.tagName.toLowerCase(),
       text: (e.innerText || e.value || e.getAttribute('aria-label') || '').trim().slice(0, 80),
       id: e.id || '', automation: e.getAttribute('data-automation-id') || ''}));
  const controls = [...document.querySelectorAll('input, select, textarea')].filter(vis).slice(0, 120).map(e => ({
       tag: e.tagName.toLowerCase(), type: e.type || '', name: e.name || '', id: e.id || '',
       aria: e.getAttribute('aria-label') || '', placeholder: e.placeholder || '',
       automation: e.getAttribute('data-automation-id') || '', filled: !!(e.value || e.checked)}));
  return {title: document.title, text: (document.body.innerText || '').slice(0, 6000), buttons, controls};
}"""


def _safe(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in s)[:90]


def _clean_html(html: str) -> str:
    html = re.sub(r'(<input[^>]*type="password"[^>]*?)\svalue="[^"]*"', r"\1", html, flags=re.I)
    html = re.sub(r'\svalue="[^"]*"', ' value="…"', html)
    return re.sub(r"<script\b.*?</script>|<style\b.*?</style>", "", html, flags=re.S | re.I)


def worth_saving(status: str, detail: str) -> bool:
    return status in ("FAILED", "MANUAL") and not _EXPECTED.search(detail or "")


def save(page, base: Path, job, status: str, detail: str, trace: dict | None = None, tag: str = "") -> str:
    """Returns the path of the saved snapshot, or "" if it could not be written (never raises)."""
    try:
        day = base / datetime.now().strftime("%Y-%m-%d")
        day.mkdir(parents=True, exist_ok=True)
        trace = trace or {}
        stem = _safe(f"{job.company}-{job.job_id}-{tag or 'p' + str(trace.get('page_no', ''))}")
        try:
            seen = page.evaluate(_JS)
        except Exception as e:
            seen = {"error": str(e)[:200]}
        data = {
            "when": datetime.now().isoformat(timespec="seconds"), "company": job.company, "role": job.role,
            "site": job.site, "job_url": job.url, "page_url": getattr(page, "url", ""),
            "outcome": status, "detail": (detail or "")[:1500], "page_no": trace.get("page_no"),
            "fields": [asdict(f) | {"value": (f.value or "")[:80]} for f in trace.get("fields", [])],
            "plan": [{"label": it.field.label, "type": it.field.type, "qa_id": it.qa_id,
                      "answer": ((", ".join(it.picks) if it.picks else str(it.value)) if it.field.type != "file" else "(file)")[:80]}
                     for it in trace.get("plan_items", [])],
            "failed_fields": trace.get("bad", []), "page": seen,
        }
        (day / f"{stem}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))
        try:
            (day / f"{stem}.html").write_text(_clean_html(page.content()))
        except Exception:
            pass
        return str(day / f"{stem}.json")
    except Exception:
        return ""
