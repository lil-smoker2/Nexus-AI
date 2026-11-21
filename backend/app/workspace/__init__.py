"""Workspace manager: creation, registration, scanning, file tree, language/dependency detection."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class WorkspaceManager:
    """Manages development workspaces and project metadata."""

    def __init__(self):
        self._workspaces: Dict[str, Dict[str, Any]] = {}
        self._data_dir = Path(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))) / "nexus-ai" / "workspaces"
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._load()

    def _load(self):
        """Load registered workspaces from disk."""
        index_file = self._data_dir / "index.json"
        if index_file.exists():
            try:
                self._workspaces = json.loads(index_file.read_text())
            except Exception:
                pass

    def _save(self):
        """Save workspace index."""
        (self._data_dir / "index.json").write_text(json.dumps(self._workspaces, indent=2))

    def create(self, path: str, name: Optional[str] = None) -> Dict[str, Any]:
        """Create and register a workspace."""
        abs_path = os.path.abspath(path)
        ws_id = name or os.path.basename(abs_path)
        self._workspaces[ws_id] = {
            "id": ws_id,
            "path": abs_path,
            "name": name or ws_id,
            "created": True,
        }
        self._save()
        return self._workspaces[ws_id]

    def register(self, path: str, name: Optional[str] = None) -> Dict[str, Any]:
        """Register an existing workspace."""
        abs_path = os.path.abspath(path)
        if not os.path.isdir(abs_path):
            return {"error": f"Path not found: {abs_path}"}
        ws_id = name or os.path.basename(abs_path)
        self._workspaces[ws_id] = {
            "id": ws_id,
            "path": abs_path,
            "name": name or ws_id,
            "registered": True,
        }
        self._save()
        return self._workspaces[ws_id]

    def get(self, ws_id: str) -> Optional[Dict[str, Any]]:
        return self._workspaces.get(ws_id)

    def list(self) -> List[Dict[str, Any]]:
        return list(self._workspaces.values())

    def scan(self, ws_id: str) -> Dict[str, Any]:
        """Scan a workspace: file tree, languages, dependencies, config, git."""
        ws = self._workspaces.get(ws_id)
        if not ws:
            return {"error": f"Workspace not found: {ws_id}"}
        root = Path(ws["path"])
        if not root.is_dir():
            return {"error": f"Workspace path not found: {root}"}

        file_tree = self._file_tree(root)
        languages = self._detect_languages(root)
        dependencies = self._detect_dependencies(root)
        configs = self._detect_configs(root)
        git_info = self._detect_git(root)

        return {
            "workspace": ws_id,
            "path": str(root),
            "file_tree": file_tree,
            "languages": languages,
            "dependencies": dependencies,
            "configs": configs,
            "git": git_info,
            "file_count": len(file_tree),
        }

    def _file_tree(self, root: Path, max_depth: int = 5, max_files: int = 500) -> List[Dict[str, Any]]:
        """Build a file tree, skipping common ignore dirs."""
        ignore = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".pytest_cache", "target", ".mypy_cache", ".tox", "coverage", ".next", ".nuxt"}
        tree = []
        for dirpath, dirnames, filenames in os.walk(root):
            rel = Path(dirpath).relative_to(root)
            depth = len(rel.parts)
            if depth > max_depth:
                dirnames.clear()
                continue
            dirnames[:] = [d for d in dirnames if d not in ignore and not d.startswith(".")]
            for fn in sorted(filenames):
                if len(tree) >= max_files:
                    return tree
                fp = Path(dirpath) / fn
                rel_path = str(fp.relative_to(root))
                tree.append({
                    "path": rel_path,
                    "name": fn,
                    "type": "file",
                    "size": fp.stat().st_size,
                    "extension": fp.suffix,
                })
        return tree

    def _detect_languages(self, root: Path) -> Dict[str, int]:
        """Detect languages by file extension."""
        ext_map = {
            ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript",
            ".jsx": "JavaScript (React)", ".tsx": "TypeScript (React)",
            ".html": "HTML", ".css": "CSS", ".scss": "SCSS",
            ".sql": "SQL", ".go": "Go", ".rs": "Rust",
            ".java": "Java", ".c": "C", ".cpp": "C++", ".h": "C/C++ Header",
            ".sh": "Shell", ".yaml": "YAML", ".yml": "YAML",
            ".json": "JSON", ".toml": "TOML", ".md": "Markdown",
        }
        counts: Dict[str, int] = {}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}]
            for fn in filenames:
                ext = Path(fn).suffix.lower()
                lang = ext_map.get(ext)
                if lang:
                    counts[lang] = counts.get(lang, 0) + 1
        return dict(sorted(counts.items(), key=lambda x: -x[1]))

    def _detect_dependencies(self, root: Path) -> Dict[str, Any]:
        """Detect dependency files."""
        deps = {}
        dep_files = {
            "requirements.txt": "pip",
            "setup.py": "setuptools",
            "pyproject.toml": "pip/poetry",
            "Pipfile": "pipenv",
            "package.json": "npm",
            "package-lock.json": "npm",
            "yarn.lock": "yarn",
            "pnpm-lock.yaml": "pnpm",
            "Cargo.toml": "cargo",
            "go.mod": "go modules",
            "pom.xml": "maven",
            "build.gradle": "gradle",
        }
        for fn, manager in dep_files.items():
            p = root / fn
            if p.exists():
                deps.setdefault(manager, []).append(fn)
        return deps

    def _detect_configs(self, root: Path) -> Dict[str, Any]:
        """Detect project configuration files."""
        configs = {}
        config_files = {
            ".gitignore": "git",
            "Dockerfile": "docker",
            "docker-compose.yml": "docker-compose",
            "docker-compose.yaml": "docker-compose",
            "Makefile": "make",
            "tsconfig.json": "typescript",
            "vite.config.ts": "vite",
            "vite.config.js": "vite",
            "webpack.config.js": "webpack",
            "next.config.js": "next.js",
            "next.config.ts": "next.js",
            "alembic.ini": "alembic",
            "pytest.ini": "pytest",
            "setup.cfg": "setuptools",
            "tox.ini": "tox",
            ".env": "environment",
            ".env.example": "environment",
            "tailwind.config.js": "tailwind",
            "tailwind.config.ts": "tailwind",
        }
        for fn, category in config_files.items():
            p = root / fn
            if p.exists():
                configs.setdefault(category, []).append(fn)
        return configs

    def _detect_git(self, root: Path) -> Dict[str, Any]:
        """Detect git repository."""
        git_dir = root / ".git"
        if not git_dir.exists():
            return {"is_git": False}
        info: Dict[str, Any] = {"is_git": True}
        try:
            import subprocess
            p = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, timeout=5, cwd=str(root))
            if p.returncode == 0:
                info["branch"] = p.stdout.strip()
            p = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True, timeout=5, cwd=str(root))
            if p.returncode == 0:
                info["remote"] = p.stdout.strip()
            p = subprocess.run(["git", "log", "--oneline", "-5"], capture_output=True, text=True, timeout=5, cwd=str(root))
            if p.returncode == 0:
                info["recent_commits"] = p.stdout.strip().splitlines()
        except Exception:
            pass
        return info

    # ---- Code operations (Step 11.3) ----

    def create_file(self, ws_id: str, rel_path: str, content: str = "") -> Dict[str, Any]:
        """Create a new file in a workspace."""
        ws = self._workspaces.get(ws_id)
        if not ws:
            return {"error": f"Workspace not found: {ws_id}"}
        root = Path(ws["path"])
        fp = root / rel_path
        if fp.exists():
            return {"error": f"File already exists: {rel_path}"}
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
        return {"ok": True, "path": rel_path, "created": True, "size": len(content)}

    def edit_file(self, ws_id: str, rel_path: str, content: str) -> Dict[str, Any]:
        """Write (overwrite) content to a file in a workspace."""
        ws = self._workspaces.get(ws_id)
        if not ws:
            return {"error": f"Workspace not found: {ws_id}"}
        root = Path(ws["path"])
        fp = root / rel_path
        if not fp.exists():
            return {"error": f"File not found: {rel_path}"}
        fp.write_text(content, encoding="utf-8")
        return {"ok": True, "path": rel_path, "size": len(content)}

    def delete_file(self, ws_id: str, rel_path: str) -> Dict[str, Any]:
        """Delete a file in a workspace (requires approval semantics handled by caller)."""
        ws = self._workspaces.get(ws_id)
        if not ws:
            return {"error": f"Workspace not found: {ws_id}"}
        root = Path(ws["path"])
        fp = root / rel_path
        if not fp.exists():
            return {"error": f"File not found: {rel_path}"}
        fp.unlink()
        return {"ok": True, "path": rel_path, "deleted": True}

    def rename_file(self, ws_id: str, rel_path: str, new_rel_path: str) -> Dict[str, Any]:
        """Rename/move a file within a workspace."""
        ws = self._workspaces.get(ws_id)
        if not ws:
            return {"error": f"Workspace not found: {ws_id}"}
        root = Path(ws["path"])
        src = root / rel_path
        dst = root / new_rel_path
        if not src.exists():
            return {"error": f"File not found: {rel_path}"}
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        return {"ok": True, "path": rel_path, "new_path": new_rel_path}

    # ---- Git integration (Step 11.7) ----

    def git_status(self, ws_id: str) -> Dict[str, Any]:
        """Get git status for a workspace."""
        ws = self._workspaces.get(ws_id)
        if not ws:
            return {"error": f"Workspace not found: {ws_id}"}
        root = Path(ws["path"])
        git_info = self._detect_git(root)
        if not git_info.get("is_git"):
            return {"error": "Not a git repository"}
        try:
            p = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, timeout=10, cwd=str(root))
            changed = [line.strip() for line in p.stdout.splitlines() if line.strip()] if p.returncode == 0 else []
            p2 = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True, timeout=5, cwd=str(root))
            branch = p2.stdout.strip() if p2.returncode == 0 else None
            return {"is_git": True, "branch": branch, "changed": changed, "dirty": len(changed) > 0}
        except Exception as e:
            return {"error": str(e)}

    def git_diff(self, ws_id: str) -> Dict[str, Any]:
        """Get unstaged diff for a workspace."""
        ws = self._workspaces.get(ws_id)
        if not ws:
            return {"error": f"Workspace not found: {ws_id}"}
        root = Path(ws["path"])
        if not (root / ".git").exists():
            return {"error": "Not a git repository"}
        try:
            p = subprocess.run(["git", "diff"], capture_output=True, text=True, timeout=10, cwd=str(root))
            return {"diff": p.stdout, "returncode": p.returncode}
        except Exception as e:
            return {"error": str(e)}

    def git_commit(self, ws_id: str, message: str, files: Optional[List[str]] = None) -> Dict[str, Any]:
        """Stage and commit changes (approval-gated destructive op handled by caller)."""
        ws = self._workspaces.get(ws_id)
        if not ws:
            return {"error": f"Workspace not found: {ws_id}"}
        root = Path(ws["path"])
        if not (root / ".git").exists():
            return {"error": "Not a git repository"}
        try:
            if files:
                for f in files:
                    subprocess.run(["git", "add", f], capture_output=True, text=True, timeout=10, cwd=str(root))
            else:
                subprocess.run(["git", "add", "-A"], capture_output=True, text=True, timeout=10, cwd=str(root))
            p = subprocess.run(["git", "commit", "-m", message], capture_output=True, text=True, timeout=10, cwd=str(root))
            return {"ok": p.returncode == 0, "output": p.stdout.strip(), "error": p.stderr.strip()}
        except Exception as e:
            return {"error": str(e)}

    def git_branch(self, ws_id: str, branch_name: Optional[str] = None) -> Dict[str, Any]:
        """List or create a git branch."""
        ws = self._workspaces.get(ws_id)
        if not ws:
            return {"error": f"Workspace not found: {ws_id}"}
        root = Path(ws["path"])
        if not (root / ".git").exists():
            return {"error": "Not a git repository"}
        try:
            if branch_name:
                p = subprocess.run(["git", "checkout", "-b", branch_name], capture_output=True, text=True, timeout=10, cwd=str(root))
                return {"ok": p.returncode == 0, "branch": branch_name, "output": p.stdout.strip(), "error": p.stderr.strip()}
            p = subprocess.run(["git", "branch"], capture_output=True, text=True, timeout=10, cwd=str(root))
            branches = [b.strip().lstrip("* ").strip() for b in p.stdout.splitlines()] if p.returncode == 0 else []
            return {"branches": branches}
        except Exception as e:
            return {"error": str(e)}

    # ---- Project memory (Step 11.9) ----

    def _memory_dir(self, ws_id: str) -> Path:
        ws = self._workspaces.get(ws_id)
        if not ws:
            raise ValueError(f"Workspace not found: {ws_id}")
        d = Path(ws["path"]) / ".nexus_ai_memory"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def project_remember(self, ws_id: str, category: str, key: str, value: Any) -> Dict[str, Any]:
        """Store a project-level memory item (architecture, decisions, bugs, etc.)."""
        try:
            d = self._memory_dir(ws_id)
            mem_file = d / "project_memory.json"
            memories = {}
            if mem_file.exists():
                try:
                    memories = json.loads(mem_file.read_text())
                except Exception:
                    memories = {}
            if category not in memories:
                memories[category] = {}
            memories[category][key] = {"value": value, "timestamp": _utc_now_iso()}
            mem_file.write_text(json.dumps(memories, indent=2))
            return {"ok": True, "category": category, "key": key}
        except Exception as e:
            return {"error": str(e)}

    def project_recall(self, ws_id: str, category: Optional[str] = None, query: Optional[str] = None) -> Dict[str, Any]:
        """Retrieve project memories."""
        try:
            d = self._memory_dir(ws_id)
            mem_file = d / "project_memory.json"
            if not mem_file.exists():
                return {"memories": []}
            memories = json.loads(mem_file.read_text())
            results = []
            cats = [category] if category else list(memories.keys())
            for cat in cats:
                for key, entry in memories.get(cat, {}).items():
                    if query is None or query.lower() in str(entry.get("value", "")).lower() or query.lower() in key.lower():
                        results.append({"category": cat, "key": key, **entry})
            return {"memories": sorted(results, key=lambda x: -1)}
        except Exception as e:
            return {"error": str(e)}


workspace_manager = WorkspaceManager()