#!/usr/bin/env sh
set -eu

command -v python3 >/dev/null
command -v cmake >/dev/null
command -v clang >/dev/null || command -v cc >/dev/null
command -v llvm-as >/dev/null
command -v llc >/dev/null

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
