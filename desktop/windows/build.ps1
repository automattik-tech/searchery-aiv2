# Build Searchery-Setup-<version>.exe (Windows 10/11, x64). Run from the repository root:
#   powershell -ExecutionPolicy Bypass -File desktop\windows\build.ps1
# Needs a Python environment with requirements.txt, photos\requirements.txt,
# desktop\windows\requirements.txt and CPU-only PyTorch installed, plus Inno Setup 6
# (see desktop\README.md).
param(
    [string]$Version = "1.0.0",
    [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
$Work = "$Root\build"
$Out = "$Root\dist"

# Searchery Photos lives in its own repository, linked here as a submodule.
if (-not (Test-Path "$Root\photos\app.py")) {
    git -C $Root submodule update --init photos
    if ($LASTEXITCODE) { throw "Could not fetch the photos submodule" }
}

& $Python -m PyInstaller --noconfirm --log-level WARN `
    --distpath "$Work\pyinstaller-dist" --workpath "$Work\pyinstaller" "$Root\desktop\windows\searchery.spec"
if ($LASTEXITCODE) { throw "PyInstaller failed" }

$Iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $Iscc) {
    $Iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
              "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Iscc) { throw "Inno Setup 6 not found. Install it from https://jrsoftware.org/isdl.php or: winget install JRSoftware.InnoSetup" }

New-Item -ItemType Directory -Force $Out | Out-Null
& $Iscc /Q "/DAppVersion=$Version" "/DSourceDir=$Work\pyinstaller-dist\Searchery" "/DOutputDir=$Out" `
    "$Root\desktop\windows\searchery.iss"
if ($LASTEXITCODE) { throw "Inno Setup failed" }

# A zip of the same files, for people who'd rather not install.
$Zip = "$Out\Searchery-$Version-windows-x64-portable.zip"
if (Test-Path $Zip) { Remove-Item $Zip }
Compress-Archive -Path "$Work\pyinstaller-dist\Searchery" -DestinationPath $Zip -CompressionLevel Optimal

# Checksums, so anyone can confirm a download is exactly what this build made:
#   Get-FileHash .\Searchery-Setup-<version>.exe -Algorithm SHA256
Get-ChildItem $Out -File | Where-Object Name -ne "SHA256SUMS.txt" | ForEach-Object {
    "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)"
} | Set-Content "$Out\SHA256SUMS.txt" -Encoding ascii

Get-ChildItem $Out | Format-Table Name, @{ Label = "MB"; Expression = { [math]::Round($_.Length / 1MB) } }
