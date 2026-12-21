"""One-off diagnostic: save a LinkedIn list page so the card selector can be fixed.

Run with no pipeline run active (it uses the pipeline's Chrome profile):
    python tools/linkedin_dump.py
Writes debug/linkedin-list.html, debug/linkedin-list.png and debug/linkedin-list.json.
Reads nothing but the page; opens no job, clicks only "Show all".
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from autoapply.browser import pipeline_browser  # noqa: E402
from autoapply.linkedin import CARD, LinkedIn  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "debug"
LIST = sys.argv[1] if len(sys.argv) > 1 else "Jobs based on your preferences"


class Log:
    def step(self, msg, **k):
        print("  ", msg)

    def alert(self, *a, **k):
        print("  ALERT", a)


PROBE = r"""(card) => {
  const out = {};
  out.url = location.href;
  out.card_matches = document.querySelectorAll(card).length;
  out.jobs_view_links = document.querySelectorAll('a[href*="/jobs/view/"]').length;
  out.currentJobId_links = document.querySelectorAll('a[href*="currentJobId="]').length;
  out.li_total = document.querySelectorAll('li').length;
  // attributes on the page whose values hold a 9-11 digit number (job ids look like that)
  const attrs = {};
  for (const e of document.querySelectorAll('*')) {
    for (const a of e.attributes) {
      if (/\b\d{9,11}\b/.test(a.value) && a.name !== 'href') {
        const k = e.tagName.toLowerCase() + '[' + a.name + ']';
        attrs[k] = attrs[k] || {count: 0, sample: a.value.slice(0, 160)};
        attrs[k].count++;
      }
    }
  }
  out.id_like_attrs = attrs;
  // data-view-name values and counts
  const dv = {};
  for (const e of document.querySelectorAll('[data-view-name]')) {
    const v = e.getAttribute('data-view-name'); dv[v] = (dv[v] || 0) + 1;
  }
  out.data_view_names = dv;
  // role=button / clickable blocks that look like job cards (title + company text, moderate size)
  const cands = {};
  for (const e of document.querySelectorAll('[role="button"], [tabindex="0"], li, a')) {
    const t = (e.innerText || '').trim();
    if (t.length > 30 && t.length < 600 && t.split('\n').length >= 3) {
      const k = e.tagName.toLowerCase() + (e.getAttribute('role') ? '[role=' + e.getAttribute('role') + ']' : '');
      cands[k] = cands[k] || {count: 0, sample: t.slice(0, 200)};
      cands[k].count++;
    }
  }
  out.card_like = cands;
  return out;
}"""


def main() -> None:
    OUT.mkdir(exist_ok=True)
    with pipeline_browser() as ctx:
        li = LinkedIn(ctx, Log(), pause_s=0)
        page = li._open(f"{li.base}/jobs/")
        page.wait_for_timeout(5000)
        print(f'Opening "{LIST}" -> Show all')
        if not li._show_all(page, LIST):
            print("Section not found on the Jobs page; saving the Jobs page instead.")
        page = li.page
        page.wait_for_timeout(8000)
        for _ in range(4):
            page.mouse.wheel(0, 1500)
            page.wait_for_timeout(1200)
        (OUT / "linkedin-list.html").write_text(page.content())
        page.screenshot(path=str(OUT / "linkedin-list.png"), full_page=False)
        info = page.evaluate(PROBE, CARD)
        (OUT / "linkedin-list.json").write_text(json.dumps(info, indent=1))
        print(json.dumps({k: info[k] for k in ("url", "card_matches", "jobs_view_links",
                                               "currentJobId_links", "li_total")}, indent=1))
        print(f"Saved to {OUT}/linkedin-list.html, .png, .json")


if __name__ == "__main__":
    main()
