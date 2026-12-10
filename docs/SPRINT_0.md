# Sprint 0 — Isolation runbook

Status: in progress. 2026-12-10.

## Evidence and scope

- New GitHub repository is private; read/write access verified. Original repository remains outside scope.
- Railway project Jarvis AI exists separately from jarvis_core, with production service jarvisai sourced from ktmorris21/jarvisai/main. Initial deployment reported SUCCESS, before the isolation entry point change. No variable names, volumes, database services or public domains were reported at initial inspection.
- New health-only entry point harness.main replaces jarvis_core.main in railway.json. It deliberately does not import legacy Core, connect a database, run an agent, expose a device bridge or use inference. /health is the only route and identifies the phase. New deployment must be checked separately.
- Inherited requirements and source are preserved for now; this is an incremental migration, not a claim that legacy dependencies are needed by the new harness.
- Local isolated test: python -m pytest -q tests/test_isolation_entrypoint.py (1 passed using FastAPI 0.128.2 and httpx 0.28.1). Full inherited suite and live Pi not yet tested.
- See section 6 for the operator-demonstrated Pi baseline and remaining verification. Do not boot with motor power enabled or allow copied credentials to reach the original cloud.

## 1. Physical and network isolation first

Verify the cloned SD card, keep the original card safely separate, physically disable motor power or use a verified cutoff, and isolate the Pi from the original cloud (network disconnected until inherited cloud-facing units are stopped). Use local console if possible. Do not run any of these procedures on the original Pi installation. Do not use voice as an emergency stop.

## 2. Read-only inventory

On the clone, run the following. These commands deliberately do not print credentials, full process arguments or journal entries.

```bash
cd ~/jarvis || exit
printf '\n=== CHECKOUT ===\n'
git status --short --branch
git rev-parse HEAD
case "$(git remote get-url origin 2>/dev/null)" in
  https://github.com/ktmorris21/jarvisai|https://github.com/ktmorris21/jarvisai.git|git@github.com:ktmorris21/jarvisai.git)
    echo 'origin: new Jarvis AI repo' ;;
  *) echo 'origin: other or missing (inspect locally, do not paste credentials)' ;;
esac
printf '\n=== INSTALLED JARVIS UNITS ===\n'
systemctl list-unit-files 'jarvis*' --no-pager
printf '\n=== LOADED JARVIS UNITS ===\n'
systemctl list-units --all 'jarvis*' --no-pager
printf '\n=== RELEVANT PROCESS NAMES ===\n'
ps -eo pid,comm | grep -Ei 'python|ros|lidar|slam|nav2|camera|jarvis' || true
printf '\n=== CONFIG FILE METADATA (NOT CONTENTS) ===\n'
sudo find /etc/jarvis -maxdepth 1 -type f -printf '%f %m %u:%g\n' 2>/dev/null || true
```

Also inspect user-level systemd, timers, cron and manually started processes locally if relevant. Never paste environment files, credentials, full argv or unsanitized logs. Record installed/enabled/active state for rollback.

## 3. Quarantine inherited services

After reviewing the actual inventory, stop and disable identified legacy cloud-facing bridge/control/voice/update services and legacy motor/navigation/autonomy services on the clone only. Review timer and dependency activation paths; disable or mask where needed and verify no competing process remains. Do not blindly use a wildcard to stop all services: preserve working perception/mapping where safe. No automatic start/reconnect until configuration is isolated. Physical motor cutoff remains in place.

Historical names include jarvis-bridge@shadowfax.service, jarvis-control@shadowfax.service, jarvis-drive@shadowfax.service, jarvis-nav2.service, jarvis-agents-voice.service, jarvis-realtime.service, jarvis-voice.service, jarvis-voice-update.service and related timers. Installed units and dependencies take precedence. Mapping and camera may be retained after checking they cannot drive or call original services.

## 4. Repository and credentials

After quarantine and checking local changes, set the cloned checkout origin to the new private repo using the operator's existing GitHub authentication. Fetch and inspect differences before any fast-forward; never reset or discard local changes. Archive inherited environment files securely outside Git and replace with new scoped settings when bridge is implemented. Do not copy tokens, original DATABASE_URL or external inference keys into new service. Keep old SD card and maps/pose graph backed up.

