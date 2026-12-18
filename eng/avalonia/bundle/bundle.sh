#!/bin/bash
# Turns NativeAOT-LLVM bitcode (ILC output plus the bitcode runtime libraries) into one internalized
# wasm object, archived as libavc.a. Only the avc_* exports (and Emscripten's own symbols) stay global.
#
# Usage: bundle.sh <ilc-native-dir> <out-dir>
# Environment:
#   AVC_LLVM_DIR        LLVM tools that read the clang bitcode (opt, llvm-link, llvm-dis, llvm-as)
#   AVC_EMSDK_TOOLS     Emscripten pack tools folder (clang, llvm-ar, llvm-nm)
#   AVC_RUNTIME_BC_DIR  folder with the bitcode runtime libraries, by default the one of this package
set -euo pipefail

ILC_DIR=$(realpath "$1")
OUT=$(realpath -m "$2")
HERE=$(dirname "$(realpath "$0")")
RT=${AVC_RUNTIME_BC_DIR:-$HERE/../../runtimes/browser-wasm/bitcode}
LLVM=${AVC_LLVM_DIR:?bundle: set AVC_LLVM_DIR}
EMT=${AVC_EMSDK_TOOLS:?bundle: set AVC_EMSDK_TOOLS}
EMCC_ROOT=$EMT/emscripten
CLANG=$EMT/bin/clang
NM=$EMT/bin/llvm-nm
AR=$EMT/bin/llvm-ar

mkdir -p "$OUT/work"
W=$OUT/work
rm -f "$W"/*.bc "$W"/*.ll "$OUT/libavc.a" "$OUT/avc.o"

# 1. The ILC output: code as bitcode, data and some code as wasm objects.
ILC_BC=("$ILC_DIR"/*.bc)
[ -e "${ILC_BC[0]}" ] || { echo "bundle: no .bc files in $ILC_DIR" >&2; exit 1; }
ILC_OBJ=()
for f in "$ILC_DIR"/*.o; do
    [ "$(head -c 4 "$f" | od -An -c | tr -d ' ')" = '\0asm' ] && ILC_OBJ+=("$f")
done

# 2. The bitcode runtime. Archive members are picked with static linker rules.
RT_OBJECTS=("$RT/libbootstrapperdll.o" "$RT/libStackTraceIpCanary.o")
RT_ARCHIVES=(
    "$RT/libPortableRuntime.a"
    "$RT/libstandalonegc-disabled.a"
    "$RT/libaotminipal.a"
    "$RT/libWasmExceptionHandling.a"
    "$RT/libSystem.Native.a"
    "$RT/libSystem.Native.TimeZoneData.Invariant.a"
)
for f in "${RT_OBJECTS[@]}" "${RT_ARCHIVES[@]}"; do [ -e "$f" ] || { echo "bundle: missing $f" >&2; exit 1; }; done
rm -rf "$W/ar"
# The clang 23 bootstrapper goes first, so that the linked module keeps its data layout.
mapfile -t INPUTS < <(python3 -I "$HERE/select_members.py" "$LLVM/llvm-nm" "$EMT/bin/llvm-ar" "$W" \
    "${RT_OBJECTS[@]}" "${ILC_BC[@]}" "${ILC_OBJ[@]}" -- "${RT_ARCHIVES[@]}" | grep -v -F -x -f <(printf '%s\n' "${ILC_OBJ[@]}"))

echo "bundle: llvm-link ${#ILC_BC[@]} ILC modules + ${#INPUTS[@]} inputs in total"
"$LLVM/llvm-link" "${INPUTS[@]}" -o "$W/linked.bc" 2> >(grep -v -e '^$' -e 'different data layouts' >&2)

# 3. One logical runtime thread for any wasm thread: no thread_local on definitions.
"$LLVM/llvm-dis" "$W/linked.bc" -o "$W/linked.ll"
python3 -I "$HERE/strip_tls.py" "$W/linked.ll" "$W/notls.ll"
python3 -I "$HERE/rename_symbols.py" "$W/notls.ll" "$W/renamed.ll" "$HERE/import-renames.txt"
python3 -I "$HERE/fix_return_types.py" "$W/renamed.ll" "$W/fixed.ll"
"$LLVM/llvm-as" "$W/fixed.ll" -o "$W/notls.bc"

# 4. Internalize everything except the ABI exports, the symbols Emscripten looks up by name,
#    and the definitions that the ILC wasm objects use.
"$LLVM/llvm-nm" --defined-only -j "$W/notls.bc" | grep -E '^(avc_|__em_js__|__em_lib_deps_|__em_asm)' | sort -u > "$W/keep.txt"
cp "$W/keep.txt" "$W/keep-ir.txt"
for f in "${ILC_OBJ[@]}"; do "$NM" -u -j "$f"; done | sort -u >> "$W/keep-ir.txt"
echo "bundle: exports: $(tr '\n' ' ' < "$W/keep.txt")"
"$LLVM/opt" -passes='internalize,globaldce' -internalize-public-api-file="$W/keep-ir.txt" "$W/notls.bc" -o "$W/internal.bc"

# 5. One wasm object, built for the shared-memory host module.
"$CLANG" -target wasm32-unknown-emscripten -c -O2 "$W/internal.bc" -o "$W/bitcode.o" \
    -matomics -mbulk-memory -msimd128 -mnontrapping-fptoint \
    -fwasm-exceptions -mllvm -wasm-use-legacy-eh=0 \
    -mllvm -combiner-global-alias-analysis=false -mllvm -disable-lsr
# A call whose IR signature does not match its callee compiles to a trapping stub.
INVALID_CALLS=$("$LLVM/llvm-nm" "$W/bitcode.o" | grep bitcast_invalid || true)
if [ -n "$INVALID_CALLS" ]; then
    echo "bundle: warning: calls with mismatched signatures trap at run time:" >&2
    echo "$INVALID_CALLS" | sed 's/^/bundle:   /' >&2
fi

# 6. Merge with the ILC wasm objects, then hide what the bitcode step could not internalize.
"$EMT/bin/wasm-ld" -r --no-check-features -o "$W/merged.o" "$W/bitcode.o" "${ILC_OBJ[@]}"
python3 -I "$HERE/localize.py" "$W/merged.o" "$OUT/avc.o" "$W/keep.txt"
"$AR" rcs "$OUT/libavc.a" "$OUT/avc.o"

"$NM" "$OUT/avc.o" > "$OUT/libavc.nm.txt"
echo "bundle: $OUT/libavc.a"
echo "bundle: global defined: $(grep -cE ' [A-TV-Z] ' "$OUT/libavc.nm.txt" || true), undefined: $(grep -c ' U ' "$OUT/libavc.nm.txt" || true)"
