#!/usr/bin/env sh
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo_root=$(CDPATH= cd -- "$script_dir/.." && pwd)
cd "$repo_root"

command -v python3 >/dev/null
command -v cmake >/dev/null
command -v clang >/dev/null || command -v cc >/dev/null
command -v llvm-as >/dev/null
command -v llc >/dev/null
command -v git >/dev/null

git submodule update --init --recursive
runtime_patch="$repo_root/patches/runtime-portability.patch"
if ! git -C runtime apply --reverse --check "$runtime_patch" >/dev/null 2>&1; then
  git -C runtime apply --check "$runtime_patch"
  git -C runtime apply "$runtime_patch"
fi

cmake_args='-DJPL_BUILD_GPU=ON'
if [ "$(uname -s)" = Darwin ]; then
  cmake_args="$cmake_args -DCMAKE_OSX_ARCHITECTURES=x86_64"
fi
# shellcheck disable=SC2086
cmake -S . -B build $cmake_args
cmake --build build
if [ "$(uname -s)" = Darwin ]; then
  # The course runtime bundles a matching x86-64 libpng archive for the
  # current LLVM CPU target.
  make -C runtime
fi
python3 -m py_compile src/compiler.py src/llvm_backend.py src/spirv_gpu.py
printf '%s\n' 'Setup complete. Use: python3 src/compiler.py -c program.jpl'
