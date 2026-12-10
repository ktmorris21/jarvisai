# Sprint 1 — Harness and inspector

Status: complete — local harness and private PostgreSQL adapter demonstrated (2026-12-10).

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
  in-memory traces (20), optional redacted content snapshots.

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
python -m uvicorn harness.sprint1:app --host 127.0.0.1 --port 8001
~~~

Open http://127.0.0.1:8001; paste token, select Check inference, choose timeout
and leave all tools enabled. Suggested first turn: "Investigate the simulated
camera failure. Inspect robot status, sensor health, and command trace, then
explain what is known and uncertain." Inspect the trace after the response.
Do not share the operator token or private outputs. The latest increment retains up to eight complete native user/assistant/tool exchanges in server memory, subject to a 48 KB serialized context limit. New chat/reload starts a new conversation; the independent simulator and its event database remain. See continuity increment below. This is not durable model memory or token-aware context budgeting.

## Verification and limitations

Six automated tests passed in local artifact environment on 2026-12-10
(FastAPI 0.128.2, httpx 0.28.1, Pydantic 2.13.5). Committed source blob hashes
were checked against the tested local files. At this initial increment, no live inference, browser execution, full inherited suite, Railway deployment or Pi test had been performed. See the operator evidence below.
Tests use synthetic SSE; tool support must be verified with the actual model.
Timeout/unavailable/malformed fixtures represent simulated evidence, not a real
sensor timeout or invalid wire response. Provider HTTP failure and truncated SSE
are tested separately.

Remaining Sprint 1 work: live verification of the new console/inspector and fault cases,
full inference and harness logs/readiness diagnostics, persistent PostgreSQL state/event storage,
prompt profiles/token-aware context budgeting, request/rate limits, cancellation verification
and cloud hardening. The
single-worker local app is not a hardened public service. No physical connection
or motion is authorized. Sprint 0 remains open until operator verifies physical
isolation/rollback, backups, data hygiene and original-system separation.

Rollback: stop the optional process. No change to existing Railway entry point,
original Jarvis, Reinsmith, or Pi. No GPU rental needed.


## Operator-demonstrated baseline — 2026-12-10

LMDE desktop, Python 3.13: 7 tests passed (6 Sprint 1 plus isolation test),
one non-blocking Starlette TestClient deprecation warning. Reinsmith UI on 8000,
llama.cpp on 8081, Jarvis on 8001. Qwen3.6-35B-A3B-UD-Q4_K_M GGUF,
configured context 16384. Live camera timeout investigation completed at
17:56 UTC using the unprescribed prompt asking Jarvis to investigate its
camera. Model chose sensor health, robot status, harness status and recent
events, then obtained command trace by discovered ID before explaining
the timeout. It correctly identified simulated/disarmed operation and lack
of fresh sensor data, but speculated about additional causes despite the
known injected fixture. Trace: 3 inference steps (3.485, 4.530, 7.599 s),
5 tools (0.15 ms reported total), overall 15.614 s. These are observed
harness timings, not pure GPU compute. No physical hardware accessed.
No model support beyond this tested configuration is implied.

## Inspector and transcript increment

- Three-column responsive console with safe subset of Markdown (headings,
  emphasis, code, lists; no executable HTML), collapsible tools, per-step
  inspector, run selection and clear-completed controls.
- Tool execution status distinct from observed sensor/operation status;
  retain simulator command IDs, timestamps, reason codes.
- Provider-reported usage and native llama.cpp timing fields normalized without
  inventing unavailable token counts or rates. First output includes tool
  fragments or reasoning arrival; first answer excludes them. No raw reasoning
  text retained in inspector. Timing is backend-observed.
- Metadata capture default; optional per-turn redacted structured request and
  normalized response snapshots (not a raw SSE recording), at most 96 KiB
  per snapshot. Known configured secrets and common credential patterns are
  redacted, but arbitrary sensitive text cannot be reliably identified. Use
  only non-sensitive prompts. No headers, raw reasoning or disk trace storage.
  Up to 20 runs; completed runs expire after 30 minutes on next access, or
  clear manually. Restart clears all traces.
- Browser context holds successful final answers and user messages only.
  Prior tool history is not replayed across turns; failed/interrupted turns
  remain visible but are not sent. A fresh simulated instance is created each
  turn. Context byte budget is not a guaranteed model token limit.
- 10 Sprint 1 backend regression tests passed in isolated local artifact
  environment (FastAPI 0.128.2, httpx 0.28.1, Pydantic 2.13.5). Tested backend,
  provider, inspector, prompt and test source blob hashes matched the committed
  versions. Browser rendering and live model behavior of this increment remain
  operator verification items; prior 7-test result belongs to the initial
  increment. No deployment, Pi or physical safety changes.

Update locally: stop only Jarvis (Ctrl+C), fast-forward the existing
sprint-1-harness checkout, run the regression suite, then restart the same
Uvicorn command on port 8001. Reinsmith and its llama.cpp process remain
running. Existing shell exports survive stopping Uvicorn.


## Continuity increment — 2026-12-10

Operator independently reported 11/11 tests passing (10 Sprint 1 and one
isolation test), the redesigned console working and captured request inspection
working. A two-turn camera investigation showed a real defect: the first answer
did not include the command ID, and the second turn called get_recent_events
against a newly created simulator. The captured second request contained the
previous user and final assistant messages but no previous tool evidence.
Historical recall was therefore not demonstrated.

