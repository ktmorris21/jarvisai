# Jarvis AI — Development roadmap

Approved project direction, 2026-12-10. See [ARCHITECTURE.md](ARCHITECTURE.md) for contracts and [AGENTS.md](AGENTS.md) for development rules. All sprints are planned unless explicitly marked complete with evidence. Sprint completion is demonstration-based, not calendar-based.

## Mission

Build an embodied AI agent on the existing Jarvis PiCar-X hardware. The model chooses what to observe, say, remember, investigate and do. The harness provides opportunities to reason, typed tools and memory; the Pi implements capabilities and independently enforces physical safety. Do not implement navigation, curiosity or behavioral planning on the model's behalf.

Voice interaction must precede locomotion. Self-diagnostics must be available early enough for Jarvis to help troubleshoot its own development, not added as a late polish feature.

## Milestones

| Sprint | Focus | Demonstration | Status |
| --- | --- | --- | --- |
| 0 | Isolation and baseline | New Pi clone and cloud environment isolated, motors disarmed | In progress |
| 1 | Harness and inspector | Browser chat, simulated tools and trace inspection | Complete (2026-12-10) |
| 2 | Runpod inference | Start, use, stop and restore model without re-downloading weights | Complete by operator acceptance (2026-12-10); full compute stop/billing check deferred |
| 3 | Body bridge and self-diagnostics | Jarvis diagnoses real Pi/bridge/ROS health and injected faults | Planned |
| 4 | Visual and spatial perception | Jarvis inspects real photographs and LiDAR maps | Planned |
| 5 | Self-hosted voice | Natural speech interaction and verbal troubleshooting, motors disarmed | Planned |
| 6 | Direct locomotion and safety | Supervised bounded movements and model-led recovery decisions | Planned |
| 7 | Persistent memory | Experience survives inference and harness restarts | Planned |
| 8 | Autonomous cognition | Model initiates activity or chooses to rest in authorized sessions | Planned |
| 9 | Embodied intelligence experiments | Repeatable model/prompt comparisons with physical observations | Planned |

### Sprint 0 — Project separation and baseline

Live progress and operator procedure: [Sprint 0 isolation runbook](docs/SPRINT_0.md).

- Confirm new repo, clone remote and current Pi commit; inspect dirty tree, installed service units, environment files, tokens and destinations without exposing credentials.
- Operator is linking a new Railway project. Establish distinct service, database, secrets, device identity and deployment target; never use the original project's database or credentials.
- Inspect inherited auto-start units and disable conflicting legacy voice, Nav2, frontier, executive/autonomy and drive services on the clone only. Preserve the existing mapping/perception baseline and map backups. Do not assume all units are present or running.
- Audit tracked runtime artifacts (including jarvis.db and bytecode), sensitive history and .gitignore. Repository is public by operator decision; credentials, private runtime data and sensitive history must be protected. Do not silently rewrite history or delete the only copy of a map/database.
- Establish test baseline, deployment/rollback instructions and a physically disarmed starting state. Keep the old application isolated until a new harness entry point is ready.
- This documentation commit is not a completed isolation or deployment.

**Exit:** Operator verifies the original project is unaffected, new Pi and Railway configuration cannot address original infrastructure, no legacy actuator service is competing for motors, and safe rollback is available.

### Sprint 1 — Harness and inspector

Development evidence and local procedure: [Sprint 1 runbook](docs/SPRINT_1.md).

- Adapt Reinsmith's Python/FastAPI provider interface, OpenAI-compatible streaming, agent/tool loop, schemas, template configuration, telemetry and inspector. Do not transplant its loopback-only launcher or unauthenticated UI to the public cloud.
- Externalize identity, operational prompts, model ID, endpoint, sampling settings and context budget; support model/prompt swapping. Begin with a simulated body adapter and local or remote inference.
- Implement authenticated operator console, tool enablement, correlation IDs, timestamps, structured results and bounded execution; inspect exact requests, normalized model/tool responses and latencies (redacted and retention-limited).
- Establish diagnostic interface from day one: harness health, inference readiness, recent tool calls, errors, application logs and session state. Provide read-only mock diagnostic tools and fault injection for timeout, unavailable provider and malformed result.
- Establish persistence interface and minimal state/event storage early; full memory semantics are Sprint 7.

**Exit:** Model uses multiple simulated tools, accurately diagnoses a simulated failure using evidence, and operator can trace the same interaction. Unit tests cover tool validation, failure reporting and access restrictions.

