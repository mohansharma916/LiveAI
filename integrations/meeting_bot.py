"""Unified CLI to mint LiveKit tokens and send the Twin into Google Meet, Zoom, or Teams."""

from __future__ import annotations

import argparse
import json
from urllib.parse import urlencode
from uuid import uuid4

import httpx
from livekit import api

from agent.config import Settings, load_settings


def mint_livekit_token(
    settings: Settings,
    *,
    room_name: str,
    identity: str,
    display_name: str,
    can_publish: bool = True,
    metadata: str | None = None,
    agent_name: str | None = None,
) -> str:
    """Create a signed LiveKit JWT for callers or meeting bridges, including agent dispatch."""
    builder = (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_name(display_name)
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=can_publish,
                can_subscribe=True,
            )
        )
    )
    if metadata:
        builder = builder.with_metadata(metadata)
    dispatch_name = settings.livekit_agent_name if agent_name is None else agent_name
    if dispatch_name:
        builder = builder.with_room_config(
            api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=dispatch_name)])
        )
    return builder.to_jwt()


def _bridge_page_url(
    settings: Settings,
    *,
    room_name: str,
    twin_id: str,
    identity_prefix: str,
) -> str:
    """Mint a bridge LiveKit token and build the chromeless webpage URL rendered by meeting bots."""
    bot_jwt = mint_livekit_token(
        settings,
        room_name=room_name,
        identity=f"{identity_prefix}-{room_name}",
        display_name="Meet Audio Bridge",
        metadata=json.dumps({"twin_id": twin_id}),
        agent_name=settings.livekit_agent_name,
    )
    query = urlencode(
        {
            "bot": "1",
            "room": room_name,
            "url": settings.livekit_public_url,
            "token": bot_jwt,
        }
    )
    return f"{settings.web_app_public_url.rstrip('/')}/?{query}"


def launch_attendee_bot(
    settings: Settings,
    meeting_url: str,
    room_name: str | None = None,
    twin_id: str = "default",
) -> dict:
    """Send an Attendee (MIT) browser bot into Google Meet / Zoom / Teams via webpage-as-camera."""
    if not settings.attendee_api_token:
        raise ValueError("ATTENDEE_API_TOKEN is required to launch an Attendee bot.")

    target_room = (room_name or "").strip() or f"twin-{uuid4().hex[:8]}"
    agent_page_url = _bridge_page_url(
        settings, room_name=target_room, twin_id=twin_id, identity_prefix="meet-bridge"
    )

    resp = httpx.post(
        f"{settings.attendee_api_url.rstrip('/')}/api/v1/bots",
        headers={
            "Authorization": f"Token {settings.attendee_api_token}",
            "Content-Type": "application/json",
        },
        json={
            "meeting_url": meeting_url,
            "bot_name": f"{settings.twin_display_name} [AI]",
            "voice_agent_settings": {"url": agent_page_url},
        },
        timeout=20.0,
    )
    resp.raise_for_status()
    return resp.json()


def launch_recall_bot(
    settings: Settings,
    meeting_url: str,
    room_name: str | None = None,
    twin_id: str = "default",
) -> dict:
    """Send a Recall.ai bot using webpage Output Media into Meet/Zoom/Teams."""
    if not settings.recall_api_key:
        raise ValueError("RECALL_API_KEY is required to launch a Recall.ai bot.")

    target_room = (room_name or "").strip() or f"twin-{uuid4().hex[:8]}"
    agent_page_url = _bridge_page_url(
        settings, room_name=target_room, twin_id=twin_id, identity_prefix="recall-bridge"
    )

    resp = httpx.post(
        f"{settings.recall_api_url.rstrip('/')}/api/v1/bot/",
        headers={
            "Authorization": f"Token {settings.recall_api_key}",
            "Content-Type": "application/json",
        },
        json={
            "meeting_url": meeting_url,
            "bot_name": f"{settings.twin_display_name} [AI]",
            "variant": {"google_meet": "web_4_core"},
            "output_media": {
                "camera": {
                    "kind": "webpage",
                    "config": {"url": agent_page_url},
                }
            },
        },
        timeout=20.0,
    )
    resp.raise_for_status()
    return resp.json()


def main() -> None:
    parser = argparse.ArgumentParser(description="LiveKit token minter & Meet/Zoom bot launcher.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    tok = sub.add_parser("token", help="Mint a LiveKit user token for the web/mobile client")
    tok.add_argument("--room", default=None)
    tok.add_argument("--identity", default=None)
    tok.add_argument("--name", default="Caller")

    join = sub.add_parser("join-meeting", help="Send the AI Twin into a Google Meet / Zoom / Teams call")
    join.add_argument("--meeting-url", required=True)
    join.add_argument("--room", default=None)
    join.add_argument("--twin-id", default="default")
    join.add_argument("--provider", choices=["attendee", "recall"], default=None)

    args = parser.parse_args()
    settings = load_settings()
    room_name = (args.room or "").strip() or f"twin-{uuid4().hex[:8]}"

    if args.cmd == "token":
        identity = (args.identity or "").strip() or f"caller-{uuid4().hex[:8]}"
        print(
            mint_livekit_token(
                settings,
                room_name=room_name,
                identity=identity,
                display_name=args.name,
            )
        )
    elif args.cmd == "join-meeting":
        provider = args.provider or settings.meeting_bot_provider
        res = (
            launch_attendee_bot(settings, args.meeting_url, room_name, twin_id=args.twin_id)
            if provider == "attendee"
            else launch_recall_bot(settings, args.meeting_url, room_name, twin_id=args.twin_id)
        )
        print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
