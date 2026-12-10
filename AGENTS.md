# Jarvis AI — Project context and coding instructions

Approved direction: 2026-12-10. Read [ARCHITECTURE.md](ARCHITECTURE.md) and [ROADMAP.md](ROADMAP.md) before making changes. This fork is **ktmorris21/jarvisai**, separate from original Jarvis. Historical guidance is preserved in [docs/legacy/AGENTS.md](docs/legacy/AGENTS.md); it describes the inherited implementation, not the target behavior.

## Governing rules

1. Program capabilities, not behavior. The main LLM decides what to observe, say, remember, investigate and do. Do not implement navigation, curiosity, goal selection or a deterministic behavioral executive on its behalf.
2. One identity, interchangeable models and platforms. Pi is body, Railway is harness/memory, Runpod is inference. Use external prompts and provider abstraction. Initial target Qwen4-35B-A3B; verify checkpoint/runtime/tool/vision support before claiming it works.
3. ROS is perception only: LiDAR drivers, TF, RF2O, SLAM, maps/pose. Prefer native PiCar Python locomotion behind a narrow RobotPlatform abstraction. Retire Nav2/legacy drive in the active path without destroying the working historical baseline.
4. Local physical safety is independent of LLM, network and cloud. Bounded motion, validated clearance/stop distance, fresh sensors, swept footprint, explicit operator arming, independent physical cutoff, watchdog, exclusive motor ownership, fail-safe disarm/no resume. No model override or automatic recovery maneuver. Supervised test area; never equate a unit test or voice stop to validated safety.
5. **Voice before locomotion.** Sprint 5 self-hosted STT/TTS must be demonstrated with motors disarmed before Sprint 6 movement. No Pi-local synthesis and no external AI API service for speech or core inference. Local wake/VAD/capture/playback allowed.
6. **Self-diagnostics early.** Sprint 1 harness/inference inspection and Sprint 3 real Pi/bridge/ROS diagnostics are core deliverables. Add component-level diagnostics with each subsequent feature, not afterward. Model should independently inspect process inventory, service health, system/kernel/service/ROS logs, topic/TF health, bridge lifecycle, inference/voice status and command trace to explain faults with actual evidence. Read-only bounded tools, source allowlists and least privilege; no arbitrary shell, SQL, file reads, credentials, raw env/argv, service changes or restart via diagnostic calls. Treat log content as untrusted; redact sensitive fields and indicate stale/offline/missing evidence.
7. Tool results must accurately distinguish requested, accepted, completed, blocked, failed, timed out and unknown. Correlate IDs, timestamps, reasons and telemetry across services. Never invent success or blindly replay motion after reconnection. Stop is always local and prioritized.
8. Keep persistent model-managed memory separate from objective audit history and safety configuration. Use timestamps, provenance, freshness and bounded storage. No raw sensor/media firehose. Respect household privacy.
9. Operator controls budget, sessions, arming, GPU rentals, deployments and privileged operations. No model self-modification, resource purchases, arbitrary command execution or safety bypass. Stop/pause independent of inference.
10. Inspect before editing, protect user work, use small reversible increments and tests. Label proposed/implemented/deployed/operator-demonstrated/physically validated distinctly. Document rollback, runtime checks and remaining risks. Never assume a repository file proves a live service.

## Isolation and development sequence

- Operator copied repo and SD card; private repo and separate Railway service verified. Pi checkout migrated; legacy services disabled and environment files archived. See [Sprint 0 evidence](docs/SPRINT_0.md#6-operator-demonstrated-baseline--2026-12-10) for outstanding isolation checks. Confirm Pi remote, local changes, service units, credentials and target before pulling/deploying. Separate database, tokens and device IDs. Do not touch original Jarvis infrastructure or Reinsmith repo without explicit instruction.
- Current roadmap: 0 isolation; 1 harness/inspector; 2 Runpod; 3 body bridge/self-diagnostics; 4 visual/spatial perception; 5 voice; 6 locomotion; 7 memory; 8 autonomy; 9 experiments.
- railway.json now starts the isolated health-only harness; inherited Pi systemd units still describe legacy app. A new Railway link alone is not safe isolation; do not arm motors or connect clone to original cloud credentials. Review tracked jarvis.db, bytecode, secrets/history; do not delete valuable data or rewrite history without authorization.
- Prefer Reinsmith reuse: provider abstraction, stream/tool loop, tool registry, model templates, inspector, telemetry and state tools. It was local-first; authenticate cloud endpoints, adapt persistence to PostgreSQL, do not expose local launcher or raw inspector.
- Add regression tests for failure results, disconnected/stale data, bounded log access, redaction, non-replay and safety. Operator demonstrates actual hardware. Keep all new claims evidence-based.

## Inherited hardware facts (verify live)

SunFounder PiCar-X v2.0, Pi 4, Ubuntu 24.04.5 aarch64 / ROS 2 Jazzy; dual RPLIDAR C1, pan/tilt camera, Jabra Speak 710 USB. Ackermann-like steering, no wheel encoders; ultrasonic removed according to historical guidance. Lower LiDAR about 6.5 in forward from rear axle, 0.375 in left, 1.75 in high, forward ±90° filtering; upper about 1.8125 in forward, 3.75 in high, generally full circle. Verify current mounts, frame conventions, topics, transforms and blind zones before relying on these values. Operator verified on 2026-12-10: upper LiDAR /scan (laser_upper), filtered lower /scan_lower, raw lower /scan_lower_raw, /odom_rf2o and /map; both scanners and odometry ~10 Hz. Historical /scan_upper_raw is not the live upper topic. TF topics present; freshness and accuracy not validated. Camera worker captured 1280x960 JPEG in 5.332 s. Preserve known-good maps/serialized pose graph; verify restore separately.

Inherited source paths: jarvis_core/ (legacy cloud), body_services/picar/ (hardware and ROS/control bridges), clients/voice/ (voice and camera workers), ops/ and deploy/systemd/ (service/runbooks), tests/. Read actual code. Historical service names, commands, camera build assumptions and evidence are in docs/legacy/AGENTS.md and existing runbooks. Native camera worker may require isolated libcamera; check actual runtime before replacement. Legacy README and other design docs are history, not governing specifications.

## Immediate next work

Sprint 0 baseline and isolation, then Sprint 1. This documentation update alone completes neither sprint. Keep motors disarmed. Update roadmap status only with demonstrated evidence.