Tracked jarvis.db and Python bytecode were found. Do not remove database from the working checkout until operator confirms recoverable backup and data handling; plan removal from tracking and ignore rules. Review history for credentials and personal data without printing them; rotate exposed secrets, coordinate any history rewrite separately. Private repository status does not undo prior exposure.

## 5. Railway validation

Check the new deployment's commit, health, startup command and logs in the Jarvis AI project only. The health response must identify service jarvis-ai, phase sprint-0-isolation, and false for body_control, inference and database. No public domain or PostgreSQL has been added by this increment. Database provisioning and credentials will be configured separately before persistence is needed; do not attach the original database. If service settings override railway.json, correct only the new project. Never restore legacy startup as an automatic rollback on the clone.

## Exit checklist

- [x] Separate private GitHub repository and new Railway project/source verified.
- [x] Health-only entry point committed (deployment verification separate).
- [x] New Railway deployment reported SUCCESS; direct HTTP health query pending.
- [ ] Clone motor cutoff and network quarantine confirmed.
- [x] Pi service/process/credential/remote inventory reviewed.
- [x] Legacy conflicting units disabled and original environment files archived; physical cutoff and reboot verification tracked separately.
- [ ] Maps and copied DB safely backed up; tracked runtime artifacts and sensitive history reviewed.
- [ ] Separate database configuration verified when provisioned; no original credentials.
- [ ] Original system independently unaffected, rollback documented and operator confirms Sprint 0 exit.

## 6. Operator-demonstrated baseline — 2026-12-10

Pi: hostname jarvis, Ubuntu 24.04.5 LTS aarch64, ROS Jazzy. Operator fast-forwarded cloned checkout to 7cbe870, tracking ktmorris21/jarvisai/main. No tracked changes reported; untracked local models/cache/voices retained. Legacy bridge, control, drive, Nav2, Agents voice, Realtime and legacy voice units disabled. No Jarvis timers or user-level units reported. Mapping and camera active and enabled. /cmd_vel absent at inspection (not proof of physical motor cutoff). Legacy bridge.env and voice.env archived in root-only directory; no active copies at original paths. Physical cutoff, network quarantine and reboot persistence are not independently verified.

| Interface | Observed evidence |
| --- | --- |
| Lower LiDAR raw | /scan_lower_raw present; sllidar_lower process |
| Lower LiDAR filtered | /scan_lower, approximately 10 Hz |
| Upper LiDAR | /scan, NOT /scan_upper_raw; sllidar_upper sole publisher, 10.02 Hz, frame laser_upper |
| RF2O | /odom_rf2o, one process and publisher, approximately 10 Hz; duplicate node name still observed, no competing odometry publisher established |
| SLAM | /map, one slam_toolbox publisher, transient-local, metadata received: 93 x 135 cells, 0.05 m resolution (4.65 x 6.75 m rectangular extent; not mapped free area) |
| TF | /tf and /tf_static present; dynamic transform accuracy/freshness not verified |
| Camera | /run/jarvis-camera/camera.sock; status and capture succeeded; JPEG 1280 x 960, 120432 bytes, 5.332 s local capture; visual content not reviewed |
| Motors | /cmd_vel absent, drive/Nav2 disabled; independent physical cutoff still requires confirmation |

Both serial adapters enumerated. RF2O and SLAM subscribe to upper scan /scan. Mapping launch runs from the existing ROS workspace, not the cloud harness. Repeated RF2O Waiting for laser_scans warnings were interspersed with valid odometry output; retain as a known diagnostic observation. No ROS workspace modifications needed for this baseline. Do not rename /scan without coordinated migration. Camera latency is a Sprint 4 optimization candidate.

Railway reports the new deployment 9181f6e1-cae0-454c-904c-58e0a23588de SUCCESS, 1/1 replicas, no warnings/pending work. No public domain; direct HTTP health response not independently queried. Isolated health-only unit test repeated locally: 1 passed in 0.30s (FastAPI 0.128.2, httpx 0.28.1). Full inherited suite not run.

Current tree inventory: 39 tracked .pyc files and jarvis.db; no obvious other secret/database filenames from tree scan alone. This is not a content/history audit. Root ignore patterns added for local model/cache/voice artifacts and DB files; existing tracked database is deliberately retained until backup and handling confirmed. No history rewrite. Remaining work: verify physical isolation/rollback and original system separately, protect maps and database, assess sensitive history, and confirm separate DB configuration before using it. Sprint 0 remains in progress.
