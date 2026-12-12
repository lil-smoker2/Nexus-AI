from __future__ import annotations
import base64
import ipaddress
import json
import logging
import os
import re as _re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import unquote as _unquote, urlparse as _urlparse, parse_qs as _parse_qs
from urllib.request import urlopen
from ..common import _ok, _err

_log = logging.getLogger(__name__)
_web_driver = None
_web_driver_lock = threading.RLock()
_web_chrome_process = None
_web_tabs = set()
_web_live_lock = threading.Lock()
_web_screencast_guard = threading.Lock()
_web_screencast_condition = threading.Condition()
_web_screencast_stop: Optional[threading.Event] = None
_web_screencast_thread: Optional[threading.Thread] = None
_web_screencast_handle: Optional[str] = None
_web_screencast_frame = b""
_web_screencast_revision = 0
_web_screencast_status = "idle"
_web_screencast_error = ""
_web_live_revision = 0
_web_live_data = {
    "revision": 0,
    "active": False,
    "status": "idle",
    "action": "",
    "title": "",
    "url": "",
    "message": "Waiting for Aura to open a Chrome tab.",
}


def _web_screencast_worker(handle: str, stop: threading.Event) -> None:
    global _web_screencast_frame, _web_screencast_revision
    global _web_screencast_status, _web_screencast_error
    socket = None
    try:
        import websocket

        debugger_address = os.getenv("AURA_WEB_DEBUGGER", "").strip()
        if not debugger_address:
            raise RuntimeError("AURA_WEB_DEBUGGER is not configured.")
        if "://" not in debugger_address:
            debugger_address = "http://" + debugger_address
        parsed = _urlparse(debugger_address)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise RuntimeError("AURA_WEB_DEBUGGER must be an HTTP(S) debugger address.")

        target_id = handle.removeprefix("CDwindow-")
        targets_url = f"{parsed.scheme}://{parsed.netloc}/json/list"
        deadline = time.monotonic() + 15
        target = None
        last_error = ""
        while not stop.is_set() and time.monotonic() < deadline:
            try:
                with urlopen(targets_url, timeout=2) as response:
                    targets = json.load(response)
                target = next(
                    (
                        item for item in targets
                        if item.get("type") == "page" and item.get("id") == target_id
                    ),
                    None,
                )
                if target:
                    break
            except (OSError, URLError, json.JSONDecodeError) as exc:
                last_error = str(exc)
            stop.wait(0.2)
        if stop.is_set():
            return
        if not target or not target.get("webSocketDebuggerUrl"):
            detail = f" ({last_error})" if last_error else ""
            raise RuntimeError(f"Could not find Aura's Chrome tab for live streaming{detail}.")

        socket = websocket.create_connection(
            target["webSocketDebuggerUrl"],
            timeout=1,
            suppress_origin=True,
        )
        socket.send(json.dumps({
            "id": 1,
            "method": "Page.startScreencast",
            "params": {
                "format": "jpeg",
                "quality": 75,
                "maxWidth": 1280,
                "maxHeight": 720,
                "everyNthFrame": 2,
            },
        }))
        next_request_id = 2
        with _web_screencast_condition:
            if _web_screencast_stop is stop:
                _web_screencast_status = "streaming"
                _web_screencast_condition.notify_all()

        while not stop.is_set():
            try:
                raw_message = socket.recv()
            except websocket.WebSocketTimeoutException:
                continue
            message = json.loads(raw_message)
            if message.get("method") != "Page.screencastFrame":
                continue
            params = message.get("params", {})
            session_id = params.get("sessionId")
            frame = base64.b64decode(params.get("data", ""))
            if session_id is not None:
                socket.send(json.dumps({
                    "id": next_request_id,
                    "method": "Page.screencastFrameAck",
                    "params": {"sessionId": session_id},
                }))
                next_request_id += 1
            if not frame:
                continue
            with _web_screencast_condition:
                if _web_screencast_stop is stop:
                    _web_screencast_frame = frame
                    _web_screencast_revision += 1
                    _web_screencast_status = "streaming"
                    _web_screencast_condition.notify_all()
    except Exception as exc:
        _log.exception("Chrome screencast stream failed")
        with _web_screencast_condition:
            if _web_screencast_stop is stop and not stop.is_set():
                _web_screencast_status = "error"
                _web_screencast_error = str(exc)
                _web_screencast_condition.notify_all()
    finally:
        if socket is not None:
            socket.close()


def _start_web_screencast(handle: str) -> None:
    global _web_screencast_stop, _web_screencast_thread, _web_screencast_handle
    global _web_screencast_frame, _web_screencast_revision
    global _web_screencast_status, _web_screencast_error
    with _web_screencast_guard:
        if (
            _web_screencast_thread is not None
            and _web_screencast_thread.is_alive()
            and _web_screencast_handle == handle
        ):
            return
        if _web_screencast_stop is not None:
            _web_screencast_stop.set()
        if (
            _web_screencast_thread is not None
            and _web_screencast_thread is not threading.current_thread()
        ):
            _web_screencast_thread.join(timeout=1.5)
        stop = threading.Event()
        _web_screencast_stop = stop
        _web_screencast_handle = handle
        with _web_screencast_condition:
            _web_screencast_frame = b""
            _web_screencast_status = "connecting"
            _web_screencast_error = ""
            _web_screencast_condition.notify_all()
        thread = threading.Thread(
            target=_web_screencast_worker,
            args=(handle, stop),
            name="aura-chrome-screencast",
            daemon=True,
        )
        _web_screencast_thread = thread
        thread.start()


