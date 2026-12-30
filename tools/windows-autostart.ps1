# HostStick optional Windows Task Scheduler integration.
# Requires Windows PowerShell 5.1+ and portable Python already installed.
[CmdletBinding()]
param(
    [ValidateSet('Menu','Install','InstallAtLogon','Status','Start','Remove')]
    [string]$Mode = 'Menu'
)

$ErrorActionPreference = 'Stop'

function Get-AutoStartId {
    param([string]$Root, [switch]$Create)
    $idFile = Join-Path $Root 'data\windows-autostart-id'
    if (Test-Path -LiteralPath $idFile -PathType Leaf) {
        $raw = ([IO.File]::ReadAllText($idFile)).Trim()
        $parsed = [Guid]::Empty
        if (-not [Guid]::TryParseExact($raw, 'N', [ref]$parsed)) {
            throw 'Invalid auto-start ID. Check the original HostStick data folder before continuing.'
        }
        return $parsed.ToString('N')
    }
    if (-not $Create) { return $null }
    $id = [Guid]::NewGuid().ToString('N')
    [IO.Directory]::CreateDirectory((Split-Path -Parent $idFile)) | Out-Null
    # Exclusive creation: never overwrite the identity of an existing task.
    $stream = [IO.File]::Open($idFile, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    try {
        $bytes = [Text.Encoding]::ASCII.GetBytes($id)
        $stream.Write($bytes, 0, $bytes.Length)
    } finally { $stream.Dispose() }
    return $id
}

function Get-AutoStartVolumeSerial {
    param([string]$Root)
    if ($Root -notmatch '^[A-Za-z]:\\') {
        throw 'Auto-start requires a local disk or USB drive, not a network path.'
    }
    $drive = $Root.Substring(0, 2)
    $disk = Get-CimInstance -ClassName Win32_LogicalDisk -Filter "DeviceID='$drive'"
    if (-not $disk -or $disk.DriveType -notin @(2,3) -or
        [string]::IsNullOrWhiteSpace($disk.VolumeSerialNumber)) {
        throw 'Cannot identify this local volume. Make sure the USB stick is connected and unlocked.'
    }
    return [string]$disk.VolumeSerialNumber
}

function ConvertTo-SafeLiteral {
    param([string]$Value)
    return "'" + $Value.Replace("'", "''") + "'"
}

function New-AutoStartCommand {
    param([string]$Root, [string]$Serial, [string]$Id)
    # Embed only non-secret identity and filenames in the Windows task. Launch
    # PowerShell itself from Windows, so it can wait even if USB is not mounted yet.
    $header = @(
        ('$root = ' + (ConvertTo-SafeLiteral $Root))
        ('$expectedSerial = ' + (ConvertTo-SafeLiteral $Serial))
        ('$expectedId = ' + (ConvertTo-SafeLiteral $Id))
    ) -join [Environment]::NewLine
    $body = @'
$ErrorActionPreference = 'Stop'
$idFile = Join-Path $root 'data\windows-autostart-id'
$launcher = Join-Path $root 'hoststick.py'
$python = Join-Path $root 'runtime\python\windows-x64\python\python.exe'
$drive = $root.Substring(0,2)

# A removable drive may mount well after Windows starts; reject a different
# disk that happens to receive the same drive letter.
$deadline = [DateTime]::UtcNow.AddMinutes(3)
$ready = $false
do {
    try {
        $disk = Get-CimInstance -ClassName Win32_LogicalDisk -Filter "DeviceID='$drive'" -OperationTimeoutSec 5
        $ready = $null -ne $disk -and
            $disk.VolumeSerialNumber -eq $expectedSerial -and
            (Test-Path -LiteralPath $idFile -PathType Leaf) -and
            ([IO.File]::ReadAllText($idFile)).Trim() -ceq $expectedId -and
            (Test-Path -LiteralPath $launcher -PathType Leaf) -and
            (Test-Path -LiteralPath $python -PathType Leaf)
    } catch { $ready = $false }
    if (-not $ready) { Start-Sleep -Seconds 5 }
} while (-not $ready -and [DateTime]::UtcNow -lt $deadline)
if (-not $ready) {
    Write-Error 'The registered HostStick volume did not become available.' -ErrorAction Continue
    exit 4
}
Set-Location -LiteralPath $root
$logs = Join-Path $root 'logs'
[IO.Directory]::CreateDirectory($logs) | Out-Null
$log = Join-Path $logs 'windows-autostart.log'
# Keep the normal HostStick panel in the task's process tree. It handles
# enabled servers, duplicate-panel protection, normal saving and shutdown.
# Never use the desktop Start-Stop shortcut, which toggles running state.
# Do not request LAN access here; the panel itself stays on localhost.
$ErrorActionPreference = 'Continue'
("--- Windows auto-start " + (Get-Date -Format o) + " ---") | Out-File -LiteralPath $log -Append -Encoding utf8
& $python -u $launcher start --with-servers --foreground --host 127.0.0.1 2>&1 |
    Out-File -LiteralPath $log -Append -Encoding utf8
$result = $LASTEXITCODE
if ($null -eq $result) { $result = 1 }
exit $result
'@
    return ($header + [Environment]::NewLine + $body)
}

function Get-RegisteredTask {
    param([string]$Name,[string]$Id)
    $existing = Get-ScheduledTask -TaskName $Name -TaskPath '\' -ErrorAction SilentlyContinue
    if ($existing -and -not ([string]$existing.Description).StartsWith("HostStick portable auto-start [$Id] ")) {
        throw 'A task already exists with the same name but does not belong to this HostStick. No changes were made.'
    }
    return $existing
}

function Install-AutoStart {
    param([string]$Root, [switch]$AtLogon)
    $python = Join-Path $Root 'runtime\python\windows-x64\python\python.exe'
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'Run "Setup Python (Windows).bat" first. Auto-start uses the bundled portable Python.'
    }
    foreach ($file in @('hoststick.py','api.py','core\launcher.py')) {
        if (-not (Test-Path -LiteralPath (Join-Path $Root $file) -PathType Leaf)) {
            throw 'This is not a complete HostStick installation.'
        }
    }
    & $python --version
    if ($LASTEXITCODE -ne 0) { throw 'Portable Python does not work yet. Run Setup Python first.' }
    $serial = Get-AutoStartVolumeSerial -Root $Root
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $account = $identity.Name
    if ($identity.User.Value -in @('S-1-5-18','S-1-5-19','S-1-5-20')) {
        throw 'Run setup under your own Windows user account, not a system/service account.'
    }
    if (-not $AtLogon) {
        $principalCheck = New-Object Security.Principal.WindowsPrincipal($identity)
        if (-not $principalCheck.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
            throw 'Installation of a startup trigger requires elevated setup. Right-click the launcher, Run as administrator, using your own account.'
        }
    }
    $id = Get-AutoStartId -Root $Root -Create
    $taskName = "HostStick-Autostart-$id"
    if (Get-RegisteredTask -Name $taskName -Id $id) {
        throw 'Auto-start is already registered for this stick. Remove the old task first before changing mode or drive letter.'
    }
    $code = New-AutoStartCommand -Root $Root -Serial $serial -Id $id
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($code))
    $psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $action = New-ScheduledTaskAction -Execute $psExe -Argument "-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -EncodedCommand $encoded"
    $settingsParams = @{
        MultipleInstances = 'IgnoreNew'
        AllowStartIfOnBatteries = $true
        DontStopIfGoingOnBatteries = $true
        StartWhenAvailable = $true
        ExecutionTimeLimit = [TimeSpan]::Zero
        RestartCount = 2
        RestartInterval = (New-TimeSpan -Minutes 1)
    }
    $settings = New-ScheduledTaskSettingsSet @settingsParams
    $registration = @{
        TaskName = $taskName
        TaskPath = '\'
        Action = $action
        Settings = $settings
        Description = "HostStick portable auto-start [$id] $Root"
    }
    if ($AtLogon) {
        $registration.Trigger = New-ScheduledTaskTrigger -AtLogOn -User $account
        $registration.Principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask @registration | Out-Null
    } else {
        $registration.Trigger = New-ScheduledTaskTrigger -AtStartup
        Write-Host "Windows will run the task as $account (normal rights), even before you log on."
        Write-Host 'Windows Task Scheduler needs the actual Windows password, not a PIN or Playit password.'
        $credential = Get-Credential -UserName $account -Message 'Enter your Windows account password for Task Scheduler. HostStick does not save it.'
        if (-not $credential -or $credential.UserName -ine $account) {
            throw 'Cancelled or wrong account. No task was registered.'
        }
        $password = $null
        try {
            # Task Scheduler accepts a temporary password string. It manages
            # credentials itself; neither HostStick files nor process arguments
            # ever contain this password. No credential is sent over the internet.
            $password = $credential.GetNetworkCredential().Password
            if ([string]::IsNullOrEmpty($password)) { throw 'Empty Windows account password is not supported.' }
            Register-ScheduledTask @registration -User $account -Password $password -RunLevel Limited | Out-Null
        } finally {
            $password = $null
            $credential = $null
        }
    }
    $registered = Get-RegisteredTask -Name $taskName -Id $id
    if (-not $registered) { throw 'Windows did not return the registered task.' }
    Write-Host "Auto-start installed: $taskName" -ForegroundColor Green
    Write-Host 'Nothing was started yet. Use option 4 to test, or reboot the PC.'
    Write-Host 'The panel is local-only (http://127.0.0.1:64001); game tunnels run separately.'
}

