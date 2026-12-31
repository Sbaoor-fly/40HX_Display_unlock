# power_limit_install.ps1
# Install / remove the SYSTEM startup task "40HX Power Limit 220W".
# Install: action = powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File <Runner> -Watts <Watts>
#          trigger = AtStartup + DelaySeconds, SYSTEM, highest.
# Remove:  unregister the task (if present).
param(
    [ValidateSet('Install', 'Remove')][string]$Action = 'Install',
    [int]$Watts = 220,
    [string]$TaskName = '40HX Power Limit 220W',
    [string]$Runner = '',
    [int]$DelaySeconds = 20
)
$ErrorActionPreference = 'Stop'

if ($Action -eq 'Remove') {
    $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($null -eq $t) { Write-Output ("MISSING: '{0}'" -f $TaskName); exit 0 }
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Output ("REMOVED: '{0}'" -f $TaskName)
    exit 0
}

if (-not $Runner -or -not (Test-Path -LiteralPath $Runner)) {
    throw "Runner script not found: $Runner"
}
$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$argLine = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $Runner + '" -Watts ' + $Watts
# NOTE: variable names are case-insensitive; never assign the task action to $action (it collides with the [ValidateSet] param $Action).
$taskAction = New-ScheduledTaskAction -Execute $ps -Argument $argLine
$trigger = New-ScheduledTaskTrigger -AtStartup
$trigger.Delay = ('PT{0}S' -f [int]$DelaySeconds)
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null

$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
$a = @($t.Actions)[0]
Write-Output ("OK: registered '{0}' -> {1} {2} (SYSTEM, startup + {3}s, state={4})" -f $TaskName, $a.Execute, $a.Arguments, $DelaySeconds, $t.State)