def _stop_web_screencast() -> None:
    global _web_screencast_stop, _web_screencast_thread, _web_screencast_handle
    global _web_screencast_status, _web_screencast_error
    with _web_screencast_guard:
        if _web_screencast_stop is not None:
            _web_screencast_stop.set()
        if (
            _web_screencast_thread is not None
            and _web_screencast_thread is not threading.current_thread()
        ):
            _web_screencast_thread.join(timeout=1.5)
        _web_screencast_stop = None
        _web_screencast_thread = None
        _web_screencast_handle = None
    with _web_screencast_condition:
        _web_screencast_status = "idle"
        _web_screencast_error = ""
        _web_screencast_condition.notify_all()


def _web_live_frame():
    with _web_screencast_condition:
        return (
            _web_screencast_frame,
            _web_screencast_revision,
            _web_screencast_status,
            _web_screencast_error,
        )


def _read_chrome_debugger(base_url: str, timeout: float = 1.0) -> Optional[Dict[str, Any]]:
    try:
        with urlopen(f"{base_url}/json/version", timeout=timeout) as response:
            info = json.load(response)
    except HTTPError as exc:
        raise RuntimeError(
            f"Chrome debugger at {base_url} returned HTTP {exc.code}."
        ) from exc
    except (OSError, URLError, json.JSONDecodeError):
        return None
    if not isinstance(info, dict) or not info.get("webSocketDebuggerUrl"):
        raise RuntimeError(f"No Chrome DevTools endpoint was found at {base_url}.")
    return info


def _chrome_binary() -> Optional[str]:
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        binary = shutil.which(name)
        if binary:
            return binary
    return None


