import sys
import gc
import subprocess
import os
import platform
import shutil
from pathlib import Path
from source_file import SourceFile
from lexer import Lexer
from parser import Parser
from typechecker import TypeChecker
from spirv_gpu import emit_gpu_artifacts
from llvm_backend import LLVMBackend, LLVMBackendError

# Default recursion limit is 1000 and we can
# pretty easily go past that on accident.
sys.setrecursionlimit(10000)
# Garbage collection is by default ran at 700 
# objects for persistent programs, but we're a
# compiler so that's not applicable to us.
# Ref counted objects are still handled, but 
# cyclical stuff is now dealt with later).
gc.set_threshold(200_000, 20, 20)

def native_target():
    """Returns the LLVM triple and linker arguments for the host CPU ABI."""
    system = platform.system()
    if system == "Darwin":
        # The checked-in runtime archive is x86-64 Mach-O.
        return "x86_64-apple-macosx14.0.0", ["-arch", "x86_64"]
    if system == "Linux":
        return "x86_64-pc-linux-gnu", []
    if system == "Windows":
        return "x86_64-pc-windows-msvc", []
    raise RuntimeError(f"unsupported host platform: {system}")

def llvm_tool(name):
    """Find an LLVM program without making Homebrew part of the ABI."""
    environment_name = name.upper().replace("-", "_")
    configured = os.environ.get(environment_name)
    if configured:
        return configured
    found = shutil.which(name)
    if found:
        return found
    # Homebrew is a convenience fallback for this development machine only.
    homebrew = Path("/opt/homebrew/opt/llvm/bin") / name
    if homebrew.exists():
        return str(homebrew)
    raise FileNotFoundError(f"cannot find {name}; add LLVM's bin directory to PATH")

def runtime_library():
    """Return an up-to-date native runtime archive.

    The archive is part of the generated program's ABI.  Always invoke its
    incremental build rule so an existing archive cannot hide runtime changes
    introduced by a pull.
    """
    legacy_runtime = Path("runtime/runtime.a")

    if platform.system() == "Darwin":
        # The supplied runtime Makefile builds an x86-64 archive matching the
        # macOS LLVM target selected by native_target().
        subprocess.run(["make", "-C", "runtime"], check=True)
        if legacy_runtime.exists():
            return str(legacy_runtime)
    else:
        cmake_runtime = Path("build/runtime/libjpl_runtime.a")
        subprocess.run(["cmake", "-S", ".", "-B", "build",
                        "-DJPL_BUILD_GPU=OFF"], check=True)
        subprocess.run(["cmake", "--build", "build", "--target", "jpl_runtime"],
                       check=True)
        if cmake_runtime.exists():
            return str(cmake_runtime)

    raise FileNotFoundError("could not build the JPL runtime archive")

def print_tokens(tokens):
    """
    Prints all tokens according to jpl 
    spec for the -l flag.
    """
    with open('../output.txt', 'w') as file:
        output = ""
        for token in tokens:
            if token.type == "NEWLINE" or token.type == "END_OF_FILE":
                output += str(token.type) + "\n"
            else:
                output += str(token.type) + " '" + token.substring + "'\n"
        file.write(output)
    file.close()
    return output

def print_AST(ast):
    """
    Prints all nodes in an ast as 
    S-expressionsto jpl spec for the 
    -p flag.
    """
    with open('../output.txt', 'w') as file:
        output = ""
        for node in ast.commands:
            output += str(node) + "\n"
        file.write(output)
    file.close()
    return output

def print_checked_AST(ast):
    """
    """
    with open('../output.txt', 'w') as file:
        output = ""
        for node in ast.commands:
            output += str(node) + "\n"
        file.write(output)
    file.close()
    return output

