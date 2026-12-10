# Sprint 1 — Harness and inspector

Status: in progress, first opt-in development increment (2026-12-10).

## Scope and provenance

Based on Jarvis AI main 321bcdeb3cf28acc99a4178d8f1b4b72867cd30d and Reinsmith
6140be3fda66599d26a8a1a8d2048d9c6e1adbd7 (v0.0.13). Provider, native tool
registry and bounded agent loop patterns are adapted from Reinsmith. Both
repositories were verified public after the operator explicitly approved public
source visibility. This does not authorize publishing credentials, household
data, diagnostic payloads, databases or sensitive history. Sprint 0's recorded
private-repository assumption is superseded; its other open checks remain open.

- Separate opt-in entry point harness.sprint1:app; Railway's existing health-only
  harness.main entry point remains unchanged. No Pi or actual device access.
- Bearer-token protected API, public static login shell and liveness only.
  Token stays in browser memory; no authorization headers in traces.
- OpenAI-compatible SSE provider, five-step/twelve-tool bounded agent loop,
  typed read-only simulated diagnostic tools and explicit fault fixtures.
- Browser console, separate identity and operational prompt files, bounded
  in-memory metadata traces (20).

## Run locally on development PC

From repository root, with Python 3.11+ and requirements installed:

~~~sh
python -m pytest -q tests/test_sprint1.py tests/test_isolation_entrypoint.py
~~~

With an already running local OpenAI-compatible inference server, set its exact
model ID (from /v1/models). Do not bind this development console publicly.

~~~sh
export JARVIS_OPERATOR_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export JARVIS_INFERENCE_BASE_URL=http://127.0.0.1:8081/v1
export JARVIS_MODEL='YOUR_EXACT_MODEL_ID'
# Optional for protected inference:
# read -rs JARVIS_INFERENCE_API_KEY; export JARVIS_INFERENCE_API_KEY
printf 'Local operator token: %s\n' "$JARVIS_OPERATOR_TOKEN"
python -m uvicorn harness.sprint1:app --host 127.0.0.1 --port 8000
~~~

Open http://127.0.0.1:8000; paste token, select Check inference, choose timeout
and leave all tools enabled. Suggested first turn: "Investigate the simulated
camera failure. Inspect robot status, sensor health, and command trace, then
explain what is known and uncertain." Inspect the trace after the response.
Do not share the operator token or private outputs. The browser sends independent
single user turns, not persistent chat history.

## Verification and limitations

Six automated tests passed in local artifact environment on 2026-12-10
(FastAPI 0.128.2, httpx 0.28.1, Pydantic 2.13.5). Committed source blob hashes
were checked against the tested local files. No live inference, browser
execution, full inherited suite, Railway deployment or Pi test performed.
Tests use synthetic SSE; tool support must be verified with the actual model.
Timeout/unavailable/malformed fixtures represent simulated evidence, not a real
sensor timeout or invalid wire response. Provider HTTP failure and truncated SSE
are tested separately.

Remaining Sprint 1 work: redacted exact request/normalized response inspector,
inference and harness logs/readiness diagnostics, timestamps and latency metrics,
persistent PostgreSQL state/event storage, prompt profiles/context budgeting,
multi-turn chat, rate/request limits, cancellation and cloud hardening. The
single-worker local app is not a hardened public service. No physical connection
or motion is authorized. Sprint 0 remains open until operator verifies physical
isolation/rollback, backups, data hygiene and original-system separation.

Rollback: stop the optional process. No change to existing Railway entry point,
original Jarvis, Reinsmith, or Pi. No GPU rental needed.
