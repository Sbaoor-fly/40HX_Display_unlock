# power_limit_run.ps1
# Invoked by scheduled task "40HX Power Limit 220W" (SYSTEM, AtStartup +20s):
#   wait for nvidia-smi (up to ~2 min), then "nvidia-smi -i <gpu> -pl <Watts>" for every GPU
#   and log the readback. The power limit is volatile (driver reload / reboot resets it),
#   so the task re-applies it on every boot.
# Source idea: 11th-gen community package 220W power toggle script (nvidia-smi -pl 220); platform independent.
param(
    [int]$Watts = 220
)
$ErrorActionPreference = 'SilentlyContinue'

$stateDir = 'C:\ProgramData\CMP40HX-Unlock'
$logDir = Join-Path $stateDir 'logs'
$log = Join-Path $logDir 'power_limit.log'

function L([string]$m) {
    try {
        if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
        ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) | Add-Content -LiteralPath $log -Encoding UTF8
    } catch { }
}

if ($Watts -lt 50 -or $Watts -gt 600) { L ("invalid Watts={0} -> abort" -f $Watts); exit 1 }
$smi = Join-Path $env:SystemRoot 'System32\nvidia-smi.exe'
if (-not (Test-Path -LiteralPath $smi)) { $smi = 'nvidia-smi.exe' }

$ready = $false
for ($i = 0; $i -lt 40; $i++) {
    $out = & $smi --query-gpu=index --format=csv,noheader 2>$null
    if ($LASTEXITCODE -eq 0 -and $out) { $ready = $true; break }
    Start-Sleep -Seconds 3
}
if (-not $ready) { L ("nvidia-smi not ready -> abort (Watts={0})" -f $Watts); exit 1 }

$idxs = @(& $smi --query-gpu=index --format=csv,noheader 2>$null)
foreach ($g in $idxs) {
    $g = ([string]$g).Trim()
    if ($g -eq '') { continue }
    $o = & $smi -i $g -pl $Watts 2>&1
    L ("gpu={0} -pl {1} -> {2}" -f $g, $Watts, ((($o | Out-String).Trim()) -replace '\s+', ' '))
}
$q = & $smi --query-gpu=index,power.limit --format=csv,noheader,nounits 2>$null
L ("readback: " + ((($q | Out-String).Trim()) -replace '\r?\n', ' | '))
exit 0
