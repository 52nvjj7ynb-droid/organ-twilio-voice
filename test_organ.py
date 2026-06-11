"""Behavioural tests for the twilio-voice organ's pure decider.

Pins parse_intent's faithful semantics: longest-phrase-match scoring (the
"goodbye" vs "go" tiebreak), case-insensitivity, the empty/unmatched
fail-safe to 'unknown', the context['intents'] override, and that decide()
never raises.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import organ

ROOT = Path(__file__).parent


def _intent(transcript, context=None):
    return organ.decide({"transcript": transcript}, context)["output"]["intent"]


def test_basic_intents():
    assert _intent("approve") == "approve"
    assert _intent("yes") == "approve"
    assert _intent("go") == "approve"
    assert _intent("discard") == "discard"
    assert _intent("no") == "discard"
    assert _intent("skip") == "skip"
    assert _intent("repeat") == "repeat"
    assert _intent("hang up now") == "hangup"


def test_longest_phrase_match_tiebreak():
    """'goodbye' (hangup, 7 chars) must beat 'go' (approve, 2 chars) even
    though 'go' is a substring — the source's exact bug-avoider."""
    out = organ.decide({"transcript": "ok goodbye"}, None)["output"]
    assert out["intent"] == "hangup"
    assert out["matched_phrase"] == "goodbye"
    assert out["recognized"] is True


def test_case_insensitive():
    assert _intent("APPROVE IT") == "approve"
    assert _intent("  Discard  ") == "discard"


def test_empty_and_unmatched_failsafe():
    assert _intent("") == "unknown"
    assert _intent("the weather is lovely today") == "unknown"
    out = organ.decide({"transcript": ""}, None)["output"]
    assert out["matched_phrase"] is None
    assert out["recognized"] is False


def test_none_and_non_string_transcript():
    assert organ.decide({"transcript": None}, None)["output"]["intent"] == "unknown"
    assert organ.decide({"transcript": 42}, None)["output"]["intent"] == "unknown"
    assert organ.decide({}, None)["output"]["intent"] == "unknown"


def test_never_raises_on_garbage_state():
    # decide must be fail-safe, never raise
    for bad in (None, [], "string", 0, {"transcript": []}):
        res = organ.decide(bad, None)
        assert res["output"]["intent"] == "unknown"


def test_context_intents_override():
    grammar = {"affirm": ["aye", "roger"], "deny": ["nay"]}
    assert _intent("aye captain", {"intents": grammar}) == "affirm"
    assert _intent("nay", {"intents": grammar}) == "deny"
    # baked-in words no longer match under the override
    assert _intent("approve", {"intents": grammar}) == "unknown"


def test_malformed_context_intents_falls_back():
    # garbage intents override falls back to baked-in grammar
    assert _intent("approve", {"intents": "not a dict"}) == "approve"
    assert _intent("approve", {"intents": {}}) == "approve"


def test_output_shape_complete():
    res = organ.decide({"transcript": "approve"}, None)
    assert set(res["output"].keys()) == {"intent", "matched_phrase", "recognized"}
    assert set(res.keys()) == {"output", "rationale", "self_metric"}
    sm = res["self_metric"]
    assert sm["intent"] == "approve"
    assert sm["match_length"] == len("approve")
    assert 0.0 <= sm["confidence"] <= 1.0


def test_main_cli_runs_on_samples():
    for s in sorted((ROOT / "samples").glob("*.json")):
        env = dict(os.environ, ORGAN_INPUT=str(s))
        proc = subprocess.run(
            [sys.executable, str(ROOT / "organ.py")],
            env=env,
            capture_output=True, text=True,
        )
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert "intent" in out["output"]
