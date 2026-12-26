#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CMP 40HX 解锁工具：一键还原所有设定到初始测试状态。

推荐直接双击独立的 CMP40HX_Reset_All.exe（会自动请求管理员权限并停留显示结果）；
源码模式可用同目录的「一键还原所有设定.cmd」。默认执行“完整重置”：
  1. 先备份 tool 数据、当前 CMP 显示类注册表、BCD/任务快照到 reset-backups；
  2. 按工具写前备份还原显示类注册表（vbios / RMI2cValidatedPortMask / RM keys）；
  3. 按 Gen3 备份还原 RMPcieLinkSpeed / 电源计划 / PCIe ASPM / 快速启动 / ESP 策略；
  4. 清除 BootNext、移除 40HX Display Unlock Test 启动项（含官方 40HX Unlock 残留）；
  5. 删除本工具部署的 ESP EFI、策略、LOGS；删除计划任务、固定运行组件和本地状态；
  6. 校验并留下 reset-all.log 与备份，供安全恢复。

注意：完整重置会让下次开机回到未解锁、未改 Gen3 的状态；如 CMP 40HX 是无输出矿卡，
重启前请准备核显 / 远程桌面或恢复 U 盘。只想保留当前显示解锁、仅清工具设置时，可用
--keep-unlock（需在管理员 Python 终端直接运行本 py）。
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import textwrap
import time
import traceback
import winreg
from pathlib import Path

_IS_FROZEN = bool(getattr(sys, "frozen", False))
ROOT = Path(sys.executable).resolve().parent if _IS_FROZEN else Path(__file__).resolve().parent
TOOL_DIR = ROOT / "CMP40HX-Tool"
SRC_DIR = TOOL_DIR / "src"
if not _IS_FROZEN and str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
import core  # noqa: E402  (复用已经过实机验证的还原逻辑)

PROGRAMDATA = Path(os.environ.get("ProgramData") or r"C:\ProgramData")
TOOL_PD = PROGRAMDATA / "CMP40HX-Unlock"
GEN3_PD = PROGRAMDATA / "40HXUnlock"
WORK_DIR = core.WORK_DIR
BACKUP_BASE = ROOT / "reset-backups"
CREATE_NO_WINDOW = 0x08000000
TASK_NAMES = [
    "40HX PCIe Gen3 Bring-up",
    "40HX RMPcieLinkSpeed Guard",
    "40HX Unlock",
    "40HX Gen3 Auto Retry",
    "40HX OneClick Resume",
]
# 与官方 rollback_registry_overrides.ps1 的移除清单一致；由 Python 直接删，
# 不再依赖该 PowerShell 的“强信号”匹配（真机上 RTX 2070 模式可能没有 PNP/SUBSYS）。
DISPLAY_EXPERIMENTAL_VALUES = (
    "vbios", "RmDisableDisplay", "RmDisableGsp", "RmDisableGspLoad",
    "RmDpuHdcpOffload", "RmDisableHdcp22", "RMHdcpOffload",
    "RMDisableDispNotifyCfgCmd", "RmDisableDisplayMux", "RMEnableIMP",
    "EdidLock", "DevicesConnected", "RMDisableOptimalPowerForPadlinkPll",
    "RMDisableDispClkDisablement", "RmDispLowPowerFeatures",
    "RmDispInitLatencyDispclkOptimization", "RMI2cValidatedPortMask",
    "RMI2cRevalidateDdcPortWAR", "RMUseSwI2c", "RMPcieLinkSpeed",
    "EnableGpuFirmware",
)
LOG_PATH: Path | None = None


def log(msg: object = "", level: str = "info") -> None:
    text = str(msg)
    stamp = time.strftime("%H:%M:%S")
    for line in text.splitlines() or [""]:
        full = f"[{stamp}][{level}] {line}"
        try:
            print(full, flush=True)
        except Exception:
            print(full.encode("ascii", "backslashreplace").decode("ascii"), flush=True)
        if LOG_PATH is not None:
            try:
                with open(LOG_PATH, "a", encoding="utf-8") as f:
                    f.write(full + "\n")
            except Exception:
                pass


def decode_console(data: bytes | None) -> str:
    b = data or b""
    for enc in ("utf-8-sig", "gbk", "mbcs", "latin1"):
        try:
            return b.decode(enc)
        except Exception:
            continue
    return repr(b)


