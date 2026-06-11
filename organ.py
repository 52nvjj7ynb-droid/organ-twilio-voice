#!/usr/bin/env python3
"""
Twilio Voice Organ — extracted decision logic from discovery-engine.

A pure decider that classifies the **caller's spoken intent** in the
voice-approvals flow: given the speech transcript Twilio's ``<Gather>``
captured, which approvals action did the caller mean — approve / discard /
skip / repeat / hangup — or was it unrecognised? "Say approve, discard, or
skip."

This is the pure core of discovery-engine's
``app/services/twilio_voice.py`` (``parse_intent`` — the one
side-effect-free decider in an otherwise impure SDK-wrapper module). The
module's other functions are the spine's job, not the organ's:

  * ``send_message`` / ``initiate_approvals_call`` — call the Twilio REST
    API (network I/O, credentials, fail-open on a missing SDK),
  * ``build_intro_twiml`` / ``build_approval_twiml`` / ``build_done_twiml``
    — render TwiML XML (presentation, imports the Twilio SDK),
  * ``verify_request`` — HMAC signature validation against the auth token
    (security side-effect, reads env),
  * ``is_configured`` — reads the ``TWILIO_*`` env vars.

The organ keeps only the decision: **transcript → intent**. The route
handler downstream maps the returned ``intent`` onto the actual action on
the pending approval (the organ never touches an approval row).

The source's one subtlety is reproduced faithfully — **longest-phrase-match
scoring**. The intent grammar is scanned for every phrase that is a
substring of the (lowercased, stripped) transcript, and the *longest*
matching phrase wins. This is exactly why the source avoids the bug where
``"go"`` (approve) eats ``"goodbye"`` (hangup): ``"goodbye"`` is the longer
match, so hangup wins regardless of dict iteration order.

Contract (see CONTRACT.md):
  INPUT state: {
    "transcript": "approve" | "say discard please" | "" | null
                  # the raw speech transcript from Twilio's <Gather input=
                  # "speech">. Lowercased + stripped before matching.
  }

  INPUT context (all optional — organ works with context absent): {
    "intents": {                  # OPTIONAL override of the intent grammar.
      "approve": ["approve", "yes", ...],   # When absent, the baked-in
      "discard": ["discard", "no", ...],    # _INTENTS grammar (verbatim from
      ...                                   # the source) is used. A config
    }                                       # knob, not a wiring port.
  }

  OUTPUT: {
    "output": {
      "intent": str,               # approve|discard|skip|repeat|hangup|unknown
      "matched_phrase": str | null,# the longest phrase that matched, or null
      "recognized": bool           # convenience: intent != "unknown"
    },
    "rationale": str,
    "self_metric": {
      "confidence": float,
      "decision_path": str,
      "intent": str,
      "match_length": int
    }
  }

The organ is pure: all inputs via JSON, no SDK/network/env/clock calls,
deterministic, fail-safe to ``intent="unknown"`` (the same value the source
returns for an empty / unmatched transcript) on malformed or empty
``state`` — it never raises. Stdlib-only.
"""
from __future__ import annotations

import json
import os
import sys

# The intent grammar, verbatim from discovery-engine's twilio_voice._INTENTS.
# Order is irrelevant to the result — longest-phrase-match decides — but kept
# in source order for readability. Overridable via context["intents"].
_INTENTS = {
    "approve": ("approve", "yes", "send", "go", "do it", "ship it"),
    "discard": ("discard", "reject", "no", "trash", "delete"),
    "skip": ("skip", "next", "later", "pass"),
    "repeat": ("repeat", "again", "what", "sorry"),
    "hangup": ("hang up", "goodbye", "bye", "stop"),
}

# The value the source returns when nothing matches / transcript is empty.
_UNKNOWN = "unknown"


