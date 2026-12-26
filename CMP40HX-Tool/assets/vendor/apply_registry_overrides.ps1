<#
.SYNOPSIS
    Apply pure-software VBIOS override and official NVIDIA RM registry keys for CMP 40HX
    (10DE:1F0B stock / 1F07 RTX 2070 mode / 1F06 RTX 2060 SUPER mode).

.DESCRIPTION
    Auto-discovers the HKLM Display Class subkey for the CURRENT CMP 40HX device
    (VEN_10DE&DEV_1F0B, or DEV_1F07 / DEV_1F06 after DEVID.CFG swap with SUBSYS_88041043),
    writes the user-supplied patched VBIOS as `vbios` (REG_BINARY), sets the verified
    RM DWORDs (including RMPcieLinkSpeed=0x5), removes hazardous keys and reads back.

    Does NOT flash SPI VBIOS, does NOT patch nvlddmkm.sys, does NOT load unsigned drivers.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory = $true)]
    [string]$VbiosPath,

    [string]$DevId = 'auto',

    [switch]$ForceConnectJ5,

    [switch]$Force
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $VbiosPath)) {
    throw "VBIOS file not found: $VbiosPath"
}
$vbiosBytes = [System.IO.File]::ReadAllBytes((Resolve-Path -LiteralPath $VbiosPath))
if ($vbiosBytes.Length -ne 0x4FE00) {
    if (-not $Force) {
        throw "Invalid VBIOS image size=$($vbiosBytes.Length) (expected 327168 / 0x4FE00)."
    }
}
if ($vbiosBytes.Length -lt 65536 -or $vbiosBytes[0] -ne 0x55 -or $vbiosBytes[1] -ne 0xAA) {
    throw "Invalid VBIOS image (size=$($vbiosBytes.Length), missing 0x55AA signature)."
}
$sha = [System.BitConverter]::ToString(
    [System.Security.Cryptography.SHA256]::Create().ComputeHash($vbiosBytes)
).Replace('-', '')
Write-Host "Input VBIOS: $($vbiosBytes.Length) B  SHA256=$sha" -ForegroundColor Cyan
if ($sha -ne 'DFE7ED94AF32BA160C79CA43CBBFD66D9CB77DBB5741D1772B27299B0F838E84' -and -not $Force) {
    Write-Host 'Warning: SHA256 differs from standard V19; the caller already validated the image.' -ForegroundColor Yellow
}

$classRoot = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
$all = @(Get-ChildItem -Path $classRoot -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -match '^\d{4}$' })

function Get-KeyInfo($key) {
    $p = Get-ItemProperty -Path $key.PSPath -ErrorAction SilentlyContinue
    if ($null -eq $p) { return $null }
    $mid = [string]$p.MatchingDeviceId
    $pnp = [string]$p.PNPDeviceID
    $desc = [string]$p.DriverDesc
    $ident = ($mid + ' ' + $pnp).ToLower()
    $dev = $null
    if ($ident -match 'ven_10de&dev_(1f0b|1f07|1f06)') { $dev = $Matches[1] }
    if (-not $dev) { return $null }
    $strong = ($dev -eq '1f0b') -or ($ident -match 'subsys_88041043') -or ($desc -match 'CMP\s*40HX')
    return [pscustomobject]@{
        Key = $key.PSPath; Name = $key.PSChildName; Dev = $dev; Matching = $mid; Desc = $desc; Strong = $strong
    }
}

$candidates = @()
foreach ($k in $all) {
    $info = Get-KeyInfo $k
    if ($null -ne $info) { $candidates += $info }
}

Write-Host '=== display class candidates ===' -ForegroundColor Cyan
foreach ($c in $candidates) {
    Write-Host ("  {0}\{1}  dev_{2}  strong={3}  {4}" -f $classRoot, $c.Name, $c.Dev, $c.Strong, $c.Matching)
}
if ($candidates.Count -eq 0) {
    throw 'No display class key matching VEN_10DE&DEV_1F0B / 1F07 / 1F06 found. Install the driver first.'
}

$liveDevs = @()
try {
    $liveDevs = @(Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue |
        Where-Object { $_.InstanceId -match '^PCI\\VEN_10DE&DEV_(1F0B|1F06|1F07)' } |
        Where-Object { $_.InstanceId -match 'SUBSYS_88041043' -or $_.InstanceId -match 'DEV_1F0B' } |
        ForEach-Object { if ($_.InstanceId -match 'DEV_([0-9A-Fa-f]{4})') { $Matches[1].ToLower() } } |
        Select-Object -Unique)
} catch { }
Write-Host ("live compact device: " + $(if ($liveDevs.Count) { $liveDevs -join ',' } else { 'none (or PnP query unavailable)' })) -ForegroundColor DarkGray