def _frozen_prepare_console() -> None:
    """独立 console exe：统一用 UTF-8 code page，避免中文在 PowerShell/终端捕获时乱码。"""
    if not _IS_FROZEN:
        return
    try:
        k32 = ctypes.windll.kernel32
        k32.SetConsoleOutputCP(65001)
        k32.SetConsoleCP(65001)
        k32.SetConsoleTitleW("CMP40HX 一键还原所有设定")
    except Exception:
        pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _frozen_relaunch_as_admin() -> bool:
    """冻结后的 exe 非管理员启动时用 UAC 重开自己；源码模式保持原行为（由 .cmd 提权）。"""
    if not _IS_FROZEN or is_admin():
        return False
    if any(a in sys.argv[1:] for a in ("--dry-run", "--help", "-h")):
        return False
    try:
        shell32 = ctypes.windll.shell32
        shell32.ShellExecuteW.argtypes = [
            ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
            ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_int,
        ]
        shell32.ShellExecuteW.restype = ctypes.c_void_p
        params = subprocess.list2cmdline(sys.argv[1:])
        rc = shell32.ShellExecuteW(None, "runas", sys.executable, params, str(ROOT), 1)
        if rc and int(rc) > 32:
            return True
        print("UAC 被取消或无法启动管理员实例（ShellExecuteW rc=%s）。" % (rc,))
    except Exception as exc:
        print("请求管理员权限失败：%r" % (exc,))
    return False


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _mkdir_new_backup() -> Path:
    BACKUP_BASE.mkdir(parents=True, exist_ok=True)
    stem = "reset-" + time.strftime("%Y%m%d-%H%M%S")
    dst = BACKUP_BASE / stem
    n = 2
    while dst.exists():
        dst = BACKUP_BASE / f"{stem}-{n}"
        n += 1
    dst.mkdir(parents=True, exist_ok=False)
    return dst


def dry_run(keep_unlock: bool) -> int:
    print("=" * 72)
    print(" CMP 40HX 一键还原所有设定 —— 只读预览（DRY RUN，不修改任何内容）")
    print("=" * 72)
    print("工具版本:", core.APP_VERSION)
    print("管理员:", is_admin())
    print("打包模式:", "exe (冻结)" if _IS_FROZEN else "Python 源码")
    # 验证冻结包里的动态 vendor 脚本确实可导入、资产齐全（--dry-run 也能验包）。
    try:
        vd = core.vendor_dir()
        needed = ("uefi_boot_helper.py", "linkspeed_guard_install.ps1")
        missing = [n for n in needed if not (vd / n).is_file()]
        if missing:
            raise FileNotFoundError(f"vendor assets missing: {missing}")
        core._vendor_module("uefi_boot_helper")
        print("打包资源: vendor assets OK; uefi_boot_helper import OK; path=" + str(vd if not _IS_FROZEN else "bundle/_MEIPASS/assets/vendor"))
    except Exception as exc:
        print("打包资源检查失败:", repr(exc))
        return 1
    try:
        env = core.detect_env()
        print("当前显卡 dev:", ", ".join(env.get("cmp_devids") or []) or "(无)")
        for k in env.get("cmp_display_keys") or []:
            print(f"  CMP 显示类键 {k.get('index')}: dev={k.get('dev')} RMPcieLinkSpeed={k.get('rm_link')!r}")
        print("电源计划:", env.get("power_plan"), "ASPM:", env.get("aspm"))
        print("当前工具配置 WORK_DIR:", WORK_DIR, "存在:", WORK_DIR.exists())
    except Exception as exc:
        print("读取当前状态时警告:", repr(exc))
    print("\n完整重置将执行:")
    print("  1) 备份工具数据/注册表/BCD 到:", BACKUP_BASE)
    print("  2) 按 last-apply.json 备份还原显示类注册表（vbios + RM 键）")
    print("  3) 按 gen3-env-*.json 还原 RMPcieLinkSpeed/快速启动/电源/ASPM/ESP 策略")
    print("  4) 删除这些计划任务（若存在）:", ", ".join(TASK_NAMES))
    if keep_unlock:
        print("  5) [--keep-unlock] 保留显示解锁 EFI、BootOrder 与 ESP 文件")
    else:
        print("  5) 清除 BootNext，移除 40HX 启动项；删除 ESP 中 \\EFI\\40HX-DIAG、")
        print("     \\EFI\\40HX 的 CMP 策略/日志（默认完整重置，重启后回到未解锁状态）")
    print("  6) 删除数据目录:")
    print("     ", WORK_DIR)
    print("     ", TOOL_PD)
    print("     ", GEN3_PD)
    print("  7) 删除本工具 Run/RunOnce 启动项（若有）")
    print("\n这是预览模式，未执行任何修改。")
    return 0