def main():
    # Read from standard-in and sort args into flags or files, ignore first argument.
    args = sys.argv[1:]
    flags = set()
    files = []
    for arg in args:
        if arg.startswith("-"):
            flags.add(arg)
        else:
            files.append(arg)

    # Ensure that at least one file exists.
    if len(files) == 0:
        print("Compilation failed: No input files", flush=True)
        return
    try:
        with open(files[0], 'r', encoding="utf-8", errors="replace") as file:
            content = file.read()
    except FileNotFoundError:
        print("Compilation failed: No input files", flush=True)
        return

    source_program = SourceFile(files[0], content)
    lexer = Lexer(source_program.name)
    tokens = lexer.tokenize(source_program.text)
    if "-l" in flags:
        token_string = print_tokens(tokens)
        print(token_string + "Compilation succeeded: lexical analysis complete", flush=True)
        return
    parser = Parser(source_program)
    ast = parser.parse(tokens)
    if "-p" in flags:
        ast_string = print_AST(ast)
        print(ast_string + "Compilation succeeded: parsing complete", flush=True)
        return
    typechecker = TypeChecker(source_program)
    checked_ast = typechecker.typecheck(ast)
    if "-t" in flags:
        type_checked_string = print_checked_AST(checked_ast)
        print(type_checked_string + "Compilation succeeded: type-checking complete", flush=True)
        return

    if "-g" in flags:
        output_dir, descriptors = emit_gpu_artifacts(checked_ast, files[0])
        eligible = sum(descriptor.eligible for descriptor in descriptors)
        print(f"GPU manifest: {output_dir / 'manifest.json'} "
              f"({eligible}/{len(descriptors)} kernels emitted)", flush=True)
        if "-c" not in flags:
            return

    if "-c" in flags:
        source_path = Path(files[0])
        try:
            target_triple, linker_target = native_target()
            gpu_directory = str(source_path.with_suffix("").with_name(source_path.stem + ".gpu")) if "-g" in flags else None
            llvm_ir = LLVMBackend(target_triple, gpu_enabled="-g" in flags,
                                  gpu_directory=gpu_directory).program(checked_ast)
            llvm_as = llvm_tool("llvm-as")
            llc = llvm_tool("llc")
        except (LLVMBackendError, FileNotFoundError, RuntimeError) as error:
            print(f"Compilation failed: {error}", flush=True)
            return
        ir_path = source_path.with_suffix(".ll")
        bitcode_path = source_path.with_suffix(".bc")
        object_path = source_path.with_suffix(".o")
        executable_path = source_path.with_suffix("")
        ir_path.write_text(llvm_ir, encoding="utf-8")
        clang = os.environ.get("CC", "clang")
        command = [llvm_as, str(ir_path), "-o", str(bitcode_path)]
        # The LLVM IR is deliberately straightforward and benefits greatly
        # from LLVM's inlining, scalar-replacement, and loop optimizations.
        # Keep debug artifacts controlled by -k, but make normal executables
        # production-quality rather than llc's unoptimized default.
        lower = [llc, f"-mtriple={target_triple}", "-O3"]
        # Modern Linux distributions link executables as PIE by default.  The
        # LLVM object and the static runtime must therefore be PIC as well.
        if platform.system() == "Linux":
            lower.append("-relocation-model=pic")
        lower.extend(["-filetype=obj", str(bitcode_path), "-o", str(object_path)])
        try:
            runtime_archive = runtime_library()
        except (OSError, subprocess.CalledProcessError, FileNotFoundError) as error:
            print(f"Compilation failed: could not prepare runtime: {error}", flush=True)
            return
        runtime_link_libraries = ["-lz", "-lm"]
        if platform.system() == "Linux":
            # Unlike the macOS Makefile archive, the CMake runtime archive
            # keeps libpng external and relies on the system development
            # package installed by setup.
            runtime_link_libraries.insert(0, "-lpng")
        link = [clang, *linker_target, str(object_path), runtime_archive,
                *runtime_link_libraries, "-o", str(executable_path)]
        if "-g" in flags:
            gpu_cmake = ["cmake", "-S", ".", "-B", "build", "-DJPL_BUILD_GPU=ON"]
            if platform.system() == "Darwin":
                gpu_cmake.append("-DCMAKE_OSX_ARCHITECTURES=x86_64")
            subprocess.run(gpu_cmake, check=True)
            subprocess.run(["cmake", "--build", "build"], check=True)
            vulkan_runtime = Path("build/gpu/libjpl_gpu_vulkan.a")
            stub_runtime = Path("build/libjpl_gpu_stub.a")
            if vulkan_runtime.exists():
                gpu_link = [str(vulkan_runtime)]
                if platform.system() == "Darwin":
                    gpu_link.append("-L/usr/local/lib")
                gpu_link.append("-lvulkan")
                if platform.system() == "Darwin":
                    gpu_link.append("-Wl,-rpath,/usr/local/lib")
            elif stub_runtime.exists():
                gpu_link = [str(stub_runtime)]
            else:
                raise FileNotFoundError("could not build a JPL GPU dispatcher")
            # Static archives must follow the LLVM object that references
            # their dispatcher symbols.
            link[-2:-2] = gpu_link
        try:
            subprocess.run(command, check=True)
            subprocess.run(lower, check=True)
            subprocess.run(link, check=True)
        except (OSError, subprocess.CalledProcessError):
            print("Compilation failed: C compiler/linker invocation failed", flush=True)
            return
        if "-k" not in flags:
            for temporary_path in (ir_path, bitcode_path, object_path):
                temporary_path.unlink(missing_ok=True)
        print(f"Compilation succeeded: {executable_path}", flush=True)
        return


    if len(flags) == 0:
        print("Compilation succeeded", flush=True)


if __name__ == "__main__":
    main()
