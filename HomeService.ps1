# Run in Windows PowerShell as the household owner. Do not run as SYSTEM.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true,Position=0)]
    [ValidateSet('Install','Start','Stop','Restart','Status','Remove')] [string]$Action,
    [string]$Data,
    [switch]$AdminOnly,
    [switch]$Https
)
$ErrorActionPreference = 'Stop'
$name = 'Trimlight Home 2'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$script = Join-Path $PSScriptRoot 'home_service.py'
$arguments = '-B "' + $script + '" run'
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$task = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
if ($task -and ($task.Actions.Count -ne 1 -or $task.Actions[0].Execute -ne $python -or
                $task.Actions[0].Arguments -ne $arguments)) {
    throw 'A task with this name exists for a different installation. Stop here.'
}
if ($Action -eq 'Install') {
    if ($task) { throw 'Task already exists. Use Status or remove it before reinstalling.' }
    if (!$Data) { $Data = Read-Host 'Full path of existing household data folder' }
    $mode = if ($AdminOnly) { 'admin' } elseif ($Https) { 'https' } else { 'local' }
    if ($Https -or $AdminOnly) {
        Write-Host 'Review the saved HTTPS scope below. Use HomeAdmin option 4 to change devices or approve one subnet.'
    }
    & $python -B $script prepare $Data $mode
    if ($LASTEXITCODE) { throw 'Enrollment failed.' }
    $job = New-ScheduledTaskAction -Execute $python -WorkingDirectory $PSScriptRoot -Argument $arguments
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $login = Get-Credential -UserName $user -Message 'Windows account password for Task Scheduler, not the home PIN'
    if (!$login -or $login.UserName -ne $user) { throw 'Use the same account that completed setup.' }
    try {
        Register-ScheduledTask -TaskName $name -Action $job -Trigger $trigger -Settings $settings -RunLevel Limited -User $user -Password ($login.GetNetworkCredential().Password) | Out-Null
    } finally { $login = $null }
} elseif (!$task) { throw 'No registered Trimlight Home task.' }
if ($Action -in 'Stop','Restart','Remove' -and $task.State -eq 'Running') {
    & $python -B $script stop
    if ($LASTEXITCODE) { throw 'No healthy instance acknowledged. Inspect Task Scheduler.' }
    for ($n=0; $n -lt 60; $n++) {
        if ((Get-ScheduledTask -TaskName $name -TaskPath '\').State -ne 'Running') { break }
        Start-Sleep -Seconds 1
    }
    if ($n -ge 60) { throw 'Stop timed out. Check the task before continuing.' }
}
if ($Action -eq 'Remove') {
    Unregister-ScheduledTask -TaskName $name -TaskPath '\' -Confirm
} elseif ($Action -in 'Install','Start','Restart') {
    Start-ScheduledTask -TaskName $name -TaskPath '\'
    & $python -B $script ready
    if ($LASTEXITCODE -or (Get-ScheduledTask -TaskName $name -TaskPath '\').State -ne 'Running') {
        throw 'Startup not verified. Review saved passwords, data path and network.'
    }
} elseif ($Action -eq 'Status') {
    $task | Select-Object TaskName,State
    & $python -B $script health
    if ($LASTEXITCODE -or $task.State -ne 'Running') { throw 'Service is not healthy.' }
}
