# gen3_retry_install.ps1
# Install or restore the auto-retry wrapper on task "40HX PCIe Gen3 Bring-up".
# Install: change action to powershell.exe -File gen3_retry_run.ps1 (keeps trigger/principal).
# Restore: change action back to "<Exe>" -gen3 -silent.
param(
    [ValidateSet('Install', 'Restore')]
    [string]$Action = 'Install',
    [Parameter(Mandatory = $true)][string]$Exe,
    [string]$Wrapper = '',
    [string]$TaskName = '40HX PCIe Gen3 Bring-up'
)
$ErrorActionPreference = 'Stop'

$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($null -eq $t) {
    throw "Scheduled task '$TaskName' not found. Apply Gen3 first (or register the task)."
}

if ($Action -eq 'Install') {
    if (-not $Wrapper -or -not (Test-Path -LiteralPath $Wrapper)) {
        throw "Retry wrapper script not found: $Wrapper"
    }
    $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $argLine = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $Wrapper + '"'
    $newAction = New-ScheduledTaskAction -Execute $ps -Argument $argLine
    Set-ScheduledTask -TaskName $TaskName -Action $newAction | Out-Null
    $chk = Export-ScheduledTask -TaskName $TaskName
    if ($chk -notmatch 'gen3_retry_run\.ps1') {
        throw 'Verification failed: retry wrapper not found in task action.'
    }
    Write-Output 'OK: Gen3 retry wrapper installed (task action -> powershell gen3_retry_run.ps1).'
} else {
    if (-not (Test-Path -LiteralPath $Exe)) {
        throw "Installer executable not found: $Exe"
    }
    $newAction = New-ScheduledTaskAction -Execute $Exe -Argument '-gen3 -silent'
    Set-ScheduledTask -TaskName $TaskName -Action $newAction | Out-Null
    $chk = Export-ScheduledTask -TaskName $TaskName
    if ($chk -match 'gen3_retry_run\.ps1') {
        throw 'Verification failed: retry wrapper still present in task action.'
    }
    Write-Output 'OK: official Gen3 task action restored (-gen3 -silent).'
}
