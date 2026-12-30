# HostStick - fetch portable Eclipse Temurin JREs for Windows.
# Requires internet once. No system Java installation is needed.
param([string]$Platform = "windows-x64")
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Here
$Base = "https://api.adoptium.net/v3/binary/latest"
$Versions = @("8","17","21","25")
if ($Platform -ne "windows-x64") { Write-Host "Unknown platform '$Platform'"; exit 1 }
$failed = $false
foreach ($ver in $Versions) {
    $dest = Join-Path $Root "runtime\java\$Platform\$ver"
    $java = Get-ChildItem -LiteralPath $dest -Recurse -Filter java.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($java) { Write-Host "  $Platform ${ver}: already installed."; continue }
    $url = "$Base/$ver/ga/windows/x64/jre/hotspot/normal/eclipse"
    $tmp = Join-Path $env:TEMP ("hoststick-jre-$ver-" + [Guid]::NewGuid().ToString("N") + ".zip")
    $stage = $dest + ".partial-" + [Guid]::NewGuid().ToString("N")
    Write-Host "  $Platform ${ver}: downloading ..."
    try {
        Invoke-WebRequest -Uri $url -OutFile $tmp -UseBasicParsing
        if ((Get-Item -LiteralPath $tmp).Length -lt 1000000) { throw "Invalid or incomplete Temurin download" }
        Expand-Archive -LiteralPath $tmp -DestinationPath $stage -Force
        $java = Get-ChildItem -LiteralPath $stage -Recurse -Filter java.exe | Select-Object -First 1
        if (-not $java) { throw "Extraction did not produce java.exe" }
        if (Test-Path -LiteralPath $dest) {
            # Preserve any incomplete earlier runtime instead of overwriting it.
            Move-Item -LiteralPath $dest -Destination ($dest + ".previous-" + [Guid]::NewGuid().ToString("N"))
        }
        Move-Item -LiteralPath $stage -Destination $dest
        Write-Host "  $Platform ${ver}: installed -> runtime\java\$Platform\$ver"
    } catch {
        Write-Warning "  $Platform ${ver}: $($_.Exception.Message)"
        $failed = $true
    } finally {
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force }
        if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
    }
}
if ($failed) { Write-Host "Some Java versions could not be installed."; exit 1 }
Write-Host "Done."
