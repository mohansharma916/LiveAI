"""Unit tests ensuring memory recall timeout, collection scoping, and Qdrant failure isolation."""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest
from qdrant_client.http.exceptions import ResponseHandlingException

from agent.config import Settings
from agent.memory import TwinMemoryStore


class _SlowMemoryBackend:
    def __init__(self, delay_sec: float) -> None:
        self._delay_sec = delay_sec

    async def search(self, query: str, *, filters=None, top_k: int = 4):
        await asyncio.sleep(self._delay_sec)
        return {"results": [{"memory": "Should never arrive before timeout"}]}

    async def add(self, messages: list[dict[str, str]], user_id: str):
        return None


class _FastMemoryBackend:
    async def search(self, query: str, *, filters=None, top_k: int = 4):
        assert isinstance(filters, dict) and "user_id" in filters
        return {"results": [{"memory": "User prefers metric units."}]}

    async def add(self, messages: list[dict[str, str]], user_id: str):
        return None


class _FailingQdrantBackend:
    async def search(self, query: str, *, filters=None, top_k: int = 4):
        raise ResponseHandlingException(httpx.ConnectError("Connection refused"))

    async def add(self, messages: list[dict[str, str]], user_id: str):
        raise ResponseHandlingException(httpx.ConnectError("Connection refused"))


@pytest.mark.asyncio
async def test_recall_returns_empty_within_hard_timeout() -> None:
    settings = Settings(mem0_recall_timeout_ms=100)
    store = TwinMemoryStore(settings=settings, memory_backend=_SlowMemoryBackend(delay_sec=1.0))

    start = time.monotonic()
    res = await store.recall("What units?", user_id="user-1")
    elapsed = time.monotonic() - start

    assert res == []
    assert elapsed < 0.35


@pytest.mark.asyncio
async def test_recall_returns_memories_when_fast_and_skips_missing_user_id() -> None:
    settings = Settings(mem0_recall_timeout_ms=350)
    store = TwinMemoryStore(settings=settings, memory_backend=_FastMemoryBackend(), twin_id="Maya (Demo)")

    assert store.collection_name == "twin_maya-demo"
    assert await store.recall("units", user_id="user-1") == ["User prefers metric units."]
    assert await store.recall("units", user_id=None) == []
    assert await store.recall("units", user_id="   ") == []


@pytest.mark.asyncio
async def test_qdrant_down_response_handling_exception_falls_back_gracefully(monkeypatch) -> None:
    settings = Settings(mem0_enabled=True, qdrant_host="127.0.0.1", qdrant_port=65500)

    class _BrokenAsyncMemory:
        @classmethod
        def from_config(cls, _cfg):
            raise ResponseHandlingException(httpx.ConnectError("Qdrant down"))

    import mem0  # type: ignore

    monkeypatch.setattr(mem0, "AsyncMemory", _BrokenAsyncMemory)
    init_store = TwinMemoryStore(settings=settings, twin_id="alex")
    await init_store.initialize()  # must NOT crash the call when Qdrant is down
    assert init_store._memory is None

    failing_store = TwinMemoryStore(settings=settings, memory_backend=_FailingQdrantBackend())
    assert await failing_store.recall("hello", user_id="u1") == []
    await failing_store.retain_background("hi", "hello back", user_id="u1")
