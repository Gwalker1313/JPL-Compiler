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
`.ll`, `.bc`, and `.o` files for inspection. Use `CC=/path/to/clang` if
`clang` is not on `PATH`.

The present CPU lowering supports scalar `int`, `float`, and `bool` programs,
functions, conditionals, arithmetic, `show`, `print`, and assertions. Arrays,
images, structs, loops, and `time`/I/O remain intentionally rejected by the C
backend; they need allocation/layout lowering and are not silently interpreted
with incorrect semantics.

The `gpu/jpl_gpu_stub.c` API is the fallback implementation for macOS. It
always selects the CPU path. A Windows Vulkan implementation needs the Vulkan
SDK, a physical device feature report, descriptor upload/download, error
buffer handling, and the completed CPU array lowering before it can safely
launch a module from `-g`.
