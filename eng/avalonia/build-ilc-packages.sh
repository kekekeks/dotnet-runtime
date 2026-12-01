#!/bin/bash
# Builds the NativeAOT-LLVM packages like eng/pipelines/runtimelab-official.yml (browser_wasm_linux_x64_naot_llvm).
# Runs inside mcr.microsoft.com/dotnet-buildtools/prereqs:azurelinux-3.0-net10.0-cross-amd64-sanitizer.
# Environment: OFFICIAL_BUILD_ID (yyyymmdd.r), TOOLS_DIR (emsdk and LLVM 18, cached between runs).
set -euxo pipefail
: "${OFFICIAL_BUILD_ID:?}"
: "${TOOLS_DIR:?}"
export ROOTFS_DIR=${ROOTFS_DIR:-/crossrootfs/x64}
OFFICIAL="/p:OfficialBuildId=$OFFICIAL_BUILD_ID"
# Cached trees belong to the runner user, the container runs as root.
git config --global --add safe.directory '*'
# The container has python3 but no python; emsdk and emsdk_env.sh honor EMSDK_PYTHON.
export EMSDK_PYTHON=${EMSDK_PYTHON:-$(command -v python3)}

# Emscripten 3.1.56 (emsdk at the commit runtimelab pins), for the wasm objects in the browser-wasm runtime pack.
if [ ! -x "$TOOLS_DIR/emsdk/upstream/emscripten/emcc" ]; then
    rm -rf "$TOOLS_DIR/emsdk"
    pwsh eng/pipelines/runtimelab/install-emscripten.ps1 "$TOOLS_DIR"
    [ -x "$TOOLS_DIR/emsdk/upstream/emscripten/emcc" ] || { echo "emsdk install failed"; exit 1; }
fi
export EMSDK=$TOOLS_DIR/emsdk

# LLVM 18.1.3 (LLVMCore, LLVMBitWriter) for the LLVM JIT that ILC uses. A cached build is used as is.
LLVM_BUILD=$TOOLS_DIR/llvm-project/build-release
if [ ! -f "$LLVM_BUILD/lib/libLLVMCore.a" ] || [ ! -f "$LLVM_BUILD/lib/libLLVMBitWriter.a" ]; then
    rm -rf "$TOOLS_DIR/llvm-project"
    pwsh eng/pipelines/runtimelab/install-llvm.ps1 -CloneDir "$TOOLS_DIR" -Configs Release -Arch x64 -CI
fi
export LLVM_CMAKE_CONFIG=$TOOLS_DIR/llvm-project/build-release/lib/cmake/llvm
export LLVM_DIR=$LLVM_CMAKE_CONFIG

t0=$(date +%s)
./build.sh -ci -arch wasm -os browser -s clr.aot+libs -c Release "$OFFICIAL"
t1=$(date +%s)
./build.sh clr.llvmjit+clr.aot -a x64 -c Release -cross "$OFFICIAL" -ci
t2=$(date +%s)
./build.sh nativeaot.packages -os browser -a wasm -c Release "$OFFICIAL" -ci
t3=$(date +%s)
./build.sh libs+nativeaot.packages -a x64 -c Release -cross "$OFFICIAL" -ci
t4=$(date +%s)
echo "timing: wasm runtime+libs $((t1-t0))s, ILC $((t2-t1))s, target packages $((t3-t2))s, host libs+packages $((t4-t3))s"
ls -la artifacts/packages/Release/Shipping
df -h "$PWD"
