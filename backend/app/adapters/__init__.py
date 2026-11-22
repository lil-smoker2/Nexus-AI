"""Application adapter framework for NEXUS AI.

Adapters provide a modular interface for controlling desktop applications.
Each adapter declares a spec (identity, detection, capabilities, actions,
verification, limitations) and implements detection + action execution.

Phase 10: application adapter framework.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class AdapterSpec:
    """Specification for an application adapter."""

    identifier: str
    name: str
    supported_versions: List[str] = field(default_factory=list)
    detection_rules: Dict[str, Any] = field(default_factory=dict)
    automation_capabilities: List[str] = field(default_factory=list)
    required_dependencies: List[str] = field(default_factory=list)
    api_integrations: List[str] = field(default_factory=list)
    accessibility_requirements: List[str] = field(default_factory=list)
    screenshot_templates: List[str] = field(default_factory=list)
    supported_actions: List[str] = field(default_factory=list)
    action_permissions: Dict[str, str] = field(default_factory=dict)  # action -> read/write/execute/destructive
    verification_rules: List[str] = field(default_factory=list)
    known_limitations: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "identifier": self.identifier,
            "name": self.name,
            "supported_versions": self.supported_versions,
            "detection_rules": self.detection_rules,
            "automation_capabilities": self.automation_capabilities,
            "required_dependencies": self.required_dependencies,
            "api_integrations": self.api_integrations,
            "accessibility_requirements": self.accessibility_requirements,
            "screenshot_templates": self.screenshot_templates,
            "supported_actions": self.supported_actions,
            "action_permissions": self.action_permissions,
            "verification_rules": self.verification_rules,
            "known_limitations": self.known_limitations,
        }


class BaseAdapter:
    """Base class for application adapters."""

    spec: AdapterSpec

    def __init__(self, spec: Optional[AdapterSpec] = None):
        if spec is not None:
            self.spec = spec
        elif not hasattr(self, "spec"):
            raise ValueError("Adapter must define spec")

    @property
    def identifier(self) -> str:
        return self.spec.identifier

    @property
    def name(self) -> str:
        return self.spec.name

    def detect(self) -> bool:
        """Return True if this adapter's application is detected on the system."""
        return False

    def get_version(self) -> Optional[str]:
        """Return the detected version of the application, or None."""
        return None

    def capabilities(self) -> Dict[str, Any]:
        """Return a dict of adapter capabilities and their availability."""
        detected = False
        version = None
        error = None
        try:
            detected = bool(self.detect())
            if detected:
                version = self.get_version()
        except Exception as exc:  # pragma: no cover - defensive
            error = str(exc)
        return {
            "identifier": self.spec.identifier,
            "name": self.spec.name,
            "detected": detected,
            "version": version,
            "supported_versions": self.spec.supported_versions,
            "automation_capabilities": self.spec.automation_capabilities,
            "required_dependencies": self.spec.required_dependencies,
            "api_integrations": self.spec.api_integrations,
            "accessibility_requirements": self.spec.accessibility_requirements,
            "supported_actions": self.spec.supported_actions,
            "verification_rules": self.spec.verification_rules,
            "known_limitations": self.spec.known_limitations,
            "error": error,
        }

    def execute(self, action: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Execute a supported action. Override in subclasses."""
        params = params or {}
        if action not in self.spec.supported_actions:
            return {
                "ok": False,
                "error": f"Action '{action}' not supported by {self.spec.name}",
                "supported_actions": self.spec.supported_actions,
            }
        handler = getattr(self, f"action_{action}", None)
        if callable(handler):
            try:
                result = handler(**params)
                if isinstance(result, dict):
                    result.setdefault("ok", True)
                    result.setdefault("adapter", self.spec.identifier)
                    result.setdefault("action", action)
                    return result
                return {"ok": True, "adapter": self.spec.identifier, "action": action, "result": result}
            except TypeError as exc:
                return {"ok": False, "error": f"Invalid parameters for {action}: {exc}", "adapter": self.spec.identifier, "action": action}
            except Exception as exc:  # pragma: no cover - defensive
                return {"ok": False, "error": str(exc), "adapter": self.spec.identifier, "action": action}
        return {"ok": False, "error": f"Action '{action}' not implemented by {self.spec.name}", "adapter": self.spec.identifier, "action": action}

    def health_check(self) -> Dict[str, Any]:
        """Check adapter health."""
        try:
            detected = bool(self.detect())
            version = self.get_version() if detected else None
            return {"healthy": detected, "detected": detected, "version": version, "adapter": self.spec.identifier, "name": self.spec.name}
        except Exception as exc:  # pragma: no cover - defensive
            return {"healthy": False, "detected": False, "version": None, "adapter": self.spec.identifier, "name": self.spec.name, "error": str(exc)}


__all__ = ["AdapterSpec", "BaseAdapter"]
