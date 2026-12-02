$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $repoRoot

foreach ($tool in @('cmake', 'clang', 'git')) {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
    throw "Missing required tool: $tool"
  }
}
$checkVersion = 'import sys; sys.exit(not ((3, 12) <= sys.version_info[:2] <= (3, 14)))'
$venvPython = Join-Path $repoRoot 'venv\Scripts\python.exe'
if (-not (Test-Path venv)) {
  $created = $false
  if (Get-Command python -ErrorAction SilentlyContinue) {
    & python -c $checkVersion
    if ($LASTEXITCODE -eq 0) {
      & python -m venv venv
      if ($LASTEXITCODE -ne 0) { throw 'Failed to create venv' }
      $created = $true
    }
  }
  if (-not $created -and (Get-Command py -ErrorAction SilentlyContinue)) {
    foreach ($version in @('-3.14', '-3.13', '-3.12')) {
      & py $version -c $checkVersion 2>$null
      if ($LASTEXITCODE -eq 0) {
        & py $version -m venv venv
        if ($LASTEXITCODE -ne 0) { throw 'Failed to create venv' }
        $created = $true
        break
      }
    }
  }
  if (-not $created) { throw 'Setup requires Python 3.12–3.14' }
}
if (-not (Test-Path $venvPython -PathType Leaf)) { throw 'Move the unusable venv aside and rerun setup' }
& $venvPython -c $checkVersion
if ($LASTEXITCODE -ne 0) {
  throw 'The existing venv uses an unsupported Python. Move it aside and rerun setup.'
}
& $venvPython -m pip install --only-binary=:all: -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Failed to install Python requirements' }
& git submodule update --init --recursive
if ($LASTEXITCODE -ne 0) { throw 'Failed to initialize runtime submodule' }
$runtimePatch = Join-Path $repoRoot 'patches\runtime-portability.patch'
$runtimeCMake = Join-Path $repoRoot 'runtime\CMakeLists.txt'
$baseRuntimePresent = (Test-Path $runtimeCMake) -and
  (Select-String -Path $runtimeCMake -SimpleMatch 'add_library(jpl_runtime STATIC runtime.c pngstuff.c)' -Quiet)
if (-not $baseRuntimePresent) {
  & git -C runtime apply --check $runtimePatch
  if ($LASTEXITCODE -ne 0) { throw 'Runtime portability patch no longer applies' }
  & git -C runtime apply $runtimePatch
  if ($LASTEXITCODE -ne 0) { throw 'Failed to apply runtime portability patch' }
}
$runtimePicPatch = Join-Path $repoRoot 'patches\runtime-pic.patch'
$picRuntimePresent = (Select-String -Path $runtimeCMake -SimpleMatch 'POSITION_INDEPENDENT_CODE ON' -Quiet)
if (-not $picRuntimePresent) {
  & git -C runtime apply --check $runtimePicPatch
  if ($LASTEXITCODE -ne 0) { throw 'Runtime PIC patch no longer applies' }
  & git -C runtime apply $runtimePicPatch
  if ($LASTEXITCODE -ne 0) { throw 'Failed to apply runtime PIC patch' }
}
$runtimeAggregatePatch = Join-Path $repoRoot 'patches\runtime-aggregate-show.patch'
$aggregateRuntimePresent = Select-String -Path (Join-Path $repoRoot 'runtime\runtime.c') -SimpleMatch 'size_t align_type(uint8_t t)' -Quiet
if (-not $aggregateRuntimePresent) {
  & git -C runtime apply --check $runtimeAggregatePatch
  if ($LASTEXITCODE -ne 0) { throw 'Runtime aggregate-display patch no longer applies' }
  & git -C runtime apply $runtimeAggregatePatch
  if ($LASTEXITCODE -ne 0) { throw 'Failed to apply runtime aggregate-display patch' }
}
$runtimeArenaPatch = Join-Path $repoRoot 'patches\runtime-arena-cleanup.patch'
$arenaRuntimePresent = Select-String -Path (Join-Path $repoRoot 'runtime\runtime.c') -SimpleMatch 'static void jpl_arena_cleanup(void)' -Quiet
if (-not $arenaRuntimePresent) {
  & git -C runtime apply --check $runtimeArenaPatch
  if ($LASTEXITCODE -ne 0) { throw 'Runtime arena-cleanup patch no longer applies' }
  & git -C runtime apply $runtimeArenaPatch
  if ($LASTEXITCODE -ne 0) { throw 'Failed to apply runtime arena-cleanup patch' }
}
$runtimeReferencePatch = Join-Path $repoRoot 'patches\runtime-reference-count.patch'
$referenceRuntimePresent = Select-String -Path (Join-Path $repoRoot 'runtime\runtime.c') -SimpleMatch 'void jpl_retain(void *mem)' -Quiet
if (-not $referenceRuntimePresent) {
  & git -C runtime apply --check $runtimeReferencePatch
  if ($LASTEXITCODE -ne 0) { throw 'Runtime reference-count patch no longer applies' }
  & git -C runtime apply $runtimeReferencePatch
  if ($LASTEXITCODE -ne 0) { throw 'Failed to apply runtime reference-count patch' }
}
$runtimeImageAbiPatch = Join-Path $repoRoot 'patches\runtime-image-write-abi.patch'
$imageAbiRuntimePresent = Select-String -Path (Join-Path $repoRoot 'runtime\runtime.c') -SimpleMatch 'void write_image_parts(int64_t height' -Quiet
if (-not $imageAbiRuntimePresent) {
  & git -C runtime apply --check $runtimeImageAbiPatch
  if ($LASTEXITCODE -ne 0) { throw 'Runtime image-write ABI patch no longer applies' }
  & git -C runtime apply $runtimeImageAbiPatch
  if ($LASTEXITCODE -ne 0) { throw 'Failed to apply runtime image-write ABI patch' }
}
$runtimeScalarAbiPatch = Join-Path $repoRoot 'patches\runtime-scalar-abi.patch'
$scalarAbiRuntimePresent = Select-String -Path (Join-Path $repoRoot 'runtime\runtime.c') -SimpleMatch 'void read_image_parts(int64_t *height' -Quiet
if (-not $scalarAbiRuntimePresent) {
  & git -C runtime apply --check $runtimeScalarAbiPatch
  if ($LASTEXITCODE -ne 0) { throw 'Runtime scalar ABI patch no longer applies' }
  & git -C runtime apply $runtimeScalarAbiPatch
  if ($LASTEXITCODE -ne 0) { throw 'Failed to apply runtime scalar ABI patch' }
}
cmake -S . -B build -DJPL_BUILD_GPU=ON
cmake --build build --config Release
& $venvPython -m py_compile src/compiler.py src/llvm_backend.py src/spirv_gpu.py
if ($LASTEXITCODE -ne 0) { throw 'Failed to check Python compiler modules' }
$gpuRuntime = (Select-String -Path (Join-Path $repoRoot 'build\CMakeCache.txt') -SimpleMatch 'JPL_GPU_RUNTIME_KIND:INTERNAL=' | Select-Object -First 1).Line.Split('=')[-1]
if ($gpuRuntime -eq 'vulkan') {
  Write-Host 'GPU setup: Vulkan dispatcher built. Run vulkaninfo --summary to verify a hardware device.'
} else {
  Write-Host 'GPU setup: CPU fallback stub built (no Vulkan development package detected).'
}
Write-Host 'Setup complete. Use: .\venv\Scripts\python.exe src/compiler.py -c program.jpl'
