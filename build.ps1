# Builds dist\TranscriptSimulator-Setup-<version>.exe (+ .sha256).
#   .\build.ps1                    -> version from version.py, uses .venv if present
#   .\build.ps1 -Version v1.2.3    -> stamps version.py with 1.2.3 (used by the release workflow)
param(
    [string]$Version,
    [string]$Python
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not $Python) {
    $Python = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
}
if ($Version) {
    $Version = $Version.TrimStart("v")
    (Get-Content version.py -Raw) -replace '__version__ = "[^"]*"', "__version__ = `"$Version`"" |
        Set-Content version.py -Encoding utf8 -NoNewline
} else {
    $Version = [regex]::Match((Get-Content version.py -Raw), '__version__ = "([^"]+)"').Groups[1].Value
}
Write-Host "== Building $Version"

& $Python -m pip install --disable-pip-version-check -q -r requirements.txt -r requirements-build.txt
if ($LASTEXITCODE) { throw "pip install failed" }

Remove-Item build, dist -Recurse -Force -ErrorAction SilentlyContinue
& $Python -m PyInstaller TranscriptSimulator.spec --noconfirm --clean
if ($LASTEXITCODE) { throw "PyInstaller failed" }

# Smoke test of the frozen app (imports, espeak phonemizer, PortAudio).
$out = Join-Path $env:TEMP "ts-selftest.txt"
$p = Start-Process "dist\TranscriptSimulator\TranscriptSimulator.exe" -ArgumentList "--selftest", "`"$out`"" -Wait -PassThru
Get-Content $out | Write-Host
if ($p.ExitCode -ne 0) { throw "Self-test failed" }

# Start the real app and check its main window actually becomes visible (v1.2.0 regression).
$ui = Join-Path $env:TEMP "ts-uicheck.txt"
Remove-Item $ui -ErrorAction SilentlyContinue
$p = Start-Process "dist\TranscriptSimulator\TranscriptSimulator.exe" -ArgumentList "--ui-check", "`"$ui`"" -PassThru
if (-not $p.WaitForExit(60000)) { $p.Kill(); throw "UI check timed out" }
$result = Get-Content $ui -ErrorAction SilentlyContinue
Write-Host "UI check: $result"
if ($result -notmatch "^(OK|SKIP)") { throw "UI check failed: main window not visible" }

$iscc = @(
    (Get-Command iscc -ErrorAction SilentlyContinue).Source,
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $iscc) {
    Write-Host "Inno Setup not found, installing with Chocolatey…"
    choco install innosetup -y --no-progress | Out-Null
    $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
}
& $iscc /Qp "/DAppVersion=$Version" installer\TranscriptSimulator.iss
if ($LASTEXITCODE) { throw "Inno Setup failed" }

$setup = "dist\TranscriptSimulator-Setup-$Version.exe"
$hash = (Get-FileHash $setup -Algorithm SHA256).Hash.ToLower()
"$hash  $(Split-Path $setup -Leaf)" | Set-Content "$setup.sha256" -Encoding ascii -NoNewline
Write-Host ("== Done: {0} ({1:N0} MB)" -f $setup, ((Get-Item $setup).Length / 1MB))