def _launch_chrome_debugger(parsed) -> Dict[str, Any]:
    global _web_chrome_process
    host = parsed.hostname or ""
    try:
        is_loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        is_loopback = host.lower() == "localhost"
    if parsed.scheme != "http" or not is_loopback or parsed.port is None:
        raise RuntimeError(
            "Aura can auto-start Chrome only for a loopback AURA_WEB_DEBUGGER "
            "address such as 127.0.0.1:9222."
        )

    binary = _chrome_binary()
    if not binary:
        raise RuntimeError(
            "Could not find Chromium or Google Chrome. Install a browser or start "
            "Chrome manually with remote debugging enabled."
        )

    config_home = Path(
        os.getenv("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    ).expanduser()
    profile = config_home / "aura" / "chrome-debug-profile"
    profile.mkdir(parents=True, exist_ok=True, mode=0o700)
    profile.chmod(0o700)
    base_url = f"{parsed.scheme}://{parsed.netloc}"
    command = [
        binary,
        "--remote-debugging-address=127.0.0.1",
        f"--remote-debugging-port={parsed.port}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
    ]

    last_error = "Chrome did not respond to the DevTools readiness check."
    for launch_attempt in range(2):
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            raise RuntimeError(f"Could not start Chromium: {exc}") from exc
        _web_chrome_process = process
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            info = _read_chrome_debugger(base_url)
            if info:
                return info
            exit_code = process.poll()
            if exit_code is not None:
                last_error = f"Chrome exited with status {exit_code}."
                break
            time.sleep(0.25)
        if process.poll() is None:
            last_error = "Chrome did not become ready within 12 seconds."
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
        _web_chrome_process = None
        if launch_attempt == 1:
            break
    raise RuntimeError(
        f"Chrome startup failed at {base_url} after two attempts: {last_error} "
        "Check that Chromium can open on this desktop."
    )


def _ensure_chrome_debugger(debugger_address: str) -> tuple[str, Dict[str, Any]]:
    debugger_url = (
        debugger_address if "://" in debugger_address else "http://" + debugger_address
    )
    parsed = _urlparse(debugger_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise RuntimeError("AURA_WEB_DEBUGGER must be an HTTP(S) Chrome debugging address.")
    base_url = f"{parsed.scheme}://{parsed.netloc}"
    info = _read_chrome_debugger(base_url)
    if info is None:
        info = _launch_chrome_debugger(parsed)
    return parsed.netloc, info


def _publish_web_live_state(action: str, message: str = "") -> None:
    global _web_live_revision, _web_live_data
    driver = _web_driver
    state = {
        "active": False,
        "status": "idle",
        "action": action,
        "title": "",
        "url": "",
        "message": message or "No Aura-controlled Chrome tab is open.",
    }
    if driver is not None:
        try:
            if driver.current_window_handle in _web_tabs:
                state.update({
                    "active": True,
                    "status": "active",
                    "title": driver.title,
                    "url": driver.current_url,
                    "message": message or "Chrome page updated.",
                })
        except Exception as exc:
            state.update({
                "active": True,
                "status": "error",
                "message": f"Could not capture the Chrome preview: {exc}",
            })
    with _web_live_lock:
        _web_live_revision += 1
        _web_live_data = {"revision": _web_live_revision, **state}


def _web_live_snapshot(since: int = 0) -> Dict[str, Any]:
    with _web_live_lock:
        if since >= _web_live_revision:
            result = {"ok": True, "changed": False, "revision": _web_live_revision}
        else:
            result = {"ok": True, "changed": True, **_web_live_data}
    _, _, stream_status, stream_error = _web_live_frame()
    result["stream_status"] = stream_status
    if stream_error:
        result["stream_error"] = stream_error
    return result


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
    with _web_driver_lock:
        return _get_web_driver_locked()


def _get_web_driver_locked():
    global _web_driver
    from selenium.common.exceptions import WebDriverException
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    if _web_driver is not None:
        try:
            _web_driver.current_window_handle
        except WebDriverException:
            _discard_web_driver()
        else:
            return _web_driver

    debugger_address = os.getenv("AURA_WEB_DEBUGGER", "").strip()
    if not debugger_address:
        raise RuntimeError(
            "Set AURA_WEB_DEBUGGER to the loopback Chrome debugging address, "
            "for example 127.0.0.1:9222."
        )
    debugger_address, _ = _ensure_chrome_debugger(debugger_address)
    opts = Options()
    opts.debugger_address = debugger_address
    last_error = None
    for attempt in range(2):
        try:
            _web_driver = webdriver.Chrome(options=opts)
            return _web_driver
        except WebDriverException as exc:
            last_error = exc
            if attempt < 1:
                time.sleep(0.5)
    raise RuntimeError(
        f"Could not attach to Chrome remote debugging at {debugger_address} "
        f"after two attempts: {last_error}"
    ) from last_error

def _open_web_tab(driver, url: str) -> None:
    driver.switch_to.new_window("tab")
    _web_tabs.add(driver.current_window_handle)
    driver.get(url)
    _start_web_screencast(driver.current_window_handle)

def _ensure_web_tab(driver) -> None:
    if driver.current_window_handle not in _web_tabs:
        driver.switch_to.new_window("tab")
        _web_tabs.add(driver.current_window_handle)

def _discard_web_driver() -> None:
    global _web_driver
    with _web_driver_lock:
        _stop_web_screencast()
        driver = _web_driver
        _web_driver = None
        _web_tabs.clear()
        _publish_web_live_state("disconnect", "Chrome disconnected; browser session cleared.")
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
    _publish_web_live_state("navigate", "Page loaded")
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
    _publish_web_live_state("read_page", "Page controls inspected")
    return _ok(buttons=out[:20], truncated=len(out) > 20)

def _web_click(a: Dict[str, Any]) -> Dict[str, Any]:
    d = _get_web_driver()
    from selenium.webdriver.common.by import By

    if "index" in a and a["index"] is not None:
        els = d.find_elements(By.CSS_SELECTOR, "button, a, input[type=submit], input[type=button]")
        if int(a["index"]) >= len(els):
            return _err("web_click: index out of range")
        els[int(a["index"])].click()
        _publish_web_live_state("click", "Clicked page control")
        return _ok(clicked_index=a["index"])
    text = a.get("text")
    if text:
        els = d.find_elements(By.XPATH, f"//*[normalize-space(text())='{text}']")
        if not els:
            return _err(f"web_click: no element with text '{text}'")
        els[0].click()
        _publish_web_live_state("click", "Clicked page control")
        return _ok(clicked_text=text)
    if a.get("selector"):
        d.find_element(By.CSS_SELECTOR, a["selector"]).click()
        _publish_web_live_state("click", "Clicked page control")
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
    _publish_web_live_state("type", "Entered text on page")
    return _ok(typed=len(text))

def _web_text(a: Dict[str, Any]) -> Dict[str, Any]:
    d = _get_web_driver()
    from selenium.webdriver.common.by import By

    body = d.find_element(By.TAG_NAME, "body").text
    maxc = int(a.get("max_chars") or 2000)
    _publish_web_live_state("read_page", "Page content inspected")
    return _ok(title=d.title, url=d.current_url, text=body[:maxc], truncated=len(body) > maxc)

def _web_close() -> Dict[str, Any]:
    if _web_driver is None:
        return _ok(closed=False, note="No Aura browser tab is open.")

    handle = _web_driver.current_window_handle
    if handle not in _web_tabs:
        return _err("web_close: refusing to close a tab Aura did not open")
    if len(_web_driver.window_handles) <= 1:
        return _ok(closed=False, note="Kept the last tab open to avoid closing Chrome.")

    _stop_web_screencast()
    _web_driver.close()
    _web_tabs.discard(handle)
    remaining = _web_driver.window_handles
    target = next((h for h in remaining if h not in _web_tabs), remaining[0])
    _web_driver.switch_to.window(target)
    _publish_web_live_state("close", "Aura closed its browser tab.")
    return _ok(closed=True)
