"""Unit tests for naturalness guardrails and multi-party Google Meet turn gating."""

from __future__ import annotations

from dataclasses import dataclass

from agent.main import evaluate_room_participation
from agent.prompts import (
    build_system_prompt,
    extract_spoken_twin_names,
    sanitize_spoken_text,
    should_respond_in_call,
)


@dataclass
class _FakeParticipant:
    identity: str


class _FakeRoom:
    def __init__(self, identities: list[str]) -> None:
        self.remote_participants = {i: _FakeParticipant(i) for i in identities}


def test_sanitize_strips_turn_initial_fillers_and_markdown() -> None:
    assert sanitize_spoken_text("Um, **sure**, let's check that.") == "sure, let's check that."
    assert sanitize_spoken_text("Uh... I think so.") == "I think so."
    assert (
        sanitize_spoken_text("That's actually a great point, let's review it.")
        == "That's actually a great point, let's review it."
    )


def test_build_system_prompt_includes_memory_and_emotion_when_set() -> None:
    prompt = build_system_prompt(
        display_name="Alex",
        base_persona="Helpful partner.",
        recalled_memories=["Prefers concise morning updates."],
        emotion_state="User sounds hurried.",
        ai_disclosure=True,
    )
    assert "Alex" in prompt
    assert "Prefers concise morning updates." in prompt
    assert "User sounds hurried." in prompt
    assert "AI or digital twin" in prompt


def test_group_call_gate_with_demo_name_worker_exclusion_and_vocatives() -> None:
    assert extract_spoken_twin_names("Alex (Demo)") == ["alex"]
    assert extract_spoken_twin_names("Maya Lin [AI]") == ["maya lin", "maya"]

    # 1:1 call with avatar worker present counts as 2 human participants, not a group call
    room_1on1 = _FakeRoom(["caller-1", "twin-avatar-worker"])
    count, is_group = evaluate_room_participation(room_1on1, "twin-avatar-worker")
    assert count == 2
    assert is_group is False
    assert should_respond_in_call("Hi, how are you?", "Alex (Demo)", count, is_group_call=is_group) is True

    # Meeting bridge counts as group call even when only 1 bridge participant is connected
    room_meet = _FakeRoom(["meet-bridge-abc", "twin-avatar-worker"])
    meet_count, meet_is_group = evaluate_room_participation(room_meet, "twin-avatar-worker")
    assert meet_is_group is True
    assert should_respond_in_call("Alex, how are you?", "Alex (Demo)", meet_count, is_group_call=True) is True
    assert (
        should_respond_in_call(
            "Hey John, can you send the deck?", "Alex (Demo)", meet_count, is_group_call=True
        )
        is False
    )
    assert (
        should_respond_in_call("Hey, can you summarize that?", "Alex (Demo)", meet_count, is_group_call=True)
        is True
    )