$pick = $null
if ($DevId -ne 'auto') {
    $wanted = $DevId.ToLower()
    $pick = $candidates | Where-Object { $_.Dev -eq $wanted -and $_.Strong } | Select-Object -First 1
    if (-not $pick) { $pick = $candidates | Where-Object { $_.Dev -eq $wanted } | Select-Object -First 1 }
    if (-not $pick) { throw "Requested dev_$wanted class key not found." }
} else {
    foreach ($d in $liveDevs) {
        $pick = $candidates | Where-Object { $_.Dev -eq $d -and $_.Strong } | Select-Object -First 1
        if (-not $pick) { $pick = $candidates | Where-Object { $_.Dev -eq $d } | Select-Object -First 1 }
        if ($pick) { break }
    }
    if (-not $pick) {
        foreach ($d in @('1f07', '1f06', '1f0b')) {
            $pick = $candidates | Where-Object { $_.Dev -eq $d -and $_.Strong } | Select-Object -First 1
            if (-not $pick) { $pick = $candidates | Where-Object { $_.Dev -eq $d } | Select-Object -First 1 }
            if ($pick) { break }
        }
    }
    if ($pick -and $liveDevs.Count -and ($liveDevs -notcontains $pick.Dev)) {
        Write-Host ("WARNING: picked dev_{0} but live device reports {1}; class key may be stale." -f $pick.Dev, ($liveDevs -join ',')) -ForegroundColor Yellow
    }
}
if (-not $pick) { throw 'No suitable CMP 40HX display class key selected.' }

$regPath = $pick.Key
Write-Host ("Target: {0}\{1}  (dev_{2})" -f $classRoot, $pick.Name, $pick.Dev) -ForegroundColor Green

# Never allow hazardous RmDisableGsp (BSOD 0x3B), RmDisableDisplay or EdidLock.
foreach ($hazard in @('RmDisableGsp', 'RmDisableDisplay', 'EdidLock')) {
    if ($null -ne (Get-ItemProperty -Path $regPath -Name $hazard -ErrorAction SilentlyContinue)) {
        Remove-ItemProperty -Path $regPath -Name $hazard -Force
        Write-Host "Removed unsafe/obsolete key: $hazard" -ForegroundColor Yellow
    }
}

$dwords = [ordered]@{
    'AdapterType'                          = 1
    'EnableMsHybrid'                       = 0
    'EnableGpuFirmware'                    = 0
    'RmDisableGspLoad'                     = 1
    'RmDpuHdcpOffload'                     = 0
    'RmDisableHdcp22'                      = 1
    'RMHdcpOffload'                        = 0
    'RMDisableDispNotifyCfgCmd'            = 1
    'RMEnableIMP'                          = 0
    'RmDisableDisplayMux'                  = 17
    'RMDisableOptimalPowerForPadlinkPll'   = 1
    'RMDisableDispClkDisablement'          = 1
    'RmDispLowPowerFeatures'               = 0
    'RmDispInitLatencyDispclkOptimization' = 0
    'RMI2cValidatedPortMask'               = 0x3FF
    'RMI2cRevalidateDdcPortWAR'            = 1
    'RMPcieLinkSpeed'                      = 5
}

Set-ItemProperty -Path $regPath -Name 'vbios' -Value $vbiosBytes -Type Binary
Write-Host "Wrote vbios ($($vbiosBytes.Length) B, SHA256=$sha)" -ForegroundColor Green

foreach ($kv in $dwords.GetEnumerator()) {
    Set-ItemProperty -Path $regPath -Name $kv.Key -Value $kv.Value -Type DWord
    Write-Host ("  {0,-40} = {1} (0x{1:X})" -f $kv.Key, $kv.Value)
}

if ($ForceConnectJ5) {
    Set-ItemProperty -Path $regPath -Name 'DevicesConnected' -Value 0x100 -Type DWord
    Write-Host '  DevicesConnected = 256 (0x100) [DDC-less J5 fallback]' -ForegroundColor Yellow
} else {
    Remove-ItemProperty -Path $regPath -Name 'DevicesConnected' -ErrorAction SilentlyContinue
}

$rp = Get-ItemProperty -Path $regPath
$rb = [byte[]]$rp.vbios
$rsha = [System.BitConverter]::ToString(
    [System.Security.Cryptography.SHA256]::Create().ComputeHash($rb)
).Replace('-', '')
Write-Host ''
Write-Host '=== readback ===' -ForegroundColor Cyan
Write-Host ("vbios len={0} sha256={1}" -f $rb.Length, $rsha)
Write-Host ("RMPcieLinkSpeed={0}  RMEnableIMP={1}  RMI2cValidatedPortMask={2}  RMDisableOptimalPowerForPadlinkPll={3}" -f $rp.RMPcieLinkSpeed, $rp.RMEnableIMP, $rp.RMI2cValidatedPortMask, $rp.RMDisableOptimalPowerForPadlinkPll)
if ($rsha -ne $sha) {
    throw 'vbios readback SHA256 differs from source!'
}
Write-Host 'OK: vbios + 17 display keys + RMPcieLinkSpeed written.' -ForegroundColor Green