### Sprint 2 — Cloud inference and lifecycle

- Target Qwen4-35B-A3B, subject to verifying exact checkpoint, license, vision/tool-call support and inference engine compatibility. Operator selected llama.cpp exclusively for Sprint 2; text, tool calls and synthetic vision validated. Physical image workloads remain Sprint 4.
- Use Runpod GPU pods with reproducible configuration, authenticated inference, persistent model storage and explicit operator start/stop. Candidate sizes/quantizations are not commitments; choose using measured memory, latency and cost.
- Record provider status, startup/load failures, time to first token, token rate, GPU memory where exposed and estimated session cost. Harness remains usable with model offline; stop does not discard memory or authorize a new rental.
- Protect credentials, transport and administrative endpoints; do not expose an unrestricted inference or pod-management API to the model.

**Exit:** Operator accepted Sprint 2 complete on 2026-12-10. See [Sprint 2 runbook](docs/SPRINT_2.md). Cloud chat, tool execution, persistent profiles, memory tools and database administration demonstrated; container replacement recovery and ingress outage validated. Full compute stop/billing cessation and cold reprovision remain deferred.

### Sprint 3 — Body bridge and self-diagnostics

- Adapt outbound authenticated Pi-to-Railway WebSocket transport with capability discovery, heartbeats, reconnects, expiring commands, deduplication, correlated results and explicit offline status.
- Introduce platform adapter and simulator. Start read-only/disarmed; expose battery, CPU/RAM/disk/temperature, boot ID, uptime, network status, hardware identity, camera/audio/LiDAR health.
- Build broad read-only diagnostic access across Pi processes, systemd service units, Linux journal/kernel logs, bridge logs, ROS graph/topics/TF/scan freshness, sensor health and cloud/harness/inference diagnostics. See architecture for exact boundaries and candidate tools.
- Return structured service state, exit codes, restart counts, resource metrics, timestamps and bounded log excerpts, not just online/offline flags. Correlate failure evidence with command IDs. Report missing permissions, stale data or unreachable services accurately.
- Test stopped service, stale scans, disconnected bridge, crashed worker and simulated command failure; intentionally inject faults only in authorized test environments, with motors disarmed.
- Keep diagnostic readers independent of the subsystem being inspected where feasible; harness retains last-known evidence if Pi disconnects.

**Exit:** Asked why a real or injected operation failed, Jarvis independently calls relevant tools, cites observations, distinguishes confirmed cause from hypothesis, and suggests the next check without operator manually collecting logs. It must not claim current Pi status when disconnected. Validate bounds/redaction and read-only permissions.

### Sprint 4 — Visual and spatial perception

- Reuse existing camera worker and pan/tilt hardware; verify current worker build, latency, calibration and service state.
- Return fresh actual image data directly to a vision-capable primary model when supported; otherwise use an explicit replaceable perception adapter with its limitations identified.
- Retain ROS 2 Jazzy LiDAR drivers, TF, RF2O odometry and SLAM Toolbox. Render robot-centered local scan/occupancy views and global maps with scale, orientation, pose, age and unknown regions. Supply compact footprint-relative numerical clearances and confidence as complementary evidence.
- Protect existing map/pose-graph backups; verify restore and pose freshness. Extend ROS diagnostic tools for missing publishers, stale scans, transforms, localization/mapping failures.
- No Nav2 planning, route selection or autonomous movement.

**Exit:** While stationary, Jarvis takes and reasons over photographs and map views, compares them with numerical evidence, and diagnoses an unavailable camera or map using its own tools.

### Sprint 5 — Self-hosted voice (before locomotion)

- Reuse Pi audio capture/playback, wake word and VAD where appropriate; no TTS synthesis on Pi.
- Host STT and TTS on controlled infrastructure (Runpod or another operator-controlled service); no third-party speech/inference API. Candidate engines: Faster Whisper and Kokoro; benchmark and choose based on quality, streaming and latency.
- Stream captured audio and first speakable response chunks, keep models warm during authorized sessions, handle echo/feedback, cancellation, playback errors and bounded listening. Support model-initiated speak/listen, wake-word interaction and explicit microphone indication.
- Instrument capture, VAD, upload, transcription, inference, synthesis, first playback and cancellation; expose voice service status and logs through diagnostics.
- Aspirational simple-turn target: ~2 seconds from end of user speech to first audio, not a guaranteed latency. Report median and tail latency, warm/cold starts and tool-heavy turns.

