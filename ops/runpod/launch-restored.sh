#!/bin/bash
set -euo pipefail
cd /opt/jarvis-inference
deadline=$((SECONDS+300))
until [ -f runtime.done ]; do
  (( SECONDS < deadline )) || { echo 'Runtime restore deadline exceeded'; exit 1; }
  sleep 2
done
root="$PWD/runtime/llama-b12977"
export LD_LIBRARY_PATH="$root:${LD_LIBRARY_PATH:-}"
"$root/llama-server" --version
m=/workspace-global/models/qwen4-35b-a3b
exec "$root/llama-server" --host 127.0.0.1 --port 18081 --api-key-file local-api-key --model "$m/Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf" --mmproj "$m/mmproj-Qwen4-35B-A3B-Q8_0.gguf" --alias Qwen4-35B-A3B-Q4_K_M --ctx-size 16384 --parallel 1 --n-gpu-layers 99 --load-mode none --lazy-mode off --jinja
