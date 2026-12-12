#!/usr/bin/env python3
"""Regression evaluation suite verifying group-call turn gating, backchannel safety, and truncation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from agent.prompts import (
    sanitize_spoken_text,
    should_respond_in_call,
    truncate_interrupted_speech,
)


def run_conversation_eval() -> dict[str, object]:
    """Run deterministic 1:1 + multi-party Google Meet conversational behavior checks."""
    gate_cases = [
        # 1:1 calls with Demo suffix must always respond
        ("Hello there", "Alex (Demo)", 2, True),
        ("Yes, sounds good.", "Alex (Demo)", 2, True),
        # Multi-party Meet side chatter (including 'can you' addressed to someone else)
        ("Hey John, did you update the Jira ticket?", "Alex (Demo)", 5, False),
        ("Hey John, can you send the deck?", "Alex (Demo)", 4, False),
        ("Sarah, could you check the calendar?", "Alex (Demo)", 4, False),
        ("Mm-hmm, yeah totally agree with Sarah on that.", "Alex (Demo)", 4, False),
        ("Wait let me share my screen for a second.", "Alex (Demo)", 3, False),
        ("Okay got it, let's move to item two.", "Alex (Demo)", 6, False),
        # Multi-party Meet direct address MUST trigger reply even with '(Demo)' suffix
        ("Alex, what do you think about those numbers?", "Alex (Demo)", 5, True),
        ("Alex, how are you?", "Alex (Demo)", 3, True),
        ("Hey Alex, can you summarize the last action item?", "Alex (Demo)", 4, True),
        ("What do you think?", "Alex (Demo)", 4, True),
        ("Could you walk us through it?", "Alex (Demo)", 3, True),
    ]

    gate_failures: list[dict[str, object]] = []
    for text, name, count, expected in gate_cases:
        actual = should_respond_in_call(text, name, count)
        if actual != expected:
            gate_failures.append({"text": text, "expected": expected, "actual": actual})

    sanitizer_cases = [
        ("Um, sure I can help with that.", "sure I can help with that."),
        ("Uh... **definitely** check the calendar.", "definitely check the calendar."),
        ("Actually, that makes sense.", "Actually, that makes sense."),
    ]
    sanitizer_failures: list[dict[str, str]] = []
    for raw, expected in sanitizer_cases:
        actual = sanitize_spoken_text(raw)
        if actual != expected:
            sanitizer_failures.append({"raw": raw, "expected": expected, "actual": actual})

    trunc = truncate_interrupted_speech("One two three four five six seven eight", 0.5)
    trunc_ok = trunc == "One two three four..."

    passed = not gate_failures and not sanitizer_failures and trunc_ok
    return {
        "passed": passed,
        "gate_cases_total": len(gate_cases),
        "gate_failures": gate_failures,
        "sanitizer_cases_total": len(sanitizer_cases),
        "sanitizer_failures": sanitizer_failures,
        "barge_in_truncation_ok": trunc_ok,
    }


def main() -> None:
    report = run_conversation_eval()
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
