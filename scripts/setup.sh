#!/usr/bin/env sh
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo_root=$(CDPATH= cd -- "$script_dir/.." && pwd)
cd "$repo_root"

command -v cmake >/dev/null
command -v clang >/dev/null || command -v cc >/dev/null
command -v git >/dev/null
supported_python() {
  "$1" -c 'import sys; sys.exit(not ((3, 12) <= sys.version_info[:2] <= (3, 14)))'
}

if [ ! -e venv ]; then
  base_python=
  for candidate in python3 python3.14 python3.13 python3.12; do
    if command -v "$candidate" >/dev/null && supported_python "$candidate"; then
      base_python=$candidate
      break
    fi
  done
  if [ -z "$base_python" ]; then
    printf '%s\n' 'Setup requires Python 3.12–3.14. On macOS, run brew install python@3.14.' >&2
    exit 1
  fi
  "$base_python" -m venv venv
fi
if [ ! -x venv/bin/python ] || ! supported_python venv/bin/python; then
  printf '%s\n' 'The existing venv is unusable or uses an unsupported Python. Move it aside and rerun make setup.' >&2
  exit 1
fi
venv/bin/python -m pip install --only-binary=:all: -r requirements.txt

git submodule update --init --recursive
runtime_cmake=runtime/CMakeLists.txt
if ! test -f "$runtime_cmake" || ! grep -Fq 'add_library(jpl_runtime STATIC runtime.c pngstuff.c)' "$runtime_cmake"; then
  git -C runtime apply --check "$repo_root/patches/runtime-portability.patch"
  git -C runtime apply "$repo_root/patches/runtime-portability.patch"
fi
if ! grep -Fq 'POSITION_INDEPENDENT_CODE ON' "$runtime_cmake"; then
  git -C runtime apply --check "$repo_root/patches/runtime-pic.patch"
  git -C runtime apply "$repo_root/patches/runtime-pic.patch"
fi
if ! grep -Fq 'size_t align_type(uint8_t t)' runtime/runtime.c; then
  git -C runtime apply --check "$repo_root/patches/runtime-aggregate-show.patch"
  git -C runtime apply "$repo_root/patches/runtime-aggregate-show.patch"
fi
if ! grep -Fq 'static void jpl_arena_cleanup(void)' runtime/runtime.c; then
  git -C runtime apply --check "$repo_root/patches/runtime-arena-cleanup.patch"
  git -C runtime apply "$repo_root/patches/runtime-arena-cleanup.patch"
fi
if ! grep -Fq 'void jpl_retain(void *mem)' runtime/runtime.c; then
  git -C runtime apply --check "$repo_root/patches/runtime-reference-count.patch"
  git -C runtime apply "$repo_root/patches/runtime-reference-count.patch"
fi
if ! grep -Fq 'void write_image_parts(int64_t height' runtime/runtime.c; then
  git -C runtime apply --check "$repo_root/patches/runtime-image-write-abi.patch"
  git -C runtime apply "$repo_root/patches/runtime-image-write-abi.patch"
fi
if ! grep -Fq 'void read_image_parts(int64_t *height' runtime/runtime.c; then
  git -C runtime apply --check "$repo_root/patches/runtime-scalar-abi.patch"
  git -C runtime apply "$repo_root/patches/runtime-scalar-abi.patch"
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
venv/bin/python -m py_compile src/compiler.py src/llvm_backend.py src/spirv_gpu.py
gpu_runtime=$(sed -n 's/^JPL_GPU_RUNTIME_KIND:INTERNAL=//p' build/CMakeCache.txt)
if [ "$gpu_runtime" = vulkan ]; then
  printf '%s\n' 'GPU setup: Vulkan dispatcher built. Run vulkaninfo --summary to verify a hardware device.'
else
  printf '%s\n' 'GPU setup: CPU fallback stub built (no Vulkan development package detected).'
  printf '%s\n' 'For Ubuntu/WSL GPU builds: sudo apt install libvulkan-dev vulkan-tools'
fi
printf '%s\n' 'Setup complete. Use: venv/bin/python src/compiler.py -c program.jpl'
