"""Custom LiveKit Agents 1.5+ TTS client calling our self-hosted Chatterbox/CosyVoice TTS server."""

from __future__ import annotations

import logging

import httpx
from livekit.agents import APIConnectOptions, tts, utils
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

logger = logging.getLogger(__name__)


class LocalCloningTTS(tts.TTS):
    """Non-streaming TTS plugin bridging LiveKit Agents (via StreamAdapter sentence chunking) to local TTS."""

    def __init__(
        self,
        *,
        base_url: str,
        voice_ref_path: str,
        sample_rate: int = 24000,
        prompt_text: str | None = None,
    ) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=sample_rate,
            num_channels=1,
        )
        self._base_url = base_url.rstrip("/")
        self._voice_ref_path = voice_ref_path
        self._prompt_text = prompt_text.strip() if prompt_text else None
        self._http_client: httpx.AsyncClient | None = None

    def get_http_client(self) -> httpx.AsyncClient:
        """Return a persistent AsyncClient so consecutive sentences reuse HTTP connections."""
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(timeout=30.0)
        return self._http_client

    async def aclose(self) -> None:
        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()
        await super().aclose()

    @property
    def model(self) -> str:
        return "chatterbox-turbo-local"

    @property
    def provider(self) -> str:
        return "liveai-local-tts"

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> tts.ChunkedStream:
        return _LocalChunkedStream(tts_plugin=self, input_text=text, conn_options=conn_options)


async def _stream_sentence_pcm(
    client: httpx.AsyncClient,
    url: str,
    text: str,
    voice_ref_path: str,
    sample_rate: int,
    emitter: tts.AudioEmitter,
    prompt_text: str | None = None,
) -> None:
    """Stream PCM chunks for a single phrase into LiveKit's AudioEmitter."""
    payload: dict[str, object] = {
        "text": text,
        "voice_ref_path": voice_ref_path,
        "sample_rate": sample_rate,
    }
    if prompt_text:
        payload["prompt_text"] = prompt_text
    async with client.stream("POST", f"{url}/v1/tts/stream", json=payload, timeout=30.0) as resp:
        resp.raise_for_status()
        async for chunk in resp.aiter_bytes(chunk_size=3840):
            if chunk:
                emitter.push(chunk)


class _LocalChunkedStream(tts.ChunkedStream):
    """Synthesizes a sentence/phrase emitted by LiveKit's StreamAdapter tokenizer."""

    def __init__(
        self, *, tts_plugin: LocalCloningTTS, input_text: str, conn_options: APIConnectOptions
    ) -> None:
        super().__init__(tts=tts_plugin, input_text=input_text, conn_options=conn_options)
        self._plugin = tts_plugin

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        output_emitter.initialize(
            request_id=utils.shortuuid(),
            sample_rate=self._plugin.sample_rate,
            num_channels=self._plugin.num_channels,
            mime_type="audio/pcm",
            stream=False,
        )
        await _stream_sentence_pcm(
            self._plugin.get_http_client(),
            self._plugin._base_url,
            self._input_text,
            self._plugin._voice_ref_path,
            self._plugin.sample_rate,
            output_emitter,
            prompt_text=self._plugin._prompt_text,
        )
        output_emitter.flush()
