from __future__ import annotations
import subprocess
from typing import Any, Dict
from ..common import _ok, _err
def _open(a: Dict[str, Any]) -> Dict[str, Any]:
    cmd = a.get("cmd") or a.get("path")
    if not cmd:
        return _err("open: 'cmd' required")
    subprocess.Popen(cmd, shell=True)
    return _ok(launched=cmd)

def _run_python(a: Dict[str, Any]) -> Dict[str, Any]:
    """Execute a snippet of Python code in a subprocess with a timeout.

    Captures stdout/stderr. Network/filesystem access is not sandboxed —
    only run code you trust. Intended for local calculations and data munging.
    """
    import subprocess as _subp
    import sys as _sys

    code = a.get("code") or a.get("script")
    if not code:
        return _err("run_python: 'code' required")
    timeout = int(a.get("timeout") or 30)
    try:
        r = _subp.run(
            [_sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        out = r.stdout
        err = r.stderr
        result = {"ok": r.returncode == 0, "stdout": out, "stderr": err,
                  "returncode": r.returncode}
        if r.returncode != 0:
            result["error"] = err.strip() or f"exited with code {r.returncode}"
        return result
    except _subp.TimeoutExpired:
        return _err(f"run_python: timed out after {timeout}s")
    except Exception as e:
        return _err(f"run_python: {e}")
