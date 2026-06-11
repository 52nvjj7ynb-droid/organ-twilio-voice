# organ-twilio-voice — Contract

A pure decider that classifies the **caller's spoken intent** in the
voice-approvals flow (Stream 25). Given the speech transcript Twilio's
`<Gather input="speech">` captured, it returns which approvals action the
caller meant — approve / discard / skip / repeat / hangup — or `unknown`.

Extracted from discovery-engine `app/services/twilio_voice.py::parse_intent`
— the one side-effect-free decider in an otherwise impure Twilio-SDK wrapper.

## decide(state, context) → result

### INPUT `state`
| key | type | required | meaning |
|-----|------|----------|---------|
| `transcript` | `Str` | yes | raw speech transcript from the `<Gather>` callback. Lowercased + stripped before matching. Empty / null / non-string → `unknown`. |

### INPUT `context` (knobs — NOT wiring ports)
| key | meaning |
|-----|---------|
| `intents` | optional override of the intent→phrases grammar. Absent → the baked-in `_INTENTS` grammar (verbatim from the source). |

### OUTPUT `result`
```json
{
  "output": {
    "intent": "approve|discard|skip|repeat|hangup|unknown",
    "matched_phrase": "approve",
    "recognized": true
  },
  "rationale": "human-readable explanation",
  "self_metric": {
    "confidence": 1.0,
    "decision_path": "matched|no_match|empty_transcript|decision_error",
    "intent": "approve",
    "match_length": 7
  }
}
```

| output port | type | meaning |
|-------------|------|---------|
| `intent` | `Str` | classified intent (one of the grammar keys, or `unknown`) |
| `matched_phrase` | `Str` | the longest phrase that matched, or `null` |
| `recognized` | `Bool` | convenience: `intent != "unknown"` |

## Faithful semantics
- **Longest-phrase-match scoring.** Every grammar phrase that is a substring
  of the transcript competes; the *longest* match wins, regardless of grammar
  order. This is the source's exact bug-avoider: `"goodbye"` (hangup, 7 chars)
  beats `"go"` (approve, 2 chars) even though `"go"` is a substring.
- **Case-insensitive**, whitespace-trimmed.
- **Fail-safe to `unknown`** on empty / null / non-string / unmatched input —
  the same value the source returns. `decide()` never raises (errors fall
  through to `unknown` with `confidence=0.0`).

## Purity
All inputs via JSON. No Twilio SDK, no network, no env reads, no clock.
Deterministic. Stdlib-only.

## Ports
See `ports.json` (validated against the vendored `types.json` by
`check_ports.py` in CI). This organ introduces **no new type** — `Str` and
`Bool` already exist in the shared vocabulary.
