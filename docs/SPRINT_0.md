# Sprint 0 — Isolation runbook

Status: in progress. 2026-12-10.

## Evidence and scope

- New GitHub repository is private; read/write access verified. Original repository remains outside scope.
- Railway project Jarvis AI exists separately from jarvis_core, with production service jarvisai sourced from ktmorris21/jarvisai/main. Initial deployment reported SUCCESS, before the isolation entry point change. No variable names, volumes, database services or public domains were reported at initial inspection.
- New health-only entry point harness.main replaces jarvis_core.main in railway.json. It deliberately does not import legacy Core, connect a database, run an agent, expose a device bridge or use inference. /health is the only route and identifies the phase. New deployment must be checked separately.
- Inherited requirements and source are preserved for now; this is an incremental migration, not a claim that legacy dependencies are needed by the new harness.
- Local isolated test: python -m pytest -q tests/test_isolation_entrypoint.py (1 passed using FastAPI 0.128.2 and httpx 0.28.1). Full inherited suite and live Pi not yet tested.
- Pi clone isolation remains unverified. Do not boot with motor power enabled or allow the copied credentials to reach the original cloud.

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
- [ ] New health-only Railway deployment verified.
- [ ] Clone motor cutoff and network quarantine confirmed.
- [ ] Pi service/process/credential/remote inventory reviewed.
- [ ] Legacy conflicting units and remote destinations isolated.
- [ ] Maps and copied DB safely backed up; tracked runtime artifacts and sensitive history reviewed.
- [ ] Separate database configuration verified when provisioned; no original credentials.
- [ ] Original system independently unaffected, rollback documented and operator confirms Sprint 0 exit.
