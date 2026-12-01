$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = (Get-Command python -ErrorAction Stop).Source

& $python -m pip install -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }

& $python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

& $python -m tests.runtime_smoke --self-test
if ($LASTEXITCODE -ne 0) { throw "Source runtime self-test failed." }

& $python -m tests.runtime_smoke --ui-self-test
if ($LASTEXITCODE -ne 0) { throw "Source UI initialization test failed." }

& $python -m PyInstaller --clean --noconfirm app.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$exe = Join-Path $PSScriptRoot "dist\YEP-Music-Controller.exe"
if (-not (Test-Path $exe -PathType Leaf)) { throw "Build output is missing: $exe" }

$archiveViewer = Join-Path (Split-Path $python) "pyi-archive_viewer.exe"
if (-not (Test-Path $archiveViewer -PathType Leaf)) {
    $archiveViewer = Join-Path (Split-Path $python) "Scripts\pyi-archive_viewer.exe"
}
if (-not (Test-Path $archiveViewer -PathType Leaf)) {
    throw "PyInstaller archive viewer is missing: $archiveViewer"
}
$archiveContents = & $archiveViewer -r -b $exe
if ($LASTEXITCODE -ne 0) { throw "Could not inspect the packaged executable." }
$developmentModules = $archiveContents | Select-String -Pattern '\btests([\\/\.]|$)|\bpytest\b|\bruff\b|\bmypy\b|\bunittest\b|\bPyInstaller\b|\btruststore\._(?:macos|openssl)\b|imageio_ffmpeg[\\/]binaries[\\/]README\.md'
if ($developmentModules) {
    $moduleNames = ($developmentModules | ForEach-Object { $_.Line.Trim() }) -join ", "
    throw "Development modules were found in the packaged executable: $moduleNames"
}
if (-not ($archiveContents | Select-String -Quiet -Pattern '^\s*truststore\._windows\s*$')) {
    throw "The packaged Windows truststore backend is missing."
}

Write-Host "Unit tests, source smoke tests, build, and packaged dependency inspection passed: $exe"
