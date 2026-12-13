"""Engine "arda": try each configured tier in order, e.g. NVIDIA then local Ollama.

Upstream picks one engine per run and does not switch when a call fails.
Tiers come from ~/.openjarvis/arda.toml (or $ARDA_CONFIG), never from code.
Importing this module registers the engine; upstream files stay untouched.
"""

from __future__ import annotations

import logging
import os
import tomllib
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import httpx

from openjarvis.core.registry import EngineRegistry
from openjarvis.engine._base import EngineConnectionError, InferenceEngine
from openjarvis.engine._stubs import StreamChunk

logger = logging.getLogger(__name__)

# Rate limit (429), bad key, overload and network errors all move to the next tier.
FAILURES = (EngineConnectionError, httpx.HTTPError)


def _config_path() -> Path:
    override = os.environ.get("ARDA_CONFIG")
    return Path(override) if override else Path.home() / ".openjarvis" / "arda.toml"


def _build_tiers() -> list[tuple[str, str, InferenceEngine]]:
    path = _config_path()
    if not path.exists():
        raise RuntimeError(f"Missing {path}. Copy arda_ext/arda.example.toml there.")
    tiers = []
    for entry in tomllib.loads(path.read_text(encoding="utf-8-sig"))["tier"]:
        cls = EngineRegistry.get(entry["engine"])
        options = {"timeout": entry["timeout"]} if "timeout" in entry else {}
        tiers.append((entry["engine"], entry["model"], cls(**options)))
    return tiers


@EngineRegistry.register("arda")
class FallbackEngine(InferenceEngine):
    """Ordered fallback over other engines. The requested model name is ignored."""

    engine_id = "arda"
    is_cloud = True  # the first tier may send prompts off this machine

    def __init__(self, tiers: list[tuple[str, str, InferenceEngine]] | None = None):
        self._tiers = _build_tiers() if tiers is None else tiers

    def _warn(self, name: str, model: str, exc: Exception) -> None:
        status = getattr(getattr(exc, "response", None), "status_code", "")
        logger.warning(
            "Tier %s (%s) failed: %s %s. Trying the next tier.",
            name,
            model,
            type(exc).__name__,
            status,
        )

    def generate(self, messages, *, model: str, **kwargs: Any) -> dict[str, Any]:
        last: Exception | None = None
        for name, tier_model, engine in self._tiers:
            try:
                return engine.generate(messages, model=tier_model, **kwargs)
            except FAILURES as exc:
                self._warn(name, tier_model, exc)
                last = exc
        raise EngineConnectionError("All tiers failed") from last

    async def _stream_tiers(
        self, method: str, messages: Sequence[Any], kwargs: dict[str, Any]
    ) -> AsyncIterator[Any]:
        last: Exception | None = None
        for name, tier_model, engine in self._tiers:
            started = False
            try:
                call = getattr(engine, method)
                async for item in call(messages, model=tier_model, **kwargs):
                    started = True
                    yield item
                return
            except FAILURES as exc:
                if started:  # half an answer is already out; do not repeat it
                    raise
                self._warn(name, tier_model, exc)
                last = exc
        raise EngineConnectionError("All tiers failed") from last

    async def stream(self, messages, *, model: str, **kwargs: Any):
        async for token in self._stream_tiers("stream", messages, kwargs):
            yield token

    async def stream_full(
        self, messages, *, model: str, **kwargs: Any
    ) -> AsyncIterator[StreamChunk]:
        async for chunk in self._stream_tiers("stream_full", messages, kwargs):
            yield chunk

    def list_models(self) -> list[str]:
        return [model for _, model, _ in self._tiers]

    def health(self) -> bool:
        return any(engine.health() for _, _, engine in self._tiers)

    def close(self) -> None:
        for _, _, engine in self._tiers:
            engine.close()
