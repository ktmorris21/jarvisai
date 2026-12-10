# Sprint 2 — Cloud inference and lifecycle

Status: started 2026-12-10; planning and read-only discovery only. Base: Sprint 1 closeout 56f9868a3ee7f9623350f624c98b5da8afd49340. No pod or volume created, no deployment, no Pi changes.

## Candidate

Qwen/Qwen4-35B-A3B (Apache-2.0), released December 4, 2026, MTP update December 7. Official model card: https://huggingface.co/Qwen/Qwen4-35B-A3B . Vision and native tool use are documented; actual streaming/tool history, reasoning handling and image performance must be verified against the selected engine. First candidate: https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF Q4_K_M (~32.9 GB on disk; separate vision projector; optional MTP sidecar). Requires llama.cpp qwen4_moe support. Pin the exact engine build, weight revision and filenames/hashes before deployment. The model's additional n-gram table changes RAM/disk needs; measure actual residency, not nominal active parameter count. Start with 16384 context, one concurrent sequence, no speculative decoding; 48 GB GPU candidate, measure host RAM and disk requirements. Operator decision: standardize on llama.cpp with CUDA; no vLLM comparison in Sprint 2. Prioritize interchangeable GGUF models/projectors, identity and operational prompts, and per-model context, sampling and reasoning settings. Known-good Qwen3.6/llama.cpp remains fallback.

## Operator-controlled resources

Prefer a dedicated standard Runpod network volume mounted at /workspace, initially 100 GB for one quantized candidate, image projector and manifests; verify actual free space before downloading. Select data center after checking GPU availability. Storage survives termination, costs continue without a GPU; keep a separate copy of manifest, not private runtime data. See https://docs.runpod.io/storage/network-volumes and https://docs.runpod.io/pods/pricing . Account discovery found no existing network volumes. Existing unrelated pods are out of scope. No paid resource is authorized by this document.

Operator authorized first experiment: RTX A6000 48 GB at the quoted Secure Cloud catalog rate of $0.69/hr, and a standard 100 GB network volume. No automatic GPU substitution. Catalog Secure Cloud reference rates $0.59/$0.69/$1.09 per hour respectively; not a stock guarantee. On 2026-12-10 live Runpod catalog reported no A6000 capacity in either Secure or Community Cloud, and no standard-volume data center advertised A6000 availability. Standard storage costs $0.07/GB/month ($7/month for 100 GB). Defer creation of the region-bound volume until viable GPU placement is known, to avoid stranded storage. No resource created. Terminate compute after experiment if network volume persistence is verified; preserve only approved storage. GPU capacity may be unavailable on restart/recreation.

## Incremental work

1. Establish reproducible pinned CUDA llama.cpp runtime and model manifest, download only selected weights plus matching projector. No unreviewed remote tokenizer code on a privileged host. Authenticate inference with a dedicated random key, use TLS proxy, verify unauthorized requests are rejected; expose only the required inference surface, not shell/admin APIs or web UI. Keep credentials in operator-managed secrets, never Git or inspector. No Runpod management credential available to model.
2. Validate authenticated readiness, native streaming text/tools, multi-turn tool evidence, reasoning compatibility, and direct synthetic image input before any physical images. Test same Sprint 1 camera diagnosis and history, measure end-to-end and provider timings, GPU/host memory, startup and failures. Record exact checkpoint/engine/context/sampling configuration and observed cost; use identical workloads when comparing models.
3. Extend harness operator-only inference status and profile controls where necessary; preserve Sprint 1 provider abstraction and local fallback. Distinguish stopped, starting, ready, unreachable, failed and unknown where evidence permits. No auto-rental/restart. Keep persistent events and conversation semantics independent of inference. Do not deploy public Sprint 1 app until ingress/auth/rate/size/cancellation and cloud boundaries are reviewed.
4. Stop/terminate the test pod, independently confirm actual compute billing/resource state; verify harness remains available and reports offline. Recreate using same volume and pinned configuration; demonstrate no weight redownload, repeat chat/tool test. Record residual storage cost and rollback. Do not connect body or enable motion.