function Invoke-AutoStart {
    param([string]$Root,[string]$Command)
    switch ($Command) {
        'Install' { Install-AutoStart -Root $Root; return }
        'InstallAtLogon' { Install-AutoStart -Root $Root -AtLogon; return }
    }
    $id = Get-AutoStartId -Root $Root
    if (-not $id) { Write-Host 'Auto-start is not configured for this stick.'; return }
    $taskName = "HostStick-Autostart-$id"
    $task = Get-RegisteredTask -Name $taskName -Id $id
    if (-not $task) { Write-Host 'No auto-start task is installed on this PC.'; return }
    switch ($Command) {
        'Status' {
            $info = Get-ScheduledTaskInfo -TaskName $taskName -TaskPath '\'
            Write-Host "Task: $taskName"
            Write-Host "State: $($task.State)"
            Write-Host "User: $($task.Principal.UserId)"
            Write-Host "Logon: $($task.Principal.LogonType)"
            Write-Host "Registered folder: $($task.Description)"
            Write-Host "Last run: $($info.LastRunTime)"
            Write-Host "Last result: $($info.LastTaskResult)"
            Write-Host 'Panel: http://127.0.0.1:64001; startup log: logs\windows-autostart.log'
        }
        'Start' {
            if ($task.State -eq 'Running') { Write-Host 'Auto-start task is already running.'; return }
            if ($task.State -eq 'Disabled') { throw 'Auto-start task is disabled in Windows Task Scheduler.' }
            Start-ScheduledTask -TaskName $taskName -TaskPath '\'
            Write-Host 'Startup requested. Open http://127.0.0.1:64001 after a moment; check logs\windows-autostart.log if needed.'
        }
        'Remove' {
            if ($task.State -eq 'Running') {
                throw 'Stop HostStick using its normal Stop command or portal first, and wait for it to finish saving. Then remove this task.'
            }
            Unregister-ScheduledTask -TaskName $taskName -TaskPath '\' -Confirm:$false
            if (Get-RegisteredTask -Name $taskName -Id $id) { throw 'The task is still registered.' }
            Write-Host 'Auto-start removed from this PC. No server, world or backup file was deleted.' -ForegroundColor Green
        }
    }
}

# Dot-sourcing permits parser/fixture tests without registering Windows tasks.
if ($MyInvocation.InvocationName -eq '.') { return }
try {
    if ($env:OS -ne 'Windows_NT') { throw 'Windows Task Scheduler is only available on Windows.' }
    $root = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '..')).FullName
    if ($Mode -eq 'Menu') {
        Write-Host ''
        Write-Host 'HostStick Windows Auto-start'
        Write-Host '1. Enable at PC startup (no Windows login required)'
        Write-Host '2. Enable at Windows login (no password required)'
        Write-Host '3. Status'
        Write-Host '4. Start once / test (also starts all enabled servers)'
        Write-Host '5. Remove auto-start'
        Write-Host '0. Exit'
        $choice = Read-Host 'Choose'
        $map = @{ '1'='Install'; '2'='InstallAtLogon'; '3'='Status'; '4'='Start'; '5'='Remove' }
        if ($choice -eq '0') { exit 0 }
        if (-not $map.ContainsKey($choice)) { throw 'Unknown option.' }
        $Mode = $map[$choice]
    }
    Invoke-AutoStart -Root $root -Command $Mode
} catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