def stop_running() -> None:
    log("== 停止可能正在运行的 CMP40HX 工具/安装器 ==")
    for image in ("CMP40HX_DisplayUnlock_Tool.exe", "40HXInstaller.exe"):
        try:
            r = subprocess.run(
                ["taskkill.exe", "/IM", image, "/F", "/T"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=20,
                creationflags=CREATE_NO_WINDOW,
            )
            if r.returncode == 0:
                log(f"已结束进程 {image}")
            else:
                log(f"未结束 {image}（可能本来没运行）", "info")
        except Exception as exc:
            log(f"结束进程 {image} 时警告：{exc}", "warn")


def make_backup() -> Path:
    """在做出任何持久性修改之前，完整备份当前工具状态。"""
    log("== 建立还原前安全备份 ==")
    backup = _mkdir_new_backup()
    global LOG_PATH
    LOG_PATH = backup / "reset-all.log"
    log(f"备份目录：{backup}")
    log("提示：此备份是“还原之前”的当前状态，供失败时恢复；正常重置后请保留以备查。")
    for rel, src in (
        ("localappdata_CMP40HX-Unlock", WORK_DIR),
        ("programdata_CMP40HX-Unlock", TOOL_PD),
        ("programdata_40HXUnlock", GEN3_PD),
    ):
        if src.exists():
            dst = backup / rel
            shutil.copytree(src, dst)
            log(f"已备份 {src} -> {dst}")
        else:
            log(f"跳过不存在：{src}")
    # 当前 CMP 显示类注册表快照（独立于工具自己的旧备份）。
    try:
        env = core.detect_env()
        (backup / "registry").mkdir(exist_ok=True)
        for k in env.get("cmp_display_keys") or []:
            idx = str(k.get("index") or "")
            if not re.fullmatch(r"\d{4}", idx):
                continue
            out = backup / "registry" / f"display-class-{idx}-before-reset.reg"
            r = subprocess.run(
                ["reg.exe", "export", f"HKLM\\{core.CLASS_ROOT}\\{idx}", str(out), "/y"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=30,
                creationflags=CREATE_NO_WINDOW,
            )
            if r.returncode == 0 and out.is_file():
                log(f"已导出当前注册表：{out.name}")
            else:
                log(f"导出注册表 {idx} 警告：{decode_console(r.stdout)[:300]}", "warn")
        info = {
            "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "tool_version": core.APP_VERSION,
            "admin": env.get("admin"),
            "cmp_devids": env.get("cmp_devids"),
            "cmp_display_keys": env.get("cmp_display_keys"),
            "power_plan": env.get("power_plan"),
            "aspm": env.get("aspm"),
            "fast_startup": env.get("fast_startup"),
            "pcie_link": env.get("pcie_link"),
        }
        (backup / "inventory-before.json").write_text(
            json.dumps(info, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
        # UEFI 启动项快照（只读）。
        try:
            (backup / "boot-status-before.txt").write_text(core.boot_status(), encoding="utf-8")
        except Exception as exc:
            log(f"保存启动项快照失败（只影响安全快照，不影响后续还原）：{exc}", "warn")
    except Exception as exc:
        log(f"保存注册表/清单快照警告：{exc}", "warn")
    return backup


def rollback_registry_direct() -> bool:
    """按 last-apply.json 的 .reg 原样还原显示类；Python 直接做移除，避免厂商脚本漏目标。

    实机在 DEVID 切到 RTX 2070 后，显示类键只有 MatchingDeviceId=pci\\ven_10de&dev_1f07、
    DriverDesc=NVIDIA GeForce RTX 2070，PNPDeviceID 可能为空；厂商 PowerShell 回滚的
    “必须含 SUBSYS_88041043 或 CMP 40HX 字样”会找不到目标而直接 throw。
    工具自己的 data 目录同时已有 last-apply.json 精确批次，故这里直接按备份索引处理：
      1) 从批次索引 + 当前 core 认为在位的 CMP 显示类键中删掉全部实验值；
      2) AdapterType=1、EnableMsHybrid=1（官方回滚基线，随后 reg import 会覆盖为原值）；
      3) reg import 各写前 .reg（vbios / RMI2cValidatedPortMask 等原值）；
      4) 把 last-apply.json 改名 .restored，防止下次重复使用。
    """
    manifest = core.BACKUP_DIR / "last-apply.json"
    if not manifest.is_file():
        log("未找到 last-apply.json，跳过注册表还原（可能从未应用或已还原过）。")
        return False
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"读取 last-apply.json 失败：{exc}")
    baks = [Path(x) for x in data.get("files", []) if Path(x).is_file()]
    if not baks:
        raise RuntimeError(f"last-apply.json 指向的写前 .reg 备份不存在：{manifest}")
    indices = {str(x) for x in data.get("indices", []) if re.fullmatch(r"\d{4}", str(x))}
    for bak in baks:
        m = re.search(r"display-class-(\d{4})-", bak.name)
        if m:
            indices.add(m.group(1))
    # 加上工具当前认为在位/匹配的 CMP 候选键（即使 PNPDeviceID 为空，core 也会按 Enum\\PCI 识别）。
    try:
        for k in core._enum_display_class_keys():
            if k.get("cmp") and re.fullmatch(r"\d{4}", str(k.get("index") or "")):
                indices.add(str(k["index"]))
    except Exception as exc:
        log(f"枚举当前 CMP 键的补充信息失败（不阻断按批次索引回滚）：{exc}", "warn")
    log("注册表回滚目标键：" + ", ".join(sorted(indices)) + "（不走 strict 的厂商 PowerShell 匹配）")
    for idx in sorted(indices):
        kp = f"{core.CLASS_ROOT}\\{idx}"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, kp, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
                removed = []
                for name in DISPLAY_EXPERIMENTAL_VALUES:
                    try:
                        winreg.DeleteValue(key, name)
                        removed.append(name)
                    except FileNotFoundError:
                        pass
                for name in ("AdapterType", "EnableMsHybrid"):
                    winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)
                if removed:
                    log(f"  键 {idx} 移除实验值：{', '.join(removed)}")
                else:
                    log(f"  键 {idx} 没有需要移除的实验值（可能已回滚过）")
                log(f"  键 {idx} 已设置官方回滚基线 AdapterType=1 / EnableMsHybrid=1（随后会被原值备份覆盖）")
        except FileNotFoundError:
            log(f"  键 {idx} 不存在，跳过移除（旧设备残留索引）", "warn")
        except Exception as exc:
            raise RuntimeError(f"直接清理显示类键 {idx} 失败：{exc}")
    for bak in baks:
        log(f"正在 reg import 原始写前备份：{bak.name}")
        r = subprocess.run(
            ["reg.exe", "import", str(bak)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=60,
            creationflags=CREATE_NO_WINDOW,
        )
        txt = decode_console(r.stdout).strip()
        if txt:
            log("  " + txt)
        if r.returncode != 0:
            raise RuntimeError(f"reg import 失败（退出码 {r.returncode}）：{bak}")
    try:
        manifest.rename(core.BACKUP_DIR / f"last-apply-{time.strftime('%Y%m%d-%H%M%S')}.json.restored")
    except OSError as exc:
        log(f"写前备份导入成功，但重命名 last-apply.json 警告：{exc}", "warn")
    log("[完成] 已按写前备份还原显示类注册表（vbios / RMI2cValidatedPortMask / RM 键等原值）。", "ok")
    return True


def run_ps(script: str, name: str, backup: Path, timeout: int = 120) -> tuple[int, str]:
    p = backup / f"_ps-{name}.ps1"
    p.write_text(script, encoding="utf-8-sig")
    r = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(p)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )
    txt = decode_console(r.stdout)
    for line in txt.splitlines():
        if line.strip():
            log("  PS> " + line, "ps")
    return r.returncode, txt


def remove_tool_tasks(backup: Path) -> None:
    log("== 删除本工具创建的 Windows 计划任务 ==")
    export_dir = backup / "removed-tasks"
    export_dir.mkdir(exist_ok=True)
    script = textwrap.dedent(
        r'''
        param([Parameter(Mandatory=$true)][string]$ExportDir)
        $ErrorActionPreference = 'Stop'
        [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
        $script:errCount = 0
        $script:found = 0
        try { $all = @(Get-ScheduledTask -ErrorAction Stop) }
        catch { Write-Output ('ERROR|Get-ScheduledTask|' + $_.Exception.Message); exit 1 }
        foreach ($t in $all) {
            $name = [string]$t.TaskName
            $hit = $name -match '(?i)^(40HX($|[_ -])|CMP ?40HX|RMPcieLinkSpeed)'
            if (-not $hit) {
                foreach ($a in @($t.Actions)) {
                    $exe = ''; $argline = ''
                    if ($null -ne $a.Execute) { $exe = [string]$a.Execute }
                    if ($null -ne $a.Arguments) { $argline = [string]$a.Arguments }
                    if (($exe + ' ' + $argline) -match '(?i)CMP40HX-Unlock|40HXInstaller|linkspeed_guard_run|gen3_retry_run') { $hit = $true; break }
                }
            }
            if (-not $hit) { continue }
            $script:found++
            Write-Output ('FOUND|' + $name + '|' + $t.State + '|' + $t.TaskPath)
            $safe = ($name -replace '[^\w\.-]', '_')
            try {
                $xml = Export-ScheduledTask -TaskName $name -TaskPath $t.TaskPath -ErrorAction Stop
                Set-Content -LiteralPath (Join-Path $ExportDir ('task-' + $safe + '.xml')) -Value $xml -Encoding UTF8 -ErrorAction Stop
                if ([string]$t.State -eq 'Running') { Stop-ScheduledTask -TaskName $name -TaskPath $t.TaskPath -ErrorAction SilentlyContinue }
                Unregister-ScheduledTask -TaskName $name -TaskPath $t.TaskPath -Confirm:$false -ErrorAction Stop
                Write-Output ('REMOVED|' + $name)
            } catch {
                $script:errCount++
                Write-Output ('ERROR|' + $name + '|' + $_.Exception.Message)
            }
        }
        if ($script:found -eq 0) { Write-Output 'NONE' }
        if ($script:errCount -gt 0) { exit 1 } else { exit 0 }
        '''
    )
    # 通过 wrapper 传 ExportDir 参数（run_ps 固定 -File，不支持附加参数，故内联写入）。
    p = backup / "_ps-remove-tasks.ps1"
    p.write_text(script, encoding="utf-8-sig")
    r = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(p), str(export_dir)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=120,
        creationflags=CREATE_NO_WINDOW,
    )
    txt = decode_console(r.stdout)
    for line in txt.splitlines():
        if line.strip():
            log("  PS> " + line, "ps")
    if r.returncode != 0:
        raise RuntimeError("PowerShell 清理计划任务失败，退出码 %s" % r.returncode)
    # 交叉核对：管理员下 schtasks /Query 对已删除的任务应返回找不到。
    still = []
    for name in TASK_NAMES:
        q = subprocess.run(
            ["schtasks.exe", "/Query", "/TN", name],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=20,
            creationflags=CREATE_NO_WINDOW,
        )
        if q.returncode == 0:
            still.append(name)
    if still:
        # PowerShell 已尽力，对已知残留用 schtasks 删除一次。
        for name in still:
            d = subprocess.run(
                ["schtasks.exe", "/Delete", "/TN", name, "/F"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=20,
                creationflags=CREATE_NO_WINDOW,
            )
            log(f"  schtasks 补删 {name}：rc={d.returncode} {decode_console(d.stdout).strip()}", "warn")
        still = []
        for name in TASK_NAMES:
            q = subprocess.run(["schtasks.exe", "/Query", "/TN", name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20, creationflags=CREATE_NO_WINDOW)
            if q.returncode == 0:
                still.append(name)
    if still:
        raise RuntimeError("以下计划任务仍存在：" + ", ".join(still))
    log("计划任务清理完成（存在的已删除，不存在的已跳过）。")


def remove_extra_boot_entries() -> None:
    """补充清掉官方整合包可能留下的 “40HX Unlock” 等 Boot 项。

    uefi_boot_helper.py --remove-daily 只识别本工具的 “40HX Display Unlock Test”；
    这里再按描述/路径精准识别 40HX，不碰 Windows Boot Manager。
    """
    log("== 检查并清理其它 40HX UEFI 启动项（官方 40HX Unlock 等） ==")
    h = core._vendor_module("uefi_boot_helper")
    h.enable_sysenv_priv()
    bo = h.read_var("BootOrder")
    order = list(struct.unpack(f"<{len(bo)//2}H", bo)) if bo else []
    removed: list[int] = []
    for slot in range(16):
        raw = h.read_var(f"Boot{slot:04X}")
        if raw is None:
            continue
        try:
            _attrs, desc, fpl = h.parse_load_option(raw)
            path_txt = (fpl or b"").decode("utf-16le", errors="ignore").replace("\x00", "").lower()
        except Exception:
            continue
        if desc == "Windows Boot Manager":
            continue
        is_40hx = (
            desc in ("40HX Unlock", "40HX Display Unlock Test")
            or "40hx-diag" in path_txt
            or "\\efi\\40hx\\" in path_txt
        )
        if is_40hx:
            removed.append(slot)
    if not removed:
        log("未发现其它 40HX UEFI 启动项。")
        return
    for slot in removed:
        h.write_var(f"Boot{slot:04X}", b"")
        if h.read_var(f"Boot{slot:04X}") is not None:
            raise RuntimeError(f"Boot{slot:04X} 删除后仍存在")
    kept = [slot for slot in order if slot not in removed]
    packed = struct.pack(f"<{len(kept)}H", *kept)
    h.write_var("BootOrder", packed)
    if h.read_var("BootOrder") != packed:
        raise RuntimeError("移除 40HX 启动项后 BootOrder 回读不一致")
    bn = h.read_var("BootNext")
    if bn is not None and len(bn) == 2 and struct.unpack("<H", bn)[0] in removed:
        h.write_var("BootNext", b"")
    log("已移除其它 40HX Boot 项：" + ", ".join(f"Boot{x:04X}" for x in removed) + "；BootOrder 现在：" + str([f"Boot{x:04X}" for x in kept]))


def cleanup_esp(keep_unlock: bool) -> None:
    if keep_unlock:
        log("== --keep-unlock：保留显示解锁 EFI / BootOrder / ESP 文件 ==")
        return
    log("== 清理 ESP 上的 EFI、策略和日志 ==")
    # 先调用工具自己的函数删掉已部署的 \EFI\40HX-DIAG（有日志与原子替换保护）。
    core.remove_deployed_efi(log=log)
    with core._esp_mounted(log=log) as letter:
        root = Path(f"{letter}:\\EFI\\40HX")
        diag = Path(f"{letter}:\\EFI\\40HX-DIAG")
        if diag.exists():
            shutil.rmtree(diag)
            log(f"已删除残留 {letter}:\\EFI\\40HX-DIAG")
        # 官方 v3.2.0 安装器把解锁 EFI 同时放到 \EFI\Boot\bootx64.efi（原文件备份 .40hx.bak）：
        # 删除前必须先还原原 bootx64.efi，否则机器将无法引导 Windows。
        boot_dir = Path(f"{letter}:\\EFI\\Boot")
        boot_cur = boot_dir / "bootx64.efi"
        boot_bak = boot_dir / "bootx64.efi.40hx.bak"
        if boot_bak.is_file():
            if boot_cur.is_file():
                boot_cur.unlink()
            boot_bak.rename(boot_cur)
            log(f"已用 {letter}:\\EFI\\Boot\\bootx64.efi.40hx.bak 还原原 bootx64.efi 并移除备份")
        if root.exists():
            # 策略与官方整合包 EFI 残留均属于本次 CMP 40HX 测试范围。
            names = ["GEN3.CFG", "DISPLAY.CFG", "REBAR.CFG", "DEVID.CFG",
                     "40HXUNLK.EFI", "40HXUNLK.EFI.bak"]
            for name in names:
                p = root / name
                if p.is_file():
                    p.unlink()
                    log(f"已删除 {letter}:\\EFI\\40HX\\{name}")
            logs = root / "LOGS"
            if logs.exists():
                shutil.rmtree(logs)
                log(f"已删除 {letter}:\\EFI\\40HX\\LOGS（旧解锁日志）")
            try:
                root.rmdir()
                log(f"已删除空目录 {letter}:\\EFI\\40HX")
            except OSError:
                left = sorted(p.name for p in root.iterdir()) if root.exists() else []
                if left:
                    log(f"提示：{letter}:\\EFI\\40HX 中仍有未识别的文件，未删除：{left}", "warn")
        else:
            log(f"ESP 上没有 {letter}:\\EFI\\40HX，无需清理。")


def remove_startup_values() -> None:
    log("== 清理本工具的 Run/RunOnce 启动项（若有） ==")
    paths = [
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        r"Software\Microsoft\Windows\CurrentVersion\RunOnce",
        r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run",
        r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\RunOnce",
    ]
    found = 0
    for hive, hname in ((winreg.HKEY_LOCAL_MACHINE, "HKLM"), (winreg.HKEY_CURRENT_USER, "HKCU")):
        for path in paths:
            try:
                key = winreg.OpenKey(hive, path, 0, winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE)
            except OSError:
                continue
            try:
                to_del = []
                i = 0
                while True:
                    try:
                        name, value, _typ = winreg.EnumValue(key, i)
                        i += 1
                    except OSError:
                        break
                    v = str(value).lower()
                    if any(x in v for x in ("cmp40hx-unlock", "40hxinstaller.exe", "40hxunlk.efi", "linkspeed_guard")):
                        to_del.append(name)
                for name in to_del:
                    winreg.DeleteValue(key, name)
                    found += 1
                    log(f"已删除启动项 {hname}\\{path}\\{name}")
            finally:
                winreg.CloseKey(key)
    if not found:
        log("未发现本工具的 Run/RunOnce 启动项。")


def cleanup_state_dirs() -> list[str]:
    log("== 删除工具数据目录 / 配置 / 日志 / 运行组件（备份中已保留副本） ==")
    failures: list[str] = []
    for path in (WORK_DIR, TOOL_PD, GEN3_PD):
        if not path.exists():
            log(f"不存在，跳过：{path}")
            continue
        try:
            # 清掉只读属性后递归删除。
            def onerror(func, p, _exc_info):
                try:
                    os.chmod(p, 0o700)
                    func(p)
                except Exception:
                    raise
            shutil.rmtree(path, onerror=onerror)
            log(f"已删除：{path}")
        except Exception as exc:
            failures.append(f"删除 {path} 失败：{exc}")
            log(f"删除失败：{path}：{exc}", "err")
    # 官方安装器在临时目录写的日志（不删系统 Temp 下其它内容）。
    try:
        import tempfile
        t = Path(tempfile.gettempdir()) / "40HX_installer.log"
        if t.exists():
            t.unlink()
            log(f"已删除临时日志：{t}")
    except Exception as exc:
        log(f"删除临时日志警告：{exc}", "warn")
    return failures


def verify_after() -> list[str]:
    log("== 重置后校验 ==")
    issues: list[str] = []
    for path in (WORK_DIR, TOOL_PD, GEN3_PD):
        if path.exists():
            issues.append(f"数据目录仍存在：{path}")
        else:
            log(f"[OK] 已不存在：{path}")
    for name in TASK_NAMES:
        q = subprocess.run(["schtasks.exe", "/Query", "/TN", name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20, creationflags=CREATE_NO_WINDOW)
        if q.returncode == 0:
            issues.append(f"计划任务仍存在：{name}")
        else:
            log(f"[OK] 任务不存在或已移除：{name}")
    # 只读环境报告（此时任务应不存在；只做信息展示，ESP 的管理员检查由前面步骤完成）。
    try:
        rep = core.gen3_report(include_esp=False, log=None)
        log("  RMPcieLinkSpeed 候选键：" + json.dumps([{"key": c.get("index"), "value": c.get("rm_link"), "ok": c.get("ok")} for c in rep.get("candidate_links", [])], ensure_ascii=False))
        log("  当前电源计划：" + str(rep.get("scheme")))
        log("  当前快速启动：" + str(rep.get("fast_startup")))
        log("  ASPM：" + str(rep.get("aspm")))
    except Exception as exc:
        log(f"只读校验警告：{exc}", "warn")
    return issues


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CMP40HX 一键还原所有设定（完整重置到测试前）")
    ap.add_argument("--dry-run", action="store_true", help="只读预览，不修改")
    ap.add_argument("--keep-unlock", action="store_true", help="保留显示解锁 EFI/BootOrder/ESP（仅清其它设置；谨慎使用）")
    ap.add_argument("--no-pause", action="store_true", help="独立 exe 完成后不等待回车（自动化调用）")
    args = ap.parse_args(argv)
    if args.dry_run:
        return dry_run(args.keep_unlock)
    if not is_admin():
        print("需要管理员权限。请直接用同目录的「一键还原所有设定.cmd」双击运行，")
        print("或在管理员终端中运行: python CMP40HX-Reset-All.py")
        return 5
    print("=" * 72)
    print(" CMP 40HX 解锁工具 —— 一键还原所有设定到初始测试状态")
    print("=" * 72)
    print("警告：默认执行完整重置，会删除显示解锁 EFI / 启动项 / Gen3 与电源覆盖 / 计划任务。")
    print("      完整重置后，下一次开机将回到未解锁状态；CMP 40HX 可能没有显示输出。")
    print("      请确认有核显 / 远程桌面或恢复 U 盘。脚本不会自动重启。")
    print()
    backup = None
    failures: list[str] = []
    try:
        stop_running()
        backup = make_backup()
        log("")
        log("========== 开始还原 ==========")
        # 1) 注册表：只在工具写前备份 last-apply.json 仍在时执行，避免重复运行时误改基线。
        #    注意：不要调用厂商 PowerShell 的 strict 匹配。RTX 2070 模式下显示类键可能没有
        #    PNPDeviceID/SUBSYS_88041043，厂商脚本会报 No display class key matching 而退出。
        #    这里直接按 last-apply.json 的精确批次做删除 + reg import。
        manifest = core.BACKUP_DIR / "last-apply.json"
        if manifest.is_file():
            log("--- 注册表还原（Python 直接移除实验键 + 按写入前备份 reg import） ---")
            try:
                rollback_registry_direct()
            except Exception as exc:
                failures.append(f"注册表还原失败：{exc}")
                log(traceback.format_exc(), "err")
        else:
            log("--- 未发现 last-apply.json，跳过注册表还原（可能已还原过或无修改） ---")
        # 2) Gen3/电源/快速启动/ASPM/ESP 策略（按首次备份）。
        log("--- 还原 Gen3 / 电源 / 快速启动 / ASPM / ESP 策略 ---")
        try:
            r = core.restore_gen3_settings(log=log)
            if r.get("restored"):
                log("[完成] Gen3/电源/策略已按首次备份还原。", "ok")
            else:
                log("[信息] 没有待还原的 Gen3 环境备份（可能从未应用或已还原）。")
        except Exception as exc:
            failures.append(f"Gen3/电源设置还原失败：{exc}")
            log(traceback.format_exc(), "err")
        # 3) 启动项。
        if not args.keep_unlock:
            log("--- 清除一次性 BootNext ---")
            try:
                core.cancel_next(log=log)
                log("[完成] BootNext 清理完成。", "ok")
            except Exception as exc:
                failures.append(f"清除 BootNext 失败：{exc}")
                log(traceback.format_exc(), "err")
            log("--- 移除 40HX Display Unlock Test 日常启动项 ---")
            try:
                core.remove_daily(log=log)
                log("[完成] 日常解锁启动项移除完成。", "ok")
            except Exception as exc:
                failures.append(f"移除日常解锁启动项失败：{exc}")
                log(traceback.format_exc(), "err")
            try:
                remove_extra_boot_entries()
            except Exception as exc:
                failures.append(f"清理其它 40HX 启动项失败：{exc}")
                log(traceback.format_exc(), "err")
        else:
            log("--- --keep-unlock：跳过 BootNext/BootOrder/EFI 清理 ---")
        # 4) ESP 清理（restore_gen3_settings 已按备份删/还原策略，这里删 DIAG/LOGS/空目录）。
        try:
            cleanup_esp(args.keep_unlock)
        except Exception as exc:
            failures.append(f"清理 ESP 失败：{exc}")
            log(traceback.format_exc(), "err")
        # 5) 计划任务（官方 Gen3 任务也删；工具自己的“回滚全部”原本保留它）。
        try:
            remove_tool_tasks(backup)
        except Exception as exc:
            failures.append(f"删除计划任务失败：{exc}")
            log(traceback.format_exc(), "err")
        # 6) 注册表 Run/RunOnce。
        try:
            remove_startup_values()
        except Exception as exc:
            failures.append(f"清理启动项注册表失败：{exc}")
            log(traceback.format_exc(), "err")
        # 7) 只有前面全部成功，才删除活动数据目录；失败则保留恢复数据/日志。
        if failures:
            log("")
            log("!! 有步骤失败：为保留恢复数据，暂不删除 %LOCALAPPDATA%\\CMP40HX-Unlock 等目录。", "err")
            for f in failures:
                log("  FAIL: " + f, "err")
            log("请查看日志：" + str(LOG_PATH), "err")
            return 1
        failures.extend(cleanup_state_dirs())
        if failures:
            for f in failures:
                log("  FAIL: " + f, "err")
            return 1
        issues = verify_after()
        if issues:
            failures.extend(issues)
            log("重置后仍有残留：", "err")
            for x in issues:
                log("  - " + x, "err")
            return 1
        payload = {
            "status": "success",
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "backup": str(backup),
            "keep_unlock": bool(args.keep_unlock),
            "log": str(LOG_PATH),
        }
        (backup / "reset-result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        log("")
        log("=" * 72)
        log("一键还原完成：所有本工具写入的设置/任务/启动项/EFI/数据已清理。", "ok")
        log("还原前状态已安全备份到：" + str(backup))
        log("完整日志：" + str(LOG_PATH))
        log(f"现在可以重启 Windows，再从初始状态重新运行 v{core.APP_VERSION} 工具做完整测试。")
        log("提醒：脚本不会自动重启；默认完整重置后下次开机可能没有 40HX 显示输出，请用核显/远程桌面。", "warn")
        log("=" * 72)
        return 0
    except Exception as exc:
        log("脚本异常：" + repr(exc), "err")
        log(traceback.format_exc(), "err")
        if backup is not None:
            log("已保留备份目录：" + str(backup), "err")
        return 1


if __name__ == "__main__":
    # 独立 exe：普通双击自动 UAC 提权；管理员实例运行完停在“按回车退出”。
    _frozen_prepare_console()
    if _frozen_relaunch_as_admin():
        sys.exit(0)
    rc = 1
    try:
        rc = int(main())
    except SystemExit as exc:
        rc = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except BaseException:
        try:
            log(traceback.format_exc(), "err")
        except Exception:
            pass
        rc = 1
    if _IS_FROZEN and not any(a in sys.argv[1:] for a in ("--dry-run", "--help", "-h", "--no-pause")):
        try:
            if sys.stdin and sys.stdin.isatty():
                print("\n按回车键退出...", flush=True)
                input()
        except (EOFError, KeyboardInterrupt, OSError):
            pass
    sys.exit(rc)
