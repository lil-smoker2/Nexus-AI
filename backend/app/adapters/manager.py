"""Adapter manager for NEXUS AI application adapters.

Handles registration, discovery, loading, versioning metadata, health checks,
capability inspection, permissions gating, and action execution.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from typing import Any, Dict, List, Optional, Type

from app.adapters import AdapterSpec, BaseAdapter


class AdapterManager:
    """Manages registration and lifecycle of application adapters."""

    def __init__(self, load_builtins: bool = True):
        self._adapters: Dict[str, BaseAdapter] = {}
        self._adapter_classes: Dict[str, Type[BaseAdapter]] = {}
        self._load_errors: List[Dict[str, str]] = []
        if load_builtins:
            self._load_builtin_adapters()

    @property
    def load_errors(self) -> List[Dict[str, str]]:
        return list(self._load_errors)

    def _load_builtin_adapters(self) -> None:
        """Load built-in adapters from app.adapters package modules."""
        builtin_modules = [
            "app.adapters.terminal",
            "app.adapters.gnome_files",
            "app.adapters.firefox",
            "app.adapters.libreoffice",
        ]
        for mod_name in builtin_modules:
            try:
                module = importlib.import_module(mod_name)
                self.register_module(module)
            except Exception as exc:
                self._load_errors.append({"module": mod_name, "error": str(exc)})

    def register_module(self, module: Any) -> List[str]:
        """Register all BaseAdapter subclasses found in a module."""
        registered: List[str] = []
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if not issubclass(obj, BaseAdapter) or obj is BaseAdapter:
                continue
            if obj.__module__ != module.__name__:
                continue
            self.register(obj)
            registered.append(obj.__name__)
        return registered

    def register(self, adapter_or_cls: Any) -> BaseAdapter:
        """Register an adapter class or instance."""
        instance: BaseAdapter
        adapter_cls: Type[BaseAdapter]
        if inspect.isclass(adapter_or_cls):
            if not issubclass(adapter_or_cls, BaseAdapter):
                raise TypeError("adapter class must subclass BaseAdapter")
            adapter_cls = adapter_or_cls
            instance = adapter_cls()
        elif isinstance(adapter_or_cls, BaseAdapter):
            instance = adapter_or_cls
            adapter_cls = instance.__class__
        else:
            raise TypeError("adapter_or_cls must be BaseAdapter subclass or instance")

        spec = instance.spec
        if not isinstance(spec, AdapterSpec):
            raise TypeError("adapter.spec must be AdapterSpec")
        if not spec.identifier:
            raise ValueError("adapter.spec.identifier is required")
        self._adapter_classes[spec.identifier] = adapter_cls
        self._adapters[spec.identifier] = instance
        return instance

    def unregister(self, identifier: str) -> bool:
        existed = identifier in self._adapters
        self._adapters.pop(identifier, None)
        self._adapter_classes.pop(identifier, None)
        return existed

    def get(self, identifier: str) -> Optional[BaseAdapter]:
        """Get an adapter instance by identifier."""
        return self._adapters.get(identifier)

    def list_adapters(self, detected_only: bool = False) -> List[Dict[str, Any]]:
        """List all registered adapters with capabilities."""
        result: List[Dict[str, Any]] = []
        for ident, adapter in self._adapters.items():
            caps = adapter.capabilities()
            if detected_only and not caps.get("detected"):
                continue
            result.append({
                "identifier": ident,
                "name": adapter.spec.name,
                "detected": caps.get("detected", False),
                "version": caps.get("version"),
                "supported_actions": list(adapter.spec.supported_actions),
                "automation_capabilities": list(adapter.spec.automation_capabilities),
                "api_integrations": list(adapter.spec.api_integrations),
                "known_limitations": list(adapter.spec.known_limitations),
                "spec": adapter.spec.to_dict(),
            })
        return result

    def discover(self) -> List[Dict[str, Any]]:
        """Discovery is registry-based for builtins; returns adapter metadata."""
        return self.list_adapters()

    def detect_all(self) -> Dict[str, bool]:
        """Run detection for all adapters."""
        out: Dict[str, bool] = {}
        for ident, adapter in self._adapters.items():
            try:
                out[ident] = bool(adapter.detect())
            except Exception:
                out[ident] = False
        return out

    def health_check_all(self) -> Dict[str, Dict[str, Any]]:
        """Run health checks for all adapters."""
        return {ident: adapter.health_check() for ident, adapter in self._adapters.items()}

    def capabilities(self, identifier: str) -> Dict[str, Any]:
        adapter = self._adapters.get(identifier)
        if not adapter:
            return {"ok": False, "error": f"Adapter not found: {identifier}"}
        caps = adapter.capabilities()
        caps["ok"] = True
        return caps

    def _action_permission(self, adapter: BaseAdapter, action: str) -> str:
        perms = getattr(adapter.spec, "action_permissions", {}) or {}
        perm = perms.get(action)
        if isinstance(perm, str) and perm in {"read", "write", "execute", "destructive"}:
            return perm
        # Heuristic fallback for adapters that don't declare per-action permissions.
        if action.startswith(("get_", "list_", "detect", "inspect", "capabilities", "health", "info", "page_info", "tabs", "history", "shell_info", "detect_shell")):
            return "read"
        return "execute"

    def execute(self, identifier: str, action: str, params: Optional[Dict[str, Any]] = None, approved: bool = False) -> Dict[str, Any]:
        """Execute an action on an adapter with permission checks."""
        adapter = self._adapters.get(identifier)
        if not adapter:
            return {"ok": False, "error": f"Adapter not found: {identifier}"}
        if action not in adapter.spec.supported_actions:
            return {"ok": False, "error": f"Action '{action}' not supported by {adapter.spec.name}", "supported_actions": adapter.spec.supported_actions}

        action_perm = self._action_permission(adapter, action)
        perms = (adapter.spec.detection_rules or {}).get("permissions") or {}
        requires_approval = set(perms.get("require_approval_for") or [])
        allow = perms.get("allow")
        if isinstance(allow, list) and allow and action_perm not in allow:
            return {"ok": False, "error": f"Action '{action}' requires '{action_perm}' permission which is not allowed", "permission": action_perm, "adapter": identifier, "action": action}
        if (action in requires_approval or action_perm in {"destructive"}) and not approved:
            return {"ok": False, "error": f"Action '{action}' requires approved=true", "requires_approval": True, "permission": action_perm, "adapter": identifier, "action": action}

        result = adapter.execute(action, params or {})
        if isinstance(result, dict):
            result.setdefault("adapter", identifier)
            result.setdefault("action", action)
            result.setdefault("permission", action_perm)
        return result


adapter_manager = AdapterManager()
