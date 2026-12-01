#!/bin/bash
# Builds the LLVM tools that read the bitcode of the .NET 11 Emscripten 6.0.2 clang, from the same commit.
# Usage: build-llvm-tools.sh <source dir> <output bin dir>
set -euxo pipefail
COMMIT=ba8b85b327886a45b1574ba7b3a1cf8bd133a087
SRC=$(realpath -m "$1")
OUT=$(realpath -m "$2")
mkdir -p "$SRC"
cd "$SRC"
[ -d .git ] || git init -q
git remote get-url origin >/dev/null 2>&1 || git remote add origin https://github.com/dotnet/llvm-project.git
git fetch --depth 1 origin "$COMMIT"
git checkout -q FETCH_HEAD
cmake -S llvm -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DLLVM_TARGETS_TO_BUILD=WebAssembly -DLLVM_ENABLE_PROJECTS= \
    -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF \
    -DLLVM_ENABLE_ZSTD=OFF -DLLVM_ENABLE_ZLIB=OFF -DLLVM_ENABLE_LIBXML2=OFF -DLLVM_ENABLE_TERMINFO=OFF \
    -DLLVM_PARALLEL_LINK_JOBS=2
ninja -C build opt llvm-link llvm-dis llvm-as llvm-nm llvm-extract
mkdir -p "$OUT"
for t in opt llvm-link llvm-dis llvm-as llvm-nm llvm-extract; do cp build/bin/$t "$OUT/"; strip "$OUT/$t"; done
echo "$COMMIT" > "$OUT/../llvm-project-commit.txt"
"$OUT/opt" --version
