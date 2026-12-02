# Running JPL programs locally

After cloning, create the project Python environment and build the runtime:

```text
make setup
. venv/bin/activate
```

Setup installs the LLVM bindings in `venv/` and initializes `runtime/` from the upstream
submodule and applies the repository-tracked patches in `patches/`.

Compile and link a supported JPL program:

```text
python3 src/compiler.py -c examples/subtract.jpl
arch -x86_64 examples/subtract
```

`-c` builds and verifies LLVM IR in memory, emits a temporary native object,
and links it with the platform runtime. Add `-k` to save `.ll`, `.bc`, and
`.o` files beside the source for inspection. The LLVM bindings handle object
emission, and `clang` handles linking.
Use `CC=/path/to/clang` if `clang` is not on `PATH`.

The CPU lowering supports scalar `int`, `float`, and `bool` programs,
functions, conditionals, arithmetic, arrays and array/sum loops, structs,
images, `time`, `show`, `print`, and assertions. Unsupported operations report
a compiler error rather than being silently reinterpreted.

The `gpu/jpl_gpu_stub.c` API is the normal fallback when Vulkan is unavailable
or an emitted kernel cannot be dispatched. A `-c -g` executable automatically
selects a validated Vulkan kernel when its required features are available;
otherwise it executes the same LLVM CPU lowering.

To build the Vulkan feature dispatcher and its probe on a machine with the
Vulkan SDK installed:

```text
cmake -S gpu -B gpu/build
cmake --build gpu/build
./gpu/build/jpl_gpu_probe
```

The dispatcher creates a portability-enumerated instance on macOS and enables
only features reported by the selected device. It can therefore report an
integer-only M4 Pro accurately. The standalone runner is intentionally a
small rank-1 integer diagnostic; compiler-generated executables use the full
dispatcher ABI automatically.

## GPU kernel workflow

Emit and validate a shader before dispatching it:

```text
python3 src/compiler.py -g tests/array_loop.jpl
spirv-val --target-env vulkan1.0 tests/array_loop.gpu/jpl_kernel_0.spv
cmake -S gpu -B gpu/build
cmake --build gpu/build
./gpu/build/jpl_gpu_runner tests/array_loop.gpu/jpl_kernel_0.spv 4
```

The runner creates a storage buffer, dispatches the shader, waits for the
queue, and prints copied-back `int64` values. It is intentionally limited to
that diagnostic format. Compiler-generated programs support rank-1–4 scalar
maps with runtime dimensions, multi-input GPU-resident map chains, checked
integer division/modulo, and GPU-mapped deterministic sums. Float and `rgba`
kernels require `shaderFloat64`; an Apple M4 Pro Vulkan-on-Metal device uses
the CPU fallback for those kernels.

This path was verified on the project's Apple M4 Pro Vulkan-on-Metal device
with `tests/array_loop.jpl`, producing `0`, `2`, `4`, and `6` after device
readback.

Use `-c -g` to build the CPU executable and its sibling GPU artifact directory
in one compiler invocation. Eligible kernels dispatch to Vulkan, return a
GPU-backed host-visible JPL array, and retain CPU fallback for an unavailable
GPU, missing feature, shader error, or unsupported input. Subsequent eligible
loops can consume matching GPU-backed arrays without an intermediate host
copy. This is chaining, not yet single-dispatch fusion.

Set `JPLGPUDEBUG=1` when executing a `-c -g` build to print a dispatch trace.
This was verified on the Apple M4 Pro: the compiler-generated executable
dispatched `jpl_kernel_0.spv` and returned `[0, 2, 4, 6]`.

## CPU versus GPU benchmark

`gpu_benchmark.jpl` allocates 16 million `int64` elements, then applies the
same second GPU-eligible map twice. The first timed line includes device setup
and the first pipeline; the second proves GPU-input chaining and creates the
transform pipeline; the third repeats that transform and should use its cached
pipeline.

```text
python3 src/compiler.py -c gpu_benchmark.jpl
arch -x86_64 ./gpu_benchmark

python3 src/compiler.py -c -g gpu_benchmark.jpl
JPLGPUDEBUG=1 arch -x86_64 ./gpu_benchmark
```

The GPU trace identifies both pipeline cache state and whether the second loop
uses a GPU input buffer. This benchmark remains end-to-end: buffer allocation
and synchronization are included in the reported time.
