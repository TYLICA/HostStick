# HostStick - fetch a self-contained Python into runtime\python\windows-x64\.
#
# Windows equivalent of tools/fetch-python.sh. Downloads a relocatable CPython
# (python-build-standalone) so HostStick runs with no Python installed. Needs
# internet once. Call it via "Windows\Setup Python.bat".
param(
    [string]$Platform = "windows-x64"
)
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Here
$Tag = "20261201"
$PyVer = "3.12.16"
$Assets = @{ "windows-x64" = "cpython-$PyVer+$Tag-x86_64-pc-windows-msvc-install_only.tar.gz" }
$Asset = $Assets[$Platform]
if (-not $Asset) { Write-Host "Unknown platform '$Platform'"; exit 1 }

$Dest = Join-Path $Root "runtime\python\$Platform"
$Exe = Join-Path $Dest "python\python.exe"
if (Test-Path $Exe) { Write-Host "  ${Platform}: already installed."; exit 0 }

$Url = "https://github.com/astral-sh/python-build-standalone/releases/download/$Tag/$Asset"
$Tmp = Join-Path $env:TEMP $Asset
Write-Host "  ${Platform}: downloading $Asset ..."
Invoke-WebRequest -Uri $Url -OutFile $Tmp -UseBasicParsing
$ExpectedHash = "67d952ecde2c1e0b8d1ccc2912944e44399a7b6d67e5d23184d63c8ae6e8f4fa"
if ((Get-FileHash -Path $Tmp -Algorithm SHA256).Hash -ne $ExpectedHash) { Remove-Item $Tmp -Force; throw "Python archive SHA256 mismatch." }
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
Write-Host "  ${Platform}: extracting ..."
tar.exe -xzf $Tmp -C $Dest
if ($LASTEXITCODE -ne 0) { throw "Python extraction failed: exit code $LASTEXITCODE" }
Remove-Item $Tmp -Force

if (Test-Path $Exe) {
    Write-Host "  ${Platform}: installed -> runtime\python\$Platform\python\python.exe"
    exit 0
}
Write-Host "  Extraction did not produce python\python.exe"
exit 1
