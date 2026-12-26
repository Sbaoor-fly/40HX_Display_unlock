# register_resume_task.ps1
# Register / remove the logon task "40HX OneClick Resume" used by the v1.4.0
# one-click / resume flow. Action: "<Exe>" <Argument>   Trigger: AtLogOn + 25s.
param(
    [ValidateSet('Install', 'Remove')][string]$Action = 'Install',
    [string]$Exe = '',
    [string]$Argument = '--resume',
    [string]$TaskName = '40HX OneClick Resume',
    [int]$DelaySeconds = 25
)
$ErrorActionPreference = 'Stop'

if ($Action -eq 'Remove') {
    try { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue | Out-Null } catch {}
    $left = $null
    try { $left = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue } catch {}
    if ($left) { throw "failed to remove task '$TaskName'" }
    Write-Output ("OK: removed '{0}'" -f $TaskName)
    exit 0
}

if (-not $Exe -or -not (Test-Path -LiteralPath $Exe)) {
    throw "executable not found: $Exe"
}

$taskAction = New-ScheduledTaskAction -Execute $Exe -Argument $Argument
$trigger = New-ScheduledTaskTrigger -AtLogOn
$trigger.Delay = ('PT{0}S' -f [int]$DelaySeconds)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 45)

$registered = $false
try {
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
    Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    $registered = $true
} catch {
    try {
        $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
        Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
        $registered = $true
    } catch { $registered = $false }
}
if (-not $registered) { throw "failed to register task '$TaskName'" }

$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
$a = @($t.Actions)[0]
if (([string]$a.Arguments) -notmatch [regex]::Escape($Argument.Split(' ')[-1])) {
    throw "registered task action mismatch: $($a.Execute) $($a.Arguments)"
}
Write-Output ("OK: registered '{0}' -> {1} {2} (logon + {3}s, state={4})" -f $TaskName, $a.Execute, $a.Arguments, $DelaySeconds, $t.State)
