#!/bin/bash
set -euxo pipefail
cd /opt/jarvis-inference
git clone --depth 1 --branch v1.1.1 https://github.com/ggml-org/llama.cpp.git llama.cpp
test "$(git -C llama.cpp rev-parse HEAD)" = 1579b02545274244eb159d204218d8dfab37baf0
git -C llama.cpp rev-parse HEAD
cmake -S llama.cpp -B llama.cpp/build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=86 -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build llama.cpp/build --target llama-server -j 8
llama.cpp/build/bin/llama-server --version
touch build.done