def _coerce_intents(value) -> dict[str, tuple[str, ...]]:
    """Coerce a context['intents'] override to {intent: (phrase, ...)} or fall
    back to the baked-in grammar on anything malformed. Phrases are lowercased
    to match the case-insensitive comparison the source does on the transcript.
    """
    if not isinstance(value, dict) or not value:
        return _INTENTS
    out: dict[str, tuple[str, ...]] = {}
    for intent, phrases in value.items():
        if not isinstance(intent, str):
            continue
        if isinstance(phrases, (list, tuple)):
            cleaned = tuple(
                p.lower().strip() for p in phrases if isinstance(p, str) and p.strip()
            )
            if cleaned:
                out[intent] = cleaned
    return out or _INTENTS


def decide(state: dict, context: dict | None = None) -> dict:
    """Classify the caller's spoken intent from the handed-in transcript.

    Pure, deterministic, fail-safe to ``intent="unknown"`` (never raises)."""
    context = context or {}

    try:
        intents = _coerce_intents(context.get("intents"))

        transcript = state.get("transcript") if isinstance(state, dict) else None
        if not transcript or not isinstance(transcript, str):
            return _unknown(
                "Empty or non-string transcript — nothing to classify; "
                "returning 'unknown' (the source's empty-transcript guard).",
                "empty_transcript",
            )

        text = transcript.lower().strip()
        if not text:
            return _unknown(
                "Transcript is whitespace-only after stripping — returning "
                "'unknown'.",
                "empty_transcript",
            )

        # Longest-phrase-match scoring — verbatim semantics of the source. Every
        # phrase that is a substring wins iff it is strictly longer than the best
        # so far, so the longest match decides regardless of grammar order. This
        # is why "goodbye" (hangup) is not eaten by "go" (approve).
        best_intent = _UNKNOWN
        best_phrase: str | None = None
        best_len = 0
        for intent, phrases in intents.items():
            for phrase in phrases:
                if phrase in text and len(phrase) > best_len:
                    best_intent = intent
                    best_phrase = phrase
                    best_len = len(phrase)

        recognized = best_intent != _UNKNOWN
        if recognized:
            decision_path = "matched"
            confidence = 1.0
            rationale = (
                f"Caller intent classified as '{best_intent}' on the longest "
                f"matching phrase '{best_phrase}' ({best_len} chars) in the "
                f"transcript '{text}'."
            )
        else:
            decision_path = "no_match"
            confidence = 1.0
            rationale = (
                f"No grammar phrase matched the transcript '{text}' — returning "
                "'unknown' (the voice flow will re-prompt / repeat)."
            )

        return {
            "output": {
                "intent": best_intent,
                "matched_phrase": best_phrase,
                "recognized": recognized,
            },
            "rationale": rationale,
            "self_metric": {
                "confidence": confidence,
                "decision_path": decision_path,
                "intent": best_intent,
                "match_length": best_len,
            },
        }
    except Exception as e:  # noqa: BLE001 — fail-safe to the source's 'unknown'
        return _unknown(
            f"Organ error ({e}) — failing safe to 'unknown'.",
            "decision_error",
            confidence=0.0,
        )


def _unknown(rationale: str, decision_path: str, *, confidence: float = 1.0) -> dict:
    """The unrecognised-intent result: ``intent='unknown'``, no matched phrase.
    Mirrors the source's return value for empty / unmatched transcripts."""
    return {
        "output": {
            "intent": _UNKNOWN,
            "matched_phrase": None,
            "recognized": False,
        },
        "rationale": rationale,
        "self_metric": {
            "confidence": confidence,
            "decision_path": decision_path,
            "intent": _UNKNOWN,
            "match_length": 0,
        },
    }


def main() -> int:
    path = os.environ.get("ORGAN_INPUT")
    raw = open(path).read() if path else sys.stdin.read()
    try:
        payload = json.loads(raw)
        state = payload["state"]
    except Exception as e:
        print(json.dumps({"error": f"invalid input: {e}"}), file=sys.stderr)
        return 1
    print(json.dumps(decide(state, payload.get("context")), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
