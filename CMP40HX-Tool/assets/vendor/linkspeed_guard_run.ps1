# linkspeed_guard_run.ps1
# Logon guard (SYSTEM, AtLogOn + 5s) for "40HX RMPcieLinkSpeed Guard".
# Re-writes RMPcieLinkSpeed = 5 (DWORD) to every CMP 40HX display class key
# (VEN_10DE&DEV_1F0B, or 1F07 / 1F06 with SUBSYS_88041043 / CMP 40HX description)
# when the value is missing or has been reset (driver update / reinstall, DEVID
# key switch, or system reset). Does not touch vbios, GEN3.CFG, DEVID.CFG or
# the Gen3 logon task. Log: C:\ProgramData\CMP40HX-Unlock\logs\linkspeed_guard.log
$ErrorActionPreference = 'SilentlyContinue'

$stateDir = 'C:\ProgramData\CMP40HX-Unlock'
$logDir = Join-Path $stateDir 'logs'
$log = Join-Path $logDir 'linkspeed_guard.log'

function Write-GuardLog([string]$msg) {
    try {
        if (-not (Test-Path -LiteralPath $logDir)) {
            New-Item -ItemType Directory -Path $logDir -Force | Out-Null
        }
        ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg) | Add-Content -LiteralPath $log -Encoding UTF8
    } catch { }
}

# Do nothing in Gen2-only mode: the PCIe logon task targets Gen2 and upstream
# -gen2-enable deliberately removes RMPcieLinkSpeed=0x5.
try {
    $pcieTask = Get-ScheduledTask -TaskName '40HX PCIe Gen3 Bring-up' -ErrorAction SilentlyContinue
    if ($null -ne $pcieTask) {
        $pcieArgs = (([string](@($pcieTask.Actions)[0].Arguments)) + '').ToLower()
        if ($pcieArgs -match '-gen2-only' -or $pcieArgs -match '-targetgen\s+2\b') {
            Write-GuardLog 'gen2-only mode: skip RMPcieLinkSpeed=0x5 guard'
            exit 0
        }
    }
} catch { }

$classRoot = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
$keys = @(Get-ChildItem -Path $classRoot -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -match '^\d{4}$' })
$seen = 0
$fixed = 0
$failed = 0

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
    if ($cur -ne 5) {
        $oldTxt = if ($null -eq $cur) { 'missing' } else { '0x{0:X}' -f [int]$cur }
        Set-ItemProperty -Path $k.PSPath -Name 'RMPcieLinkSpeed' -Value 5 -Type DWord -ErrorAction SilentlyContinue
        $now = $null
        try { $now = (Get-ItemProperty -Path $k.PSPath -ErrorAction SilentlyContinue).RMPcieLinkSpeed } catch { }
        if ($now -eq 5) {
            $fixed++
            Write-GuardLog ("key={0} dev_{1} old={2} -> 5" -f $k.PSChildName, $dev, $oldTxt)
        } else {
            $failed++
            Write-GuardLog ("key={0} dev_{1} write failed (readback={2})" -f $k.PSChildName, $dev, $now)
        }
    }
}

if ($fixed -gt 0 -or $failed -gt 0) {
    Write-GuardLog ("done: seen={0} fixed={1} failed={2}" -f $seen, $fixed, $failed)
}
exit 0
