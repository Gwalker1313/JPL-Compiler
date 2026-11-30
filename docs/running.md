# Running JPL programs locally

Build the CPU runtime once:

```text
make -C runtime
```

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

The present CPU lowering supports scalar `int`, `float`, and `bool` programs,
functions, conditionals, arithmetic, `show`, `print`, and assertions. Arrays,
images, structs, loops, and `time`/I/O remain intentionally rejected by the LLVM
backend; they need allocation/layout lowering and are not silently interpreted
with incorrect semantics.

The `gpu/jpl_gpu_stub.c` API is the fallback implementation when Vulkan is not
built. The Vulkan device dispatcher currently performs feature probing only;
descriptor upload/download, error buffers, and completed CPU array lowering
are still required before it can launch a module from `-g`. The manifest is an
artifact description, not yet an executable launch plan.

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
rank-1 integer SPIR-V subset; compiler-generated automatic offload still
requires loop-selection integration.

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
in one compiler invocation. The executable currently retains CPU lowering;
the combined output is the artifact contract that the automatic-selection
runtime will consume.

Set `JPLGPUDEBUG=1` when executing a `-c -g` build to print a dispatch trace.
This was verified on the Apple M4 Pro: the compiler-generated executable
dispatched `jpl_kernel_0.spv` and returned `[0, 2, 4, 6]`.
