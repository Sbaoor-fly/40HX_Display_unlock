# linkspeed_guard_install.ps1
# Install or remove the SYSTEM logon guard task "40HX RMPcieLinkSpeed Guard".
# Install: powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File linkspeed_guard_run.ps1
#          (AtLogOn + 5s delay, SYSTEM, highest; writes RMPcieLinkSpeed=5 back to CMP keys)
# Remove : unregister only this guard task (never touches the Gen3 task or registry values)
param(
    [ValidateSet('Install', 'Remove')]
    [string]$Action = 'Install',
    [string]$Script = '',
    [string]$TaskName = '40HX RMPcieLinkSpeed Guard',
    [int]$DelaySeconds = 5
)
$ErrorActionPreference = 'Stop'

if ($Action -eq 'Install') {
    if (-not $Script -or -not (Test-Path -LiteralPath $Script)) {
        throw "Guard script not found: $Script"
    }
    $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $argLine = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $Script + '"'
    $taskAction = New-ScheduledTaskAction -Execute $ps -Argument $argLine
    $trigger = New-ScheduledTaskTrigger -AtLogOn
    $trigger.Delay = ('PT{0}S' -f [int]$DelaySeconds)
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
    Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
    $a = @($t.Actions)[0]
    Write-Output ("OK: registered '{0}' -> {1} {2} (SYSTEM, logon + {3}s, state={4})" -f $TaskName, $a.Execute, $a.Arguments, $DelaySeconds, $t.State)
} else {
    $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($null -ne $t) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction Stop
        Write-Output ("OK: removed '{0}'." -f $TaskName)
    } else {
        Write-Output ("OK: task '{0}' was not installed." -f $TaskName)
    }
}
