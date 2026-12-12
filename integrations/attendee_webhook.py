"""Webhook handler for Attendee (MIT) meeting bots: state tracking & /stop kill switch."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ValidationError

from agent.config import load_settings

logger = logging.getLogger("attendee_webhook")
app = FastAPI(title="Live AI Human Meet Bot Webhook", version="0.2.0")


class AttendeeWebhookEvent(BaseModel):
    """Subset of Attendee webhook payload fields."""

    trigger: str
    bot_id: str
    data: dict[str, Any] = {}


def verify_webhook_signature(raw_body: bytes, signature_header: str | None, secret: str) -> None:
    """Verify HMAC-SHA256 webhook signature over raw request bytes."""
    if not secret:
        raise HTTPException(
            status_code=503,
            detail="ATTENDEE_WEBHOOK_SECRET is not configured on the webhook server.",
        )
    if not signature_header:
        raise HTTPException(status_code=401, detail="Missing webhook signature header.")

    sig_value = signature_header.strip()
    if "," in sig_value and "v1=" in sig_value:
        parts = dict(item.strip().split("=", 1) for item in sig_value.split(",") if "=" in item)
        sig_value = parts.get("v1", sig_value)
    elif sig_value.lower().startswith("sha256="):
        sig_value = sig_value.split("=", 1)[1]

    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).digest()
    expected_hex = digest.hex()
    expected_b64 = base64.b64encode(digest).decode("ascii")
    if not (
        hmac.compare_digest(sig_value.lower(), expected_hex.lower())
        or hmac.compare_digest(sig_value, expected_b64)
    ):
        raise HTTPException(status_code=403, detail="Invalid webhook signature.")


async def _leave_attendee_bot(bot_id: str) -> None:
    """Command Attendee to exit the Google Meet / Zoom call immediately."""
    settings = load_settings()
    if not settings.attendee_api_token:
        return
    url = f"{settings.attendee_api_url.rstrip('/')}/api/v1/bots/{bot_id}/leave"
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            url,
            headers={"Authorization": f"Token {settings.attendee_api_token}"},
        )
        logger.info("Requested bot %s leave -> status=%s", bot_id, resp.status_code)


@app.post("/webhooks/attendee")
async def handle_attendee_webhook(request: Request) -> dict[str, str]:
    """Verify Attendee HMAC signature, track bot state, and enforce '/stop' chat kill switch."""
    settings = load_settings()
    raw_body = await request.body()
    sig_header = (
        request.headers.get("x-webhook-signature")
        or request.headers.get("x-attendee-signature")
        or request.headers.get("x-hub-signature-256")
    )
    verify_webhook_signature(raw_body, sig_header, settings.attendee_webhook_secret)

    try:
        event = AttendeeWebhookEvent.model_validate_json(raw_body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Invalid Attendee webhook payload.") from exc

    logger.info("Attendee event trigger=%s bot_id=%s", event.trigger, event.bot_id)

    if event.trigger in {"chat_messages.update", "chat.message"}:
        text = str(event.data.get("text", "")).strip().lower()
        if text == "/stop":
            await _leave_attendee_bot(event.bot_id)
            return {"action": "bot_left"}

    if event.trigger == "bot.state_change":
        new_state = event.data.get("new_state", "unknown")
        logger.info("Bot %s transitioned to state=%s", event.bot_id, new_state)

    return {"status": "ok"}
