# Builds LocalClipper for Windows: dist\LocalClipper\LocalClipper.exe and dist\LocalClipper-windows.zip
# Run from anywhere in PowerShell:  powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
# Installs what it needs: uv (+ Python 3.12, all Python packages), Node.js (via winget), ffmpeg (BtbN build).
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # Invoke-WebRequest is 10x slower with the progress bar
Set-Location (Split-Path $PSScriptRoot)

function Need($cmd) { -not (Get-Command $cmd -ErrorAction SilentlyContinue) }

if (Need uv) {
    Write-Host "Installing uv..."
    Invoke-RestMethod https://astral.sh/uv/install.ps1 -UseBasicParsing | Invoke-Expression
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}
if (Need npm) {
    Write-Host "Installing Node.js LTS..."
    winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
    $env:Path = "$env:ProgramFiles\nodejs;$env:Path"
}

Write-Host "Building the UI..."
Push-Location ui
npm ci
if ($LASTEXITCODE) { throw "npm ci failed" }
npm run build
if ($LASTEXITCODE) { throw "UI build failed" }
Pop-Location

Write-Host "Installing Python packages..."
uv sync --group build
if ($LASTEXITCODE) { throw "uv sync failed" }

$ff = "packaging\ffmpeg"
if (-not (Test-Path "$ff\ffmpeg.exe")) {
    Write-Host "Downloading ffmpeg..."
    $base = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest"
    $name = "ffmpeg-master-latest-win64-gpl.zip"
    $tmp = Join-Path $env:TEMP "lc-ffmpeg"
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory $tmp | Out-Null
    # -UseBasicParsing: Windows PowerShell 5.1 otherwise asks to confirm an IE-based parse
    Invoke-WebRequest "$base/$name" -OutFile "$tmp\$name" -UseBasicParsing
    # saved to a file: the checksum list is served as binary, so .Content would be bytes, not text
    Invoke-WebRequest "$base/checksums.sha256" -OutFile "$tmp\checksums.sha256" -UseBasicParsing
    $line = Get-Content "$tmp\checksums.sha256" | Where-Object { $_ -match [regex]::Escape($name) } | Select-Object -First 1
    if (-not $line) { throw "ffmpeg checksum list has no entry for $name" }
    $want = ($line -split "\s+")[0]
    $got = (Get-FileHash "$tmp\$name" -Algorithm SHA256).Hash
    if ($got -ne $want.ToUpper()) { throw "ffmpeg download checksum mismatch" }
    Expand-Archive "$tmp\$name" $tmp
    New-Item -ItemType Directory $ff -Force | Out-Null
    Copy-Item "$tmp\ffmpeg-master-latest-win64-gpl\bin\ffmpeg.exe", "$tmp\ffmpeg-master-latest-win64-gpl\bin\ffprobe.exe" $ff
    Remove-Item $tmp -Recurse -Force
}

Write-Host "Packaging..."
uv run pyinstaller --noconfirm --distpath dist --workpath build packaging\localclipper.spec
if ($LASTEXITCODE) { throw "PyInstaller failed" }

Write-Host "Zipping..."
Remove-Item dist\LocalClipper-windows.zip -ErrorAction SilentlyContinue
tar -a -c -f dist\LocalClipper-windows.zip -C dist LocalClipper
if ($LASTEXITCODE) { throw "zip failed" }
Write-Host "Done: dist\LocalClipper\LocalClipper.exe and dist\LocalClipper-windows.zip"
