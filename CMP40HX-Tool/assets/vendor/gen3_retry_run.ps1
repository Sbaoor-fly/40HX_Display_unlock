# gen3_retry_run.ps1
# Invoked by scheduled task "40HX PCIe Gen3 Bring-up" (SYSTEM):
#   triggers = AtStartup +45s / AtLogOn +15s / wake / repeat every 3 minutes (persistent).
# TargetGen 3 (default): re-writes RMPcieLinkSpeed=5 to every CMP 40HX display
# class key when the value is missing / reset, then repeats
# "40HXInstaller.exe -gen3 -silent" until PCIe link reaches Gen3, then exits.
# TargetGen 2 (Gen2 only): skips the RMPcieLinkSpeed guard and repeats
# "40HXInstaller.exe -gen2-only -silent" until the link reaches Gen2.
# Stop condition: fresh C:\ProgramData\40HXUnlock\gen3_status.txt with SUCCESS: line,
# or installer log reports cur=GenN xN / already running at GenN / SUCCESS.
# Persistent (v1.4.8+): each run retries fast for -FastMinutes minutes (default 20, ~5s apart,
# stops on success). If still not reached, exit this round and let the scheduled task
# trigger again every 3 minutes (never gives up). After success the task is still
# triggered every 3 minutes to re-apply Gen3 if it ever regresses (e.g. 0x5 reset).
param(
    [int]$IntervalSeconds = 5,
    [int]$FastMinutes = 20,
    [ValidateSet(2, 3)][int]$TargetGen = 3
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
                if ($tt -match '(?m)^\s*SUCCESS:') {
                    if ($TargetGen -le 2) { return $true }
                    # Gen2-only runs write "reached PCIe Gen2 or higher" - not a Gen3 success.
                    if ($tt -notmatch 'reached PCIe Gen2 or higher') { return $true }
                }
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
            if ($TargetGen -le 2) {
                if ($tt -match 'cur=Gen[23]\s+x\d+' -or $tt -match 'already running at Gen[23]' -or $tt -match 'SUCCESS:\s+\d+/\d+ CMP 40HX') { return $true }
            } else {
                if ($tt -match 'cur=Gen3\s+x\d+' -or $tt -match 'already running at Gen3') { return $true }
                if ($tt -match 'SUCCESS:\s+\d+/\d+ CMP 40HX' -and $tt -notmatch 'reached PCIe Gen2 or higher') { return $true }
            }
        } catch { }
    }
    return $false
}

function Sync-CmpLinkSpeed {
    if ($TargetGen -le 2) { return 'skipped (gen2-only)' }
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

# Custom runtime EFI support: the installer verifies that the EFI on the ESP is
# byte-identical to its selected payload. When the fixed runtime copy exists
# (C:\ProgramData\40HXUnlock\install\data\files\40HXUNLK.EFI) pass it via -efi,
# so both the official FULL EFI and the self-compiled SM-switchable FULL EFI work.
$efiArgs = @()
$runtimeEfi = Join-Path $installerState 'install\data\files\40HXUNLK.EFI'
if (Test-Path -LiteralPath $runtimeEfi) { $efiArgs = @('-efi', $runtimeEfi) }
$taskArgs = @()
if ($TargetGen -le 2) { $taskArgs = @('-gen2-only', '-silent') } else { $taskArgs = @('-gen3', '-silent') }
$taskArgs += $efiArgs
$goalTxt = if ($TargetGen -le 2) { 'Gen2' } else { 'Gen3' }
$script:lastLinkState = ''
$deadline = if ($FastMinutes -gt 0) { (Get-Date).AddMinutes($FastMinutes) } else { $null }
$i = 0
while ($true) {
    $i++
    Write-RetryLog ("attempt {0} (target={1})" -f $i, $goalTxt)
    $linkState = Sync-CmpLinkSpeed
    if ($linkState -ne $script:lastLinkState) {
        Write-RetryLog ("linkspeed state: {0}" -f $linkState)
        $script:lastLinkState = $linkState
    }
    $started = Get-Date
    try {
        Start-Process -FilePath $exe -ArgumentList $taskArgs -Wait -WindowStyle Hidden | Out-Null
    } catch { }
    if (Test-Gen3Success $started) {
        Write-RetryLog ("{0} reached; stop retrying this round." -f $goalTxt)
        exit 0
    }
    if ($null -ne $deadline -and (Get-Date) -ge $deadline) { break }
    Start-Sleep -Seconds $IntervalSeconds
}
Write-RetryLog ("no success after {0} attempts in {1} min (target={2}); exit this round, scheduled task will retry again every 3 minutes." -f $i, $FastMinutes, $goalTxt)
exit 0
