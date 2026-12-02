# JPL-Compiler

Repository for relevant coursework pertaining to CS4470 (Compilers) at the University of Utah as authored by Griffin Walker.

Instructions for assignments can be found under [this repo](https://github.com/utah-cs4470-sp25/class) while the grader can be found under [this repo](https://github.com/utah-cs4470-fa26/class).

## Installation

The compiler has a Python front end, an LLVM native-code backend, a C runtime,
and an optional Vulkan compute runtime. Install the following before building.

| Component | macOS | Linux / WSL | Windows (native) |
| --- | --- | --- | --- |
| Python | Python 3.12–3.14 and `requirements.txt` | Python 3.12–3.14 and `requirements.txt` | Python 3.12–3.14 and `requirements.txt` |
| Linker driver | `clang` (Xcode or LLVM) | `clang` | `clang` on `PATH` |
| Build tools | Xcode Command Line Tools, CMake, GNU Make | CMake, Make/Ninja, C compiler | CMake, Visual Studio Build Tools or LLVM toolchain |
| Image runtime | libpng headers/library | libpng development package | libpng development package/build |
| GPU support (optional) | LunarG Vulkan SDK with Vulkan-on-Metal | Vulkan SDK/loader and a driver | LunarG Vulkan SDK and vendor Vulkan driver |

On macOS with Homebrew, a typical CPU/GPU development installation is:

```sh
xcode-select --install
brew install python@3.14 cmake make libpng
```

Install the macOS Vulkan SDK separately from LunarG when GPU offload is wanted.
The project has been successful with Vulkan-on-Metal on Apple Silicon for a
currently supported integer GPU subset.

On Ubuntu/Debian Linux or WSL, install the CPU prerequisites with:

```sh
sudo apt install python3 python3-venv cmake make clang libpng-dev
```

For Vulkan GPU offload, also install the development package and diagnostic
tool, then verify that `vulkaninfo --summary` lists a hardware GPU rather than
only `llvmpipe`:

```sh
sudo apt install libvulkan-dev vulkan-tools
vulkaninfo --summary
```

CPU compilation does not require Vulkan. `make setup` reports whether it built
the real Vulkan dispatcher or the CPU-fallback stub.

The runtime is an upstream Git submodule. This repository tracks its exact
revision plus a small portability patch (CMake integration, Windows timing,
and reliable runtime build paths); setup applies that patch automatically.
WSL is the recommended Windows development route. Native Windows can use the
PowerShell setup script when its LLVM, CMake, and libpng dependencies are
available.

## Setup and use

Clone the project and run setup. Setup selects Python 3.12–3.14, creates
`venv/`, and installs the Python requirements from prebuilt wheels.

```sh
git clone --recurse-submodules <repository-url>
cd JPL-Compiler
make setup
```

`make setup` also initializes the submodule when starting from a plain clone.

The Unix setup wrapper verifies the required tools, initializes and patches the
runtime submodule, configures CMake, builds the runtime, and checks the Python
compiler modules. On Windows PowerShell use:

```powershell
.\scripts\setup.ps1
```

Run the following commands from the repository root. On macOS, Linux, and
WSL, use `venv/bin/python` directly or let `make run` select it.
Activation is optional. To use `python` as shorthand, run
`. venv/bin/activate` in your current shell. `make activate` prints that command.

Compile and run a JPL program on the CPU:

```sh
venv/bin/python src/compiler.py -c path/to/program.jpl
./path/to/program
```

The equivalent Make command compiles the program. Run the resulting executable separately.

```sh
make run FLAGS=-c TEST=path/to/program.jpl
```

On native Windows, invoke the project interpreter from PowerShell:

```powershell
.\venv\Scripts\python.exe src/compiler.py -c path/to/program.jpl
```

Build both CPU fallback and GPU artifacts:

```sh
venv/bin/python src/compiler.py -c -g tests/array_loop.jpl
JPLGPUDEBUG=1 ./tests/array_loop
```

### Optional macOS workflow without a virtual environment

For a checkout whose runtime has already been set up, you can invoke the
compiler with Homebrew Python 3.14 and install the Python requirements into
a user-owned directory. Homebrew LLVM is useful for general LLVM development.
JPL's `llvmlite` Python wheel supplies the LLVM libraries used by the compiler.

```sh
brew install python@3.14
python3.14 -m pip install --only-binary=:all: \
  --target "$HOME/.local/lib/jpl-python314" -r requirements.txt
PYTHONPATH="$HOME/.local/lib/jpl-python314" \
  python3.14 src/compiler.py -c examples/blur.jpl
(cd examples && ./blur)
```

This invocation uses Python 3.14 explicitly. `make setup` and `make run`
still use the project's `venv/`.

## Compiler options

On Unix, invoke the compiler as `venv/bin/python src/compiler.py [options] program.jpl`.
Use `.\venv\Scripts\python.exe` as the interpreter on native Windows.
A source file is required. Options may appear before or after it.

| Option | Result |
| --- | --- |
| `-l` | Lex only. Prints tokens and stops before parsing. |
| `-p` | Parse only. Prints the AST and stops before type checking. |
| `-t` | Type-check only. Prints the checked AST and stops before code generation. |
| `-c` | Build and verify LLVM IR, emit a native object, and link the executable beside the source. |
| `-g` | Generate `<program>.gpu/manifest.json` and eligible Vulkan SPIR-V modules. With `-c`, link runtime GPU selection into the executable. |
| `-k` | Keep LLVM IR, bitcode, and object files beside the source (`<program>.ll`, `<program>.bc`, and `<program>.o`). |

Useful combinations:

```sh
# Native CPU executable only.
venv/bin/python src/compiler.py -c program.jpl

# SPIR-V manifest/modules only; no native executable.
venv/bin/python src/compiler.py -g program.jpl

# Native executable with automatic Vulkan dispatch and CPU fallback.
venv/bin/python src/compiler.py -c -g program.jpl

# Preserve LLVM intermediates for inspection.
venv/bin/python src/compiler.py -c -g -k program.jpl
```

`-l`, `-p`, and `-t` are inspection endpoints: if supplied, the compiler
stops at that phase rather than continuing to `-c` or `-g`.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `JPLGPUDEBUG=1` | Print selected-device, dispatch, cache, and CPU-fallback diagnostics at runtime. |
| `JPLRTDEBUG=1` | Print selected C runtime diagnostics, including allocations and runtime entry. |
| `CC` | Override the native linker/compiler driver; defaults to `clang`. |
| `VK_DRIVER_FILES` | Select a Vulkan ICD for one process; useful for testing a local Mesa/Dozen build under WSL. |
| `MESA_D3D12_DEFAULT_ADAPTER_NAME` | Select a D3D12 adapter by name under Mesa/WSL, for example `AMD` or `NVIDIA`. |

For example, run a WSL/Dozen build against the local ICD with diagnostics:

```sh
MESA_D3D12_DEFAULT_ADAPTER_NAME=AMD \
VK_DRIVER_FILES="$HOME/.local/mesa-dzn/share/vulkan/icd.d/dzn_icd.x86_64.json" \
JPLGPUDEBUG=1 \
./program
```

## Current capability

`-c` builds typed LLVM IR with `llvmlite.ir`, verifies it and emits native
objects with `llvmlite.binding`, then links the JPL C runtime using `clang`.
The bindings supply LLVM, so setup only needs a separate linker driver.
The CPU backend supports the JPL scalar types, functions and
conditionals, checked integer division/modulo, arrays and multidimensional
array/sum loops, structs, images, `show`, `print`, `time`, assertions, and
the runtime image operations. CPU code is the semantic authority for every
program.

`-g` writes SPIR-V artifacts beside the source as `<program>.gpu/`, including
`manifest.json`. `-c -g` additionally produces one native executable with
automatic runtime selection: an eligible Vulkan kernel is used when dispatch
succeeds; otherwise that exact operation executes through the LLVM CPU path.
It is therefore safe to use `-c -g` on machines without Vulkan hardware.

The Vulkan subset currently supports:

- Map-style `array` loops of rank 1–4 with runtime dimensions.
- `int` maps; `float` maps only on devices with `shaderFloat64`.
- One to sixteen same-typed, GPU-resident input arrays and chained map loops.
- Arithmetic, comparisons, scalar conditionals, pure JPL function inlining,
  and checked integer `/` and `%` through a GPU error buffer plus CPU fallback.
- `sum` loops as a GPU map followed by a deterministic sequential CPU fold.
- `rgba` output arrays using a defined 32-byte (`r`, `g`, `b`, `a` float64)
  storage-buffer layout. These also require `shaderFloat64`.

The current GPU subset deliberately falls back to CPU for general structs,
nested arrays, aggregate inputs, image read/write residency, logical
short-circuiting, recursive or effectful functions, and any operation whose
JPL behavior cannot yet be preserved in a shader. GPU-resident chaining avoids
intermediate CPU copies, but it is not yet single-dispatch kernel fusion.

The ABI rules are documented in [`docs/GPU_ABI.md`](docs/GPU_ABI.md).

## GPU validation and diagnostics

Check that Vulkan exposes a hardware GPU rather than a software device such as
`llvmpipe`:

```sh
vulkaninfo --summary
```

Compile, validate, and run an eligible program:

```sh
venv/bin/python src/compiler.py -c -g tests/array_loop.jpl
spirv-val tests/array_loop.gpu/jpl_kernel_0.spv
JPLGPUDEBUG=1 arch -x86_64 tests/array_loop   # macOS runtime target
```

`JPLGPUDEBUG=1` reports the selected Vulkan device, feature availability,
dispatches, cache state, and why any dispatch used CPU fallback. On Linux/WSL
run the executable directly (without `arch -x86_64`).

For a performance-oriented chained-map example:

```sh
venv/bin/python src/compiler.py -c -g gpu_benchmark.jpl
JPLGPUDEBUG=1 ./gpu_benchmark
```

The first timed dispatch includes device and pipeline setup. Compare repeated
cached runs and use the debug trace to confirm that kernels actually ran on
the selected hardware GPU. See [`docs/running.md`](docs/running.md) for
additional command details.
