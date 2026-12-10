#!/bin/bash
set -euo pipefail
cd /opt/jarvis-inference
deadline=$((SECONDS+1800))
until [ -f build.done ] && [ -f download.done ]; do
  (( SECONDS < deadline )) || { echo 'Prerequisite deadline exceeded'; exit 1; }
  sleep 5
done
umask 077
python -c 'import secrets; print(secrets.token_urlsafe(32))' > local-api-key
m=/workspace-global/models/qwen4-35b-a3b
nohup llama.cpp/build/bin/llama-server --host 127.0.0.1 --port 18081 --api-key-file local-api-key --model "$m/Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf" --mmproj "$m/mmproj-Qwen4-35B-A3B-Q8_0.gguf" --alias Qwen4-35B-A3B-Q4_K_M --ctx-size 16384 --parallel 1 --n-gpu-layers 99 --load-mode none --lazy-mode off --jinja > server.log 2>&1 < /dev/null &
echo "server PID $!"
python -u smoke.py
touch smoke.done
