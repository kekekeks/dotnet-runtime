#!/bin/bash
# Builds the native runtime for browser-wasm as LLVM bitcode (-flto) with the Emscripten 6.0.2 clang (23.1.0)
# from the .NET 11 wasm-tools workload, and copies the libraries the Avalonia bundle step links to $1.
# Environment: EMSDK_TOOLS (the workload's Microsoft.NET.Runtime.Emscripten.6.0.2.Sdk.linux-x64/<ver>/tools),
# OFFICIAL_BUILD_ID, EM_CACHE (writable Emscripten cache).
set -euxo pipefail
OUT=$(realpath -m "$1")
: "${EMSDK_TOOLS:?}"
E=${EMSDK_TOOLS%/}
export EMSDK=$E EMSDK_PATH=$E
export DOTNET_EMSCRIPTEN_LLVM_ROOT=$E/bin
export DOTNET_EMSCRIPTEN_BINARYEN_ROOT=$E
export DOTNET_EMSCRIPTEN_NODE_JS=${E/Emscripten.6.0.2.Sdk/Emscripten.6.0.2.Node}/bin/node
export EM_CACHE=${EM_CACHE:-$HOME/.cache/avc-emcache} EM_FROZEN_CACHE=0
# Atomics and bulk memory, so that Interlocked is real in the shared-memory module.
export EXTRA_CFLAGS="-flto -matomics -mbulk-memory"
export EXTRA_CXXFLAGS="-flto -matomics -mbulk-memory"

./build.sh -subset clr.nativeaotruntime+libs.native -os browser -arch wasm -c Release -ci "/p:OfficialBuildId=$OFFICIAL_BUILD_ID"

mkdir -p "$OUT"
SDK=artifacts/bin/coreclr/browser.wasm.Release/aotsdk
NATIVE=$(ls -d artifacts/bin/native/net*-browser-Release-wasm | head -1)
cp "$SDK"/libbootstrapperdll.o "$SDK"/libPortableRuntime.a "$SDK"/libstandalonegc-disabled.a \
   "$SDK"/libaotminipal.a "$SDK"/libWasmExceptionHandling.a "$SDK"/libStackTraceIpCanary.o "$OUT"/
cp "$NATIVE"/libSystem.Native.a "$NATIVE"/libSystem.Native.TimeZoneData.Invariant.a "$OUT"/
git rev-parse HEAD > "$OUT"/runtimelab-commit.txt
# Every member must be bitcode.
for a in "$OUT"/*.a; do
    for m in $("$E/bin/llvm-ar" t "$a"); do
        [ "$("$E/bin/llvm-ar" p "$a" "$m" | head -c 2)" = "BC" ] || { echo "not bitcode: $a($m)"; exit 1; }
    done
done
ls -la "$OUT"
