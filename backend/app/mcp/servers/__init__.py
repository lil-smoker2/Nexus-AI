"""Domain MCP server implementations."""
from .filesystem import FilesystemMcpServer
from .terminal import TerminalMcpServer
from .browser import BrowserMcpServer
from .database import DatabaseMcpServer
from .git import GitMcpServer
from .computer import ComputerAutomationMcpServer
from .task_memory import TaskMemoryMcpServer
from .pacman import PacmanMcpServer
from .gui_recognition import GuiRecognitionMcpServer
from .adapters import AdaptersMcpServer
from .adapters import AdaptersMcpServer
from .coding import CodingAgentMcpServer
from .companion import CompanionMcpServer
from .orchestration import OrchestrationMcpServer
from .voice import VoiceMcpServer
from .security import SecurityMcpServer
from .release import ReleaseMcpServer

SERVER_CLASSES = {
    "filesystem": FilesystemMcpServer,
    "terminal": TerminalMcpServer,
    "browser": BrowserMcpServer,
    "database": DatabaseMcpServer,
    "git": GitMcpServer,
    "computer": ComputerAutomationMcpServer,
    "task_memory": TaskMemoryMcpServer,
    "pacman": PacmanMcpServer,
    "gui": GuiRecognitionMcpServer,
    "adapters": AdaptersMcpServer,
    "coding": CodingAgentMcpServer,
    "companion": CompanionMcpServer,
    "orchestration": OrchestrationMcpServer,
    "voice": VoiceMcpServer,
    "security": SecurityMcpServer,
    "release": ReleaseMcpServer,
}

# Playwright-backed browser automation server (optional; requires playwright +
# a browser binary). Registered into the manager only when Playwright is truly
# available (not merely importable), so the backend stays runnable without it.
try:  # pragma: no cover - playwright not installed in this env
    from app.browser.service import HAS_PLAYWRIGHT as _BS_HAS_PLAYWRIGHT
    if _BS_HAS_PLAYWRIGHT:
        from .playwright_browser import PlaywrightBrowserMcpServer  # noqa: F401
        SERVER_CLASSES["playwright-browser"] = PlaywrightBrowserMcpServer
    HAS_PLAYWRIGHT_SERVER = bool(_BS_HAS_PLAYWRIGHT)
except Exception:  # pragma: no cover
    HAS_PLAYWRIGHT_SERVER = False

__all__ = [
    "FilesystemMcpServer",
    "TerminalMcpServer",
    "BrowserMcpServer",
    "DatabaseMcpServer",
    "GitMcpServer",
    "ComputerAutomationMcpServer",
    "TaskMemoryMcpServer",
    "PacmanMcpServer",
    "AdaptersMcpServer",
    "HAS_PLAYWRIGHT_SERVER",
]
if HAS_PLAYWRIGHT_SERVER:  # pragma: no cover
    __all__.append("PlaywrightBrowserMcpServer")
