"""Main LiveKit Agents 1.5+ conversational orchestrator for the Live AI Human."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from urllib.parse import quote

import httpx
from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    TurnHandlingOptions,
    cli,
)
from livekit.agents.llm import StopResponse
from livekit.plugins import deepgram, google, openai, silero

from agent.avatar_output import AvatarAudioOutput
from agent.config import Settings, load_settings
from agent.memory import TwinMemoryStore
from agent.perception import (
    VocalEmotionEstimator,
    VocalEmotionResult,
    fuse_perception_cues,
    sanitize_visual_cues,
)
from agent.prompts import (
    build_system_prompt,
    sanitize_spoken_text,
    should_respond_in_call,
    truncate_interrupted_speech,
)
from agent.tts_client import LocalCloningTTS
from agent.twin_registry import resolve_twin_profile

logger = logging.getLogger("liveai_agent")


class LiveAIHumanAgent(Agent):
    """Digital twin agent with pre-turn memory recall, multimodal emotion cues, and Meet turn gating."""

    def __init__(
        self,
        *,
        settings: Settings,
        display_name: str,
        memory_store: TwinMemoryStore,
        room: rtc.Room,
        user_id: str | None,
    ) -> None:
        self._settings = settings
        self._display_name = display_name
        self._memory = memory_store
        self._room = room
        self._user_id = user_id
        self.latest_visual_state: str | None = None
        self.latest_vocal_state: VocalEmotionResult | None = None
        self.last_user_text: str = ""
        super().__init__(
            instructions=build_system_prompt(
                display_name=display_name,
                base_persona=settings.twin_persona_prompt,
                ai_disclosure=settings.ai_disclosure_on_join,
            )
        )

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:  # type: ignore[override]
        """Inject timeout-bounded Mem0 recall + fused emotion cues; gate replies in multi-party calls."""
        user_text = str(
            getattr(new_message, "text_content", None) or getattr(new_message, "content", "")
        )
        participant_count, is_group_call = evaluate_room_participation(
            self._room, self._settings.avatar_worker_identity
        )

        if not should_respond_in_call(
            transcript=user_text,
            twin_name=self._display_name,
            participant_count=participant_count,
            is_group_call=is_group_call,
        ):
            logger.info("Group-call gate suppressed unsolicited turn: %s", user_text[:80])
            raise StopResponse()

        self.last_user_text = user_text
        memories = (
            await self._memory.recall(query=user_text, user_id=self._user_id)
            if self._user_id
            else []
        )
        emotion = (
            fuse_perception_cues(self.latest_visual_state, self.latest_vocal_state)
            if self._settings.emotion_perception_enabled
            else None
        )

        await self.update_instructions(
            build_system_prompt(
                display_name=self._display_name,
                base_persona=self._settings.twin_persona_prompt,
                recalled_memories=memories,
                emotion_state=emotion,
                ai_disclosure=self._settings.ai_disclosure_on_join,
            )
        )
        await super().on_user_turn_completed(turn_ctx, new_message)


def _create_llm(settings: Settings):
    """Instantiate fast non-reasoning LLM (Gemini 2.5 Flash, OpenAI, or self-hosted vLLM/Ollama)."""
    if settings.llm_provider == "google":
        kwargs: dict[str, object] = {"model": settings.llm_model, "temperature": 0.7}
        if settings.google_api_key:
            kwargs["api_key"] = settings.google_api_key
        return google.LLM(**kwargs)  # type: ignore[arg-type]
    if settings.llm_provider == "openai_compatible" and settings.llm_base_url:
        return openai.LLM(
            model=settings.llm_model,
            base_url=settings.llm_base_url,
            api_key=settings.openai_api_key or "local-oss-key",
            temperature=0.7,
        )
    kwargs = {"model": settings.llm_model, "temperature": 0.7}
    if settings.openai_api_key:
        kwargs["api_key"] = settings.openai_api_key
    return openai.LLM(**kwargs)  # type: ignore[arg-type]


def _create_stt(settings: Settings):
    """Use Deepgram Nova-3 multilingual STT or Flux STTv2, self-hosted OpenAI-compatible STT, or OpenAI."""
    if settings.stt_provider == "deepgram" and settings.deepgram_api_key:
        if settings.stt_model.startswith("flux"):
            return deepgram.STTv2(
                model=settings.stt_model,
                api_key=settings.deepgram_api_key,
                eot_threshold=0.7,
            )
        return deepgram.STT(
            model=settings.stt_model,
            language=settings.stt_language,
            api_key=settings.deepgram_api_key,
            interim_results=True,
            smart_format=True,
        )
    if settings.stt_provider == "openai_compatible" and settings.stt_base_url:
        return openai.STT(
            model=settings.stt_model,
            base_url=settings.stt_base_url,
            api_key=settings.openai_api_key or "local-oss-key",
        )
    kwargs: dict[str, object] = {"model": "gpt-4o-mini-transcribe"}
    if settings.openai_api_key:
        kwargs["api_key"] = settings.openai_api_key
    return openai.STT(**kwargs)  # type: ignore[arg-type]


async def _sample_vocal_emotion(
    track: rtc.Track,
    estimator: VocalEmotionEstimator,
    twin_agent: LiveAIHumanAgent,
) -> None:
    """Sample incoming remote audio frames into 2s windows for SenseVoice/energy estimation."""
    pcm_buf = bytearray()
    target_bytes = 16000 * 2 * 2  # ~2 seconds at 16 kHz s16le
    audio_stream = rtc.AudioStream(track, sample_rate=16000, num_channels=1)
    try:
        async for event in audio_stream:
            pcm_buf.extend(bytes(event.frame.data))
            if len(pcm_buf) >= target_bytes:
                sample = bytes(pcm_buf[:target_bytes])
                pcm_buf.clear()
                result = await asyncio.to_thread(estimator.estimate_from_pcm16, sample, 16000)
                twin_agent.latest_vocal_state = result
    except asyncio.CancelledError:
        pass
    finally:
        await audio_stream.aclose()


_BRIDGE_PREFIXES = ("meet-bridge-", "recall-bridge-")


def evaluate_room_participation(
    room: rtc.Room, avatar_worker_identity: str
) -> tuple[int, bool]:
    """Count non-worker participants and flag meeting-bridge rooms as group calls."""
    humans = [
        p for p in room.remote_participants.values() if p.identity != avatar_worker_identity
    ]
    has_bridge = any(p.identity.startswith(_BRIDGE_PREFIXES) for p in humans)
    participant_count = len(humans) + 1
    is_group_call = has_bridge or participant_count > 2
    return participant_count, is_group_call


def _iter_participant_metadata(room: rtc.Room, avatar_worker_identity: str):
    """Yield (participant, parsed_metadata_dict) for non-worker participants."""
    for participant in room.remote_participants.values():
        if participant.identity == avatar_worker_identity or not participant.metadata:
            continue
        try:
            meta = json.loads(participant.metadata)
        except json.JSONDecodeError:
            continue
        if isinstance(meta, dict):
            yield participant, meta


def _extract_twin_id(room: rtc.Room, avatar_worker_identity: str) -> str:
    """Read twin_id from non-worker participant metadata, defaulting to 'default'."""
    for _, meta in _iter_participant_metadata(room, avatar_worker_identity):
        if meta.get("twin_id"):
            return str(meta["twin_id"])
    return "default"


def _extract_stable_user_id(room: rtc.Room, avatar_worker_identity: str) -> str | None:
    """Read an authenticated/stable user_id from metadata, skipping anonymous & bridge callers."""
    for participant, meta in _iter_participant_metadata(room, avatar_worker_identity):
        if participant.identity.startswith(_BRIDGE_PREFIXES):
            continue
        raw_user_id = str(meta.get("user_id") or "").strip()
        if raw_user_id:
            return raw_user_id
    return None


server = AgentServer(
    port=int(os.getenv("AGENT_PORT", "8085")),
    num_idle_processes=int(os.getenv("AGENT_IDLE_PROCESSES", "1")),
)


@server.rtc_session(agent_name="liveai-human-twin")
async def entrypoint(ctx: JobContext) -> None:
    """Connect to LiveKit room, wire Flux + Gemini + Local TTS + Avatar Output, and handle lifecycle."""
    load_dotenv(override=False)
    settings = load_settings()

    await ctx.connect()
    if not ctx.room.remote_participants:
        try:
            await asyncio.wait_for(ctx.wait_for_participant(), timeout=5.0)
        except TimeoutError:
            pass

    twin_profile = resolve_twin_profile(
        settings, _extract_twin_id(ctx.room, settings.avatar_worker_identity)
    )
    primary_user_id = _extract_stable_user_id(ctx.room, settings.avatar_worker_identity)
    memory_store = TwinMemoryStore(settings, twin_id=twin_profile.twin_id)
    await memory_store.initialize()

    twin_agent = LiveAIHumanAgent(
        settings=settings,
        display_name=twin_profile.display_name,
        memory_store=memory_store,
        room=ctx.room,
        user_id=primary_user_id,
    )
    vocal_estimator = VocalEmotionEstimator() if settings.emotion_perception_enabled else None
    audio_tasks: list[asyncio.Task[None]] = []

    @ctx.room.on("track_subscribed")
    def on_track_subscribed(
        track: rtc.Track,
        _publication: rtc.RemoteTrackPublication,
        participant: rtc.RemoteParticipant,
    ) -> None:
        if (
            vocal_estimator is not None
            and track.kind == rtc.TrackKind.KIND_AUDIO
            and participant.identity != settings.avatar_worker_identity
        ):
            audio_tasks.append(
                asyncio.create_task(_sample_vocal_emotion(track, vocal_estimator, twin_agent))
            )

    @ctx.room.on("data_received")
    def on_data_received(packet: rtc.DataPacket) -> None:
        """Accept only allowlisted MediaPipe blendshape labels over DataChannel."""
        if not settings.emotion_perception_enabled or packet.topic != "emotion_state":
            return
        try:
            payload = json.loads(packet.data.decode("utf-8"))
            if not isinstance(payload, dict):
                return
            safe_cue = sanitize_visual_cues(str(payload.get("summary", "")))
            if safe_cue:
                twin_agent.latest_visual_state = safe_cue
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.debug("Ignored malformed emotion_state payload: %s", exc)

    tts_plugin = LocalCloningTTS(
        base_url=settings.tts_server_url,
        voice_ref_path=str(twin_profile.voice_wav),
        sample_rate=settings.tts_sample_rate,
        prompt_text=twin_profile.voice_prompt_text,
    )

    uses_flux_stt = (
        settings.stt_provider == "deepgram"
        and bool(settings.deepgram_api_key)
        and settings.stt_model.startswith("flux")
    )
    session = AgentSession(
        stt=_create_stt(settings),
        llm=_create_llm(settings),
        tts=tts_plugin,
        vad=silero.VAD.load(),
        turn_handling=TurnHandlingOptions(
            turn_detection="stt" if uses_flux_stt else "vad",
            interruption={
                "mode": "adaptive",
                "min_duration": 0.45,
                "resume_false_interruption": True,
            },
        ),
    )

    avatar_ws_base = settings.avatar_worker_url.replace("http://", "ws://").replace(
        "https://", "wss://"
    ).rstrip("/")
    room_encoded = quote(ctx.room.name, safe="")

    prebuffer_map = {"flashhead": 0.96, "musetalk": 0.16}
    avatar_output = AvatarAudioOutput(
        worker_ws_url=f"{avatar_ws_base}/ws/{room_encoded}",
        sample_rate=settings.tts_sample_rate,
        prebuffer_delay_sec=prebuffer_map.get(settings.avatar_engine, 0.0),
    )
    session.output.audio = avatar_output

    async def _shutdown_cleanup(_reason: str = "") -> None:
        for task in audio_tasks:
            task.cancel()
        await avatar_output.aclose()
        await tts_plugin.aclose()
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                await client.post(
                    f"{settings.avatar_worker_url.rstrip('/')}/sessions/stop",
                    json={"room_name": ctx.room.name},
                )
        except httpx.HTTPError:
            pass

    ctx.add_shutdown_callback(_shutdown_cleanup)

    @session.on("close")
    def on_session_close(_event) -> None:
        ctx.shutdown(reason="agent_session_closed")

    # Dynamically attach the GPU Avatar Worker to this caller's room & selected twin
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            await client.post(
                f"{settings.avatar_worker_url.rstrip('/')}/sessions/start",
                json={"room_name": ctx.room.name, "twin_id": twin_profile.twin_id},
            )
    except httpx.HTTPError as exc:
        logger.warning("Could not auto-start avatar worker session: %s", exc)

    @session.on("conversation_item_added")
    def on_item_added(event) -> None:
        item = getattr(event, "item", None)
        if not item or getattr(item, "role", None) != "assistant":
            return
        raw_text = sanitize_spoken_text(str(getattr(item, "text_content", "") or ""))
        if not raw_text:
            return
        interrupted = bool(getattr(item, "interrupted", False))
        spoken_text = truncate_interrupted_speech(raw_text, 0.5) if interrupted else raw_text
        if spoken_text and twin_agent.last_user_text and primary_user_id:
            asyncio.create_task(
                memory_store.retain_background(
                    user_text=twin_agent.last_user_text,
                    assistant_text=spoken_text,
                    user_id=primary_user_id,
                )
            )

    await session.start(room=ctx.room, agent=twin_agent)
    if settings.ai_disclosure_on_join:
        await session.generate_reply(
            instructions=(
                f"Greet the caller warmly in one short sentence as {twin_profile.display_name}, "
                "and briefly note you are an AI digital twin."
            )
        )


if __name__ == "__main__":
    load_dotenv(override=False)
    cli.run_app(server)