**Exit:** Operator can verbally converse with Jarvis and ask it to diagnose its own Pi/bridge/ROS/voice problems. No locomotion required; motors remain disarmed. No external AI speech API or Pi-local TTS.

### Sprint 6 — Direct locomotion and independent safeguards

- Native PiCar Python motor/steering adapter preferred over ROS locomotion. Retire Nav2/legacy drive ownership for this fork; ROS remains for perception and optional pose feedback.
- Implement bounded forward/reverse and turning arcs, stop, calibrated motion, measured/estimated results. PiCar-X cannot rotate in place and lacks wheel encoders; report uncertainty.
- Local non-model safety gate evaluates footprint/swept path, sensor coverage, fresh readings, stopping distance and speed. Provisional 6-inch (0.1524 m) minimum from physical footprint, validated with stopping margin; no blind-zone assumptions. Reject unsafe/unknown motion; stop immediately on faults, stale input, disconnect, expiry or watchdog.
- Independent physical cutoff, explicit local/operator arming, exclusive motor ownership, safe startup and no auto-resume. Test wheels raised/disarmed, then low-speed supervised obstacle tests away from people, pets and stairs. No unsupervised operation implied.
- Motion returns command ID, requested/achieved movement, reason code, sensor/pose age and safety evidence; logs accessible by command ID. Model can diagnose failure verbally using Sprint 3/5 tools. Safety gate never picks a detour or recovery behavior.

**Exit:** Jarvis verbally discusses and executes bounded supervised motion, identifies a blocked or failed command from real diagnostics, and chooses its next permitted action. Verify stop behavior and fault tests physically before expanding operation.

### Sprint 7 — Persistent model-managed memory

- Extend the basic model-managed memory_list/get/set/delete already delivered in Sprint 2 (PostgreSQL, bounded JSON, timestamps and revisions) with namespaces, search and richer event-history tools.
- Distinguish working state, observations/episodic and semantic memory, conversation and objective telemetry/audit. Model can curate its own state but not edit authoritative logs or safety rules.
- Include observation time, update time, provenance, confidence where appropriate, and freshness/decay semantics. Avoid automatically treating old physical observations as present facts. Keep media and sensitive records limited and retention-controlled.
- Preserve data across pod/harness restarts, independent of inference provider.

**Exit:** Jarvis learns something through physical observation and recalls/applies it after complete inference shutdown and harness restart; stale observations are identified and rechecked.

### Sprint 8 — Autonomous cognition

- Minimal event/timer-driven opportunities to reason; model chooses goals, tool calls, attention, wait duration and subscriptions within operator-configured limits.
- Candidate tools: wait, set_goal, list_goals, complete_goal, subscribe_to_event. No scripted curiosity, frontier exploration, route planner or deterministic behavior engine.
- Bound inference/tool loops, concurrency, sessions, cost, time and event rate; permit pause/cancel and human override. No compute purchases, self-deployment, modification of safeguards or unsupervised physical operation.
- Do not stream every sensor sample into context or persist all media; on-demand observations and bounded events are preferred.

**Exit:** In a supervised authorized session without an immediate task, model chooses to observe, speak, move within approved limits, remember or rest; operator can stop the session immediately.

### Sprint 9 — Embodied intelligence experiments

- Evaluate unfamiliar room, novel object, moved furniture, obstructed route, object finding, memory recall, free time, speech during exploration and restart continuity.
- Compare models under identical prompts and prompts under identical model/hardware conditions. Preserve repeatable setups, selected observations, tool outcomes, failures, latency and cost.
- Record limitations and counterexamples, not only successes. Treat apparent agency as observed behavior, not evidence of consciousness.
- Keep household audio/images/logs private, access-controlled and retention-limited.

**Exit:** Repeatable experimental report documents capabilities, failures, safety boundaries, performance and costs; future platform can be substituted without changing model-facing tool semantics.

## Development practice

Work incrementally; update status only after evidence. For each sprint record commits, tests, runtime verification, operator demonstrations, open risks and rollback. Next: Sprint 3 planning and read-only body bridge work, with unresolved Sprint 0 isolation/safety gates verified before connecting physical hardware. Complete full compute lifecycle validation when the operator is ready to stop the GPU.
