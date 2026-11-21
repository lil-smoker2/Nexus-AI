"""Phase 8 — Browser navigation and web automation tests.

Playwright (and a browser binary) is optional. These tests assert graceful
degradation when Playwright is unavailable, and exercise the pure-logic
security/page-not-found paths that do not require a live browser. Any test that
needs a real browser skips rather than fails, mirroring the Phase 7 pattern.
"""

import pytest

from app.browser.service import BrowserService, HAS_PLAYWRIGHT
from app.mcp.servers import HAS_PLAYWRIGHT_SERVER
from app.mcp.servers.playwright_browser import PlaywrightBrowserMcpServer
from app.mcp.base import McpServerConfig


def test_hass_playwright_flags_consistent():
    """HAS_PLAYWRIGHT_SERVER must mirror HAS_PLAYWRIGHT in this env."""
    assert HAS_PLAYWRIGHT_SERVER == HAS_PLAYWRIGHT


def test_server_capabilities_report_unavailable_without_playwright():
    server = PlaywrightBrowserMcpServer(McpServerConfig(id="test-browser", name="playwright-browser"))
    result = server.capabilities({})
    assert result.success is True
    content = result.content
    assert content["available"] is False
    assert "playwright install chromium" in content["requirement"]


def test_service_start_returns_error_without_playwright():
    service = BrowserService()
    result = service.start()
    assert result["ok"] is False
    assert "playwright is not installed" in result["error"]


def test_service_is_available_false_without_playwright():
    service = BrowserService()
    assert service.is_available() is False


def test_domain_normalization():
    service = BrowserService()
    assert service._normalize_domains(None) is None
    assert service._normalize_domains([]) is None
    assert service._normalize_domains(["Example.COM", "  example.org:8080", "https://sub.example.net/path"]) == [
        "example.com",
        "example.org",
        "sub.example.net",
    ]


def test_domain_allow_deny_policy():
    service = BrowserService(
        allowed_domains=["example.com", "trusted.org"],
        denied_domains=["evil.com"],
    )
    # deny takes precedence over allow
    assert service._domain_allowed("https://evil.com/secret") is False
    # allowed domain reachable
    assert service._domain_allowed("https://example.com/page") is True
    assert service._domain_allowed("http://example.com:8080/x") is True
    # not in allow list -> blocked
    assert service._domain_allowed("https://other.com/") is False
    # denied even if it would otherwise match
    assert service._domain_allowed("https://evil.com/") is False
    # no allow list configured -> only deny applies
    open_service = BrowserService(denied_domains=["blocked.com"])
    assert open_service._domain_allowed("https://anything-else.org/") is True
    assert open_service._domain_allowed("https://blocked.com/") is False


def test_download_disabled_without_downloads_dir():
    service = BrowserService()
    result = service.download("bogus-page-id", "https://example.com/file.pdf")
    assert result["ok"] is False
    assert "downloads_dir is not configured" in result["error"]


def test_page_actions_return_page_not_found_without_browser():
    service = BrowserService()
    # No browser started and no pages registered; these page-scoped ops must
    # report "page not found" rather than crash.
    for method, kwargs in (
        (service.page_understand, {"page_id": "bogus"}),
        (service.click, {"page_id": "bogus", "selector": "button"}),
        (service.fill, {"page_id": "bogus", "selector": "input", "value": "x"}),
        (service.type_text, {"page_id": "bogus", "selector": "input", "value": "x"}),
        (service.select_option, {"page_id": "bogus", "selector": "select", "value": "a"}),
        (service.scroll, {"page_id": "bogus"}),
        (service.extract, {"page_id": "bogus", "selector": "div"}),
        (service.download, {"page_id": "bogus", "url": "https://example.com/x"}),
        (service.upload, {"page_id": "bogus", "selector": "input", "file_paths": ["/tmp/x"]}),
    ):
        result = method(**kwargs)
        assert result["ok"] is False, (method.__name__, result)
        assert "page not found" in result["error"], (method.__name__, result)


def test_page_dialogs_unknown_page_returns_empty():
    # page_dialogs is lenient: it reports dialogs for a page id (empty when none
    # captured) rather than requiring the page to still exist.
    service = BrowserService()
    result = service.page_dialogs("bogus")
    assert result["ok"] is True
    assert result["dialogs"] == []
    assert result["count"] == 0


def _inject_fake_page(service: BrowserService, page_id: str = "fake") -> BrowserService:
    # Register a placeholder page so page-existence checks pass without a real
    # browser, letting validation/downloads_dir guards be exercised directly.
    service._pages[page_id] = {"context_id": "c", "page": None}
    return service


def test_download_disabled_without_downloads_dir():
    service = _inject_fake_page(BrowserService())
    result = service.download("fake", "https://example.com/file.pdf")
    assert result["ok"] is False
    assert "downloads_dir is not configured" in result["error"]


def test_select_option_requires_value_or_values():
    service = _inject_fake_page(BrowserService())
    result = service.select_option("fake", "select")
    assert result["ok"] is False
    assert "value or values is required" in result["error"]


def test_extract_requires_selector_or_js():
    service = _inject_fake_page(BrowserService())
    result = service.extract("fake")
    assert result["ok"] is False
    assert "selector or js is required" in result["error"]


@pytest.mark.skipif(HAS_PLAYWRIGHT, reason="requires a real browser; only runs when Playwright is installed")
def test_start_requires_browser_binary():
    """Documented expectation: start fails without a browser binary."""
    service = BrowserService()
    result = service.start()
    assert result["ok"] is False