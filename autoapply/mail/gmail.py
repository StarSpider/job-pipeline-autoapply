"""Read-only Gmail access: find verification links/codes and employer replies.

Email bodies are read in memory to find a link or code, or to label a reply.
They are never written to the logs or the sheet.
"""

from __future__ import annotations

import base64
import html
import re
import time
from dataclasses import dataclass
from datetime import timezone
from email.utils import parseaddr, parsedate_to_datetime


@dataclass
class Mail:
    id: str
    sender: str           # "Name <addr>"
    sender_addr: str
    subject: str
    received: float       # epoch seconds
    text: str             # plain text body (never logged)
    html: str
    link: str             # Gmail web link

    @property
    def sender_domain(self) -> str:
        return self.sender_addr.rsplit("@", 1)[-1].lower()


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


def _walk(part: dict, out: dict) -> None:
    mime = part.get("mimeType", "")
    data = part.get("body", {}).get("data")
    if data and mime == "text/plain":
        out["text"] += _decode(data)
    elif data and mime == "text/html":
        out["html"] += _decode(data)
    for p in part.get("parts", []) or []:
        _walk(p, out)


def html_to_text(h: str) -> str:
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", h)
    return html.unescape(re.sub(r"<[^>]+>", " ", h))


class Gmail:
    def __init__(self, service):
        self.svc = service

    def search(self, query: str, limit: int = 25) -> list[Mail]:
        res = self.svc.users().messages().list(userId="me", q=query, maxResults=limit).execute()
        return [self.get(m["id"]) for m in res.get("messages", [])]

    def get(self, mid: str) -> Mail:
        m = self.svc.users().messages().get(userId="me", id=mid, format="full").execute()
        headers = {h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])}
        body = {"text": "", "html": ""}
        _walk(m.get("payload", {}), body)
        text = body["text"] or html_to_text(body["html"])
        if m.get("internalDate"):                    # Gmail's own receive time (always UTC-based)
            received = int(m["internalDate"]) / 1000
        else:
            try:
                d = parsedate_to_datetime(headers.get("date", ""))
                received = (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
            except Exception:
                received = 0.0
        sender = headers.get("from", "")
        return Mail(mid, sender, parseaddr(sender)[1].lower(), headers.get("subject", ""), received,
                    text, body["html"], f"https://mail.google.com/mail/u/0/#all/{mid}")

    # ------------------------------------------------- verification links / codes
    def wait_for(self, since: float, find, timeout_s: int = 300, poll_s: int = 10, hint: str = ""):
        """Poll for a new email after `since` until find(mail) returns something."""
        deadline = time.time() + timeout_s
        q = f"after:{int(since) - 60} (verify OR verification OR confirm OR activate OR code OR otp OR passcode)"
        while True:
            mails = [m for m in self.search(q) if m.received >= since - 60]
            mails.sort(key=lambda m: (hint and hint in (m.sender + m.subject + m.text).lower(), m.received), reverse=True)
            for m in mails:
                got = find(m)
                if got:
                    return got
            if time.time() >= deadline:
                return None
            time.sleep(poll_s)


_LINK = re.compile(r"https?://[^\s\"'<>]+", re.I)
_LINK_WORDS = re.compile(r"verif|confirm|activat|validat|token|registration", re.I)
_CODE = re.compile(r"(?i)(?:code|otp|passcode|pin)[^0-9]{0,40}(\d{4,8})\b|\b(\d{6})\b(?=[^0-9]{0,40}(?:is your|verification|code))")


def verification_link(m: Mail) -> str | None:
    hrefs = re.findall(r'href=["\']([^"\']+)["\']', m.html or "", re.I) or _LINK.findall(m.text)
    for h in hrefs:
        h = html.unescape(h)
        if _LINK_WORDS.search(h) and not re.search(r"unsubscribe|privacy|terms", h, re.I):
            return h
    return None


def verification_code(m: Mail) -> str | None:
    hit = _CODE.search(f"{m.subject}\n{m.text}")
    return (hit.group(1) or hit.group(2)) if hit else None
