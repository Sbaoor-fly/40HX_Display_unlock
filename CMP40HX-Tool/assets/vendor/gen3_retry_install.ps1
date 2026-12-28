# gen3_retry_install.ps1
# Install or restore the auto-retry wrapper on task "40HX PCIe Gen3 Bring-up".
# Install: change action to powershell.exe -File gen3_retry_run.ps1 -TargetGen N,
#          and make the task persistent: triggers = AtStartup +45s, AtLogOn +15s,
#          wake (Power-Troubleshooter EventID 1, best effort) and repeat every
#          RetryMinutes (default 3) indefinitely; MultipleInstances=IgnoreNew.
# Restore: change action back to "<Exe>" -gen3 -silent (or "-gen2-only -silent" when -TargetGen 2)
#          and restore the single AtLogOn +15s trigger.
param(
    [ValidateSet('Install', 'Restore')]
    [string]$Action = 'Install',
    [Parameter(Mandatory = $true)][string]$Exe,
    [string]$Wrapper = '',
    [string]$TaskName = '40HX PCIe Gen3 Bring-up',
    [ValidateSet(2, 3)][int]$TargetGen = 3,
    [int]$RetryMinutes = 3,
    [int]$StartupDelaySeconds = 45,
    [int]$LogonDelaySeconds = 15
)
$ErrorActionPreference = 'Stop'

$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($null -eq $t) {
    throw "Scheduled task '$TaskName' not found. Apply Gen3 first (or register the task)."
}

if ($RetryMinutes -lt 1) { $RetryMinutes = 3 }

function Get-WakeTrigger {
    # Wake trigger (Power-Troubleshooter EventID 1); skipped if unsupported, other triggers still work.
    try {
        $cls = Get-CimClass -ClassName MSFT_TaskWmiTrigger -Namespace Root/Microsoft/Windows/TaskScheduler -ErrorAction Stop
        $sub = '<QueryList><Query Id="0" Path="System"><Select Path="System">*[System[Provider[@Name=''Microsoft-Windows-Power-Troubleshooter''] and EventID=1]]</Select></Query></QueryList>'
        return New-CimInstance -CimClass $cls -Property @{ Enabled = $true; Subscription = $sub } -ClientOnly -ErrorAction Stop
    } catch {
        return $null
    }
}

if ($Action -eq 'Install') {
    if (-not $Wrapper -or -not (Test-Path -LiteralPath $Wrapper)) {
        throw "Retry wrapper script not found: $Wrapper"
    }
    $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $argLine = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $Wrapper + '" -TargetGen ' + $TargetGen
    $newAction = New-ScheduledTaskAction -Execute $ps -Argument $argLine

    $triggers = @()
    try {
        $tStart = New-ScheduledTaskTrigger -AtStartup
        $tStart.Delay = ('PT{0}S' -f [int]$StartupDelaySeconds)
        $triggers += $tStart
    } catch { }
    $tLogon = New-ScheduledTaskTrigger -AtLogOn
    $tLogon.Delay = ('PT{0}S' -f [int]$LogonDelaySeconds)
    $triggers += $tLogon
    $wake = Get-WakeTrigger
    if ($null -ne $wake) { $triggers += $wake }
    try {
        $tRepeat = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) -RepetitionInterval (New-TimeSpan -Minutes $RetryMinutes)
        $triggers += $tRepeat
    } catch {
        # Fallback: at least one hourly repetition trigger.
        try {
            $tRepeat = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) -RepetitionInterval (New-TimeSpan -Hours 1)
            $triggers += $tRepeat
        } catch { }
    }
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
        -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)

    Set-ScheduledTask -TaskName $TaskName -Action $newAction -Trigger $triggers -Settings $settings | Out-Null
    $chk = Export-ScheduledTask -TaskName $TaskName
    if ($chk -notmatch 'gen3_retry_run\.ps1') {
        throw 'Verification failed: retry wrapper not found in task action.'
    }
    if ($chk -notmatch ('-TargetGen\s+' + $TargetGen + '\b')) {
        throw 'Verification failed: -TargetGen not found in task action.'
    }
    if ($chk -notmatch ('PT' + $RetryMinutes + 'M')) {
        Write-Output ("WARN: repetition interval PT{0}M not found in exported task XML." -f $RetryMinutes)
    }
    Write-Output ("OK: PCIe retry wrapper installed (task action -> powershell gen3_retry_run.ps1 -TargetGen {0}; persistent triggers=AtStartup+{1}s/AtLogOn+{2}s/wake/every {3} min)." -f $TargetGen, $StartupDelaySeconds, $LogonDelaySeconds, $RetryMinutes)
} else {
    if (-not (Test-Path -LiteralPath $Exe)) {
        throw "Installer executable not found: $Exe"
    }
    $taskArg = if ($TargetGen -eq 2) { '-gen2-only -silent' } else { '-gen3 -silent' }
    $newAction = New-ScheduledTaskAction -Execute $Exe -Argument $taskArg
    $tLogon = New-ScheduledTaskTrigger -AtLogOn
    $tLogon.Delay = ('PT{0}S' -f [int]$LogonDelaySeconds)
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
    Set-ScheduledTask -TaskName $TaskName -Action $newAction -Trigger @($tLogon) -Settings $settings | Out-Null
    $chk = Export-ScheduledTask -TaskName $TaskName
    if ($chk -match 'gen3_retry_run\.ps1') {
        throw 'Verification failed: retry wrapper still present in task action.'
    }
    Write-Output ("OK: official PCIe task action restored ({0}; trigger back to AtLogOn + {1}s)." -f $taskArg, $LogonDelaySeconds)
}
