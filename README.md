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

On Ubuntu/Debian Linux or WSL, install the equivalent packages, for example:

```sh
sudo apt install python3 cmake make clang llvm libpng-dev
```

Install the Vulkan SDK and a functioning Vulkan driver separately for GPU
offload. CPU compilation does not require Vulkan.

Native Windows support requires a Windows-built JPL runtime and matching LLVM
target/link configuration. Until that runtime build is supplied, WSL is the
recommended Windows development route.

## Setup and use

From the repository root, run one setup command after the prerequisites are
installed:

```sh
make setup
```

The Unix setup wrapper verifies the required tools, configures CMake, builds
the runtime, and checks the Python compiler modules. On Windows PowerShell use:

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
