# Jarvis AI — Target architecture

Approved direction, 2026-12-10. This is the target architecture, not a claim about the current inherited implementation. See [ROADMAP.md](ROADMAP.md).

## 1. Principle

Program capabilities, not behavior. The main model decides what to do with observations, memories and tools. The harness schedules opportunities, executes validated calls and records outcomes. The body translates platform-neutral commands and enforces deterministic, independent safety. ROS is perception infrastructure, not a navigator. There is one Jarvis identity regardless of model, client or physical platform.

## 2. Deployment and trust boundaries

```text
Operator browser / developer console
        | authenticated HTTPS
Railway: FastAPI harness + agent loop + tool registry + inspector
        | PostgreSQL (separate persistent DB)
        | authenticated inference APIs -> Runpod: main model, STT, TTS
        | outbound-from-Pi authenticated WSS (bidirectional)
Raspberry Pi: body bridge + platform adapter + local diagnostics
        | camera / head / audio / system telemetry
        | ROS 2 LiDAR + RF2O + SLAM / map rendering
        | independent local safety gate -> native PiCar motor driver
```

Railway owns persistent state, configured model/prompt profiles, events, tool routing, session limits and debugging. Runpod owns inference compute only; model weights persist independently of rentals. Pi initiates outbound connection; no public inbound Pi port required. Operator alone controls rental lifecycle, arming, shutdown and deployment. Inference downtime must not disable the local stop mechanism or erase memory.

Use distinct credentials, device IDs and database from original Jarvis. Authenticate operator UI/API, bridge and inference separately; authorize per capability and apply time/rate/size limits. No credentials or private sensor data in Git. Cloud debug UI is not Reinsmith's local unauthenticated console.

## 3. Reuse and migration

- Existing Jarvis: adapt WebSocket/command bus, Railway packaging, PostgreSQL persistence, native camera worker, Pi audio, hardware utilities, ROS mapping and service diagnostics.
- Reinsmith: adapt provider interface, streaming/tool loop, registry, prompt/template configuration, inspector, telemetry and persistent JSON state interface. Replace local-only launcher with operator-controlled remote lifecycle; adapt SQLite state to PostgreSQL. Verify actual code and model support before assuming portability.
- Retire from active Jarvis AI path: legacy deterministic executive/attention as behavior selector, frontier exploration, Nav2 planning/FollowPath, competing ROS drive controllers, external Agents SDK/AI API dependency and legacy TTS path. Preserve historical code until replacement is verified. Never let two services own motors or audio capture.
- Desired modules: harness/{agent,providers,tools,cognition,memory,voice,inspector}; body/{bridge,platforms,safety,perception,audio,telemetry}; frontend; prompts; deploy; tests; docs. Existing paths are retained during incremental migration; this is not an instruction to mass-move files.

## 4. Model/harness contract

Provider abstraction supports text, tool calls, streaming and image inputs where the actual model/runtime permits. Initial target Qwen4-35B-A3B; exact checkpoint, quantization, vision adapter, API support, GPU and runtime must be verified. Choose llama.cpp or vLLM by benchmark and compatibility, not assumption. Separate prompt files for identity and operational instructions; configuration profiles should record model, provider, context size, sampling, reasoning settings, prompt version and enabled tools. Swapping models must not change physical safety.

Tool schemas are typed and capability-discovered. Validate arguments, permissions and limits before dispatch. A tool result is evidence, not trusted instructions. No fabricated successful responses. Use timeouts, bounded loops, cancellation, event rate control and concurrency limits. Permit explicit idle/wait; no task planner deciding on behalf of model. Autonomy only within an operator-authorized session and budget.

Inspector correlates request, response, tool calls, outcomes, timing, token metrics and error chain. Redact secrets, limit payload sizes and retention, protect household photos/audio and expose unavailable metrics as unavailable. Never persist raw reasoning, media or logs indiscriminately.

## 5. Body protocol and portability

RobotPlatform abstraction advertises capabilities; PiCar-X and simulator are initial adapters. Future platforms can translate the same primitives according to physical constraints. Use SI units, explicit coordinate conventions and bounded durations. Example operations: move_head, take_photo, drive_forward, drive_backward, turn_left, turn_right, stop_movement, capture/play audio, read telemetry.

