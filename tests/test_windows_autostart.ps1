# No Windows Task Scheduler registration. This checks the actual generated
# startup action in a sandbox with a mocked serial-number check and test executable.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\tools\windows-autostart.ps1')

function Assert([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

$tokens = $null; $errors = $null
[void][Management.Automation.Language.Parser]::ParseFile(
    (Join-Path $PSScriptRoot '..\tools\windows-autostart.ps1'),
    [ref]$tokens, [ref]$errors)
Assert ($errors.Count -eq 0) 'Installer syntax failed.'

$root = Join-Path ([IO.Path]::GetTempPath()) ("HostStick test ' " + [Guid]::NewGuid().ToString('N'))
$pythonDir = Join-Path $root 'runtime\python\windows-x64\python'
[IO.Directory]::CreateDirectory($pythonDir) | Out-Null
try {
    Assert ($null -eq (Get-AutoStartId -Root $root)) 'Read-only ID check unexpectedly created an ID.'
    $id = Get-AutoStartId -Root $root -Create
    Assert ($id -match '^[0-9a-f]{32}$') 'ID format invalid.'
    Assert ((Get-AutoStartId -Root $root -Create) -eq $id) 'Existing ID was overwritten.'
    [IO.File]::WriteAllText((Join-Path $root 'hoststick.py'), '# fixture')
    $code = New-AutoStartCommand -Root $root -Serial '11223344' -Id $id
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($code))
    Assert (([Text.Encoding]::Unicode.GetString([Convert]::FromBase64String($encoded))) -ceq $code) 'Encoded action did not roundtrip.'
    $errors = $null
    [void][Management.Automation.Language.Parser]::ParseInput($code, [ref]$tokens, [ref]$errors)
    Assert ($errors.Count -eq 0) 'Generated action syntax failed.'
    Assert ($code.Contains('start --with-servers --foreground --host 127.0.0.1')) 'Incorrect startup command.'

    # Test the real generated action with a harmless fake portable interpreter on Linux.
    # A real Windows .exe cannot be fabricated here without a compiler.
    if ($env:OS -ne 'Windows_NT') {
        $fake = Join-Path $pythonDir 'python.exe'
        [IO.File]::WriteAllText($fake, "#!/bin/sh" + [Environment]::NewLine + 'printf "%s\n" "$@"')
        & chmod +x $fake
        $child = (Get-Process -Id $PID).Path
        $fixture = Join-Path $root 'fixture.ps1'
        $mock = @'
function Get-CimInstance {
    param($ClassName,$Filter,$OperationTimeoutSec)
    return [PSCustomObject]@{ VolumeSerialNumber='11223344'; DriveType=2 }
}
'@
        [IO.File]::WriteAllText($fixture, $mock + [Environment]::NewLine + $code)
        & $child -NoLogo -NoProfile -File $fixture
        Assert ($LASTEXITCODE -eq 0) 'Generated launch action failed.'
        $log = Get-Content -LiteralPath (Join-Path $root 'logs\windows-autostart.log')
        Assert ($log -contains '--with-servers') 'Enabled servers flag missing.'
        Assert ($log -contains '127.0.0.1') 'Localhost binding missing.'
        Assert ($log -contains (Join-Path $root 'hoststick.py')) 'Wrong installation path passed.'
        Assert (-not ($log -contains 'toggle')) 'Toggle launcher used.'
        # For a mismatch, shorten the real waiting loop for the test only.
        $wrongCode = $code.Replace('AddMinutes(3)', 'AddSeconds(0)').Replace('Start-Sleep -Seconds 5','Start-Sleep -Milliseconds 1')
        $wrongMock = $mock.Replace("VolumeSerialNumber='11223344'","VolumeSerialNumber='DEADBEEF'")
        [IO.File]::WriteAllText($fixture, $wrongMock + [Environment]::NewLine + $wrongCode)
        $before = (Get-Item -LiteralPath (Join-Path $root 'logs\windows-autostart.log')).Length
        & $child -NoLogo -NoProfile -File $fixture 2>$null
        Assert ($LASTEXITCODE -eq 4) 'Wrong volume was not rejected.'
        Assert ((Get-Item -LiteralPath (Join-Path $root 'logs\windows-autostart.log')).Length -eq $before) 'Wrong disk executed the launcher.'
        [IO.File]::WriteAllText((Join-Path $root 'data\windows-autostart-id'), ('a' * 32))
        [IO.File]::WriteAllText($fixture, $mock + [Environment]::NewLine + $wrongCode)
        & $child -NoLogo -NoProfile -File $fixture 2>$null
        Assert ($LASTEXITCODE -eq 4) 'Wrong marker was not rejected.'
    }
    Write-Host 'PASS: installer and encoded action syntax, stable marker, path quoting, startup arguments, local-only binding, wrong disk and marker rejection.'
} finally {
    Remove-Item -LiteralPath $root -Recurse -Force
}
