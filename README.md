# JPL-Compiler

Repository for relevant coursework pertaining to CS4470 (Compilers) at the University of Utah as authored by Griffin Walker.

Instructions for assignments can be found under [this repo](https://github.com/utah-cs4470-sp25/class) while the grader can be found under [this repo](https://github.com/utah-cs4470-fa26/class).

## Installation

The compiler has a Python front end, an LLVM native-code backend, a C runtime,
and an optional Vulkan compute runtime. Install the following before building.

| Component | macOS | Linux / WSL | Windows (native) |
| --- | --- | --- | --- |
| Python | Python 3.12+ | Python 3.12+ | Python 3.12+ |
| LLVM tools | LLVM with `clang`, `llvm-as`, `llc` | LLVM with `clang`, `llvm-as`, `llc` | LLVM package with `clang`, `llvm-as`, `llc` on `PATH` |
| Build tools | Xcode Command Line Tools, CMake, GNU Make | CMake, Make/Ninja, C compiler | CMake, Visual Studio Build Tools or LLVM toolchain |
| Image runtime | libpng headers/library | libpng development package | libpng development package/build |
| GPU support (optional) | LunarG Vulkan SDK with Vulkan-on-Metal | Vulkan SDK/loader and a driver | LunarG Vulkan SDK and vendor Vulkan driver |

On macOS with Homebrew, a typical CPU/GPU development installation is:

```sh
xcode-select --install
brew install python llvm cmake make libpng
```

Install the macOS Vulkan SDK separately from LunarG when GPU offload is wanted.
The project has been successful with Vulkan-on-Metal on Apple Silicon for a
currently supported integer GPU subset.

On Ubuntu/Debian Linux or WSL, install the CPU prerequisites with:

```sh
sudo apt install python3 cmake make clang llvm libpng-dev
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

Clone with submodules and run one setup command after installing the
prerequisites:

```sh
git clone --recurse-submodules <repository-url>
cd JPL-Compiler
make setup
```

`make setup` also initializes the submodule, so a plain clone works as well:

```sh
git clone <repository-url>
cd JPL-Compiler
make setup
```

The Unix setup wrapper verifies the required tools, initializes and patches the
runtime submodule, configures CMake, builds the runtime, and checks the Python
compiler modules. On Windows PowerShell use:

```powershell
.\scripts\setup.ps1
```

Compile and run a JPL program on the CPU:

```sh
python3 src/compiler.py -c path/to/program.jpl
arch -x86_64 path/to/program       # macOS current runtime target
```

Build both CPU fallback and GPU artifacts:

```sh
python3 src/compiler.py -c -g tests/array_loop.jpl
JPLGPUDEBUG=1 arch -x86_64 tests/array_loop
```

The GPU path is currently conservative: rank-1 integer array loops in the
supported SPIR-V subset can dispatch through Vulkan, and a subsequent eligible
map may consume one matching GPU-backed array without an intermediate host
copy. Rank-1 float maps use the same path on devices with `shaderFloat64`;
they automatically use CPU lowering elsewhere. See
[`docs/running.md`](docs/running.md) for validation and benchmarking.
