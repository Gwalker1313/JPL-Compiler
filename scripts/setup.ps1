$ErrorActionPreference = 'Stop'
foreach ($tool in @('python', 'cmake', 'clang', 'llvm-as', 'llc')) {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
    throw "Missing required tool: $tool"
  }
}
cmake -S . -B build -DJPL_BUILD_GPU=ON
cmake --build build --config Release
python -m py_compile src/compiler.py src/llvm_backend.py src/spirv_gpu.py
Write-Host 'Setup complete. Use: python src/compiler.py -c program.jpl'