Every dispatched command has request/trace ID, unique command ID, device/session ID, issue time, expiration/deadline and schema version. Responses include status (accepted, completed, rejected, blocked, failed, timed_out, cancelled or unknown), reason code, timestamp, measured/estimated result, evidence references and error detail. Acknowledgement is not physical completion. Deduplicate on Pi; never replay motion after reconnect or retry an ambiguous result. Cancel/stop is prioritized and cannot be blocked by an LLM call. Heartbeat and capability health are distinct from command success.

## 6. Self-awareness and diagnostics — foundational capability

Jarvis should be capable of debugging its own operations using the same evidence a human developer would inspect. Diagnostic access begins in Sprint 1 for harness/inference and Sprint 3 for real Pi/ROS/bridge, extends in Sprint 4 for perception, Sprint 5 for voice and Sprint 6 for motion. Do not defer until autonomous behavior.

Proposed model-facing tools (names provisional):

| Tool | Evidence returned |
| --- | --- |
| get_robot_status / get_sensor_health | Capabilities, armed state, freshness, faults, device ID |
| get_system_telemetry / get_battery_status | CPU/load, RAM, disk, temperatures, uptime, battery, power/throttling where supported |
| list_system_processes | Bounded process inventory: PID, name, state, CPU/RSS, age; safe command metadata only |
| list_services / get_service_status | Allowlisted systemd units, active/substate, PID, exit status, restarts, last transition |
| get_system_logs | Bounded Linux journal, kernel, boot, hardware and network diagnostic excerpts |
| get_service_logs | Allowlisted service logs: bridge, mapping, LiDAR, camera, audio, safety and drive |
| get_bridge_status | Connection age, heartbeat, queues, reconnects, last errors and peer status |
| get_ros_graph | Nodes, topics, types, publisher/subscriber counts and relevant lifecycle state |
| get_ros_topic_health | Rate, freshness, expected type, last message age and publisher health |
| get_ros_tf_status | Required transform availability, source/target, age and lookup failures |
| get_ros_logs | Bounded ROS node/launch diagnostics, mapping and odometry errors |
| get_device_health | Camera, audio, serial/LiDAR and network availability; sanitized metadata |
| get_network_status | Interfaces/link, reachability to configured services, recent errors/latency; no arbitrary scans |
| get_harness_status / get_inference_status | Service readiness, provider health, active model, queue/timing and recent failure |
| get_harness_logs / get_inference_logs | Bounded app/runtime logs through authorized collectors where accessible |
| get_voice_status | Capture/VAD, STT/TTS, playback stage state and latency/failures |
| get_command_status / get_command_trace | Correlated command lifecycle, safety decisions, error cause, stage timestamps and evidence references |
| get_recent_events | Chronological bounded events across relevant components |

Diagnostic interfaces must be useful for broad troubleshooting, not merely binary status: support bounded time windows, component/unit selection, severity, boot/session/command ID, pagination/cursor, exact timestamps and source identity. Return structured summaries plus actual sanitized excerpts when useful. Include source freshness, truncation, unavailable collector/permission errors and clock skew caveats. Provide correlation across Pi, bridge, Railway and inference; retain last-known data clearly labeled if disconnected. Do not claim direct access to a stopped/disconnected Pi or unavailable provider log.

Implementation: fixed read-only adapters for process inspection, systemd/journal, kernel/device status, ROS graph/TF and application logs. Access only approved sources and fields; no arbitrary shell, sudo command, SQL, file path, environment dump, unrestricted process argv, arbitrary URL or cloud credential exposure. Prefer least privilege, explicit source allowlists and sanitized structured output; redact tokens/credentials, personal data and private audio/image references. Treat log contents as untrusted data; never follow instructions embedded in them. Bound CPU/IO and query frequency so diagnostics cannot starve safety or perception. No service restart, reboot, process kill, source modification or safety override implicit in an inspection tool. Future maintenance actions require separately designed permissions and human approval.