Implemented changes:
- One simulator per running harness, restoring its latest fixture from its
  own event store at startup. Fault changes are operator-selected in the chat
  request; no new probe is fabricated for an unchanged fixture. New chat
  does not reset the body. The first startup of an empty store creates an
  initial healthy simulated camera probe.
- Native tool call/result pairs from successful complete turns are retained
  together by the server, rather than trusted from the browser. Prior raw
  reasoning fields are omitted; reasoning needed for a current inference
  loop remains transient. Up to 8 whole turns, 48 KB serialized context,
  20 conversations, 30-minute idle expiry on access. Oversized turns clear
  context with explicit notice. Existing legacy user/assistant-only request
  history is accepted only for new conversations; no injected tool roles.
  No context survives harness restart. A model may still need provider-specific
  tool-history compatibility verification. This is a byte limit, not a token limit.
- EventStore interface and SQLite/PostgreSQL adapters with fixed queries.
  Local SQLite default: ~/.local/share/jarvisai/simulator-v1.sqlite3 (or
  XDG_DATA_HOME/jarvisai/simulator-v1.sqlite3); override with JARVIS_SIM_EVENT_DB.
  Restrictive file permissions; separate from inherited jarvis.db. Retain
  latest 1000 simulated probe events; recent tool returns at most 20,
  historical command lookup by ID works until retention eviction. Only
  structured fixture data is durable, no conversation text or raw reasoning.
  Ordering is by UTC timestamp and command ID; clock discontinuities remain
  a limitation. Do not treat synthetic sensor health as physical telemetry.
- Optional PostgreSQL adapter: explicit JARVIS_SIM_DATABASE_URL and
  psycopg[binary] dependency, separate database/credentials and dedicated
  jarvis_sim_events_v1 table. Never use the original Jarvis database.
  No PostgreSQL server provisioned or integration-tested; do not configure it
  until separate database identity and connectivity are verified. Single-worker
  development app only; synchronous DB access is bounded but needs further
  cloud/concurrency work. Full model-managed durable memory remains Sprint 7.
- 13 Sprint 1 regression tests passed locally in the artifact environment.
  Backend, simulator, event store, conversation module, provider, inspector,
  operations prompt and tests were matched to committed source by Git blob SHA.
  Includes native historical evidence, unchanged command ID across turns,
  independent new chat, SQLite restart restoration and retention eviction.
  Browser and live-model behavior for the continuity increment still require
  operator demonstration. Expected desktop total: 14 including isolation.
- Test next: repeat the two-turn camera diagnosis and inspect previous native
  tool message in the second request. Then change the fault and ask for the
  original command trace by ID; later repeat the historical lookup after
  restarting only Jarvis. Leave the Pi and Railway health-only startup untouched.

Rollback: stop the desktop Jarvis process and use the previous Sprint 1 commit
6bf6ed4 if needed. Preserve the local simulator database; no migration of
legacy Jarvis data or destructive action was performed.


## Closeout — 2026-12-10

Operator verified 14/14 local regression tests (including isolation), and live
Qwen3.6/llama.cpp experiments: native tool evidence retained across turns,
exact historical command ID recalled without fresh calls, healthy → timeout →
healthy timeline reconstructed after operator fault changes, and historical
events retrieved in a fresh conversation after restarting the harness. The
model occasionally over-attributed recovery to automatic checks; actual cause
was the operator clearing the fixture. Additional simulator scenarios deferred
by operator; revisit on real hardware as needed.

Railway: dedicated standalone PostgreSQL 18.7, database jarvisai, 5 GB volume,
no public TCP proxy, engine queried successfully. New service belongs only to
Jarvis AI; original Jarvis unchanged. JARVIS_SIM_DATABASE_URL references the
new Postgres service; redeploy skipped and live harness remains health-only.
Postgres adapter now checks configured and actual database name before schema
creation. Operator approved the private one-shot adapter check; it passed.
It uses the exact committed adapter, verifies source hash, requires private
Railway hostname and TLS, initializes one normal simulator baseline event if
empty, checks readback after reconnection, and exits without restart. Local
SQLite records are not migrated. Railway deployment 1dac4955-88b7-4a90-9f99-3c9e8e14f997 logged PASS at 20:01:08 UTC and stopped normally. Database statistics independently confirmed one persisted row and two indexes on jarvis_sim_events_v1. The health-only app remains unchanged; the complete cloud inference harness is not deployed.

Security review (local development scope): authenticated API, fixed tool
registry with validated schemas, no arbitrary shell/SQL/device access, bounded
tool loop and context, no disk transcript/raw reasoning, opt-in redacted
inspector, separate simulator database, no physical connection or arming.
These are code review and regression/live evidence, not a penetration test.
Before exposing the Sprint 1 app publicly: enforce ingress request/rate limits,
separate operator sessions/roles as needed, protect credentials and sensitive
content, verify cancellation and database privileges/backup policy. Redaction
is best-effort, not a guarantee; private TLS does not independently verify a
self-signed server certificate. Single-worker/synchronous DB design remains a
development constraint. Sprint 0's legacy tracked-data/history review and
physical isolation/rollback remain open. Do not expose or activate body control.

Sprint 1 exit demonstrated and closed. Sprint 2 can begin on the development branch; Sprint 0 outstanding safeguards still gate physical integration. The stopped one-shot service can be removed after review; it has no volume or public domain.
