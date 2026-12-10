from __future__ import annotations
import os
import re as _re
import time
from typing import Any, Dict, List, Optional
from urllib.parse import unquote as _unquote, urlparse as _urlparse, parse_qs as _parse_qs
from ..common import _ok, _err

_web_driver = None
_web_tabs = set()
def _ddg_search(query: str, limit: int) -> List[Dict[str, str]]:
    """Keyless DuckDuckGo HTML search. Returns [] if blocked/no results."""
    import httpx

    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        r = httpx.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers=headers,
            timeout=20,
            follow_redirects=True,
        )
    except Exception:
        return []
    if r.status_code != 200:
        return []
    html = r.text
    results: List[Dict[str, str]] = []
    for m in _re.finditer(
        r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html, _re.S
    ):
        href, title = m.group(1), _re.sub("<[^>]+>", "", m.group(2)).strip()
        if "uddg=" in href:
            q = _parse_qs(_urlparse(href).query).get("uddg")
            if q:
                href = _unquote(q[0])
        results.append({"title": title, "url": href})
        if len(results) >= limit:
            break
    snippets = [
        _re.sub("<[^>]+>", "", s).strip()
        for s in _re.findall(
            r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>', html, _re.S
        )
    ]
    for i, res in enumerate(results):
        if i < len(snippets):
            res["snippet"] = snippets[i]
    return results

def _wiki_search(query: str, limit: int) -> List[Dict[str, str]]:
    """Keyless Wikipedia search fallback."""
    import httpx

    headers = {"User-Agent": "AuraPersonalAI/1.0 (personal; keyless)"}
    try:
        r = httpx.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "format": "json",
                "srlimit": limit,
            },
            headers=headers,
            timeout=20,
        )
        if r.status_code != 200:
            return []
        hits = r.json().get("query", {}).get("search", [])
    except Exception:
        return []
    out: List[Dict[str, str]] = []
    for h in hits:
        title = h.get("title", "")
        snippet = _re.sub("<[^>]+>", "", h.get("snippet", "")).strip()
        out.append(
            {
                "title": title,
                "url": "https://en.wikipedia.org/wiki/" + title.replace(" ", "_"),
                "snippet": snippet,
            }
        )
    return out

def _web_search(a: Dict[str, Any]) -> Dict[str, Any]:
    query = a.get("query") or a.get("q")
    if not query:
        return _err("web_search: 'query' required")
    limit = int(a.get("limit") or 5)
    results = _ddg_search(query, limit)
    source = "duckduckgo"
    if not results:
        results = _wiki_search(query, limit)
        source = "wikipedia"
    return _ok(query=query, source=source, results=results)

def _get_web_driver():
    global _web_driver
    if _web_driver is not None:
        return _web_driver

    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    debugger_address = os.getenv("AURA_WEB_DEBUGGER", "").strip()
    if not debugger_address:
        raise RuntimeError(
            "Browser automation will not start Chrome. Set AURA_WEB_DEBUGGER "
            "to the address of an already-running Chrome with remote debugging enabled."
        )
    opts = Options()
    opts.debugger_address = debugger_address
    _web_driver = webdriver.Chrome(options=opts)
    return _web_driver

def _open_web_tab(driver, url: str) -> None:
    driver.switch_to.new_window("tab")
    _web_tabs.add(driver.current_window_handle)
    driver.get(url)

def _ensure_web_tab(driver) -> None:
    if driver.current_window_handle not in _web_tabs:
        driver.switch_to.new_window("tab")
        _web_tabs.add(driver.current_window_handle)

def _discard_web_driver() -> None:
    global _web_driver
    driver = _web_driver
    _web_driver = None
    _web_tabs.clear()
    if driver is None:
        return

    from selenium.common.exceptions import WebDriverException

    try:
        driver.quit()
    except WebDriverException:
        pass

