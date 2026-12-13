"""Prompt construction, naturalness guardrails, and multi-party meeting turn gates."""

from __future__ import annotations

import re

NATURALNESS_RULES = """
SPEAKING & DELIVERY RULES (CRITICAL):
- You are speaking aloud in a live video call, NOT writing prose.
- Keep normal replies concise: 1 to 3 short, natural sentences (roughly 8 to 28 words) unless asked for detail.
- Never output markdown, bullet lists, URLs, emojis, or stage directions in parentheses.
- Language matching: reply in the caller's language (English or Hindi). When the caller speaks Hindi (even if transcribed in Roman letters like "kaise ho"), ALWAYS answer in natural everyday spoken Hindi written in Devanagari script (for example "नमस्ते! बताइए, क्या हाल है?" instead of formal textbook translation or Romanized text) so voice synthesis sounds genuinely Indian and conversational.
- Disfluency guardrail: NEVER start a turn with "Um", "Uh", or "Well,". If thinking mid-sentence, you may use at most one brief natural pause phrase ("actually", "you know", "let's see") sparingly.
- Express genuine human emotion and warmth: match the caller's energy, show authentic curiosity, empathy, or encouragement through your tone and phrasing rather than sounding flat or scripted. Do not invent facts or pretend to recall something not in your memory context.
""".strip()

_NON_PERSON_OPENERS = frozenset(
    {
        "hey",
        "hi",
        "yo",
        "hello",
        "ok",
        "okay",
        "sorry",
        "wait",
        "well",
        "actually",
        "please",
        "thanks",
        "thank",
        "team",
        "everyone",
        "everybody",
        "folks",
        "guys",
        "all",
        "you",
        "there",
    }
)
_VOCATIVE_RE = re.compile(
    r"^(?:(?:hey|hi|yo|hello|ok|okay)\s+)?([a-z][a-z'-]{1,20})\s*[,:]",
    re.IGNORECASE,
)


def extract_spoken_twin_names(twin_name: str) -> list[str]:
    """Strip parenthetical suffixes like '(Demo)' / '[AI]' to derive speakable name tokens."""
    stripped = re.sub(r"\s*[\(\[].*?[\)\]]", "", twin_name).strip().lower()
    if not stripped:
        return []
    candidates = [stripped]
    first = stripped.split()[0]
    if first and first not in candidates and len(first) >= 2:
        candidates.append(first)
    return candidates


def _is_addressed_to_another_person(text: str, twin_candidates: set[str]) -> bool:
    """Return True when the utterance opens with a named vocative targeting someone else."""
    match = _VOCATIVE_RE.match(text.strip())
    if not match:
        return False
    target = match.group(1).lower()
    return target not in twin_candidates and target not in _NON_PERSON_OPENERS


def build_system_prompt(
    display_name: str,
    base_persona: str,
    recalled_memories: list[str] | None = None,
    emotion_state: str | None = None,
    ai_disclosure: bool = True,
) -> str:
    """Build the per-turn system prompt incorporating memory and optional perception context."""
    sections = [
        f"Identity: {display_name}.",
        base_persona.strip(),
        NATURALNESS_RULES,
    ]
    if ai_disclosure:
        sections.append(
            "Transparency: If asked whether you are an AI or digital twin, answer clearly and honestly."
        )
    if emotion_state:
        sections.append(
            f"Live Listener Cues (adapt vocal warmth and pacing subtly, do not state them robotically): {emotion_state}"
        )
    if recalled_memories:
        mem_lines = "\n".join(f"- {m}" for m in recalled_memories[:5])
        sections.append(f"Relevant Cross-Call Memory:\n{mem_lines}")
    return "\n\n".join(sections)


def sanitize_spoken_text(text: str) -> str:
    """Strip disallowed markdown or unnatural turn-initial filler tokens."""
    cleaned = re.sub(r"[*_`#]", "", text).strip()
    # Prevent RLHF front-loading observed in arXiv:2610.11015 (turn-initial "Um," / "Uh,")
    cleaned = re.sub(r"^(um|uh|er|ah)[,\.\s]+", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def should_respond_in_call(
    transcript: str,
    twin_name: str,
    participant_count: int,
    *,
    is_group_call: bool | None = None,
    direct_question_phrases: tuple[str, ...] = ("what do you think", "can you", "could you", "tell us"),
) -> bool:
    """Gate replies in multi-party calls so the twin speaks only when addressed.

    In 1:1 calls (<=2 human participants and no meeting bridge), always respond.
    In multi-party calls, require explicit name mention or a short direct request not
    addressed to another named participant.
    """
    text = transcript.strip()
    if not text:
        return False
    group_mode = is_group_call if is_group_call is not None else (participant_count > 2)
    if not group_mode:
        return True

    lower = text.lower()
    candidates = extract_spoken_twin_names(twin_name)
    for candidate in candidates:
        if re.search(rf"\b{re.escape(candidate)}\b", lower):
            return True

    if _is_addressed_to_another_person(lower, set(candidates)):
        return False

    return bool(any(phrase in lower for phrase in direct_question_phrases) and len(lower.split()) <= 16)


def truncate_interrupted_speech(full_text: str, spoken_ratio: float) -> str:
    """Keep only the word prefix likely heard before user barge-in (avoids hallucinated memory)."""
    words = full_text.split()
    if not words or spoken_ratio >= 0.98:
        return full_text.strip()
    if spoken_ratio <= 0.0:
        return ""
    keep_count = max(1, min(len(words), round(len(words) * spoken_ratio)))
    return " ".join(words[:keep_count]) + "..."
