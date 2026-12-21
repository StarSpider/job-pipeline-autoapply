"""Read a job description from the company's own page, in the pipeline's browser.

Used only when career-ops could not read the page (JS-rendered portals that return a shell to
its fetch). Text only: nothing is clicked, nothing is submitted.
"""

from __future__ import annotations

JD_SELECTORS = ("[data-automation-id='jobPostingDescription']", ".job-description", "#job-details",
                "[class*='jobDescription']", "[id*='jobDescription']", "article", "main")


def read_jd(browser_context, url: str, log, timeout_ms: int = 45000) -> str:
    """The JD text, or "" when the page cannot be read."""
    page = None
    try:
        page = browser_context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        page.wait_for_timeout(3500)                       # JS portals fill the page after load
        text = page.evaluate("""sels => {
            for (const s of sels) {
                const e = document.querySelector(s);
                const t = e ? (e.innerText || '').trim() : '';
                if (t.length > 400) return t;
            }
            return (document.body ? document.body.innerText : '').trim();
        }""", list(JD_SELECTORS))
        text = (text or "").strip()
        if len(text) < 400:                               # a shell page, a login wall or a 404
            return ""
        return text[:20000]
    except Exception as e:
        log.step(f"Could not read {url}: {str(e).splitlines()[0][:150]}", stage="Score", ok=False)
        return ""
    finally:
        if page:
            try:
                page.close()
            except Exception:
                pass