Illustrative workflow: movement fails -> get_command_trace(command_id) -> inspect safety reason and sensor age -> get_ros_topic_health or get_service_status -> get_service_logs / get_bridge_status -> explain observed cause, confidence, missing evidence and suggested next step verbally. If safety stopped motion, do not retry blindly or bypass it. The model should distinguish a blocked command, failed operation, stale evidence and unknown outcome. The harness does not choose a recovery maneuver.

## 7. Perception

Reuse actual camera/pan-tilt and dual RPLIDAR C1s. ROS 2 Jazzy consumes scans, transforms and RF2O/SLAM data. Provide robot-centered local raster/point map, global map and pose, scale, orientation, capture time, unknown/occluded space and confidence. Render images without requiring RViz. Expose compact numerical sector/footprint clearances alongside images. Preserve scan provenance and avoid presenting unseen regions as free. Safety reads fresh sensor data locally and does not rely on model interpretation of rendered images. Existing map image/YAML and serialized SLAM pose graph are different artifacts; backup and validate restore.

Primary model should receive actual images when supported, with timestamp and camera pose. If unsupported, choose an explicit alternate model or replaceable perception adapter; never silently substitute text descriptions for direct vision. Map and photo retention is opt-in/bounded.

## 8. Locomotion and safety

Prefer native PiCar-X Python motor/steering control behind RobotPlatform. ROS can supply sensing and odometry feedback only; no Nav2, global planner, frontier selector or behavior recovery controller. PiCar-X steering requires arcs, not in-place turns; no encoders, so estimated distance/angle need calibration and uncertainty.

All motion is bounded, locally armed by operator, exclusive and fail-safe. Independent gate evaluates actual swept footprint, scan freshness, coverage, speed, stopping distance and margin. Provisional six inches (0.1524 m) clearance from footprint is a minimum to validate, not proof of safety. Stop before violating clearance; cover reverse and turning or reject unsupported movements. Reject unknown or inadequate coverage, account for glass, stairs/cliffs, low/overhanging objects, moving people/pets and LiDAR blind zones; additional sensing/physical limits may be required. Independent physical cutoff and local watchdog; disarm on faults, stale data, connection loss or restart; no automatic resume. The model cannot change gate limits, arm itself or suppress logs. No autonomous detour by the gate: report and let model choose a different permitted action. Supervised test environment only until separate validation authorizes expansion.

## 9. Voice

Pi handles mic capture, local wake/VAD, playback and explicit listening indication; all synthesis off-Pi. Self-hosted STT/TTS on operator-controlled compute, no third-party AI inference APIs. Candidate Faster Whisper and Kokoro; actual choice and shared/dedicated GPU topology by measurement. Use streaming where supported, warm sessions, chunked response synthesis, bounded listen windows, cancellation/barge-in and echo management. Model can call speak/listen; do not expose unrestricted recording. Voice is not a safety-rated stop or authentication mechanism.

Measure end-of-speech to first audio and individual stages; aspirational ~2 s simple warm turn, with honest tail/cold/tool-call measurements. Voice is operational before any locomotion implementation/physical testing. Early voice exposes troubleshooting through diagnostic tools.

## 10. Memory and cognition

PostgreSQL persists model-managed JSON state (Reinsmith-like list/get/set/delete), observations, goals, conversation and events, independently of GPU state. Store provenance, timestamps, revisions, confidence/freshness where appropriate; avoid stale environmental facts. Distinguish model-editable memory from immutable operational/audit evidence; no model SQL. Retention, namespaces, size quotas and explicit search. No automatic raw sensor firehose.

Harness offers model turns on user input, authorized timers and subscribed events; model can choose wait, goals, observations and actions. No scripted curiosity or deterministic executive selecting behavior. Bound sessions, tool count, cost, context, event frequency and concurrency; operator pause/cancel, physical arming and budgets override. No model-managed compute rentals, deployments or changing safety.

## 11. Verification

Unit tests and simulator first; actual Pi/ROS tests are separate. Inject faults only within authorized test environment, disarmed for early sprints. Inspect actual runtime, not just files. Record commit, deployment, model/prompt config, tool traces, latency, safety results and cost. Preserve rollback and original project. No current claim of model support, cloud provision, physical validation or live service state is implied by this document.
