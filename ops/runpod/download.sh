#!/bin/bash
set -euxo pipefail
cd /opt/jarvis-inference
base=https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF/resolve/a13293c9b6e09d4a3d767b3f5cad8e0b8491eb11
dest=/workspace-global/models/qwen4-35b-a3b
cat > manifest.sha256 <<'EOF'
3541f3a49fa532033534566924d059f408365636fb0bb7e43743e3a1868e972c  Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf
5adee87dac6970b651dae0221d822f8ffbe99f3dbd49b9f654c750ae091a0634  Qwen4-35B-A3B-Q4_K_M-00002-of-00003.gguf
70d8ede707bb6c36bdd91c3d728b76378e61a991177cdcc7b65bee70dde5f5e7  Qwen4-35B-A3B-Q4_K_M-00003-of-00003.gguf
a9a7a9f782a7865bf7df063814d0c7914d4c726979c397f9bcad7bd8a79cc491  mmproj-Qwen4-35B-A3B-Q8_0.gguf
EOF
while read -r hash file; do
 if [ -f "$dest/$file" ] && printf '%s  %s\n' "$hash" "$dest/$file" | sha256sum -c -; then continue; fi
 curl -fL --retry 3 --connect-timeout 20 -C - -o "staging/$file" "$base/$file"
 printf '%s  %s\n' "$hash" "staging/$file" | sha256sum -c -
 cp "staging/$file" "$dest/$file"
 printf '%s  %s\n' "$hash" "$dest/$file" | sha256sum -c -
 rm "staging/$file"
done < manifest.sha256
cp manifest.sha256 "$dest/manifest.sha256"
touch download.done
