# Avalonia NativeAOT-LLVM packages

This branch is dotnet/runtimelab `feature/NativeAOT-LLVM` at `9954350a58ede8b8eaaeb24112ca4f1e78cc527c`, plus the patches that
the Avalonia browser worker compositor needs, plus `.github/workflows/avalonia-naot-llvm.yml`. The workflow builds:

| Package | Content |
|---|---|
| `Microsoft.DotNet.ILCompiler.LLVM`, `runtime.linux-x64.Microsoft.DotNet.ILCompiler.LLVM`, `runtime.browser-wasm.Microsoft.DotNet.ILCompiler.LLVM` | the NativeAOT-LLVM compiler and runtime packs, built from this branch like the runtimelab official build |
| `Avalonia.NativeAotLlvm.RuntimeBitcode.browser-wasm` | the native runtime as LLVM bitcode (`-flto -matomics -mbulk-memory`, Emscripten 6.0.2 clang from the .NET 11 `wasm-tools` workload), in `runtimes/browser-wasm/bitcode/`, and the bundle scripts in `tools/bundle/` |
| `Avalonia.NativeAotLlvm.LlvmTools.linux-x64` | `llvm-link`, `llvm-dis`, `llvm-as`, `llvm-nm`, `llvm-extract` 23.1.0 from dotnet/llvm-project `ba8b85b327886a45b1574ba7b3a1cf8bd133a087`, in `tools/bin/` |
| `Avalonia.NativeAotLlvm.Opt.linux-x64` | `opt` from the same build, in `tools/bin/` (a separate package, because the feed limits the package size) |

All packages of one run share one version, `10.0.0-avalonia.<date stamp>.<run number>`. The workflow pushes them to
`https://nuget.avaloniaui.net/feeds/runtime-experiments/v3/index.json` (anonymous restore) and uploads them as the
`nupkgs` artifact of the run.

Scripts:
- `build-ilc-packages.sh` runs in the runtimelab cross-build container and follows `eng/pipelines/runtimelab-official.yml`.
- `build-runtime-bitcode.sh` builds the bitcode runtime on the runner.
- `build-llvm-tools.sh` builds the LLVM tools.
- `bundle/bundle.sh` turns the ILC output of a library and the bitcode runtime into `libavc.a`: one internalized wasm object
  that exports only the `avc_*` functions. It runs from the package, as `bash tools/bundle/bundle.sh <ilc-native-dir> <out-dir>`.
- `pack/` packs the bitcode runtime with the bundle scripts, and the tools.
