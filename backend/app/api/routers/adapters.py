"""Application adapter API router (Phase 10)."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.adapters.manager import adapter_manager

router = APIRouter()


class AdapterExecuteRequest(BaseModel):
    action: str
    params: Dict[str, Any] = Field(default_factory=dict)
    approved: bool = False


@router.get("")
async def list_adapters(detected_only: bool = False):
    return {"adapters": adapter_manager.list_adapters(detected_only=detected_only), "load_errors": adapter_manager.load_errors}


@router.get("/detect")
async def detect_adapters():
    return {"detections": adapter_manager.detect_all()}


@router.get("/health")
async def health_adapters():
    return {"health": adapter_manager.health_check_all()}


@router.get("/{identifier}")
async def get_adapter(identifier: str):
    caps = adapter_manager.capabilities(identifier)
    if not caps.get("ok"):
        raise HTTPException(status_code=404, detail=caps.get("error", "Adapter not found"))
    return caps


@router.get("/{identifier}/health")
async def get_adapter_health(identifier: str):
    adapter = adapter_manager.get(identifier)
    if not adapter:
        raise HTTPException(status_code=404, detail="Adapter not found")
    return adapter.health_check()


@router.post("/{identifier}/execute")
async def execute_adapter(identifier: str, req: AdapterExecuteRequest):
    result = adapter_manager.execute(identifier, req.action, params=req.params, approved=req.approved)
    if result.get("ok"):
        return result
    status = 404 if "not found" in str(result.get("error", "")).lower() else 400
    raise HTTPException(status_code=status, detail=result)