Exit evidence: actual start, chat, tool execution, synthetic image, stop/offline and restore with cached weights; actual resource/billing check; benchmark results, limitations, security checks and rollback. Sprint 0 unresolved safeguards still gate physical integration. No live Qwen4 runtime or paid resource has yet been validated.

## Development branch decision

Operator requested direct development on main. Main was fast-forwarded to bc7bb8f (Sprint 1 closeout plus Sprint 2 initial runbook) without history rewrite. Preserve rollback commits and continue incremental testing. The production Railway entrypoint remains health-only unless separately changed.

## Provisioning — 2026-12-10

Operator expanded approved GPU candidates to suitable ~48 GB CUDA GPUs, hard ceiling $1.50/hour without further approval. A6000 allocation failed due to live stock changing. Successfully provisioned one Secure Cloud NVIDIA A40 (48 GB nominal VRAM, nvidia-smi reports 46068 MiB), EU-SE-1, $0.59/hour, running. Official Runpod PyTorch base image runpod/pytorch:1.0.2-cu1281-torch280-ubuntu2404, 50 GB ephemeral disk, CUDA compiler present, driver 595.112.07. No exposed ports, Jupyter or SSH enabled. Direct authenticated Runpod exec works. No model installed or inference exposed yet.

Storage design revised to a dedicated Runpod Global Volume (beta), mounted at /workspace-global and verified inside the container as fuse.geesefs. Global storage is region-independent; first 100 GB stored per account free, additional $0.09/GB/month, Class A requests $0.005/1000, Class B $0.0005/1000. Container disk priced separately at $0.10/GB/month while running. Global volumes are object-backed, not POSIX; verify llama.cpp --no-mmap or stage model files on ephemeral disk if needed, verify hashes and restore behavior. Keep packages/builds/temp files on local disk, never place PostgreSQL or mutable application state on the model volume. No regional network volume created. Existing unrelated pods untouched. No credentials, resource identifiers or endpoint secrets committed to public repo. Runpod operator console controls rental; GPU left running at operator's request for today's development. No automatic rentals or exceeding approved budget.

## CUDA runtime bootstrap — 2026-12-10

Actual pinned llama.cpp v1.1.1 commit 1579b02545274244eb159d204218d8dfab37baf0; model revision a13293c9b6e09d4a3d767b3f5cad8e0b8491eb11 of ggml-org/Qwen4-35B-A3B-GGUF. First verified shard reports architecture qwen4exp (corrects provisional qwen4_moe naming above), present in pinned engine source. Total selected files 33,512,032,704 bytes (including Q8_0 vision projector). Build and download started on A40; SHA256 checks on downloaded and persisted files, first shard verified. No public port or credential exposure. Source scripts under ops/runpod/ are initial development bootstrap, not yet end-to-end verified. Build targets SM86; use appropriate CUDA architecture for other GPUs. The server uses explicit --load-mode none --lazy-mode off to avoid random on-demand reads from object storage. Local smoke test checks auth, SSE, native tools and tool history, and a synthetic red image. Smoke runner is bounded to 30 minutes for prerequisites and leaves only a loopback server if it starts. No actual successful inference is claimed yet. Operator-only control and auth proxy integration remain outstanding.

## Future enhancement — precompiled inference container

Operator-requested follow-up: minimize cold-start time by distributing a precompiled, versioned llama.cpp CUDA container instead of compiling llama.cpp each time a Runpod GPU pod is provisioned. Startup latency is the primary motivation; reduced idle GPU rental expense is secondary.

- Build and publish an OCI/Docker image using a pinned llama.cpp commit and CUDA base image, preferably through CI without renting a GPU for compilation. Include appropriate supported CUDA compute architectures and validate on actual GPU hardware.
- Keep GGUF weights and vision projectors in the persistent model volume, independent of the runtime image, so models and instructions remain readily interchangeable. Inject credentials at deployment; never bake them into the image.
- Pin production image digests, retain previous working versions for rollback, and test readiness, authenticated streaming, tool calls and vision after image updates.
- Measure pod provisioning, image pull, model loading and time to first successful inference separately. Acceptance: a newly provisioned pod can restore inference from persistent weights without source compilation or model redownload.

Deferred until the initial inference configuration is validated; not a prerequisite for the current installation.