def _by(role: Optional[str]):
    from selenium.webdriver.common.by import By

    return {
        "css": By.CSS_SELECTOR,
        "id": By.ID,
        "name": By.NAME,
        "xpath": By.XPATH,
        "text": By.XPATH,
    }.get(role or "css", By.CSS_SELECTOR)

def _web_navigate(a: Dict[str, Any]) -> Dict[str, Any]:
    url = a.get("url")
    if not url:
        return _err("web_navigate: 'url' required")
    if "://" not in url:
        url = "https://" + url
    d = _get_web_driver()
    _open_web_tab(d, url)
    return _ok(url=d.current_url, title=d.title)

def _web_buttons(a: Dict[str, Any]) -> Dict[str, Any]:
    d = _get_web_driver()
    from selenium.webdriver.common.by import By

    els = d.find_elements(By.CSS_SELECTOR, "button, a, input[type=submit], input[type=button]")
    out: List[Dict[str, Any]] = []
    for i, el in enumerate(els):
        try:
            if not el.is_displayed():
                continue
            txt = (el.text or el.get_attribute("value") or el.get_attribute("aria-label") or "").strip()
            if not txt:
                continue
            out.append({"index": i, "text": txt[:80], "tag": el.tag_name})
        except Exception:
            continue
    return _ok(buttons=out[:20], truncated=len(out) > 20)

def _web_click(a: Dict[str, Any]) -> Dict[str, Any]:
    d = _get_web_driver()
    from selenium.webdriver.common.by import By

    if "index" in a and a["index"] is not None:
        els = d.find_elements(By.CSS_SELECTOR, "button, a, input[type=submit], input[type=button]")
        if int(a["index"]) >= len(els):
            return _err("web_click: index out of range")
        els[int(a["index"])].click()
        return _ok(clicked_index=a["index"])
    text = a.get("text")
    if text:
        els = d.find_elements(By.XPATH, f"//*[normalize-space(text())='{text}']")
        if not els:
            return _err(f"web_click: no element with text '{text}'")
        els[0].click()
        return _ok(clicked_text=text)
    if a.get("selector"):
        d.find_element(By.CSS_SELECTOR, a["selector"]).click()
        return _ok(clicked_selector=a["selector"])
    return _err("web_click: give 'index', 'text', or 'selector'")

def _web_type(a: Dict[str, Any]) -> Dict[str, Any]:
    d = _get_web_driver()
    from selenium.webdriver.common.by import By

    text = a.get("text", "")
    if a.get("selector"):
        el = d.find_element(By.CSS_SELECTOR, a["selector"])
    elif a.get("name"):
        el = d.find_element(By.NAME, a["name"])
    else:
        el = d.find_element(By.CSS_SELECTOR, "input[type=text], textarea, input:not([type])")
    el.clear()
    el.send_keys(text)
    if a.get("submit"):
        from selenium.webdriver.common.keys import Keys

        el.send_keys(Keys.ENTER)
    return _ok(typed=len(text))

def _web_text(a: Dict[str, Any]) -> Dict[str, Any]:
    d = _get_web_driver()
    from selenium.webdriver.common.by import By

    body = d.find_element(By.TAG_NAME, "body").text
    maxc = int(a.get("max_chars") or 2000)
    return _ok(title=d.title, url=d.current_url, text=body[:maxc], truncated=len(body) > maxc)

def _web_close() -> Dict[str, Any]:
    if _web_driver is None:
        return _ok(closed=False, note="No Aura browser tab is open.")

    handle = _web_driver.current_window_handle
    if handle not in _web_tabs:
        return _err("web_close: refusing to close a tab Aura did not open")
    if len(_web_driver.window_handles) <= 1:
        return _ok(closed=False, note="Kept the last tab open to avoid closing Chrome.")

    _web_driver.close()
    _web_tabs.discard(handle)
    remaining = _web_driver.window_handles
    target = next((h for h in remaining if h not in _web_tabs), remaining[0])
    _web_driver.switch_to.window(target)
    return _ok(closed=True)
