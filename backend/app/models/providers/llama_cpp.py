"""llama-cpp-python model provider for offline GGUF model inference.

Loads a local GGUF model file using llama-cpp-python and provides
text generation via the standard ModelProvider interface.

No API keys or network required — everything runs locally on CPU.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

try:
    from llama_cpp import Llama
    HAS_LLAMA_CPP = True
except ImportError:  # pragma: no cover - llama-cpp-python may not be installed
    HAS_LLAMA_CPP = False

from app.models.providers.base import (
    GenerationConfig,
    ModelInfo,
    ModelMessage,
    ModelProvider,
    ModelProviderError,
    ModelResponse,
    ToolCall,
)

# Default directory for GGUF model files (relative to project root)
DEFAULT_MODELS_DIR = Path(__file__).resolve().parents[4] / "desktop" / "models"


class LlamaCppProvider(ModelProvider):
    """Adapter for llama-cpp-python local GGUF model inference."""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__("llama-cpp", config or {})
        self._llama: Optional[Llama] = None
        self._model_path: Optional[str] = None
        self._model_name: Optional[str] = None
        self._n_ctx: int = 4096
        self._n_threads: Optional[int] = None
        self._temperature: float = 0.7
        self._top_p: float = 0.9
        self._top_k: int = 40
        self._repeat_penalty: float = 1.1
        self._max_tokens: int = 512

    async def initialize(self) -> None:
        if not HAS_LLAMA_CPP:
            raise ModelProviderError(
                "llama-cpp-python is not installed. Install with: pip install llama-cpp-python"
            )

        cfg = self.config
        model_path = cfg.get("model_path") or os.getenv("LLAMA_MODEL_PATH")
        if not model_path:
            # Auto-detect first .gguf file in desktop/models/
            models_dir = cfg.get("models_dir") or str(DEFAULT_MODELS_DIR)
            gguf_files = sorted(Path(models_dir).glob("*.gguf")) if Path(models_dir).exists() else []
            if gguf_files:
                model_path = str(gguf_files[0])
            else:
                raise ModelProviderError(
                    f"No GGUF model found in {models_dir}. "
                    f"Place a .gguf file there or set LLAMA_MODEL_PATH."
                )

        self._model_path = model_path
        self._model_name = cfg.get("model_name") or Path(model_path).stem
        self._n_ctx = int(cfg.get("n_ctx", os.getenv("LLAMA_N_CTX", "4096")))
        self._n_threads = cfg.get("n_threads") or os.getenv("LLAMA_N_THREADS")
        self._temperature = float(cfg.get("temperature", os.getenv("LLAMA_TEMPERATURE", "0.7")))
        self._top_p = float(cfg.get("top_p", os.getenv("LLAMA_TOP_P", "0.9")))
        self._top_k = int(cfg.get("top_k", os.getenv("LLAMA_TOP_K", "40")))
        self._repeat_penalty = float(cfg.get("repeat_penalty", os.getenv("LLAMA_REPEAT_PENALTY", "1.1")))
        self._max_tokens = int(cfg.get("max_tokens", os.getenv("LLAMA_MAX_TOKENS", "512")))

        # Load the model (blocking CPU operation — run in executor to avoid blocking event loop)
        import asyncio

        loop = asyncio.get_event_loop()

        def _load():
            kwargs: Dict[str, Any] = {
                "model_path": self._model_path,
                "n_ctx": self._n_ctx,
                "verbose": False,
            }
            if self._n_threads is not None:
                kwargs["n_threads"] = int(self._n_threads)
            return Llama(**kwargs)

        self._llama = await loop.run_in_executor(None, _load)
        self._initialized = True

    async def list_models(self) -> List[ModelInfo]:
        if not self._llama:
            return []
        return [
            ModelInfo(
                id=self._model_name or "llama-cpp-local",
                name=self._model_name or "Local GGUF Model",
                provider="llama-cpp",
                context_window=self._n_ctx,
                supports_streaming=True,
                supports_tools=False,
                supports_structured_output=False,
                is_local=True,
                is_available=True,
                metadata={"model_path": self._model_path or ""},
            )
        ]

    async def generate(
        self,
        messages: List[ModelMessage],
        config: Optional[GenerationConfig] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> ModelResponse:
        if not self._llama:
            raise ModelProviderError("llama-cpp provider not initialized")

        if tools:
            # llama-cpp-python doesn't support tool calling in this basic adapter
            pass

        cfg = config or GenerationConfig()
        prompt = self._messages_to_prompt(messages)

        import asyncio

        loop = asyncio.get_event_loop()

        def _generate():
            return self._llama.create_completion(
                prompt=prompt,
                temperature=cfg.temperature or self._temperature,
                top_p=cfg.top_p if cfg.top_p is not None else self._top_p,
                top_k=cfg.top_k if cfg.top_k is not None else self._top_k,
                repeat_penalty=self._repeat_penalty,
                max_tokens=cfg.max_tokens or self._max_tokens,
                stop=cfg.stop_sequences or ["</s>", "User:", "user:"],
                stream=False,
            )

        try:
            result = await loop.run_in_executor(None, _generate)
        except Exception as exc:
            raise ModelProviderError(f"llama-cpp generation error: {exc}") from exc

        content = result.get("choices", [{}])[0].get("text", "")
        usage = result.get("usage", {})

        return ModelResponse(
            content=content.strip(),
            role="assistant",
            finish_reason=result.get("choices", [{}])[0].get("finish_reason", "stop"),
            usage={
                "prompt_tokens": usage.get("prompt_tokens", 0),
                "completion_tokens": usage.get("completion_tokens", 0),
                "total_tokens": usage.get("total_tokens", 0),
            },
            model=self._model_name or "llama-cpp-local",
        )

    async def stream(
        self,
        messages: List[ModelMessage],
        config: Optional[GenerationConfig] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> AsyncIterator[ModelResponse]:
        if not self._llama:
            raise ModelProviderError("llama-cpp provider not initialized")

        cfg = config or GenerationConfig()
        prompt = self._messages_to_prompt(messages)

        import asyncio

        loop = asyncio.get_event_loop()

        def _stream():
            return self._llama.create_completion(
                prompt=prompt,
                temperature=cfg.temperature or self._temperature,
                top_p=cfg.top_p if cfg.top_p is not None else self._top_p,
                top_k=cfg.top_k if cfg.top_k is not None else self._top_k,
                repeat_penalty=self._repeat_penalty,
                max_tokens=cfg.max_tokens or self._max_tokens,
                stop=cfg.stop_sequences or ["</s>", "User:", "user:"],
                stream=True,
            )

        try:
            stream = await loop.run_in_executor(None, _stream)
        except Exception as exc:
            raise ModelProviderError(f"llama-cpp streaming error: {exc}") from exc

        for chunk in stream:
            choice = chunk.get("choices", [{}])[0]
            content = choice.get("text", "")
            if content:
                yield ModelResponse(
                    content=content,
                    role="assistant",
                    finish_reason=None,
                    model=self._model_name or "llama-cpp-local",
                )
            if choice.get("finish_reason"):
                yield ModelResponse(
                    content="",
                    role="assistant",
                    finish_reason=choice["finish_reason"],
                    model=self._model_name or "llama-cpp-local",
                )
                break

    async def is_available(self) -> bool:
        return self._llama is not None

    async def shutdown(self) -> None:
        self._llama = None
        self._initialized = False

    def _messages_to_prompt(self, messages: List[ModelMessage]) -> str:
        """Convert chat messages to a llama-cpp-compatible prompt string."""
        parts: List[str] = []
        for msg in messages:
            role = msg.role
            content = msg.content or ""
            if role == "system":
                parts.append(f"System: {content}")
            elif role == "user":
                parts.append(f"User: {content}")
            elif role == "assistant":
                parts.append(f"Assistant: {content}")
            else:
                parts.append(f"{role.capitalize()}: {content}")
        parts.append("Assistant:")
        return "\n".join(parts)
