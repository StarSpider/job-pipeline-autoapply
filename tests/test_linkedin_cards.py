"""LinkedIn list pages (Dec 2026 markup): every card carries its job id in
componentkey="job-card-component-ref-<id>" on a <div role="button">, class names are obfuscated,
and there are no /jobs/view/ links. All cards must be collected without clicking them."""

from playwright.sync_api import sync_playwright

from autoapply import linkedin as L

CARD_HTML = """
<div role="button" tabindex="0" class="bjxjho bjxgjm" componentkey="job-card-component-ref-{id}">
  <div class="bjxkf5" componentkey="job-card-component-ref-{id}">
    <p>Senior Software Engineer {n}</p><p>Company {n}</p><p>Bengaluru (On-site)</p>
  </div>
</div>"""

PAGE = """<html><body>
<a href="/jobs/search-results/?currentJobId=4461719667&origin=PREFERENCES_LANDING">Jobs</a>
<a href="/jobs/view/4461719667/">open job</a>
<div class="list">{cards}</div>
</body></html>"""

IDS = ["4461719667", "4474138505", "4490755916", "4492373616", "4485977522"]


class Log:
    def __init__(self):
        self.lines = []

    def step(self, msg, **k):
        self.lines.append(msg)


def test_list_page_cards_are_read_from_componentkey_without_clicking():
    html = PAGE.format(cards="".join(CARD_HTML.format(id=i, n=n) for n, i in enumerate(IDS)))
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            page = b.new_page()
            page.set_content(html)
            assert page.locator(L.CARD).count() == len(IDS)
            li = L.LinkedIn.__new__(L.LinkedIn)
            li.log = Log()
            ids = li._ids_on_page(page)
        finally:
            b.close()
    assert ids == IDS                                    # all five, in list order, no duplicates
    assert not any("did not open" in m for m in li.log.lines)   # nothing was clicked
