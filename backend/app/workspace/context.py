"""Code context engine: file retrieval, symbol search, code search, relevance, change tracking."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class CodeContextEngine:
    """Provides code context for the coding agent."""

    def __init__(self, workspace_path: str):
        self.workspace_path = Path(workspace_path)
        self._symbol_cache: Dict[str, List[Dict[str, Any]]] = {}
        self._file_mtimes: Dict[str, float] = {}

    def get_file(self, rel_path: str, start_line: int = 1, end_line: Optional[int] = None) -> Dict[str, Any]:
        """Retrieve a file with optional line range."""
        fp = self.workspace_path / rel_path
        if not fp.exists():
            return {"error": f"File not found: {rel_path}"}
        try:
            lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception as e:
            return {"error": str(e)}
        total = len(lines)
        start = max(1, start_line)
        end = min(end_line or total, total)
        return {
            "path": rel_path,
            "total_lines": total,
            "start_line": start,
            "end_line": end,
            "content": "\n".join(lines[start-1:end]),
        }

    def search_symbols(self, query: str, language: Optional[str] = None) -> List[Dict[str, Any]]:
        """Search for symbols (functions, classes, etc.) in the workspace."""
        if not self._symbol_cache:
            self._index_symbols()
        results = []
        query_lower = query.lower()
        for fp, symbols in self._symbol_cache.items():
            for sym in symbols:
                if query_lower in sym["name"].lower():
                    if language is None or sym.get("language") == language:
                        results.append({**sym, "file": fp})
        return results[:100]

    def _index_symbols(self):
        """Index symbols across the workspace."""
        ignore = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
        for dirpath, dirnames, filenames in os.walk(self.workspace_path):
            dirnames[:] = [d for d in dirnames if d not in ignore and not d.startswith(".")]
            for fn in filenames:
                fp = Path(dirpath) / fn
                rel = str(fp.relative_to(self.workspace_path))
                try:
                    content = fp.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                symbols = self._extract_symbols(content, fn)
                if symbols:
                    self._symbol_cache[rel] = symbols
                self._file_mtimes[rel] = fp.stat().st_mtime

    def _extract_symbols(self, content: str, filename: str) -> List[Dict[str, Any]]:
        """Extract symbols from file content based on language."""
        symbols = []
        ext = Path(filename).suffix.lower()
        if ext == ".py":
            # Python: def/class
            for i, line in enumerate(content.splitlines(), 1):
                m = re.match(r'^(\s*)(def|class)\s+(\w+)', line)
                if m:
                    symbols.append({
                        "name": m.group(3),
                        "kind": m.group(2),
                        "line": i,
                        "language": "Python",
                    })
        elif ext in (".js", ".jsx", ".ts", ".tsx"):
            lang = "TypeScript" if ext in (".ts", ".tsx") else "JavaScript"
            for i, line in enumerate(content.splitlines(), 1):
                m = re.match(r'^\s*(export\s+)?(function|class|const|let|var)\s+(\w+)', line)
                if m:
                    symbols.append({
                        "name": m.group(3),
                        "kind": m.group(2),
                        "line": i,
                        "language": lang,
                    })
        return symbols

    def search_code(self, query: str, file_pattern: Optional[str] = None, max_results: int = 50) -> List[Dict[str, Any]]:
        """Search code content across the workspace."""
        results = []
        ignore = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
        for dirpath, dirnames, filenames in os.walk(self.workspace_path):
            dirnames[:] = [d for d in dirnames if d not in ignore and not d.startswith(".")]
            for fn in filenames:
                if file_pattern and not fn.endswith(file_pattern):
                    continue
                fp = Path(dirpath) / fn
                rel = str(fp.relative_to(self.workspace_path))
                try:
                    content = fp.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                for i, line in enumerate(content.splitlines(), 1):
                    if query.lower() in line.lower():
                        results.append({
                            "file": rel,
                            "line": i,
                            "content": line.strip(),
                        })
                        if len(results) >= max_results:
                            return results
        return results

    def get_relevant_files(self, query: str, max_files: int = 10) -> List[Dict[str, Any]]:
        """Select relevant files based on query matching."""
        scores: Dict[str, int] = {}
        query_words = set(query.lower().split())
        for dirpath, dirnames, filenames in os.walk(self.workspace_path):
            dirnames[:] = [d for d in dirnames if d not in {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}]
            for fn in filenames:
                fp = Path(dirpath) / fn
                rel = str(fp.relative_to(self.workspace_path))
                score = 0
                # Filename match
                for word in query_words:
                    if word in fn.lower():
                        score += 10
                # Content match
                try:
                    content = fp.read_text(encoding="utf-8", errors="ignore").lower()
                    for word in query_words:
                        score += content.count(word)
                except Exception:
                    pass
                if score > 0:
                    scores[rel] = score
        ranked = sorted(scores.items(), key=lambda x: -x[1])[:max_files]
        return [{"path": p, "score": s} for p, s in ranked]

    def track_changes(self) -> Dict[str, Any]:
        """Detect changed files since last scan."""
        changed = []
        new_files = []
        for dirpath, dirnames, filenames in os.walk(self.workspace_path):
            dirnames[:] = [d for d in dirnames if d not in {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}]
            for fn in filenames:
                fp = Path(dirpath) / fn
                rel = str(fp.relative_to(self.workspace_path))
                try:
                    mtime = fp.stat().st_mtime
                except Exception:
                    continue
                if rel in self._file_mtimes:
                    if mtime > self._file_mtimes[rel]:
                        changed.append(rel)
                    self._file_mtimes[rel] = mtime
                else:
                    new_files.append(rel)
                    self._file_mtimes[rel] = mtime
        return {"changed": changed, "new": new_files, "total_tracked": len(self._file_mtimes)}