# Vulkan GPU offload contract

`python3 src/compiler.py -g program.jpl` type-checks the program and writes
`program.gpu/manifest.json`.  It also writes one `.spv` module for every loop
the current emitter can lower.  The default compiler path is unchanged.

The modules are Shader-flavor, logical-addressed SPIR-V 1.0 for Vulkan compute;
they are not OpenCL/Kernel SPIR-V produced from an LLVM pointer ABI.  Each
module has one `GLCompute` entry point named `main`, a 64-thread X local size,
an output storage buffer at descriptor set 0/binding 0, and a four-byte push
constant containing the flattened element count.  The host must dispatch
`ceil(element_count / 64)` workgroups and retain the CPU lowering as fallback.

The manifest is the handoff boundary for the future CPU/Vulkan runtime.  Before
launching, that runtime must check `shaderInt64` and, for float kernels,
`shaderFloat64` plus the needed Vulkan float-controls properties; it must also
reject zero loop bounds and sizes that cannot be represented by the current
uint32 dispatch count. Float arithmetic results carry `NoContraction`, but
that alone does not establish JPL's signed-zero/NaN/infinity guarantees.

## Current semantic boundary

The emitter deliberately accepts only rank-1 `array` loops whose result is an
`int` or `float`, whose body is made from the loop variable, literals, unary
minus, and `+`, `-`, or `*`. It emits 64-bit integer or float storage values
for that subset, subject to the required device features and float controls.
Everything else is described as ineligible in the
manifest and must remain on the CPU:

- captured scalars/arrays, function calls and struct/`rgba` expressions;
- rank-N flattening, input descriptors and structure-of-arrays conversion;
- conditionals, indexing, divide/modulo checks and device error reporting;
- `sum` reductions (especially float sums, whose parallel order is not exact).

This is intentional semantic protection, not an optimization decision.  For
example, emitting unchecked division, `OpSelect` for a conditional branch that
can fail, or parallel float reduction would violate JPL's runtime-error or
bit-exactness requirements.

## Runtime and Windows notes

Contrary to the handoff's premise, `runtime/` contains C source and a complete
ABI description in `runtime/README.md`, not only precompiled binaries.  Its
present Makefile is macOS/x86-64-specific (`-arch x86_64`), so a Windows build
should add a separate MSVC/Vulkan-runtime build rather than altering the macOS
path.  The existing CPU runtime cannot be called by a shader.  A Vulkan host
runtime will need an error buffer, buffer layout conversion (JPL `rgba` is AoS;
the GPU design should use SoA), and CPU fallback before image workloads can be
offloaded.

Validate generated modules on the Windows target with the Vulkan SDK:

```text
spirv-val --target-env vulkan1.0 program.gpu/jpl_kernel_0.spv
vulkaninfo --summary
```

The local development machine has neither `spirv-val` nor a Vulkan device, so
the repository tests check the binary header, manifest, and conservative
eligibility policy only.
