"""Pre-turn cross-call memory recall with a strict latency timeout (Mem0 + Qdrant)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from agent.config import Settings
from agent.twin_registry import sanitize_twin_id

logger = logging.getLogger(__name__)


class TwinMemoryStore:
    """Wraps Mem0 AsyncMemory with non-blocking, timeout-bounded, per-twin recall."""

    def __init__(
        self,
        settings: Settings,
        memory_backend: Any | None = None,
        twin_id: str = "default",
    ) -> None:
        self._settings = settings
        self._twin_id = sanitize_twin_id(twin_id)
        self._timeout_sec = settings.mem0_recall_timeout_ms / 1000.0
        self._memory = memory_backend
        self._initialized = memory_backend is not None

    @property
    def collection_name(self) -> str:
        """Per-twin isolated Qdrant collection name."""
        return f"twin_{self._twin_id}"

    async def initialize(self, twin_id: str | None = None) -> None:
        """Lazily construct Mem0 AsyncMemory when enabled; fall back gracefully on DB errors."""
        if twin_id is not None:
            self._twin_id = sanitize_twin_id(twin_id)
        if self._initialized or not self._settings.mem0_enabled:
            return
        try:
            from mem0 import AsyncMemory  # type: ignore

            using_google = bool(self._settings.google_api_key)
            llm_cfg = (
                {"provider": "gemini", "config": {"model": self._settings.llm_model, "temperature": 0.1}}
                if using_google
                else {"provider": "openai", "config": {"model": "gpt-4.1-mini", "temperature": 0.1}}
            )
            embed_cfg = (
                {"provider": "gemini", "config": {"model": "gemini-embedding-001", "embedding_dims": 768}}
                if using_google
                else {"provider": "openai", "config": {"model": "text-embedding-3-small"}}
            )
            qdrant_cfg: dict[str, Any] = {
                "host": self._settings.qdrant_host,
                "port": self._settings.qdrant_port,
                "collection_name": self.collection_name,
            }
            if using_google:
                qdrant_cfg["embedding_model_dims"] = 768
            cfg = {
                "vector_store": {
                    "provider": "qdrant",
                    "config": qdrant_cfg,
                },
                "llm": llm_cfg,
                "embedder": embed_cfg,
            }
            self._memory = AsyncMemory.from_config(cfg)
            self._initialized = True
        except Exception as exc:  # noqa: BLE001 - intentional fail-open boundary when Qdrant/Mem0 is down
            logger.warning("Mem0 disabled (fallback to stateless session): %s", exc)
            self._memory = None

    async def recall(self, query: str, user_id: str | None, limit: int = 4) -> list[str]:
        """Fetch top relevant memories under a hard timeout so voice turns never stall."""
        if not self._memory or not query.strip() or not user_id or not user_id.strip():
            return []

        uid = user_id.strip()

        async def _query() -> list[str]:
            try:
                res = await self._memory.search(query, filters={"user_id": uid}, top_k=limit)
            except TypeError:
                res = await self._memory.search(query, user_id=uid, limit=limit)
            items = res.get("results", []) if isinstance(res, dict) else res
            return [item["memory"] for item in items if isinstance(item, dict) and "memory" in item]

        try:
            return await asyncio.wait_for(_query(), timeout=self._timeout_sec)
        except TimeoutError:
            logger.debug(
                "Mem0 recall timed out after %.0f ms; proceeding without memory",
                self._timeout_sec * 1000,
            )
            return []
        except Exception as exc:  # noqa: BLE001 - intentional fail-open boundary when Qdrant/httpx fails
            logger.warning("Mem0 recall error ignored: %s", exc)
            return []

    async def retain_background(
        self, user_text: str, assistant_text: str, user_id: str | None
    ) -> None:
        """Persist completed turn asynchronously without blocking the call loop."""
        if (
            not self._memory
            or not user_id
            or not user_id.strip()
            or not user_text.strip()
            or not assistant_text.strip()
        ):
            return
        messages = [
            {"role": "user", "content": user_text},
            {"role": "assistant", "content": assistant_text},
        ]
        try:
            await self._memory.add(messages, user_id=user_id.strip())
        except Exception as exc:  # noqa: BLE001 - intentional fail-open boundary when Qdrant/httpx fails
            logger.warning("Mem0 background add failed: %s", exc)
