# Jarvis AI

An experimental embodied AI agent using the existing Jarvis PiCar-X hardware. Forked to preserve the original project. The AI chooses what to do; software supplies capabilities, observations, memory and independently enforced safety.

## Project direction

- [Development roadmap](ROADMAP.md) — ten testable milestones; voice precedes locomotion and self-diagnostics are foundational.
- [Target architecture](ARCHITECTURE.md) — body/harness/inference boundaries, diagnostics, safety and model portability.
- [Development instructions](AGENTS.md) — governing rules and inherited hardware context.
- [Historical README](docs/legacy/README.md) and [historical guidance](docs/legacy/AGENTS.md) — original implementation context.

Target: Pi hardware bridge with ROS perception only, Railway harness/PostgreSQL, self-hosted Runpod models (initial target Qwen4-35B-A3B, subject to compatibility validation), direct bounded native locomotion, remote STT/TTS, model-managed memory and self-directed cognition.

## Current status

Planning / Sprint 0 pending. The existing application and deployment files are inherited from original Jarvis and have not yet been migrated. The new repository is private; the operator is arranging a separate Railway project. Verify separate credentials, database, device identity, Pi services and deployment destination before running inherited software. Do not enable motor control or connect the cloned Pi to original Jarvis infrastructure. No new hardware or cloud deployment is implied by these documents.
