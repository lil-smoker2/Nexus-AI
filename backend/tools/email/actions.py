from __future__ import annotations
import time
from typing import Any, Dict
from urllib.parse import quote
from selenium.webdriver.common.by import By
from ..common import _ok, _err
from ..browser.actions import _ensure_web_tab, _get_web_driver, _open_web_tab

GMAIL = "https://mail.google.com/mail/u/0/"
def _gmail_ready(d, want_inbox=True):
    """Wait for Gmail to finish loading. Returns True if it looks usable."""
    from selenium.webdriver.common.by import By

    for _ in range(20):
        try:
            if want_inbox and d.find_elements(By.CSS_SELECTOR, "tr.zA"):
                return True
            if not want_inbox and d.find_elements(By.CSS_SELECTOR, "div[role=text], div[aria-label]"):
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False

def _email_list(a: Dict[str, Any]) -> Dict[str, Any]:
    """List recent emails from the logged-in Gmail tab (no API key, no app
    password). Uses the visible Chrome window the user is already signed into."""
    d = _get_web_driver()
    from selenium.webdriver.common.by import By

    try:
        limit = int(a.get("limit") or 10)
    except Exception:
        limit = 10
    _ensure_web_tab(d)
    d.get(GMAIL + "#inbox")
    _gmail_ready(d)
    rows = d.find_elements(By.CSS_SELECTOR, "tr.zA")[:limit]
    out = []
    for i, r in enumerate(rows):
        try:
            subj = r.find_element(By.CSS_SELECTOR, "span.bog").text
        except Exception:
            subj = ""
        sender = ""
        try:
            se = r.find_element(By.CSS_SELECTOR, "span.zF")
            sender = se.get_attribute("email") or se.get_attribute("name") or se.text
        except Exception:
            try:
                sender = r.find_element(By.CSS_SELECTOR, "span.ba").text
            except Exception:
                sender = ""
        try:
            snippet = r.find_element(By.CSS_SELECTOR, "span.y2").text
        except Exception:
            snippet = ""
        out.append({"index": i, "from": sender, "subject": subj, "snippet": snippet[:120]})
    return _ok(count=len(out), emails=out,
               note="open with email_read index, or reply/compose with email_send")

def _email_read(a: Dict[str, Any]) -> Dict[str, Any]:
    """Open one email by its list index in the logged-in Gmail tab and read it."""
    d = _get_web_driver()
    from selenium.webdriver.common.by import By

    try:
        idx = int(a.get("index"))
    except Exception:
        return _err("email_read: provide integer 'index' from email_list")
    _ensure_web_tab(d)
    d.get(GMAIL + "#inbox")
    _gmail_ready(d)
    rows = d.find_elements(By.CSS_SELECTOR, "tr.zA")
    if idx >= len(rows):
        return _err(f"email_read: index {idx} out of range ({len(rows)} emails)")
    rows[idx].click()
    time.sleep(2)
    try:
        subj = d.find_element(By.CSS_SELECTOR, "h2.hP").text
    except Exception:
        subj = ""
    try:
        body = d.find_element(By.CSS_SELECTOR, "div.a3s").text
    except Exception:
        body = d.find_element(By.TAG_NAME, "body").text
    maxc = int(a.get("max_chars") or 3000)
    return _ok(index=idx, subject=subj, body=body[:maxc], truncated=len(body) > maxc)

def _email_send(a: Dict[str, Any]) -> Dict[str, Any]:
    """Open a prefilled Gmail compose window in the logged-in Gmail tab
    (no API key, no app password). If send=True, also click Send."""
    d = _get_web_driver()
    from selenium.webdriver.common.by import By
    from urllib.parse import quote

    to = a.get("to")
    if not to:
        return _err("email_send: provide 'to'")
    subject = a.get("subject", "")
    body = a.get("body") or a.get("text", "")
    url = f"{GMAIL}?view=cm&fs=1&to={quote(to)}&su={quote(subject)}&body={quote(body)}"
    _open_web_tab(d, url)
    time.sleep(2.5)
    if a.get("send"):
        for sel in ("div[aria-label='Send']", "div[role=button][data-tooltip='Send']"):
            btns = d.find_elements(By.CSS_SELECTOR, sel)
            if btns:
                btns[0].click()
                return _ok(sent=True, to=to, subject=subject)
        return _err("email_send: compose opened but Send button not found; review and send manually")
    return _ok(sent=False, to=to, subject=subject,
               note="compose window opened prefilled; review and click Send, or call again with send=true")
