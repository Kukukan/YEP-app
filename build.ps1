$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = (Get-Command python -ErrorAction Stop).Source

& $python -m pip install -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }

# & $python -m unittest discover -s tests -v
# if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

# & $python app.py --self-test
# if ($LASTEXITCODE -ne 0) { throw "Source runtime self-test failed." }

# & $python app.py --ui-self-test
# if ($LASTEXITCODE -ne 0) { throw "Source UI initialization test failed." }

# & $python app.py --video-self-test
# if ($LASTEXITCODE -ne 0) { throw "Source video playback test failed." }

& $python -m PyInstaller --clean --noconfirm app.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$exe = Join-Path $PSScriptRoot "dist\YEP-Music-Controller.exe"
if (-not (Test-Path $exe -PathType Leaf)) { throw "Build output is missing: $exe" }

& $exe --self-test
if ($LASTEXITCODE -ne 0) { throw "Packaged runtime self-test failed." }

& $exe --ui-self-test
if ($LASTEXITCODE -ne 0) { throw "Packaged UI initialization test failed." }

& $exe --video-self-test
if ($LASTEXITCODE -ne 0) { throw "Packaged video playback test failed." }

Write-Host "Build, runtime, UI, and video playback tests passed: $exe"
