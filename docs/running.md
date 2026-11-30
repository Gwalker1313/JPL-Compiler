# Running JPL programs locally

After cloning, initialize the compiler and its pinned runtime submodule once:

```text
make setup
```

The setup command initializes `runtime/` from the configured upstream
submodule and applies the repository-tracked portability patch. Do not commit
the resulting local modifications inside `runtime/`; the patch in
`patches/runtime-portability.patch` is the source of truth for this project.

Compile and link a supported JPL program:

```text
python3 src/compiler.py -c examples/subtract.jpl
arch -x86_64 examples/subtract
```

`-c` leaves only the executable beside the source. It generates LLVM IR,
bitcode, and an x86-64 Mach-O object temporarily, then links the object with
`runtime/runtime.a`, zlib, and libm. Add `-k` to retain those intermediate
`.ll`, `.bc`, and `.o` files for inspection. The compiler finds `llvm-as` and
`llc` on `PATH` (or via `LLVM_AS` / `LLC`); Homebrew is only a macOS fallback.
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
integer-only M4 Pro accurately. Its standalone runner can launch the current
rank-1 integer SPIR-V subset, and compiler-generated executables use the same
dispatcher automatically.

## Validated integer GPU kernel workflow

For a rank-1 integer loop in the currently supported GPU subset, emit and
validate the shader before dispatching it:

```text
python3 src/compiler.py -g tests/array_loop.jpl
spirv-val --target-env vulkan1.0 tests/array_loop.gpu/jpl_kernel_0.spv
cmake -S gpu -B gpu/build
cmake --build gpu/build
./gpu/build/jpl_gpu_runner tests/array_loop.gpu/jpl_kernel_0.spv 4
```

The runner creates the storage buffer, dispatches the shader, waits for the
queue, and prints the copied-back `int64` values. It is intentionally limited
to integer output: a device with `shaderFloat64 = false`, such as the observed
Apple M4 Pro Vulkan-on-Metal device, is required to use CPU fallback for float
kernels.

This path was verified on the project's Apple M4 Pro Vulkan-on-Metal device
with `tests/array_loop.jpl`, producing `0`, `2`, `4`, and `6` after device
readback.

Use `-c -g` to build the CPU executable and its sibling GPU artifact directory
in one compiler invocation. Eligible rank-1 integer array loops dispatch to
Vulkan, return a GPU-backed host-visible JPL array, and retain CPU fallback
for an unavailable GPU or unsupported input. The same path supports rank-1
`float` loops only on devices reporting `shaderFloat64`; the M4 Pro uses CPU
fallback for them. A second eligible loop may read one matching GPU-backed
rank-1 array as a Vulkan input buffer, avoiding an intermediate host copy.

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
