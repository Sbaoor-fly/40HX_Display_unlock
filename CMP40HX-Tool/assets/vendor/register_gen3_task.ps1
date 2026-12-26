# register_gen3_task.ps1
# Register (or repair) the SYSTEM logon task "40HX PCIe Gen3 Bring-up".
# Action: "<Exe>" -gen3 -silent   Trigger: AtLogOn + 15s delay, SYSTEM, highest.
# Works with both official installer v3.1.0 (-task) and v3.1.5 (-gen3-enable).
param(
    [Parameter(Mandatory = $true)][string]$Exe,
    [string]$TaskName = '40HX PCIe Gen3 Bring-up',
    [int]$DelaySeconds = 15
)
$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $Exe)) {
    throw "Installer executable not found: $Exe"
}

$action = New-ScheduledTaskAction -Execute $Exe -Argument '-gen3 -silent'
$trigger = New-ScheduledTaskTrigger -AtLogOn
$trigger.Delay = ('PT{0}S' -f [int]$DelaySeconds)
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null

$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
$a = @($t.Actions)[0]
Write-Output ("OK: registered '{0}' -> {1} {2} (SYSTEM, logon + {3}s, state={4})" -f $TaskName, $a.Execute, $a.Arguments, $DelaySeconds, $t.State)
