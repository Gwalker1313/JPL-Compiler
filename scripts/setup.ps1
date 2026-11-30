$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $repoRoot

foreach ($tool in @('python', 'cmake', 'clang', 'llvm-as', 'llc')) {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
    throw "Missing required tool: $tool"
  }
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
  throw 'Missing required tool: git'
}
& git submodule update --init --recursive
if ($LASTEXITCODE -ne 0) { throw 'Failed to initialize runtime submodule' }
$runtimePatch = Join-Path $repoRoot 'patches\runtime-portability.patch'
& git -C runtime apply --reverse --check $runtimePatch 2>$null
if ($LASTEXITCODE -ne 0) {
  & git -C runtime apply --check $runtimePatch
  if ($LASTEXITCODE -ne 0) { throw 'Runtime portability patch no longer applies' }
  & git -C runtime apply $runtimePatch
  if ($LASTEXITCODE -ne 0) { throw 'Failed to apply runtime portability patch' }
}
cmake -S . -B build -DJPL_BUILD_GPU=ON
cmake --build build --config Release
python -m py_compile src/compiler.py src/llvm_backend.py src/spirv_gpu.py
Write-Host 'Setup complete. Use: python src/compiler.py -c program.jpl'
