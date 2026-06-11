# organ-twilio-voice

A single-purpose, pure **decider** organ extracted from discovery-engine's
`app/services/twilio_voice.py`. It answers one question:

> Given what the caller said into the voice-approvals line, which approvals
> action did they mean?

`decide(state, context)` takes a speech `transcript` and returns the
classified `intent` — `approve` / `discard` / `skip` / `repeat` / `hangup`,
or `unknown` — using the same longest-phrase-match grammar the source uses.
The route handler downstream maps the intent onto the action on the pending
approval; the organ itself touches nothing.

## Why only `parse_intent`?

`twilio_voice.py` is a multi-concern SDK wrapper. Its other functions are the
**spine's** job, not a pure decision:

- `send_message` / `initiate_approvals_call` — Twilio REST API calls (network)
- `build_intro_twiml` / `build_approval_twiml` / `build_done_twiml` — TwiML XML rendering (presentation, imports the SDK)
- `verify_request` — HMAC signature validation against the auth token (security side-effect)
- `is_configured` — reads `TWILIO_*` env vars

The only side-effect-free decision — the module's pure core — is
`parse_intent`. That is this organ.

## Run it

```bash
echo '{"state":{"transcript":"ok goodbye"}}' | python3 organ.py
# -> intent: hangup  (longest match "goodbye" beats "go")

ORGAN_INPUT=samples/approve.json python3 organ.py
```

## Ports (the connection standard)

`ports.json` is the typed manifest — the Lego stud (see `CONNECTORS.md` in the
orchestrator). `decide` reads `state["transcript"]` (input) and writes
`intent` / `matched_phrase` / `recognized` under `output`. Each `type` is a
name from the shared vocabulary `types.json`. This organ proposes **no new
type** (`Str`, `Bool` already exist).

`check_ports.py` (run in CI by `.github/workflows/conformance.yml`) asserts:
1. `ports.json` parses and is structurally valid,
2. every referenced type exists in `types.json`,
3. `decide` reads each declared input name under `state` (and required inputs
   appear in a sample),
4. `decide` writes each declared output name under `output` (shadow-run on
   every sample).

## Tests

```bash
python3 -m pytest -v        # test_organ.py (behaviour) + test_ports.py (manifest)
python3 check_ports.py      # standalone port-manifest conformance
```
