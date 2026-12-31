#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""CMP 40HX 解锁工具：一键清除所有改动（还原到初始测试状态）。

本模块是“清除所有改动 / 一键还原所有设定”的共享实现，两处入口复用同一套逻辑：
  • 主工具界面一键卡片里的「清除所有改动」按钮（app.py 调用 run_reset）；
  • 独立脚本 CMP40HX-Reset-All.py / 独立 exe CMP40HX_Reset_All.exe。
默认执行“完整重置”：
  1. 先备份 tool 数据、当前 CMP 显示类注册表、BCD/任务快照到 reset-backups；
  2. 按工具写前备份还原显示类注册表（vbios / RMI2cValidatedPortMask / RM keys）；
  3. 按 Gen3 备份还原 RMPcieLinkSpeed / 电源计划 / PCIe ASPM / 快速启动 / ESP 策略；
  4. 清除 BootNext、移除 40HX Display Unlock Test / 40HX Unlock / 40HX HDA（音频链）等全部 40HX 启动项；
  5. 删除 ESP 上 40HX 解锁 EFI 与策略（整目录备份后清空，bootx64.efi 还原）、
     其它 40HX/CMP40HX 目录与散落文件；删除计划任务、固定运行组件和本地状态；
  6. 即使没有本工具备份，也通过官方 -display-disable / -nodevid-swap 复位显示与 DEVID，
     并清理旧版驱动服务（含 40hx_bridge 等）/ 驱动文件、策略键（HKLM\SOFTWARE\40HXUnlock 等）、
     PCIe 暂停记录、Run 项、ESP 根目录与 \EFI\Boot 残留；重置后复核最多 256 个 UEFI 启动项、
     显示 / Gen3 注册表值与全部数据目录，仍不干净会明确报未完成并保留备份。

注意：完整重置会让下次开机回到未解锁、未改 Gen3 的状态；如 CMP 40HX 是无输出矿卡，
重启前请准备核显 / 远程桌面或恢复 U 盘。只想保留当前显示解锁、仅清工具设置时，可用
--keep-unlock（需在管理员 Python 终端直接运行独立脚本）。
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import ctypes
import hashlib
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

import core  # 同目录 core.py（已经过实机验证的还原逻辑）

PROGRAMDATA = Path(os.environ.get("ProgramData") or r"C:\ProgramData")
TOOL_PD = PROGRAMDATA / "CMP40HX-Unlock"
GEN3_PD = PROGRAMDATA / "40HXUnlock"
WORK_DIR = core.WORK_DIR


