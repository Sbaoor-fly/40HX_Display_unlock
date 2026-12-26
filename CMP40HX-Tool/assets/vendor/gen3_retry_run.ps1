# gen3_retry_run.ps1
# Invoked by scheduled task "40HX PCIe Gen3 Bring-up" (SYSTEM, AtLogOn + 15s).
# First re-writes RMPcieLinkSpeed=5 to every CMP 40HX display class key when the
# value is missing / reset (driver update, DEVID key switch, system reset), then
# repeats "40HXInstaller.exe -gen3 -silent" until PCIe link reaches Gen3, then exits.
# Stop condition: fresh C:\ProgramData\40HXUnlock\gen3_status.txt with SUCCESS: line,
# or installer log reports cur=Gen3 xN / already running at Gen3 / SUCCESS.
param(
    [int]$IntervalSeconds = 5,
    [int]$MaxMinutes = 20
)
$ErrorActionPreference = 'SilentlyContinue'

$agentDir = $PSScriptRoot
$exe = Join-Path $agentDir '40HXInstaller.exe'
if (-not (Test-Path -LiteralPath $exe)) { exit 0 }

$stateDir = 'C:\ProgramData\CMP40HX-Unlock'
$logDir = Join-Path $stateDir 'logs'
$log = Join-Path $logDir 'gen3_retry.log'
$installerState = Join-Path $env:ProgramData '40HXUnlock'
$statusFile = Join-Path $installerState 'gen3_status.txt'

function Write-RetryLog([string]$msg) {
    try {
        if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
        ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg) | Add-Content -LiteralPath $log -Encoding UTF8
    } catch { }
}

function Test-Gen3Success([datetime]$since) {
    try {
        if (Test-Path -LiteralPath $statusFile) {
            $fi = Get-Item -LiteralPath $statusFile
            if ($fi.LastWriteTime -ge $since.AddSeconds(-2)) {
                $tt = [IO.File]::ReadAllText($statusFile)
                if ($tt -match '(?m)^\s*SUCCESS:') { return $true }
            }
        }
    } catch { }
    $tempDir = $env:TEMP
    $logs = @(
        (Join-Path $tempDir '40HX_installer.log'),
        'C:\Windows\SystemTemp\40HX_installer.log',
        'C:\Windows\Temp\40HX_installer.log',
        (Join-Path $env:SystemRoot 'System32\config\systemprofile\AppData\Local\Temp\40HX_installer.log')
    )
    foreach ($lp in $logs) {
        try {
            if (-not (Test-Path -LiteralPath $lp)) { continue }
            $fi = Get-Item -LiteralPath $lp
            if ($fi.LastWriteTime -lt $since.AddSeconds(-2)) { continue }
            $tt = [IO.File]::ReadAllText($lp)
            if ($tt -match 'cur=Gen3\s+x\d+' -or $tt -match 'already running at Gen3' -or $tt -match 'SUCCESS:\s+\d+/\d+ CMP 40HX') { return $true }
        } catch { }
    }
    return $false
}

function Sync-CmpLinkSpeed {
    $classRoot = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
    $keys = @(Get-ChildItem -Path $classRoot -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -match '^\d{4}$' })
    $seen = 0; $ok = 0; $fixed = 0; $failed = 0
    foreach ($k in $keys) {
        $p = Get-ItemProperty -Path $k.PSPath -ErrorAction SilentlyContinue
        if ($null -eq $p) { continue }
        $ident = (([string]$p.MatchingDeviceId) + ' ' + ([string]$p.PNPDeviceID)).ToLower()
        $desc = [string]$p.DriverDesc
        if ($ident -notmatch 'ven_10de&dev_(1f0b|1f07|1f06)') { continue }
        $dev = $Matches[1]
        $strong = ($dev -eq '1f0b') -or ($ident -match 'subsys_88041043') -or ($desc -match 'CMP\s*40HX')
        if (-not $strong) { continue }
        $seen++
        $cur = $null
        try { $cur = $p.RMPcieLinkSpeed } catch { }
        if ($cur -eq 5) { $ok++; continue }
        $oldTxt = if ($null -eq $cur) { 'missing' } else { '0x{0:X}' -f [int]$cur }
        Set-ItemProperty -Path $k.PSPath -Name 'RMPcieLinkSpeed' -Value 5 -Type DWord -ErrorAction SilentlyContinue
        $now = $null
        try { $now = (Get-ItemProperty -Path $k.PSPath -ErrorAction SilentlyContinue).RMPcieLinkSpeed } catch { }
        if ($now -eq 5) {
            $fixed++
            Write-RetryLog ("linkspeed guard: key={0} dev_{1} old={2} -> 5" -f $k.PSChildName, $dev, $oldTxt)
        } else {
            $failed++
            Write-RetryLog ("linkspeed guard: key={0} dev_{1} write failed (readback={2})" -f $k.PSChildName, $dev, $now)
        }
    }
    return ("seen={0} ok={1} fixed={2} failed={3}" -f $seen, $ok, $fixed, $failed)
}

$script:lastLinkState = ''
$deadline = (Get-Date).AddMinutes($MaxMinutes)
$i = 0
while ($true) {
    $i++
    Write-RetryLog ("attempt {0}" -f $i)
    $linkState = Sync-CmpLinkSpeed
    if ($linkState -ne $script:lastLinkState) {
        Write-RetryLog ("linkspeed state: {0}" -f $linkState)
        $script:lastLinkState = $linkState
    }
    $started = Get-Date
    try {
        Start-Process -FilePath $exe -ArgumentList '-gen3', '-silent' -Wait -WindowStyle Hidden | Out-Null
    } catch { }
    if (Test-Gen3Success $started) {
        Write-RetryLog 'Gen3 reached; stop retrying.'
        exit 0
    }
    if ((Get-Date) -ge $deadline) { break }
    Start-Sleep -Seconds $IntervalSeconds
}
Write-RetryLog ("gave up after {0} attempts ({1} min)." -f $i, $MaxMinutes)
exit 0
