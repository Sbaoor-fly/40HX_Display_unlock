<#
.SYNOPSIS
    One-click rollback: removes all experimental CMP 40HX display/VBIOS registry overrides
    (VEN_10DE&DEV_1F0B / 1F06 / 1F07 with SUBSYS_88041043).
#>
$ErrorActionPreference = 'Stop'

$classRoot = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
# 真机 DEVID 切到 1F07 后，显示类键可能没有 PNPDeviceID/SUBSYS_88041043。
# 此时用 Enum\PCI 的实机 SUBSYS 与 Driver 反查它实际绑定的显示类键（等同 core._live_cmp_device_map）。
$liveIndices = @()
try {
    $pciRoot = 'HKLM:\SYSTEM\CurrentControlSet\Enum\PCI'
    foreach ($dev in @(Get-ChildItem -Path $pciRoot -ErrorAction SilentlyContinue)) {
        if ($dev.PSChildName -notmatch '^VEN_10DE&DEV_(1F0B|1F06|1F07)') { continue }
        $devId = $Matches[1].ToLower()
        if ($devId -ne '1f0b' -and $dev.PSChildName -notmatch 'SUBSYS_88041043') { continue }
        foreach ($inst in @(Get-ChildItem -Path $dev.PSPath -ErrorAction SilentlyContinue)) {
            try {
                $drv = [string](Get-ItemProperty -Path $inst.PSPath -Name Driver -ErrorAction Stop).Driver
                if ($drv -match '\{4d36e968-e325-11ce-bfc1-08002be10318\}\\(\d{4})$') {
                    $liveIndices += $Matches[1]
                }
            } catch { }
        }
    }
} catch { }
$liveIndices = @($liveIndices | Select-Object -Unique)
$targets = Get-ChildItem -Path $classRoot -ErrorAction SilentlyContinue | Where-Object {
    $_.PSChildName -match '^\d{4}$'
} | Where-Object {
    $p = Get-ItemProperty -Path $_.PSPath -ErrorAction SilentlyContinue
    if ($null -eq $p) { return $false }
    $ident = (([string]$p.MatchingDeviceId) + ' ' + ([string]$p.PNPDeviceID) + ' ' + ([string]$p.DriverDesc)).ToLower()
    if ($ident -match 'ven_10de&dev_1f0b') { return $true }
    if ($liveIndices -contains $_.PSChildName) { return $true }
    if ($ident -match 'ven_10de&dev_(1f06|1f07)' -and ($ident -match 'subsys_88041043' -or $ident -match 'cmp\s*40hx')) { return $true }
    return $false
}

if (-not $targets) {
    throw "No display class key matching CMP 40HX (VEN_10DE&DEV_1F0B / 1F06 / 1F07; live indices: $($liveIndices -join ', ')) found under $classRoot"
}

$removeKeys = @(
    'vbios', 'RmDisableDisplay', 'RmDisableGsp', 'RmDisableGspLoad',
    'RmDpuHdcpOffload', 'RmDisableHdcp22', 'RMHdcpOffload',
    'RMDisableDispNotifyCfgCmd', 'RmDisableDisplayMux', 'RMEnableIMP',
    'EdidLock', 'DevicesConnected',
    'RMDisableOptimalPowerForPadlinkPll', 'RMDisableDispClkDisablement',
    'RmDispLowPowerFeatures', 'RmDispInitLatencyDispclkOptimization',
    'RMI2cValidatedPortMask', 'RMI2cRevalidateDdcPortWAR', 'RMUseSwI2c',
    'RMPcieLinkSpeed', 'EnableGpuFirmware'
)

foreach ($t in $targets) {
    Write-Host "Rolling back $($t.Name) ..." -ForegroundColor Cyan
    foreach ($name in $removeKeys) {
        if ($null -ne (Get-ItemProperty -Path $t.PSPath -Name $name -ErrorAction SilentlyContinue)) {
            Remove-ItemProperty -Path $t.PSPath -Name $name -Force
            Write-Host "  Removed $name" -ForegroundColor Green
        }
    }
    Set-ItemProperty -Path $t.PSPath -Name 'AdapterType' -Value 1 -Type DWord
    Set-ItemProperty -Path $t.PSPath -Name 'EnableMsHybrid' -Value 1 -Type DWord
    Write-Host '  Restored baseline AdapterType=1, EnableMsHybrid=1' -ForegroundColor Green
}

Write-Host 'Rollback complete. Reboot to return to stock behavior.' -ForegroundColor Cyan