def default_workspace_root() -> Path:
    """还原备份 reset-backups 的默认根目录。

    冻结 exe：exe 所在目录；源码运行：工作区根目录（CMP40HX-Tool 的上一级）。
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


BACKUP_BASE = default_workspace_root() / "reset-backups"
CREATE_NO_WINDOW = 0x08000000
TASK_NAMES = [
    "40HX PCIe Gen3 Bring-up",
    "40HX RMPcieLinkSpeed Guard",
    "40HX Unlock",
    "40HX Gen3 Auto Retry",
    "40HX OneClick Resume",
    "40HXGen2",
    "40HX PCIe Gen2 Bring-up",
    "40HXGen2Retry",
    "40HXGspEnsure",
    "40HX Display Unlock Test",
    "40HX Power Limit 220W",
]
# 第三方 / 旧版工具可能留下的本地目录、驱动服务与文件（v1.4.2 起一并清理）。
LOCALAPPDATA = Path(
    os.environ.get("LOCALAPPDATA")
    or os.environ.get("LocalAppData")
    or (Path.home() / "AppData" / "Local")
)
LEGACY_LOG_DIR = LOCALAPPDATA / "40HXUnlock"
LEGACY_DRIVER_FILES = (
    "ThrottleStop.sys", "WinRing0x64.sys", "WinRing0ARM64.sys",
    # 旧版 40HX 整合包自带的专用驱动（v3.2.0 时期）
    "40hx_bridge.sys", "40hx_early.sys", "40hx_early-d.sys",
)
LEGACY_SERVICE_NAMES = ("40hx_bridge", "40hx_early", "40hx_early-d")
# 第三方 / 旧版工具写入的策略与暂停记录键（完整清除时备份后一并删除）
POLICY_REG_KEYS = (
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\40HXUnlock", "hklm-SOFTWARE-40HXUnlock"),
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\40HXUnlock", "hklm-WOW6432Node-40HXUnlock"),
    (winreg.HKEY_CURRENT_USER, r"Software\40HXUnlock", "hkcu-Software-40HXUnlock"),
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\CMP40HX", "hklm-SOFTWARE-CMP40HX"),
)
DRIVER_DIRS = (
    Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32" / "drivers",
    Path(os.environ.get("SystemRoot") or r"C:\Windows") / "SysWOW64" / "drivers",
)
SERVICES_KEY = r"SYSTEM\CurrentControlSet\Services"
TASK_NAME_PATTERN = re.compile(r"(?i)40hx|cmp\s?40hx|rmpcielinkspeed")
# 与官方 rollback_registry_overrides.ps1 的移除清单一致；由 Python 直接删，
# 不再依赖该 PowerShell 的“强信号”匹配（真机上 RTX 2070 模式可能没有 PNP/SUBSYS）。
DISPLAY_EXPERIMENTAL_VALUES = (
    "vbios", "RmDisableDisplay", "RmDisableGsp", "RmDisableGspLoad",
    "RmDpuHdcpOffload", "RmDisableHdcp22", "RMHdcpOffload",
    "RMDisableDispNotifyCfgCmd", "RmDisableDisplayMux", "RMEnableIMP",
    "EdidLock", "DevicesConnected", "DisableDynamicPstate",
    "RMDisableOptimalPowerForPadlinkPll",
    "RMDisableDispClkDisablement", "RmDispLowPowerFeatures",
    "RmDispInitLatencyDispclkOptimization", "RMI2cValidatedPortMask",
    "RMI2cRevalidateDdcPortWAR", "RMUseSwI2c", "RMPcieLinkSpeed",
    "EnableGpuFirmware", "RmForceEnableGen2",
)
_IS_FROZEN = bool(getattr(sys, "frozen", False))
LOG_PATH: Path | None = None
LAST_BACKUP: Path | None = None
# 界面调用时把日志接到界面日志框；为 None 时打印到控制台（独立 exe / 脚本）。
_LOG_SINK = None


def log(msg: object = "", level: str = "info") -> None:
    text = str(msg)
    stamp = time.strftime("%H:%M:%S")
    for line in text.splitlines() or [""]:
        full = f"[{stamp}][{level}] {line}"
        sink = _LOG_SINK
        if sink is not None:
            try:
                sink(line, level)
            except Exception:
                pass
        else:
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
        rc = shell32.ShellExecuteW(None, "runas", sys.executable, params, str(default_workspace_root()), 1)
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


def scan_legacy_services() -> list[dict]:
    """只读枚举 ImagePath 指向旧版 40HX 工具驱动文件的服务。"""
    found: list[dict] = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SERVICES_KEY, 0, winreg.KEY_READ) as root:
            i = 0
            while True:
                try:
                    name = winreg.EnumKey(root, i)
                    i += 1
                except OSError:
                    break
                try:
                    with winreg.OpenKey(root, name, 0, winreg.KEY_QUERY_VALUE) as sk:
                        val, _typ = winreg.QueryValueEx(sk, "ImagePath")
                    image = str(val)
                except OSError:
                    continue
                low = image.lower()
                if (str(name).lower() in LEGACY_SERVICE_NAMES
                        or any(fn.lower() in low for fn in LEGACY_DRIVER_FILES)):
                    found.append({"name": name, "image": image})
    except OSError:
        pass
    return found


def scan_legacy_driver_files() -> list[Path]:
    hits: list[Path] = []
    seen: set[str] = set()
    for d in DRIVER_DIRS:
        for fn in LEGACY_DRIVER_FILES:
            p = d / fn
            key = str(p).lower()
            if key in seen:
                continue
            seen.add(key)
            if p.is_file():
                hits.append(p)
    return hits


def scan_temp_residue() -> list[Path]:
    out: list[Path] = []
    try:
        import tempfile

        roots = {Path(tempfile.gettempdir()), Path(os.environ.get("SystemRoot") or r"C:\Windows") / "Temp"}
        for root in roots:
            if not root.is_dir():
                continue
            for p in root.iterdir():
                if p.is_file() and re.match(r"(?i)^40hx.*\.(log|txt|tmp)$", p.name):
                    out.append(p)
    except Exception:
        pass
    return out


def scan_residual_tasks() -> list[str]:
    """按 schtasks CSV 清单查找所有含 40HX / CMP40HX / RMPcieLinkSpeed 的任务（带路径）。"""
    names: list[str] = []
    try:
        r = subprocess.run(
            ["schtasks.exe", "/Query", "/FO", "CSV", "/NH"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=60,
            creationflags=CREATE_NO_WINDOW,
        )
        txt = decode_console(r.stdout)
    except Exception:
        return names
    for row in csv.reader(txt.splitlines()):
        if not row:
            continue
        name = row[0].strip()
        if not name:
            continue
        if TASK_NAME_PATTERN.search(name):
            names.append(name)
    return sorted(set(names))


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _looks_like_40hx_efi(p: Path) -> bool:
    """判断某个 .efi 是否像 40HX 解锁 EFI（内置哈希或二进制特征串）。"""
    try:
        if not p.is_file() or p.stat().st_size > 8 * 1024 * 1024:
            return False
        data = p.read_bytes()
    except OSError:
        return False
    known = {
        str(v.get("sha256") or "").lower()
        for v in getattr(core, "BUNDLED_EFIS", {}).values()
        if isinstance(v, dict)
    }
    known.discard("")
    if hashlib.sha256(data).hexdigest() in known:
        return True
    low = data.lower()
    return any(k in low for k in (b"40hxunlk", b"\\efi\\40hx", b"40hx-diag", b"40hx-disp", b"cmp40hx"))


def dry_run(keep_unlock: bool, backup_base: str | Path | None = None) -> int:
    global BACKUP_BASE
    if backup_base is not None:
        BACKUP_BASE = Path(backup_base)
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
    print("\n当前检测到的第三方 / 旧版残留（只读扫描）:")
    try:
        svcs = scan_legacy_services()
        print("  旧版驱动服务:", ", ".join(f"{s['name']} ({s['image']})" for s in svcs) or "(无)")
        dfiles = scan_legacy_driver_files()
        print("  旧版驱动文件:", ", ".join(str(p) for p in dfiles) or "(无)")
        print("  官方安装器日志目录:", LEGACY_LOG_DIR, "存在" if LEGACY_LOG_DIR.exists() else "不存在")
        temps = scan_temp_residue()
        print("  临时日志残留:", ", ".join(str(p) for p in temps) or "(无)")
        tasks = scan_residual_tasks()
        print("  残留计划任务:", ", ".join(tasks) or "(无)")
        print("  last-apply.json 备份:", "存在" if (core.BACKUP_DIR / "last-apply.json").is_file() else "不存在（将改用官方复位）")
    except Exception as exc:
        print("  残留扫描警告:", repr(exc))
    print("\n完整重置将执行:")
    print("  1) 备份工具数据/注册表/BCD/ESP 内容到:", BACKUP_BASE)
    print("  2) 注册表：有 last-apply.json 时按写前 .reg 还原；")
    print("     无论有无备份，都用官方 v3.2.0 栈复位：undo 恒频补丁 + -display-disable +")
    print("     清理旧版/无官方备份的显示实验值与 CMP40HXDisplayBackupV1 残留 + -nodevid-swap（ESP 兜底写 0）")
    print("  3) 按 gen3-env-*.json 还原 RMPcieLinkSpeed/快速启动/电源/ASPM/ESP 策略（无备份时官方兜底）")
    print("  4) 删除这些计划任务（若存在）:", ", ".join(TASK_NAMES))
    print("     并删除任务名含 40HX/CMP40HX/RMPcieLinkSpeed 或动作指向 40HXUnlock/40HXInstaller/40HXUninstaller/40HXCheck/")
    print("     linkspeed_guard/gen3_retry/register_resume_task 的所有任务")
    if keep_unlock:
        print("  5) [--keep-unlock] 保留显示解锁 EFI、BootOrder 与 ESP 文件")
    else:
        print("  5) 清除 BootNext，移除全部 40HX 固件启动项（含第三方命名/路径、音频链 “40HX HDA”）；")
        print("     \\EFI\\40HX 与 \\EFI\\40HX-DIAG 整目录备份后清空，\\EFI 下其它 40HX/CMP40HX 目录与散落文件一并清理；")
        print("     bootx64.efi 若仍是解锁 EFI：优先用 .40hx.bak 还原，无备份时用 bootmgfw.efi 恢复后删除残留备份")
    print("  6) 备份并移除旧版驱动服务（ImagePath 指向 ThrottleStop.sys / WinRing0x64.sys 等）与驱动文件")
    print("  7) 删除 HKLM/HKCU Run/RunOnce 中所有指向 40HX / CMP40HX 的启动值；")
    print("     备份并删除旧版 / 第三方策略键 HKLM\\SOFTWARE\\40HXUnlock、SOFTWARE\\CMP40HX（含 PCIe 暂停记录）")
    print("  8) 删除数据目录（存在即删，已先备份）:")
    for d in (WORK_DIR, TOOL_PD, GEN3_PD, LEGACY_LOG_DIR):
        print("     ", d)
    print("     并删除 %TEMP% / Windows\\Temp 下 40HX*.log / 40HX*.txt 等临时日志")
    print("\n这是预览模式，未执行任何修改。")
    return 0


def _kill_writer_processes() -> None:
    """结束仍可能改写注册表/启动项的残留进程（不会动当前进程自身）。

    覆盖两类：
      1) 本工具常驻/重试 PowerShell 脚本（gen3_retry_run.ps1 每 ~6 秒会把
         RMPcieLinkSpeed=5 写回；linkspeed_guard_run.ps1 登录时写回；以及续跑任务注册等）；
      2) 其它正在跑的 “--resume” 续跑实例（CMP40HX_DisplayUnlock_Tool.exe --resume / main.py --resume）。
    计划任务删除后这些进程不会自动退出；重置前后都要调用，否则清理过的
    RMPcieLinkSpeed 会被重新写回，表现为“重置后仍有残留”。
    """
    ps = textwrap.dedent(r'''
        $ErrorActionPreference = 'SilentlyContinue'
        $pat = '(?i)gen3_retry_run\.ps1|linkspeed_guard_run\.ps1|register_resume_task|gen3_retry_install|CMP40HX-Unlock|40HXUnlock'
        Get-CimInstance Win32_Process -Filter "Name='powershell.exe' OR Name='pwsh.exe'" |
          Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -match $pat } |
          ForEach-Object {
            Write-Output ('KILL|' + $_.ProcessId + '|' + $_.CommandLine)
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
          }
        $pat2 = '(?i)(CMP40HX_DisplayUnlock_Tool\.exe|main\.py).*--resume|--resume.*(CMP40HX_DisplayUnlock_Tool\.exe|main\.py)'
        Get-CimInstance Win32_Process -Filter "Name='CMP40HX_DisplayUnlock_Tool.exe' OR Name='python.exe' OR Name='pythonw.exe'" |
          Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -match $pat2 } |
          ForEach-Object {
            Write-Output ('KILLRESUME|' + $_.ProcessId + '|' + $_.CommandLine)
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
          }
    ''')
    try:
        r = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", ps],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30,
            creationflags=CREATE_NO_WINDOW,
        )
        txt = decode_console(r.stdout)
        killed = [ln.strip() for ln in txt.splitlines() if ln.strip().startswith(("KILL|", "KILLRESUME|"))]
        if killed:
            log("已结束残留后台进程：" + "；".join(killed[:4]))
    except Exception as exc:
        log(f"检查残留后台进程警告：{exc}", "warn")


def stop_running(include_self: bool = True) -> None:
    """结束可能占用文件的进程。

    include_self=False 供主工具界面“清除所有改动”按钮调用：界面进程自己正在执行清除，
    不能执行 taskkill /IM CMP40HX_DisplayUnlock_Tool.exe（会把界面自己杀掉）。
    官方辅助程序（安装器 / 检查器 / 卸载器）始终终止，避免它们占用固定运行目录。
    """
    log("== 停止可能正在运行的 CMP40HX 工具/安装器 ==")
    images = ["40HXInstaller.exe", "40HXCheck.exe", "40HXUninstaller.exe"]
    if include_self:
        images.insert(0, "CMP40HX_DisplayUnlock_Tool.exe")
    for image in images:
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
    # 结束本工具常驻脚本（Gen3 重试 / RMPcieLinkSpeed 守护）与其它 --resume 续跑实例。
    _kill_writer_processes()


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
        ("localappdata_40HXUnlock", LEGACY_LOG_DIR),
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
        # 旧版 / 第三方策略键与 PCIe 暂停记录（完整清除前先导出备份）。
        for hive, subkey, tag in POLICY_REG_KEYS:
            if not _reg_key_exists(hive, subkey):
                continue
            hive_name = "HKLM" if hive == winreg.HKEY_LOCAL_MACHINE else "HKCU"
            out_pol = backup / "registry" / f"{tag}-before-reset.reg"
            r = subprocess.run(
                ["reg.exe", "export", f"{hive_name}\\{subkey}", str(out_pol), "/y"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=30,
                creationflags=CREATE_NO_WINDOW,
            )
            if r.returncode == 0 and out_pol.is_file():
                log(f"已备份策略键：{hive_name}\\{subkey} -> {out_pol.name}")
            else:
                log(f"导出策略键 {subkey} 警告：{decode_console(r.stdout)[:200]}", "warn")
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
        # ESP 原始内容快照（修改前先备份 \EFI\40HX、\EFI\40HX-DIAG、\EFI\Boot\bootx64*）。
        try:
            with core._esp_mounted(log=log) as letter:
                esp_bak = backup / "esp-before"
                for rel, tag in (
                    (r"\EFI\40HX", "dir-40HX"),
                    (r"\EFI\40HX-DIAG", "dir-40HX-DIAG"),
                    (r"\EFI\Boot\bootx64.efi", "boot/bootx64.efi"),
                ):
                    src = Path(f"{letter}:{rel}")
                    if src.is_dir():
                        shutil.copytree(src, esp_bak / tag, dirs_exist_ok=True)
                        log(f"已备份 ESP 目录 {letter}:{rel}")
                    elif src.is_file():
                        (esp_bak / tag).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, esp_bak / tag)
                        log(f"已备份 ESP 文件 {letter}:{rel}")
                boot_dir = Path(f"{letter}:\\EFI\\Boot")
                if boot_dir.is_dir():
                    for p in boot_dir.iterdir():
                        if p.is_file() and p.name.lower().startswith("bootx64") and p.name.lower() != "bootx64.efi":
                            (esp_bak / "boot").mkdir(parents=True, exist_ok=True)
                            shutil.copy2(p, esp_bak / "boot" / p.name)
                            log(f"已备份 ESP 引导备份 {letter}:\\EFI\\Boot\\{p.name}")
        except Exception as exc:
            log(f"保存 ESP 内容快照失败（只影响安全快照，不影响后续清理）：{exc}", "warn")
    except Exception as exc:
        log(f"保存注册表/清单快照警告：{exc}", "warn")
    return backup


def _reg_key_exists(hive, subkey: str) -> bool:
    try:
        with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ):
            return True
    except OSError:
        return False


def _delete_reg_tree(hive, subkey: str) -> None:
    """递归删除注册表键（子键先删；删除前应已备份）。"""
    with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        while True:
            try:
                child = winreg.EnumKey(key, 0)
            except OSError:
                break
            _delete_reg_tree(hive, f"{subkey}\\{child}")
    winreg.DeleteKey(hive, subkey)


def cleanup_policy_keys(backup: Path) -> list[str]:
    """备份并删除旧版 / 第三方策略键（HKLM\\SOFTWARE\\40HXUnlock 等）与 PCIe 暂停记录。"""
    log("== 清理旧版 / 第三方策略注册表键（HKLM\\SOFTWARE\\40HXUnlock、SOFTWARE\\CMP40HX） ==")
    failures: list[str] = []
    out_dir = backup / "registry"
    found = 0
    for hive, subkey, tag in POLICY_REG_KEYS:
        if not _reg_key_exists(hive, subkey):
            continue
        found += 1
        hive_name = "HKLM" if hive == winreg.HKEY_LOCAL_MACHINE else "HKCU"
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            reg_file = out_dir / f"{tag}-before-reset.reg"
            r = subprocess.run(
                ["reg.exe", "export", f"{hive_name}\\{subkey}", str(reg_file), "/y"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=30,
                creationflags=CREATE_NO_WINDOW,
            )
            if r.returncode == 0 and reg_file.is_file():
                log(f"已备份策略键：{hive_name}\\{subkey} -> {reg_file.name}")
            else:
                log(f"导出策略键 {subkey} 警告：{decode_console(r.stdout)[:200]}", "warn")
            _delete_reg_tree(hive, subkey)
            if _reg_key_exists(hive, subkey):
                failures.append(f"策略键仍存在：{hive_name}\\{subkey}")
                log(f"策略键仍存在：{hive_name}\\{subkey}", "err")
            else:
                log(f"已移除策略键：{hive_name}\\{subkey}")
        except Exception as exc:
            failures.append(f"清理策略键 {hive_name}\\{subkey} 失败：{exc}")
            log(f"清理策略键 {hive_name}\\{subkey} 失败：{exc}", "err")
    if not found:
        log("未发现旧版 / 第三方策略键或 PCIe 暂停记录。")
    return failures


def cleanup_leftover_display_registry() -> list[str]:
    """兜底清理官方 -display-disable 之后仍残留的显示 / Gen3 注册表值。

    覆盖：无 last-apply.json 时没有还原路径的 V19 / DP++ vbios、显示实验值、
    RMPcieLinkSpeed=5（仅安装器管理的 0x5，保留用户自定义值）、RmForceEnableGen2；
    若官方备份 CMP40HXDisplayBackupV1 仍存在则记为失败（需要人工/官方再还原）。
    """
    log("== 兜底清理残留的显示解锁 / Gen3 注册表值 ==")
    failures: list[str] = []
    cleaned = 0
    try:
        keys = [k for k in core._enum_display_class_keys() if k.get("cmp")]
    except Exception as exc:
        return [f"枚举当前 CMP 显示类键失败：{exc}"]
    for k in keys:
        idx = str(k.get("index") or "")
        if not re.fullmatch(r"\d{4}", idx):
            continue
        kp = f"{core.CLASS_ROOT}\\{idx}"
        try:
            try:
                bk = core.display_backup_info(idx)
            except Exception:
                bk = {"present": False}
            if bk.get("present"):
                failures.append(f"Class 键 {idx} 仍残留官方显示备份 {core.DISPLAY_BACKUP_NAME}")
                log(f"  Class 键 {idx} 仍有官方显示备份 {core.DISPLAY_BACKUP_NAME}（官方 -display-disable 未完成）", "err")
                continue
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, kp, 0,
                               winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
                def qv(name):
                    try:
                        return winreg.QueryValueEx(key, name)[0]
                    except OSError:
                        return None

                vb = core.vbios_state(qv("vbios"))
                removed: list[str] = []
                if vb.get("is_v19"):
                    try:
                        winreg.DeleteValue(key, "vbios")
                        removed.append("vbios")
                    except FileNotFoundError:
                        pass
                    for n in DISPLAY_EXPERIMENTAL_VALUES:
                        if n == "vbios":
                            continue
                        try:
                            winreg.DeleteValue(key, n)
                            removed.append(n)
                        except FileNotFoundError:
                            pass
                    for n in ("AdapterType", "EnableMsHybrid"):
                        winreg.SetValueEx(key, n, 0, winreg.REG_DWORD, 1)
                    log(f"  Class 键 {idx} 仍残留 V19 / DP++ vbios：已清理/重置 {len(removed)} 项")
                else:
                    for n in ("RmForceEnableGen2",):
                        try:
                            winreg.DeleteValue(key, n)
                            removed.append(n)
                        except FileNotFoundError:
                            pass
                    link = qv("RMPcieLinkSpeed")
                    if isinstance(link, int) and link == getattr(core, "GEN3_LINK_SPEED_DWORD", 5):
                        winreg.DeleteValue(key, "RMPcieLinkSpeed")
                        removed.append("RMPcieLinkSpeed=0x5")
                    for n in ("RmDisableGsp", "RmDisableDisplay", "EdidLock", "DisableDynamicPstate"):
                        try:
                            winreg.DeleteValue(key, n)
                            removed.append(n)
                        except FileNotFoundError:
                            pass
                if removed:
                    cleaned += len(removed)
                    log(f"  Class 键 {idx} 清理残留值：{', '.join(removed[:12])}"
                        + ("…" if len(removed) > 12 else ""))
        except FileNotFoundError:
            continue
        except Exception as exc:
            failures.append(f"清理 Class 键 {idx} 残留值失败：{exc}")
            log(f"清理 Class 键 {idx} 残留值失败：{exc}", "err")
    if cleaned == 0 and not failures:
        log("未发现显示 / Gen3 注册表残留。")
    elif cleaned:
        log(f"[完成] 兜底清理显示 / Gen3 注册表残留 {cleaned} 项。", "ok")
    return failures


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
            $hit = $name -match '(?i)40HX|CMP ?40HX|RMPcieLinkSpeed'
            if (-not $hit) {
                foreach ($a in @($t.Actions)) {
                    $exe = ''; $argline = ''
                    if ($null -ne $a.Execute) { $exe = [string]$a.Execute }
                    if ($null -ne $a.Arguments) { $argline = [string]$a.Arguments }
                    if (($exe + ' ' + $argline) -match '(?i)CMP40HX|40HXUnlock|40HXInstaller|40HXUninstaller|40HXCheck|40HX-DIAG|40HXGen2|40HXGspEnsure|linkspeed_guard_run|gen3_retry_run|register_resume_task|40hxunlk') { $hit = $true; break }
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
    # 交叉核对：除已知名称外，再按 schtasks CSV 清单复核所有 40HX/CMP40HX/RMPcie 任务。
    still: list[str] = []

    def _residual() -> list[str]:
        out = list(scan_residual_tasks())
        for name in TASK_NAMES:
            if name in out:
                continue
            q = subprocess.run(
                ["schtasks.exe", "/Query", "/TN", name],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=20,
                creationflags=CREATE_NO_WINDOW,
            )
            if q.returncode == 0:
                out.append(name)
        return sorted(set(out))

    still = _residual()
    if still:
        # PowerShell 已尽力，对残留用 schtasks 逐个删除一次。
        for name in still:
            d = subprocess.run(
                ["schtasks.exe", "/Delete", "/TN", name, "/F"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=20,
                creationflags=CREATE_NO_WINDOW,
            )
            log(f"  schtasks 补删 {name}：rc={d.returncode} {decode_console(d.stdout).strip()}", "warn")
        still = _residual()
    if still:
        raise RuntimeError("以下计划任务仍存在：" + ", ".join(still))
    log("计划任务清理完成（存在的已删除，不存在的已跳过）。")


def scan_40hx_boot_slots(h) -> tuple[list[int], list[int]]:
    """只读扫描全部 BootXXXX（最多 256 项）中描述 / 路径指向 40HX 的启动项。

    返回 (命中的 Boot 槽位列表, 当前 BootOrder 槽位列表)；不动 Windows Boot Manager。
    之前只扫 0..15，高编号 Boot 项（UEFI 反复增删后很容易出现 Boot0010+）会漏清。
    """
    bo = h.read_var("BootOrder")
    order = list(struct.unpack(f"<{len(bo)//2}H", bo)) if bo else []
    hits: list[int] = []
    for slot in range(0x100):
        raw = h.read_var(f"Boot{slot:04X}")
        if raw is None:
            continue
        try:
            _attrs, desc, fpl = h.parse_load_option(raw)
            path_txt = (fpl or b"").decode("utf-16le", errors="ignore").replace("\x00", "").lower()
        except Exception:
            continue
        desc_l = (desc or "").strip().lower()
        if desc_l == "windows boot manager" or "\\efi\\microsoft\\" in path_txt:
            continue
        is_40hx = (
            "40hx" in desc_l
            or "cmp40hx" in desc_l
            or "40hx-diag" in desc_l
            or "display unlock" in desc_l
            or "40hx" in path_txt
            or "cmp40hx" in path_txt
            or "40hxunlk" in path_txt
        )
        if is_40hx:
            hits.append(slot)
    return hits, order


def _firmware_40hx_blocks(raw: str) -> list[tuple[str, str]]:
    """从 bcdedit /enum firmware 输出里挑出 40HX 相关条目（排除 Windows Boot Manager）。

    返回 [(GUID, 描述)]。只用于“删除 BCD 里的 40HX 固件对象”，不改任何其它启动项。
    """
    out: list[tuple[str, str]] = []
    if not raw:
        return out
    seen: set[str] = set()
    for block in re.split(r"\r?\n[ \t]*\r?\n", raw):
        low = block.lower()
        if "windows boot manager" in low or "\\efi\\microsoft\\" in low or "bootmgfw.efi" in low:
            continue
        if not any(k in low for k in ("40hx", "cmp40hx", "display unlock")):
            continue
        gm = re.search(r"\{[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}", block)
        if not gm:
            continue
        guid = gm.group(0)
        if guid.lower() in seen:
            continue
        seen.add(guid.lower())
        dm = re.search(r"(?m)^\s*(?:description|描述)\s+(.+?)\s*$", block)
        desc = dm.group(1).strip() if dm else ""
        if desc.strip().lower() in ("windows boot manager", "windows 启动管理器"):
            continue
        out.append((guid, desc))
    return out


def remove_40hx_bcd_objects() -> list[tuple[str, str]]:
    """用 bcdedit 删除 BCD 中 40HX 相关的固件启动对象（返回已删的 [(GUID, 描述)]）。

    官方安装器用 bcdedit 创建的 “40HX Unlock” 在 BCD 里留有固件对象；只删 NVRAM 的
    Boot#### 变量的话，后续任何 bcdedit 调用（例如 _legacy_boot_entries 的
    `bcdedit /enum firmware`）都会把对象重新同步回 NVRAM，表现为“删了又出现 Boot0000”。
    所以必须先用 bcdedit /delete {guid} /f 把 BCD 对象也删掉。
    """
    raw = core._bcd_firmware_raw()
    if not raw:
        return []
    removed: list[tuple[str, str]] = []
    for guid, desc in _firmware_40hx_blocks(raw):
        rc, out = core._run_capture(["bcdedit.exe", "/delete", guid, "/f"], timeout=25)
        if rc == 0:
            removed.append((guid, desc))
        else:
            log(f"bcdedit 删除 {guid}（{desc or '无描述'}）失败：rc={rc} {out.strip()[:140]}", "warn")
    return removed


def remove_extra_boot_entries(final: bool = False) -> None:
    """清掉 “40HX Unlock” 等 40HX Boot 项（最多扫 256 项）。

    顺序：先删 BCD 里的 40HX 固件对象（避免被 bcdedit 复活）→ 再删 NVRAM 的 Boot####
    并重写 BootOrder/BootNext → 再扫一遍确认没有“删了又回来”。重复最多 3 轮。
    """
    if final:
        log("== 最终复查 40HX UEFI 启动项 ==")
    else:
        log("== 检查并清理其它 40HX UEFI 启动项（官方 40HX Unlock 等） ==")
    try:
        objs = remove_40hx_bcd_objects()
        if objs:
            log("已删除 BCD 中的 40HX 固件启动对象：" + ", ".join(
                f"{g}（{d or '无描述'}）" for g, d in objs))
    except Exception as exc:
        log(f"清理 BCD 40HX 固件对象失败（继续直接清 Boot####）：{exc}", "warn")
    h = core._vendor_module("uefi_boot_helper")
    h.enable_sysenv_priv()
    any_removed = False
    for _attempt in range(3):
        removed, order = scan_40hx_boot_slots(h)
        if not removed:
            break
        any_removed = True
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
        log("已移除其它 40HX Boot 项：" + ", ".join(f"Boot{x:04X}" for x in removed)
            + "；BootOrder 现在：" + str([f"Boot{x:04X}" for x in kept]))
        time.sleep(0.15)
    still, _ = scan_40hx_boot_slots(h)
    if still:
        raise RuntimeError("移除后仍反复出现 40HX 启动项：" + ", ".join(f"Boot{x:04X}" for x in still))
    if not any_removed:
        log("已复查：无 40HX UEFI 启动项残留。" if final else "未发现其它 40HX UEFI 启动项。")


def cleanup_esp(keep_unlock: bool, backup: Path | None = None) -> None:
    if keep_unlock:
        log("== --keep-unlock：保留显示解锁 EFI / BootOrder / ESP 文件 ==")
        return
    log("== 清理 ESP 上的 EFI、策略和日志（整目录 + 其它 40HX 残留，先备份） ==")
    # 先调用工具自己的函数删掉已部署的 \EFI\40HX-DIAG（有日志与原子替换保护）。
    core.remove_deployed_efi(log=log)
    backup_esp = (backup / "esp") if backup is not None else None
    with core._esp_mounted(log=log) as letter:

        def _save(src: Path, tag: str) -> None:
            if backup_esp is None or not src.exists():
                return
            dst = backup_esp / tag
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                if src.is_dir():
                    shutil.copytree(src, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(src, dst)
            except Exception as exc:
                log(f"备份 ESP 项失败（仍继续清理）：{src} -> {dst}：{exc}", "warn")

        # ---- bootx64.efi：先备份、优先还原备份、无备份用 bootmgfw.efi 兜底 ----
        boot_dir = Path(f"{letter}:\\EFI\\Boot")
        boot_cur = boot_dir / "bootx64.efi"
        bak_candidates: list[Path] = []
        if boot_dir.is_dir():
            for p in sorted(boot_dir.iterdir()):
                if not p.is_file() or p == boot_cur:
                    continue
                n = p.name.lower()
                if n.startswith("bootx64") and any(k in n for k in ("bak", "orig", "old", "40hx", "unlock")):
                    bak_candidates.append(p)
        if _looks_like_40hx_efi(boot_cur):
            restored_from = None
            for bak in bak_candidates:
                if _looks_like_40hx_efi(bak):
                    continue
                try:
                    _save(boot_cur, "boot/bootx64.efi.unlock-leftover")
                    _save(bak, f"boot/{bak.name}")
                    tmp = boot_dir / "bootx64.efi.__reset_tmp"
                    shutil.copy2(bak, tmp)
                    os.replace(tmp, boot_cur)
                    restored_from = bak.name
                    break
                except Exception as exc:
                    log(f"用 {bak.name} 还原 bootx64.efi 失败：{exc}", "warn")
            if restored_from:
                log(f"已用 {letter}:\\EFI\\Boot\\{restored_from} 还原原 bootx64.efi")
            else:
                mg = Path(f"{letter}:\\EFI\\Microsoft\\Boot\\bootmgfw.efi")
                try:
                    if mg.is_file():
                        _save(boot_cur, "boot/bootx64.efi.unlock-leftover")
                        tmp = boot_dir / "bootx64.efi.__reset_tmp"
                        shutil.copy2(mg, tmp)
                        os.replace(tmp, boot_cur)
                        log(f"未找到 bootx64 备份，已用 \\EFI\\Microsoft\\Boot\\bootmgfw.efi 重建 {letter}:\\EFI\\Boot\\bootx64.efi", "warn")
                    else:
                        log("警告：bootx64.efi 仍是解锁 EFI，且找不到备份或 bootmgfw.efi；请先修复引导再重启！", "err")
                except Exception as exc:
                    log(f"用 bootmgfw.efi 重建 bootx64.efi 失败：{exc}", "err")
            if not _looks_like_40hx_efi(boot_cur):
                # 备份文件已保存，清掉残留备份避免下次误判。
                for bak in bak_candidates:
                    try:
                        bak.unlink()
                        log(f"已移除残留引导备份：{letter}:\\EFI\\Boot\\{bak.name}")
                    except Exception as exc:
                        log(f"删除引导备份失败 {bak}：{exc}", "warn")
        else:
            # 当前 bootx64.efi 不是解锁 EFI：只清理名字带 40hx/unlock 的遗留备份（先备份）。
            for bak in bak_candidates:
                if any(k in bak.name.lower() for k in ("40hx", "unlock")):
                    _save(bak, f"boot/{bak.name}")
                    try:
                        bak.unlink()
                        log(f"已移除残留引导备份：{letter}:\\EFI\\Boot\\{bak.name}")
                    except Exception as exc:
                        log(f"删除引导备份失败 {bak}：{exc}", "warn")

        # ---- \EFI\40HX-DIAG ----
        diag = Path(f"{letter}:\\EFI\\40HX-DIAG")
        if diag.exists():
            _save(diag, "dir-40HX-DIAG")
            try:
                shutil.rmtree(diag)
                log(f"已删除 {letter}:\\EFI\\40HX-DIAG")
            except Exception as exc:
                log(f"删除 {diag} 失败：{exc}", "warn")

        # ---- \EFI\40HX 整目录（备份后全部清理，含未知文件） ----
        root = Path(f"{letter}:\\EFI\\40HX")
        if root.exists():
            _save(root, "dir-40HX")
            try:
                names = sorted(p.name + ("/" if p.is_dir() else "") for p in root.iterdir())
                shutil.rmtree(root)
                log(f"已备份并删除 {letter}:\\EFI\\40HX（含：{', '.join(names) or '空目录'}）")
            except Exception as exc:
                log(f"删除 \\EFI\\40HX 整目录失败，尝试逐项清理：{exc}", "warn")
                for p in sorted(root.iterdir()) if root.exists() else []:
                    try:
                        if p.is_dir():
                            shutil.rmtree(p)
                        else:
                            p.unlink()
                        log(f"  已删除 {letter}:\\EFI\\40HX\\{p.name}")
                    except Exception as e2:
                        log(f"  删除 {p} 仍失败：{e2}", "warn")
                with contextlib.suppress(OSError):
                    root.rmdir()
        else:
            log(f"ESP 上没有 {letter}:\\EFI\\40HX，无需清理。")

        # ---- \EFI 下其它 40HX/CMP40HX 命名目录与散落文件（不动 Microsoft / Boot） ----
        efi_root = Path(f"{letter}:\\EFI")
        if efi_root.is_dir():
            for entry in sorted(efi_root.iterdir()):
                low = entry.name.lower()
                if low in ("boot", "microsoft", "40hx", "40hx-diag"):
                    continue
                if entry.is_dir() and ("40hx" in low or "cmp40hx" in low):
                    _save(entry, f"dir-{entry.name}")
                    try:
                        shutil.rmtree(entry)
                        log(f"已备份并删除第三方目录 {letter}:\\EFI\\{entry.name}")
                    except Exception as exc:
                        log(f"删除 {entry} 失败：{exc}", "warn")
            for sub in sorted(efi_root.iterdir()):
                if not sub.is_dir():
                    continue
                if sub.name.lower() in ("boot", "microsoft", "40hx", "40hx-diag"):
                    continue
                for cur_dir, _dirs, files in os.walk(sub):
                    for fn in files:
                        low = fn.lower()
                        if not any(k in low for k in ("40hx", "cmp40hx")):
                            continue
                        if os.path.splitext(low)[1] not in (".efi", ".cfg", ".bak", ".bin", ".old"):
                            continue
                        p = Path(cur_dir) / fn
                        _save(p, f"file-{p.parent.name}-{fn}")
                        try:
                            p.unlink()
                            log(f"已备份并删除第三方 40HX 文件：{p}")
                        except Exception as exc:
                            log(f"删除 {p} 失败：{exc}", "warn")

        # ---- \EFI\Boot 内其它 40HX 文件（如旧版放进去的 40HXUNLK.EFI） ----
        boot_dir2 = Path(f"{letter}:\\EFI\\Boot")
        if boot_dir2.is_dir():
            for p in sorted(boot_dir2.iterdir()):
                low = p.name.lower()
                if low == "bootx64.efi":
                    continue
                if not any(k in low for k in ("40hx", "cmp40hx", "unlock")):
                    continue
                _save(p, f"boot/{p.name}")
                try:
                    if p.is_dir():
                        shutil.rmtree(p)
                    else:
                        p.unlink()
                    log(f"已备份并删除 ESP 启动目录残留：{letter}:\\EFI\\Boot\\{p.name}")
                except Exception as exc:
                    log(f"删除 {p} 失败：{exc}", "warn")

        # ---- ESP 根目录的 40HX 残留（如旧 C EFI 的 40hx_log.txt、第三方目录） ----
        try:
            esp_root = Path(f"{letter}:\\")
            for entry in sorted(esp_root.iterdir()):
                low = entry.name.lower()
                if not any(k in low for k in ("40hx", "cmp40hx")):
                    continue
                _save(entry, f"root-{entry.name}")
                try:
                    if entry.is_dir():
                        shutil.rmtree(entry)
                    else:
                        entry.unlink()
                    log(f"已备份并删除 ESP 根目录残留：{letter}:\\{entry.name}")
                except Exception as exc:
                    log(f"删除 {entry} 失败：{exc}", "warn")
        except Exception as exc:
            log(f"扫描 ESP 根目录警告：{exc}", "warn")


STARTUP_REG_PATHS = (
    r"Software\Microsoft\Windows\CurrentVersion\Run",
    r"Software\Microsoft\Windows\CurrentVersion\RunOnce",
    r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run",
    r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\RunOnce",
)
STARTUP_VALUE_PATTERN = re.compile(
    r"40hx|cmp40hx|rmpcielinkspeed|linkspeed_guard|gen3_retry|register_resume_task",
)


def scan_startup_values() -> list[str]:
    """只读枚举 Run/RunOnce 中仍指向本工具 / 旧版 40HX 的启动值。"""
    out: list[str] = []
    for hive, hname in ((winreg.HKEY_LOCAL_MACHINE, "HKLM"), (winreg.HKEY_CURRENT_USER, "HKCU")):
        for path in STARTUP_REG_PATHS:
            try:
                key = winreg.OpenKey(hive, path, 0, winreg.KEY_QUERY_VALUE)
            except OSError:
                continue
            try:
                i = 0
                while True:
                    try:
                        name, value, _typ = winreg.EnumValue(key, i)
                        i += 1
                    except OSError:
                        break
                    if STARTUP_VALUE_PATTERN.search(str(name).lower() + " " + str(value).lower()):
                        out.append(f"{hname}\\{path}\\{name}")
            finally:
                winreg.CloseKey(key)
    return out


def remove_startup_values() -> None:
    log("== 清理本工具的 Run/RunOnce 启动项（若有） ==")
    paths = list(STARTUP_REG_PATHS)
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
                    if STARTUP_VALUE_PATTERN.search(str(name).lower() + " " + str(value).lower()):
                        to_del.append(name)
                for name in to_del:
                    winreg.DeleteValue(key, name)
                    found += 1
                    log(f"已删除启动项 {hname}\\{path}\\{name}")
            finally:
                winreg.CloseKey(key)
    if not found:
        log("未发现本工具的 Run/RunOnce 启动项。")


def remove_legacy_drivers(backup: Path) -> list[str]:
    """备份并移除旧版 Gen2 工具可能留下的驱动服务与驱动文件。"""
    log("== 清理旧版工具可能留下的驱动服务与驱动文件 ==")
    errors: list[str] = []
    out_dir = backup / "drivers"

    def _run(args: list[str], timeout: int = 40) -> subprocess.CompletedProcess:
        return subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )

    services = scan_legacy_services()
    if not services:
        log("未发现引用 ThrottleStop.sys / WinRing0x64.sys / 40hx_bridge.sys 等旧版驱动的服务。")
    for svc in services:
        name = svc["name"]
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            reg_file = out_dir / f"service-{name}.reg"
            r = _run(["reg.exe", "export", f"HKLM\\SYSTEM\\CurrentControlSet\\Services\\{name}", str(reg_file), "/y"], 30)
            if r.returncode == 0 and reg_file.is_file():
                log(f"已备份驱动服务注册表：{name} -> {reg_file.name}")
            else:
                log(f"导出服务 {name} 注册表警告：{decode_console(r.stdout).strip()[:200]}", "warn")
            st = _run(["sc.exe", "stop", name], 30)
            log(f"sc stop {name}: rc={st.returncode} {decode_console(st.stdout).strip()[:160]}")
            d = _run(["sc.exe", "delete", name], 30)
            log(f"sc delete {name}: rc={d.returncode} {decode_console(d.stdout).strip()[:200]}")
            still = False
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{SERVICES_KEY}\\{name}"):
                    still = True
            except FileNotFoundError:
                still = False
            if still:
                errors.append(f"驱动服务 {name} 仍存在（可能已标记为重启后删除）")
                log(f"驱动服务 {name} 仍存在（可能需重启后才彻底移除）", "warn")
            else:
                log(f"已移除驱动服务：{name}")
        except Exception as exc:
            errors.append(f"移除驱动服务 {name} 失败：{exc}")
            log(f"移除驱动服务 {name} 失败：{exc}", "err")

    for p in scan_legacy_driver_files():
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            dst = out_dir / p.name
            shutil.copy2(p, dst)
            log(f"已备份驱动文件 {p} -> {dst.name}")
            p.unlink()
            log(f"已删除旧版驱动文件：{p}")
        except Exception as exc:
            errors.append(f"删除旧版驱动文件 {p} 失败：{exc}")
            log(f"删除旧版驱动文件 {p} 失败：{exc}", "err")
    return errors


def cleanup_state_dirs() -> list[str]:
    log("== 删除工具数据目录 / 配置 / 日志 / 运行组件（备份中已保留副本） ==")
    failures: list[str] = []
    for path in (WORK_DIR, TOOL_PD, GEN3_PD, LEGACY_LOG_DIR):
        if not path.exists():
            log(f"不存在，跳过：{path}")
            continue
        # 清掉只读/系统属性后递归删除；被杀软 / 任务 / 索引器短暂占用时重试几次。
        def onerror(func, p, _exc_info):
            try:
                os.chmod(p, 0o700)
                func(p)
            except Exception:
                raise

        ok_del = False
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                shutil.rmtree(path, onerror=onerror)
                ok_del = True
                break
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    # 再结束一次可能重新启动的官方辅助程序，然后等待句柄释放。
                    for image in ("40HXInstaller.exe", "40HXCheck.exe", "40HXUninstaller.exe"):
                        with contextlib.suppress(Exception):
                            subprocess.run(["taskkill.exe", "/IM", image, "/F", "/T"],
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           timeout=15, creationflags=CREATE_NO_WINDOW)
                    time.sleep(0.7)
        if ok_del:
            log(f"已删除：{path}")
        else:
            failures.append(f"删除 {path} 失败：{last_exc}")
            log(f"删除失败：{path}：{last_exc}", "err")
    # 官方安装器 / 检查器在临时目录写的 40HX 日志（不删系统 Temp 下其它内容）。
    for t in scan_temp_residue():
        try:
            t.unlink()
            log(f"已删除临时日志：{t}")
        except Exception as exc:
            failures.append(f"删除临时日志 {t} 失败：{exc}")
            log(f"删除临时日志 {t} 失败：{exc}", "err")
    return failures


def verify_after() -> list[str]:
    """重置后只读复核：目录 / 任务 / 服务 / 注册表 / ESP / 启动项 / 策略键。"""
    log("== 重置后校验 ==")
    issues: list[str] = []
    for path in (WORK_DIR, TOOL_PD, GEN3_PD, LEGACY_LOG_DIR):
        if path.exists():
            issues.append(f"数据目录仍存在：{path}")
        else:
            log(f"[OK] 已不存在：{path}")
    for name in scan_residual_tasks():
        issues.append(f"计划任务仍存在：{name}")
    for name in TASK_NAMES:
        q = subprocess.run(["schtasks.exe", "/Query", "/TN", name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20, creationflags=CREATE_NO_WINDOW)
        if q.returncode == 0:
            issues.append(f"计划任务仍存在：{name}")
        else:
            log(f"[OK] 任务不存在或已移除：{name}")
    for svc in scan_legacy_services():
        issues.append(f"旧版驱动服务仍存在：{svc['name']}")
    for p in scan_legacy_driver_files():
        issues.append(f"旧版驱动文件仍存在：{p}")
    for p in scan_temp_residue():
        issues.append(f"临时日志仍存在：{p}")
    for st in scan_startup_values():
        issues.append(f"仍残留 Run/RunOnce 启动项：{st}")
    # 策略键 / PCIe 暂停记录 / 显示类注册表残留。
    for hive, subkey, _tag in POLICY_REG_KEYS:
        hive_name = "HKLM" if hive == winreg.HKEY_LOCAL_MACHINE else "HKCU"
        if _reg_key_exists(hive, subkey):
            issues.append(f"策略注册表键仍存在：{hive_name}\\{subkey}")
        else:
            log(f"[OK] 策略键不存在：{hive_name}\\{subkey}")
    try:
        for k in core._enum_display_class_keys():
            if not k.get("cmp"):
                continue
            idx = str(k.get("index") or "")
            if not re.fullmatch(r"\d{4}", idx):
                continue
            kp = f"{core.CLASS_ROOT}\\{idx}"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, kp, 0, winreg.KEY_QUERY_VALUE) as key:
                def qv(name):
                    try:
                        return winreg.QueryValueEx(key, name)[0]
                    except OSError:
                        return None

                if core.display_backup_info(idx).get("present"):
                    issues.append(f"Class 键 {idx} 仍残留官方显示备份 {core.DISPLAY_BACKUP_NAME}")
                vb = core.vbios_state(qv("vbios"))
                if vb.get("is_v19"):
                    issues.append(f"Class 键 {idx} 仍残留 V19 / DP++ vbios（{vb.get('sha', '')[:12]}…）")
                link = qv("RMPcieLinkSpeed")
                if isinstance(link, int) and link == getattr(core, "GEN3_LINK_SPEED_DWORD", 5):
                    issues.append(f"Class 键 {idx} 仍残留 RMPcieLinkSpeed=0x5")
                if qv("RmForceEnableGen2") is not None:
                    issues.append(f"Class 键 {idx} 仍残留 RmForceEnableGen2")
                for n in ("RmDisableGsp", "RmDisableDisplay", "EdidLock", "DisableDynamicPstate"):
                    if qv(n) is not None:
                        issues.append(f"Class 键 {idx} 仍残留冲突键 {n}")
    except Exception as exc:
        log(f"显示类注册表只读复核警告：{exc}", "warn")
    # 只读核对 ESP 是否仍有 40HX 残留（需要管理员挂载）。
    try:
        with core._esp_mounted(log=log) as letter:
            for rel in ("\\EFI\\40HX", "\\EFI\\40HX-DIAG"):
                if Path(f"{letter}:{rel}").exists():
                    issues.append(f"ESP 仍有 {rel}：{letter}:")
            boot = Path(f"{letter}:\\EFI\\Boot\\bootx64.efi")
            if _looks_like_40hx_efi(boot):
                issues.append("ESP 的 \\EFI\\Boot\\bootx64.efi 仍是 40HX 解锁 EFI")
            boot_dir = Path(f"{letter}:\\EFI\\Boot")
            if boot_dir.is_dir():
                for p in boot_dir.iterdir():
                    low = p.name.lower()
                    if low != "bootx64.efi" and any(k in low for k in ("40hx", "cmp40hx", "unlock")):
                        issues.append(f"ESP 启动目录仍有残留：\\EFI\\Boot\\{p.name}")
            try:
                for p in Path(f"{letter}:\\").iterdir():
                    low = p.name.lower()
                    if any(k in low for k in ("40hx", "cmp40hx")):
                        issues.append(f"ESP 根目录仍有残留：{p.name}")
            except Exception:
                pass
            efi_root = Path(f"{letter}:\\EFI")
            if efi_root.is_dir():
                for p in efi_root.iterdir():
                    low = p.name.lower()
                    if low not in ("boot", "microsoft", "40hx", "40hx-diag") and any(
                            k in low for k in ("40hx", "cmp40hx")):
                        issues.append(f"ESP 仍有第三方 40HX 目录 / 文件：\\EFI\\{p.name}")
    except Exception as exc:
        log(f"ESP 只读复核警告：{exc}", "warn")
    # 只读核对 UEFI 启动项（全部 BootXXXX，不只前 16 个）。
    try:
        h = core._vendor_module("uefi_boot_helper")
        try:
            h.enable_sysenv_priv()
        except Exception:
            pass
        hits, _order = scan_40hx_boot_slots(h)
        for slot in hits:
            issues.append(f"UEFI 启动项仍存在 40HX 条目：Boot{slot:04X}")
        if not hits:
            log("[OK] UEFI 启动项无 40HX 残留")
    except Exception as exc:
        log(f"UEFI 启动项只读复核警告：{exc}", "warn")
    # 只读环境报告（此时任务应不存在；只做信息展示，ESP 的管理员检查由前面步骤完成）。
    try:
        rep = core.gen3_report(include_esp=False, log=None)
        log("  RMPcieLinkSpeed 候选键：" + json.dumps([{"key": c.get("index"), "value": c.get("rm_link"), "ok": c.get("ok")} for c in rep.get("candidate_links", [])], ensure_ascii=False))
        log("  当前电源计划：" + str(rep.get("scheme")))
        log("  当前快速启动：" + str(rep.get("fast_startup")))
        log("  ASPM：" + str(rep.get("aspm")))
    except Exception as exc:
        log(f"只读校验警告：{exc}", "warn")
    return list(dict.fromkeys(issues))


def _run_reset_inner(keep_unlock: bool, include_self: bool) -> int:
    global LAST_BACKUP
    if not is_admin():
        log("需要管理员权限。请直接用同目录的「一键还原所有设定.cmd」双击运行，")
        log("或在管理员终端中运行: python CMP40HX-Reset-All.py")
        return 5
    log("=" * 72)
    log(" CMP 40HX 解锁工具 —— 清除所有改动 / 一键还原到初始测试状态")
    log("=" * 72)
    log("警告：默认执行完整重置，会删除显示解锁 EFI / 启动项 / Gen3 与电源覆盖 / 计划任务。")
    log("      完整重置后，下一次开机将回到未解锁状态；CMP 40HX 可能没有显示输出。")
    log("      请确认有核显 / 远程桌面或恢复 U 盘。不会自动重启。")
    log("")
    backup = None
    failures: list[str] = []
    try:
        stop_running(include_self=include_self)
        backup = make_backup()
        LAST_BACKUP = backup
        log("")
        log("========== 开始还原 ==========")
        # 0) 先删计划任务/守护：它们的定时/登录触发会重新启动 gen3_retry_run.ps1 把
        #    RMPcieLinkSpeed=5 写回（重置后仍残留的根因之一），或再次拉起续跑实例。
        try:
            remove_tool_tasks(backup)
        except Exception as exc:
            failures.append(f"删除计划任务失败：{exc}")
            log(traceback.format_exc(), "err")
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
            log("--- 未发现 last-apply.json：仍将调用官方 v3.2.0 栈复位显示配置（含第三方工具残留） ---")
        # 无论是否有本工具写前备份，都走一遍官方复位：undo 恒频补丁 + -display-disable
        # + 旧版/第三方显示实验值清理 + -nodevid-swap（ESP 写 DEVID/REBAR/DISPLAY=0 兜底）。
        if keep_unlock:
            log("--- --keep-unlock：跳过官方显示配置 / DEVID 复位（保留当前显示解锁状态） ---")
        else:
            log("--- 官方显示配置 / 原生 1F0B 复位（-display-disable + -nodevid-swap + ESP 兜底） ---")
            try:
                rn = core.recover_native_mode(log=log)
                log("[完成] 官方显示策略已复位；DEVID.CFG=0 · REBAR.CFG=0 · DISPLAY.CFG=0。", "ok")
                if not rn.get("ok"):
                    failures.append(f"官方显示/DEVID 复位返回异常：{rn}")
            except Exception as exc:
                failures.append(f"官方显示配置 / DEVID 复位失败：{exc}")
                log(traceback.format_exc(), "err")
        # 1b) 策略键（HKLM\SOFTWARE\40HXUnlock 等）与 PCIe 暂停记录；显示 / Gen3 注册表兜底清理。
        try:
            failures.extend(cleanup_policy_keys(backup))
        except Exception as exc:
            failures.append(f"清理策略注册表键失败：{exc}")
            log(traceback.format_exc(), "err")
        if not keep_unlock:
            try:
                failures.extend(cleanup_leftover_display_registry())
            except Exception as exc:
                failures.append(f"清理显示 / Gen3 注册表残留失败：{exc}")
                log(traceback.format_exc(), "err")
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
        if not keep_unlock:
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
            try:
                core.remove_legacy_efi_entries(log=log)
            except Exception as exc:
                failures.append(f"清理旧版 EFI 启动项失败：{exc}")
                log(traceback.format_exc(), "err")
        else:
            log("--- --keep-unlock：跳过 BootNext/BootOrder/EFI 清理 ---")
        # 4) ESP 清理（restore_gen3_settings 已按备份删/还原策略，这里整目录备份后清理）。
        try:
            cleanup_esp(keep_unlock, backup)
        except Exception as exc:
            failures.append(f"清理 ESP 失败：{exc}")
            log(traceback.format_exc(), "err")
        # 5) 计划任务已在步骤 0 删除（先删，避免守护/定时任务把值写回）。
        # 6) 注册表 Run/RunOnce。
        try:
            remove_startup_values()
        except Exception as exc:
            failures.append(f"清理启动项注册表失败：{exc}")
            log(traceback.format_exc(), "err")
        # 6b) 旧版驱动服务 / 驱动文件（备份后移除）。
        try:
            failures.extend(remove_legacy_drivers(backup))
        except Exception as exc:
            failures.append(f"清理旧版驱动残留失败：{exc}")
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
        # 收尾兜底：先杀掉可能又被拉起的后台写入进程（Gen3 重试脚本 / 续跑实例），
        # 再清一次显示 / Gen3 注册表残留，最后再扫 UEFI 启动项（前面的 bcdedit 调用
        # 可能把 BCD 里的 40HX 对象同步回 NVRAM）。
        if not keep_unlock:
            try:
                _kill_writer_processes()
            except Exception as exc:
                log(f"最终清理残留后台进程警告：{exc}", "warn")
            try:
                late = cleanup_leftover_display_registry()
                if late:
                    failures.extend(late)
            except Exception as exc:
                failures.append(f"最终清理显示 / Gen3 注册表残留失败：{exc}")
                log(traceback.format_exc(), "err")
            try:
                remove_extra_boot_entries(final=True)
            except Exception as exc:
                failures.append(f"最终复查/清理 40HX 启动项失败：{exc}")
                log(traceback.format_exc(), "err")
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
            "keep_unlock": bool(keep_unlock),
            "log": str(LOG_PATH),
        }
        (backup / "reset-result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        log("")
        log("=" * 72)
        log("一键还原完成：本工具及第三方 40HX 解锁工具写入的设置/EFI/启动项/任务/驱动/数据已清理。", "ok")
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
            LAST_BACKUP = backup
            log("已保留备份目录：" + str(backup), "err")
        return 1


def run_reset(
    keep_unlock: bool = False,
    log_sink=None,
    backup_base: str | Path | None = None,
    include_self: bool = True,
) -> int:
    """执行完整重置（“清除所有改动”）。返回退出码：0 成功，1 失败，5 非管理员。

    log_sink: 可选回调 (msg, level)；界面传入自己的日志方法；None 则打印到控制台。
    backup_base: reset-backups 所在目录；None 用默认（独立 exe 旁 / 工作区根目录）。
    include_self: True 时先结束 CMP40HX_DisplayUnlock_Tool.exe；GUI 自己调用必须传 False。
    """
    global BACKUP_BASE, LOG_PATH, LAST_BACKUP, _LOG_SINK
    _LOG_SINK = log_sink
    LOG_PATH = None
    LAST_BACKUP = None
    if backup_base is not None:
        BACKUP_BASE = Path(backup_base)
    try:
        return _run_reset_inner(keep_unlock, include_self)
    finally:
        _LOG_SINK = None
