"""小小怪40HX一键解锁工具 —— 核心逻辑（与界面无关）。

所有真正改动系统的动作都委托给 cat3399/cmp40hx-display-unlock 仓库中的
官方 PoC 脚本（随工具一起打包于 assets/vendor/），本文件只负责：
  * 环境只读检测（注册表 / 固件类型 / 显卡枚举 / PCIe Gen3 与电源状态）
  * 调用 VBIOS 补丁模块、PowerShell 注册表脚本、UEFI 启动项助手、验证脚本
  * ESP 挂载与 EFI 部署、GEN3.CFG / REBAR.CFG / DEVID.CFG 策略文件
  * Windows 侧 PCIe Gen3 / 电源优化与回读校验（含备份/还原）、Gen3 登录任务与自动重试
  * RTX 2070 / 2060 SUPER 模式（DEVID 切换，1F0B / 1F07 / 1F06 注册表自适应）
  * 可选的「从源码打补丁并构建 EFI」辅助流程（支持上游 v3.0.0 / v3.1.0 静默版）

作者：WorkBuddy（工具封装）；底层脚本版权见 assets/vendor/LICENSE-upstream-cat3399.txt
"""

from __future__ import annotations

import base64
import contextlib
import ctypes
import functools
import hashlib
import importlib
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import winreg
from pathlib import Path

APP_NAME = "小小怪40HX一键解锁工具"
APP_VERSION = "1.7.0"
REPO_URL = "https://github.com/cat3399/cmp40hx-display-unlock"
UPSTREAM_URL = "https://github.com/Cyridd/cmpunlocker"
COMMUNITY_PACKAGE = "40HX-Silent-Boot-v3.1.0"
INTEGRATION_PACKAGE = "40hx解锁整合(2070,DP,官驱)测试版v2"

TARGET_VID = 0x10DE
TARGET_DID = 0x1F0B
TARGET_MATCH = "ven_10de&dev_1f0b"
CMP_DEV_IDS = ("1f0b", "1f07", "1f06")
CMP_SUBSYS = "subsys_88041043"
CMP_DEV_LABELS = {
    "1f0b": "CMP 40HX（原生 1F0B）",
    "1f07": "RTX 2070 模式（1F07，36 SM）",
    "1f06": "RTX 2060 SUPER 模式（1F06，34 SM）",
}
INSTALLER_AGENT_DIR = Path(os.environ.get("ProgramData") or r"C:\ProgramData") / "CMP40HX-Unlock" / "Agent"
EXPECTED_VBIOS_LEN = 0x4FE00
EXPECTED_STOCK_SHA256 = "980b52f4220b63acab1f8d34ef018157c16a293402711a6a98cebf215ea9a7b4"
# v3.2.1 新增支持的 ASUS CMP 40HX VBIOS 变体 90.06.67.00.04（上游 #51）
STOCK_04_SHA256 = "da1bf8b337ccf3a45228dd22b2e6576adf3940f598bf2c9acf191c53acfb5981"
EXPECTED_STOCK_SHA256S = (EXPECTED_STOCK_SHA256, STOCK_04_SHA256)
EXPECTED_V17_SHA256 = "6cf7c283cc58fcd564076a9f3056d0814d0e6f75c3431ab71ff6cd76ff32643a"
EXPECTED_V19_SHA256 = "dfe7ed94af32ba160c79ca43cbbfd66d9cb77dbb5741d1772b27299b0f838e84"
V19_04_SHA256 = "b295b4acd7bfca82d3da5f86e55f896d4733e609009b1d0aa371d856c5355aec"
EXPECTED_V19_SHA256S = (EXPECTED_V19_SHA256, V19_04_SHA256)
# 上游 7d56b33（J1 DP++，J1 被动式 DP→HDMI 转接线）：由标准 V19 改 8 个块（24 字节）生成的 DP++ 镜像
EXPECTED_V19_DPPLUS_SHA256 = "8664544fdca8c0f7212a1a8a8cbef1bbb3e93b5a46b99ae410ea3ca595e6e4d9"
V19_04_DPPLUS_SHA256 = "468425115652b02dbedd3ffeee053b74351da4e2fd4f9ec3e709f058946e2ad7"
EXPECTED_V19_DPPLUS_SHA256S = (EXPECTED_V19_DPPLUS_SHA256, V19_04_DPPLUS_SHA256)
V19_BY_STOCK_SHA256 = {
    EXPECTED_STOCK_SHA256: EXPECTED_V19_SHA256,
    STOCK_04_SHA256: V19_04_SHA256,
}
VBIOS_PROFILES = {
    "v19": {
        "label": "V19（J5 HDMI 2.0b + J1 原生 DP 1.4a）",
        "suffix": "_V19.bin",
        "ref_sha256": EXPECTED_V19_SHA256,
    },
    "v17": {
        "label": "V17（仅 J5 HDMI 2.0b，不含 J1 DP）",
        "suffix": "_V17.bin",
        "ref_sha256": EXPECTED_V17_SHA256,
    },
    "v16": {
        "label": "V16（仅 J5 纯 DVI-D，上限 1080p60）",
        "suffix": "_V16.bin",
        "ref_sha256": None,
    },
}

CLASS_ROOT = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
POWER_KEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Power"
ESP_EFI_PATH = r"\EFI\40HX-DIAG\40HX-DISP.EFI"
ESP_DESC = "40HX Display Unlock Test"
CREATE_NO_WINDOW = 0x08000000

# PCIe Gen3 / 电源环境（对齐上游 cmpUnlocker v3.1.0 与社区静默版的行为）
GEN3_TASK_NAME = "40HX PCIe Gen3 Bring-up"
HIGH_PERF_GUID = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
POWER_SCHEME_NAMES = {
    "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c": "高性能",
    "381b4222-f694-41f0-9685-ff5bb260df2e": "平衡",
    "a1841308-3541-4fab-bc81-f71556f20b4a": "节能",
}
GEN3_LINK_SPEED_DWORD = 0x5  # RMPcieLinkSpeed：Gen2+Gen3 位域（上游 Gen3 bring-up 值）
ESP_GEN3_CFG = r"\EFI\40HX\GEN3.CFG"
ESP_REBAR_CFG = r"\EFI\40HX\REBAR.CFG"
ESP_DEVID_CFG = r"\EFI\40HX\DEVID.CFG"
GEN3_CFG_ENABLE = b"CMP40HX_GEN3_V1=1\n"
GEN3_CFG_DISABLE = b"CMP40HX_GEN3_V1=0\n"
REBAR_CFG_ENABLE = b"CMP40HX_REBAR_V1=1\n"
REBAR_CFG_DISABLE = b"CMP40HX_REBAR_V1=0\n"
DEVID_CFG_ENABLE = b"CMP40HX_DEVID_SWAP_V1=1\n"
DEVID_CFG_DISABLE = b"CMP40HX_DEVID_SWAP_V1=0\n"
EFI_POLICY_MARKERS = (
    b"CMPUNLOCKER-GEN3: POLICY file=",
    b"CMPUNLOCKER-REBAR: POLICY file=",
)
EFI_DEVID_MARKER = b"CMPUNLOCKER-DEVID: POLICY file="
EFI_TPC_MARKER = b"tpc_unlk="
EFI_SM_MARKER = b"CMPUNLOCKER-SM: POLICY file="
EFI_7GATE_DIGEST = bytes.fromhex(
    "15e72e1acb212e7cab73b1dbaa681fe7f86197d6eb93df9a1cf34208e1dab3d1"
)
BUNDLED_EFIS = {
    "allinone": {
        "file": "assets/vendor/efi/40HXUNLK-v3.1.5-allinone-silent-display.efi",
        "sha256": "7b33f33992cd7671bd578275375cfc810e845e35eb6e9f3087114e7f8ea2e8c9",
        "label": "v3.1.5 全功能静默版（7-Gate + J5 交权 + TPC +2 SM + DEVID 2070/2060S + 默认静默）",
    },
    "v310": {
        "file": "assets/vendor/efi/40HXUNLK-v3.1.0-silent-display.efi",
        "sha256": "9001e272ed6527b245bb00f7ab9f6eab06a060c3265d4b2333080e11b2ee784f",
        "label": "v3.1.0 静默版（7-Gate 显示 + J5 交权，无 DEVID 切换）",
    },
    "v300": {
        "file": "assets/vendor/efi/40HXUNLK-v3.0.0-7gate-display.efi",
        "sha256": "769e5665d5f5d4fd923fd36a363c922491a42e64978f29c6ac5f71acc2f8b77b",
        "label": "v3.0.0 旧版（7-Gate 显示，带控制台输出）",
    },
}
# 随工具内置的官方 40HXInstaller.exe（v3.1.5：支持 -devid-swap / DEVID.CFG，可识别 1F07 / 1F06）
BUNDLED_INSTALLERS = {
    "v315": {
        "file": "assets/vendor/40HXInstaller-v3.1.5.exe",
        "sha256": "78e9b034c134d99f434c4f802e3ff82f6e76d6a451a4985995ce90ac52fe6295",
        "size": 7675392,
        "kind": "v3.1.5",
        "label": "v3.1.5 官方安装器（-devid-swap / DEVID.CFG，可识别 1F07 / 1F06）",
    },
}
RETRY_WRAPPER_NAME = "gen3_retry_run.ps1"
LINKSPEED_GUARD_TASK_NAME = "40HX RMPcieLinkSpeed Guard"
LINKSPEED_GUARD_SCRIPT = "linkspeed_guard_run.ps1"
# 实用工具：OpenCL 注册表修复（魔改 / 精简驱动下让 OpenCL 被系统发现；与社区 fix_opencl.bat 同源）
OPENCL_KEY_64 = r"SOFTWARE\Khronos\OpenCL\Vendors"
OPENCL_KEY_32 = r"SOFTWARE\WOW6432Node\Khronos\OpenCL\Vendors"
# 实用工具：功耗上限（nvidia-smi -pl；与社区 220W 开关同源，平台无关）
POWER_LIMIT_TASK_NAME = "40HX Power Limit 220W"
POWER_LIMIT_WATTS = 220
POWER_LIMIT_RUN_SCRIPT = "power_limit_run.ps1"
AGENT_STATE_DIR = Path(os.environ.get("ProgramData") or r"C:\ProgramData") / "CMP40HX-Unlock"
INSTALLER_STATE_DIR = Path(os.environ.get("ProgramData") or r"C:\ProgramData") / "40HXUnlock"
GEN3_STATUS_PATH = INSTALLER_STATE_DIR / "gen3_status.txt"
# 旧版官方安装器（例如随旧 release 打包的 7,595,520 B / v3.0.0.0 版）：只认原生 1F0B
INSTALLER_LEGACY_NOTE = "旧版官方安装器（有 -gen3-enable / GEN3.CFG，但不支持 DEVID 切换与 1F07/1F06 识别）"

def _default_work_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "CMP40HX-Unlock"
    import tempfile

    return Path(tempfile.gettempdir()) / "CMP40HX-Unlock"


WORK_DIR = _default_work_dir()
BACKUP_DIR = WORK_DIR / "backups"

# 任务栏 / 弹窗统一的应用标识（配合 assets/icon.ico 显示任务栏图标）
APP_USER_MODEL_ID = "Sbaoor.40HXDisplayUnlock.Tool"


def set_app_user_model_id() -> None:
    """让任务栏把主窗口 / 提示弹窗归到同一个应用并使用我们的图标。"""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            ctypes.c_wchar_p(APP_USER_MODEL_ID)
        )
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# 路径与日志工具
# --------------------------------------------------------------------------- #
def resource_path(rel: str) -> Path:
    """返回资源绝对路径。

    v1.4.6 起恢复单文件 exe：assets 全部内嵌进 PyInstaller onefile，启动时由
    引导器解压到 %TEMP%\\_MEI*（sys._MEIPASS），运行时直接读取该目录即可，
    无需在 exe 同级放置 assets 文件夹（v1.4.5 的外置方案已撤销）。
    源码运行支持 src/ 或 CMP40HX-Tool/ 下的 assets。
    """
    rel_path = Path(rel)
    if getattr(sys, "frozen", False):
        if hasattr(sys, "_MEIPASS"):
            return Path(sys._MEIPASS) / rel_path
        return Path(sys.executable).resolve().parent / rel_path
    here = Path(__file__).resolve().parent
    for base in (here, here.parent):
        cand = base / rel_path
        if cand.exists():
            return cand
    return here.parent / rel_path


def vendor_dir() -> Path:
    return resource_path("assets/vendor")


def docs_dir() -> Path:
    return resource_path("assets/docs")


def decode_bytes(data: bytes) -> str:
    if not data:
        return ""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("mbcs")
    except Exception:
        return data.decode("utf-8", errors="replace")


def _vendor_module(name: str):
    vd = str(vendor_dir())
    if vd not in sys.path:
        sys.path.insert(0, vd)
    return importlib.import_module(name)


def _log(log, msg: str, level: str = "info") -> None:
    if log is not None:
        log(msg, level)


def _emit_lines(text: str, log, level: str = "out") -> None:
    if log is None:
        return
    for line in (text or "").splitlines():
        line = line.rstrip()
        if line:
            log(line, level)


def _run_capture(argv: list[str], timeout: int = 20, cwd=None) -> tuple[int, str]:
    """运行只读系统命令并捕获输出（不弹窗；异常安全，返回 (-1, 异常文本)）。"""
    try:
        p = subprocess.run(
            argv,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        return p.returncode, decode_bytes(p.stdout)
    except Exception as exc:
        return -1, str(exc)


# --------------------------------------------------------------------------- #
# 权限与环境检测
# --------------------------------------------------------------------------- #
def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def require_admin() -> None:
    if not is_admin():
        raise RuntimeError(
            "该操作需要管理员权限。请关闭本工具，右键选择“以管理员身份运行”后重试。"
        )


def _reg_query(path: str, name: str):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _set_reg_dword(path: str, name: str, value: int) -> None:
    """写入 HKLM DWORD 值（需要管理员）。"""
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(value) & 0xFFFFFFFF)


def _delete_reg_value(path: str, name: str) -> bool:
    """删除 HKLM 下的值；不存在返回 False。"""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
            return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def _firmware_type() -> str:
    try:
        ft = ctypes.c_uint(0)
        if ctypes.windll.kernel32.GetFirmwareType(ctypes.byref(ft)):
            return {1: "BIOS (Legacy)", 2: "UEFI", 3: "UEFI"}.get(ft.value, str(ft.value))
    except Exception:
        pass
    if _reg_query(r"SYSTEM\CurrentControlSet\Control\SecureBoot\State", "UEFISecureBootEnabled") is not None:
        return "UEFI"
    return "未知"


def _os_text() -> str:
    try:
        v = sys.getwindowsversion()
        if v.major == 10 and v.build >= 22000:
            name = "Windows 11"
        elif v.major == 10:
            name = "Windows 10"
        else:
            name = f"Windows {v.major}.{v.minor}"
        arch = "x64" if (os.environ.get("PROCESSOR_ARCHITECTURE") or "").upper().endswith("64") else "x86"
        return f"{name} (Build {v.build}, {arch})"
    except Exception:
        return "Windows（版本未知）"


CM_PROBLEM_LABELS = {
    1: "未配置（代码 1）",
    10: "无法启动（代码 10）",
    18: "需重新安装驱动（代码 18）",
    22: "已禁用（代码 22）",
    24: "设备缺失（代码 24）",
    28: "驱动未安装（代码 28）",
    43: "驱动报告设备故障（代码 43）",
    45: "设备不在位（代码 45）",
    52: "数字签名校验失败（代码 52）",
}


def cm_problem_label(problem: int | None) -> str:
    if problem in (None, 0):
        return "正常"
    return CM_PROBLEM_LABELS.get(int(problem), f"错误代码 {problem}")


def _cm_devnode_state(instance_id: str) -> dict:
    """用 SetupAPI（cfgmgr32）只读查询设备节点是否在位/已启动/问题码。

    用于区分“枚举表里残留的幻影设备”和真正被驱动接管的显卡：
    CM_PROB_FAILED_INSTALL=28（DEVID 切到 1F07 但驱动 INF 不认该 ID）、
    CM_PROB_PHANTOM=45 / 定位失败（不在位）等。
    """
    try:
        from ctypes import wintypes

        cfg = ctypes.WinDLL("cfgmgr32")
        cfg.CM_Locate_DevNodeW.argtypes = [
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPCWSTR,
            wintypes.ULONG,
        ]
        cfg.CM_Locate_DevNodeW.restype = wintypes.DWORD
        cfg.CM_Get_DevNode_Status.argtypes = [
            ctypes.POINTER(wintypes.ULONG),
            ctypes.POINTER(wintypes.ULONG),
            wintypes.DWORD,
            wintypes.ULONG,
        ]
        cfg.CM_Get_DevNode_Status.restype = wintypes.DWORD
        dn = wintypes.DWORD(0)
        rc = cfg.CM_Locate_DevNodeW(ctypes.byref(dn), instance_id, 0)
        if rc != 0:
            # CR_NO_SUCH_DEVINST(13) 等：设备当前不在位（Enum 里只是幻影记录）
            return {"present": False, "started": False, "problem": None, "status": None}
        st = wintypes.ULONG(0)
        pr = wintypes.ULONG(0)
        rc2 = cfg.CM_Get_DevNode_Status(ctypes.byref(st), ctypes.byref(pr), dn, 0)
        if rc2 != 0:
            return {"present": True, "started": False, "problem": None, "status": None}
        return {
            "present": True,
            "started": bool(st.value & 0x8),  # DN_STARTED
            "problem": int(pr.value),
            "status": int(st.value),
        }
    except Exception:
        return {"present": None, "started": None, "problem": None, "status": None}


@functools.lru_cache(maxsize=1)
def _scan_installed_nvidia_inf_devids() -> dict:
    """扫描 C:\\Windows\\INF 下已安装的 NVIDIA 显示驱动 INF（oem*.inf / nv*.inf）。

    返回驱动 INF 是否声明了 DEV_1F07 / DEV_1F06（RTX 2070 / 2060 SUPER）。
    原厂 CMP 专用驱动通常只声明 DEV_1F0B：此时开启 DEVID 切换重启后，
    1F07/1F06 设备会因缺驱动变成“3D 视频控制器（代码 28）”，nvlddmkm 不启动。
    """
    out = {
        "supports_1f07": False,
        "supports_1f06": False,
        "nvidia_infs": [],
        "scanned": 0,
        "error": None,
    }
    try:
        inf_dir = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "INF"
        files: list[Path] = []
        for pat in ("oem*.inf", "nv*.inf"):
            try:
                files.extend(inf_dir.glob(pat))
            except OSError:
                pass
        seen: set[str] = set()
        for f in files:
            low = f.name.lower()
            if low in seen:
                continue
            seen.add(low)
            try:
                if f.stat().st_size > 32 * 1024 * 1024:
                    continue
                raw = f.read_bytes().lower()
            except OSError:
                continue
            out["scanned"] += 1
            # 只统计 NVIDIA 显卡驱动包（含 nvlddmkm 服务引用）
            if b"nvlddmkm" not in raw:
                continue
            out["nvidia_infs"].append(f.name)
            if b"dev_1f07" in raw:
                out["supports_1f07"] = True
            if b"dev_1f06" in raw:
                out["supports_1f06"] = True
    except Exception as exc:  # 只读探测失败不应影响界面
        out["error"] = str(exc)
    return out


def installed_driver_devid_support() -> dict:
    """已安装 NVIDIA 驱动是否支持 DEVID 切换目标（1F07 / 1F06）。

    结果缓存；驱动安装/更新后重启本工具即可重新扫描。
    """
    raw = _scan_installed_nvidia_inf_devids()
    return {
        "supports_1f07": bool(raw["supports_1f07"]),
        "supports_1f06": bool(raw["supports_1f06"]),
        "supports_any": bool(raw["supports_1f07"] or raw["supports_1f06"]),
        "driver_infs": list(raw["nvidia_infs"]),
        "scanned": int(raw["scanned"]),
        "error": raw.get("error"),
    }


def live_cmp_device_map() -> list[dict]:
    """只读扫描 Enum\\PCI：找出在位 CMP 40HX 类设备及其显示类键索引。

    原生 1F0B 直接匹配；DEVID 切换后的 1F07 / 1F06 必须带 SUBSYS_88041043，
    避免把真实的 RTX 2070 / 2060 SUPER 误认成 CMP 40HX。
    """
    out: list[dict] = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Enum\PCI")
    except OSError:
        return out
    with root:
        idx = 0
        while True:
            try:
                name = winreg.EnumKey(root, idx)
                idx += 1
            except OSError:
                break
            up = name.upper()
            m = re.match(r"VEN_10DE&DEV_(1F0B|1F06|1F07)", up)
            if not m:
                continue
            dev = m.group(1).lower()
            if dev != "1f0b" and CMP_SUBSYS.upper() not in up:
                continue
            try:
                with winreg.OpenKey(root, name) as dk:
                    j = 0
                    while True:
                        try:
                            inst = winreg.EnumKey(dk, j)
                            j += 1
                        except OSError:
                            break
                        driver = None
                        try:
                            with winreg.OpenKey(dk, inst) as ik:
                                try:
                                    driver = str(winreg.QueryValueEx(ik, "Driver")[0])
                                except OSError:
                                    driver = None
                        except OSError:
                            pass
                        key_index = None
                        if driver:
                            mi = re.search(
                                r"\{4d36e968-e325-11ce-bfc1-08002be10318\}\\(\d{4})$",
                                driver,
                                re.IGNORECASE,
                            )
                            if mi:
                                key_index = mi.group(1)
                        instance = f"PCI\\{name}\\{inst}"
                        state = _cm_devnode_state(instance)
                        out.append(
                            {
                                "instance": instance,
                                "dev": dev,
                                "index": key_index,
                                "driver": driver,
                                "present": state.get("present"),
                                "started": state.get("started"),
                                "problem": state.get("problem"),
                                "status": state.get("status"),
                            }
                        )
            except OSError:
                continue
    return out


# 兼容旧内部名（历史代码/自检调用 _live_cmp_device_map）
_live_cmp_device_map = live_cmp_device_map


def _enum_display_class_keys() -> list[dict]:
    result: list[dict] = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLASS_ROOT)
    except OSError:
        return result
    live = _live_cmp_device_map()
    live_by_index = {x["index"]: x["dev"] for x in live if x.get("index")}
    with root:
        idx = 0
        while True:
            try:
                name = winreg.EnumKey(root, idx)
                idx += 1
            except OSError:
                break
            if not re.fullmatch(r"\d{4}", name):
                continue
            try:
                with winreg.OpenKey(root, name) as sub:
                    def qv(n):
                        try:
                            return winreg.QueryValueEx(sub, n)[0]
                        except OSError:
                            return None

                    matching = str(qv("MatchingDeviceId") or "")
                    pnp = str(qv("PNPDeviceID") or "")
                    desc = str(qv("DriverDesc") or "")
                    ident = (matching + " " + pnp).lower()
                    dm = re.search(r"ven_10de&dev_(1f0b|1f07|1f06)", ident)
                    dev = dm.group(1) if dm else None
                    strong = (
                        dev == "1f0b"
                        or CMP_SUBSYS in ident
                        or bool(re.search(r"cmp\s*40hx", desc.lower()))
                    )
                    live_map = {x["index"]: x for x in live if x.get("index") == name}
                    is_live = bool(live_map)
                    is_cmp = bool(dev) and (strong or is_live)
                    keys = {}
                    for k in (
                        "RmDisableGspLoad",
                        "EnableMsHybrid",
                        "RMDisableOptimalPowerForPadlinkPll",
                        "RMI2cValidatedPortMask",
                        "RMI2cRevalidateDdcPortWAR",
                        "DevicesConnected",
                        "RMPcieLinkSpeed",
                        "EnableGpuFirmware",
                    ):
                        val = qv(k)
                        if val is not None:
                            keys[k] = val
                    result.append(
                        {
                            "index": name,
                            "desc": desc,
                            "matching": matching,
                            "pnp": pnp,
                            "dev": dev,
                            "strong": strong,
                            "live": is_live,
                            "cmp": is_cmp,
                            "has_vbios": qv("vbios") is not None,
                            "rm_link": qv("RMPcieLinkSpeed"),
                            "keys": keys,
                        }
                    )
            except OSError:
                continue
    return result


def _enum_cmp_pci_devices() -> list[str]:
    return [x["instance"] for x in _live_cmp_device_map()]


def _pick_cmp_key(env: dict | None = None) -> dict | None:
    """在检测结果中选出当前在位的 CMP 40HX 显示类键。"""
    env = env or detect_env()
    keys = env.get("cmp_display_keys") or []
    if not keys:
        return None
    if len(keys) == 1:
        return keys[0]
    for k in keys:
        if k.get("live"):
            return k
    live_devs = env.get("cmp_devids") or []
    for d in ("1f07", "1f06", "1f0b"):
        if d in live_devs:
            hit = next((k for k in keys if k.get("dev") == d), None)
            if hit:
                return hit
    return keys[0]


def _is_cmp_key_meta(key: dict | None) -> bool:
    return bool(key and key.get("cmp"))


# --------------------------------------------------------------------------- #
# Windows 侧 PCIe Gen3 / 电源状态（只读）
# --------------------------------------------------------------------------- #
_HEX_GUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)


def get_active_power_scheme() -> str | None:
    """返回当前活动电源计划 GUID（小写）；失败返回 None。"""
    rc, text = _run_capture(["powercfg.exe", "/getactivescheme"])
    if rc != 0:
        return None
    m = _HEX_GUID_RE.search(text)
    return m.group(0).lower() if m else None


def _parse_aspm_text(text: str) -> dict | None:
    """从 powercfg /query ... ASPM 输出解析交流/直流当前索引。

    兼容中英文等本地化输出：只依赖设置 GUID `ee12f906` 与末尾两个
    `0x12345678` 十六进制值（依次为当前交流、当前直流）。
    """
    if "ee12f906" not in (text or "").lower():
        return None
    vals = re.findall(r"0x([0-9a-fA-F]{8})", text or "")
    if len(vals) < 2:
        return None
    return {"ac": int(vals[-2], 16), "dc": int(vals[-1], 16)}


def get_aspm_state() -> dict | None:
    rc, text = _run_capture(
        ["powercfg.exe", "/query", "SCHEME_CURRENT", "SUB_PCIEXPRESS", "ASPM"]
    )
    if rc != 0:
        return None
    return _parse_aspm_text(text)


def _parse_gen3_task_output(text: str) -> dict:
    info = {"exists": None, "state": "", "execute": "", "arguments": ""}
    raw = text or ""
    if "MISSING" in raw:
        info["exists"] = False
        return info
    if "STATE=" in raw:
        info["exists"] = True
        for line in raw.splitlines():
            s = line.strip()
            if s.startswith("STATE="):
                info["state"] = s[len("STATE=") :].strip()
            elif s.startswith("EXECUTE="):
                info["execute"] = s[len("EXECUTE=") :].strip().strip('"')
            elif s.startswith("ARGS="):
                info["arguments"] = s[len("ARGS=") :].strip()
    return info


def _get_task_info(task_name: str, timeout: int = 20) -> dict:
    """查询任意计划任务（PowerShell Get-ScheduledTask）。

    返回 exists=None 表示无法查询（例如 PowerShell 不可用），False 表示未注册。
    """
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        f"$t=Get-ScheduledTask -TaskName '{task_name}';"
        "if($null -eq $t){Write-Output 'MISSING';exit 0};"
        "'STATE=' + [string]$t.State;"
        "$a=@($t.Actions)[0];"
        "if($null -ne $a){'EXECUTE=' + [string]$a.Execute;'ARGS=' + [string]$a.Arguments}"
    )
    rc, text = _run_capture(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=timeout,
    )
    if rc != 0 and "MISSING" not in text and "STATE=" not in text:
        return {"exists": None, "state": "", "execute": "", "arguments": ""}
    return _parse_gen3_task_output(text)


def get_gen3_task_info(timeout: int = 20) -> dict:
    """查询计划任务 `40HX PCIe Gen3 Bring-up`（PowerShell Get-ScheduledTask）。"""
    return _get_task_info(GEN3_TASK_NAME, timeout=timeout)


def get_linkspeed_guard_info(timeout: int = 20) -> dict:
    """查询 RMPcieLinkSpeed 登录守护任务 `40HX RMPcieLinkSpeed Guard`。"""
    return _get_task_info(LINKSPEED_GUARD_TASK_NAME, timeout=timeout)


def detect_env() -> dict:
    """只读环境探测，返回渲染界面所需的全部信息。"""
    live_map = _live_cmp_device_map()
    devs: list[str] = []
    for item in live_map:
        if item["dev"] not in devs:
            devs.append(item["dev"])
    present_devs: list[str] = []
    gpu_problems: list[dict] = []
    for item in live_map:
        if item.get("present") is not True:
            continue
        if item["dev"] not in present_devs:
            present_devs.append(item["dev"])
        if item.get("problem") not in (0, None) or not item.get("started"):
            gpu_problems.append(
                {
                    "dev": item["dev"],
                    "instance": item.get("instance"),
                    "problem": item.get("problem"),
                    "problem_label": cm_problem_label(item.get("problem"))
                    if item.get("problem") not in (0, None)
                    else "设备未启动",
                    "started": bool(item.get("started")),
                }
            )
    bad_dev = next(
        (
            x
            for x in gpu_problems
            if x["dev"] in ("1f07", "1f06")
        ),
        None,
    )
    info: dict = {
        "admin": is_admin(),
        "os": _os_text(),
        "firmware": _firmware_type(),
        "secure_boot": None,
        "fast_startup": None,
        "cmp_pci": [x["instance"] for x in live_map],
        "cmp_devids": devs,
        "cmp_devids_present": present_devs,
        "live_cmp": live_map,
        "gpu_problems": gpu_problems,
        "gpu_driver_ok": any(
            x.get("present") is True and x.get("started") and x.get("problem") in (0, None)
            for x in live_map
        ),
        "devid_no_driver": (bad_dev or {}).get("dev"),
        "devid_no_driver_problem": (bad_dev or {}).get("problem_label"),
        "driver_support": None,
        "display_keys": _enum_display_class_keys(),
        "pcie_link": None,
        "power_plan": None,
        "aspm": None,
    }
    if any(x["dev"] in ("1f07", "1f06") for x in live_map):
        info["driver_support"] = installed_driver_devid_support()
    sb = _reg_query(r"SYSTEM\CurrentControlSet\Control\SecureBoot\State", "UEFISecureBootEnabled")
    if sb in (0, 1):
        info["secure_boot"] = bool(sb)
    hb = _reg_query(POWER_KEY, "HiberbootEnabled")
    if hb in (0, 1):
        info["fast_startup"] = bool(hb)
    info["cmp_display_keys"] = [k for k in info["display_keys"] if k["cmp"]]
    info["other_adapters"] = [k["desc"] for k in info["display_keys"] if not k["cmp"] and k["desc"]]
    key = _pick_cmp_key(info)
    if key is not None:
        info["pcie_link"] = key.get("rm_link")
    info["power_plan"] = get_active_power_scheme()
    info["aspm"] = get_aspm_state()
    return info


# --------------------------------------------------------------------------- #
# ① VBIOS 校验与补丁
# --------------------------------------------------------------------------- #
ROM_SEGMENTS = (
    ("ROM[0]", 0x00000, 0x0F400),
    ("ROM[1]", 0x0F400, 0x20400),
    ("ROM[2]", 0x20400, 0x2BA00),
    ("ROM[3]", 0x2BA00, 0x4E200),
    ("ROM[4]", 0x4E200, 0x4FE00),
)


def _parse_vbios_image(data: bytes) -> dict:
    """校验一段 0x4FE00 字节的裸 PCI Expansion ROM（VBIOS）镜像；不合法则抛 ValueError。"""
    if len(data) != EXPECTED_VBIOS_LEN:
        raise ValueError(
            f"VBIOS 大小不符：{len(data)} 字节（应为 {EXPECTED_VBIOS_LEN} 字节 / 0x{EXPECTED_VBIOS_LEN:X}）。"
            "请确认是用 GPU-Z 导出的完整原版 VBIOS 镜像。"
        )
    if data[:2] != b"\x55\xaa":
        raise ValueError("缺少 0x55AA Option ROM 签名，这不是有效的显卡 VBIOS 镜像。")
    pcir = struct.unpack_from("<H", data, 0x18)[0]
    if pcir + 6 > len(data) or data[pcir : pcir + 4] != b"PCIR":
        raise ValueError("缺少 PCIR 头，这不是有效的 VBIOS 镜像。")
    vid, did = struct.unpack_from("<HH", data, pcir + 4)
    if (vid, did) != (TARGET_VID, TARGET_DID):
        raise ValueError(
            f"PCI ID 不匹配：{vid:04X}:{did:04X}（本工具只支持 CMP 40HX 的 10DE:1F0B）。"
        )
    return {"vid": vid, "did": did, "pcir": pcir}


def _sum8_valid(blob: bytes) -> bool:
    return all((sum(blob[s:e]) & 0xFF) == 0 for _, s, e in ROM_SEGMENTS)


def _vbios_version_text(blob: bytes) -> str:
    """从 ROM[0] 的可读字符串里抓出 VBIOS 版本号，仅用于界面展示。"""
    head = blob[:0x1000]
    m = re.search(rb"Version\s+([0-9A-Za-z.]+)", head)
    if not m:
        return ""
    return m.group(1).decode("ascii", "replace")


def _locate_embedded_vbios(data: bytes) -> dict | None:
    """在带 NVGI/IFR 头的整卡转储中定位内嵌的 0x4FE00 字节 PCI Expansion ROM。

    先按 PCI 规范要求扫描 512 字节边界（命中 55 AA + PCIR + 10DE:1F0B + 5 段 sum8 全 0），
    找不到再退化为逐字节扫描；返回首个命中的偏移、全部相同副本的偏移以及镜像字节。
    """
    n = len(data)
    aligned: list[int] = []
    for off in range(0, n - EXPECTED_VBIOS_LEN + 1, 512):
        if data[off : off + 2] != b"\x55\xaa":
            continue
        try:
            _parse_vbios_image(data[off : off + EXPECTED_VBIOS_LEN])
        except ValueError:
            continue
        if _sum8_valid(data[off : off + EXPECTED_VBIOS_LEN]):
            aligned.append(off)
    if aligned:
        blob = data[aligned[0] : aligned[0] + EXPECTED_VBIOS_LEN]
        copies = [o for o in aligned if data[o : o + EXPECTED_VBIOS_LEN] == blob]
        return {"offset": aligned[0], "offsets": aligned, "copies": copies, "blob": blob}
    # 退化路径：非 512 对齐的封装（极少见）
    start = 0
    while True:
        pos = data.find(b"\x55\xaa", start)
        if pos < 0 or pos + EXPECTED_VBIOS_LEN > n:
            return None
        try:
            _parse_vbios_image(data[pos : pos + EXPECTED_VBIOS_LEN])
        except ValueError:
            start = pos + 1
            continue
        if _sum8_valid(data[pos : pos + EXPECTED_VBIOS_LEN]):
            blob = data[pos : pos + EXPECTED_VBIOS_LEN]
            return {"offset": pos, "offsets": [pos], "copies": [pos], "blob": blob}
        start = pos + 1


def _validate_vbios(path) -> tuple[dict, bytes]:
    """校验 VBIOS 文件，返回 (元数据, 可直接打补丁的 0x4FE00 字节)。

    支持两种输入形态：
      1. 裸 327,168 字节 VBIOS 镜像（0x55AA 开头，GPU-Z 直接导出）；
      2. 约 1 MB 的整卡转储（头部带 NVGI/IFR，PCI Expansion ROM 内嵌在 512 字节边界处），
         自动定位、校验并提取，无需用户手工裁剪。
    """
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"文件不存在：{p}")
    data = p.read_bytes()
    res: dict = {
        "path": p,
        "file_size": len(data),
        "file_sha256": hashlib.sha256(data).hexdigest(),
        "embedded": False,
        "offset": 0,
        "copies": [],
    }
    blob = None
    info = None
    if len(data) == EXPECTED_VBIOS_LEN:
        info = _parse_vbios_image(data)
        blob = data
    else:
        found = _locate_embedded_vbios(data)
        if found is None:
            raise ValueError(
                f"无法从该文件识别 CMP 40HX VBIOS：文件 {len(data)} 字节，既不是 327,168 字节的裸 VBIOS，"
                "也不是内嵌有效 PCI ROM（10DE:1F0B）的整卡转储。"
            )
        blob = found["blob"]
        info = _parse_vbios_image(blob)
        res["embedded"] = True
        res["offset"] = found["offset"]
        res["offset_list"] = found["offsets"]
        res["copies"] = found["copies"]
        res["sum8_ok"] = _sum8_valid(blob)
    res["size"] = len(blob)
    res["sha256"] = hashlib.sha256(blob).hexdigest()
    res["vid"], res["did"] = info["vid"], info["did"]
    res["version"] = _vbios_version_text(blob)
    res["exact_stock"] = res["sha256"] in EXPECTED_STOCK_SHA256S
    res["stock_variant"] = (
        "90.06.67.00.06" if res["sha256"] == EXPECTED_STOCK_SHA256
        else ("90.06.67.00.04" if res["sha256"] == STOCK_04_SHA256 else "")
    )
    res["sum8_ok"] = _sum8_valid(blob)
    res["is_v19"] = res["sha256"] in (EXPECTED_V19_SHA256S + EXPECTED_V19_DPPLUS_SHA256S)
    res["dpplus"] = res["sha256"] in EXPECTED_V19_DPPLUS_SHA256S
    return res, blob


def validate_vbios_file(path) -> dict:
    res, _blob = _validate_vbios(path)
    return res


def patch_vbios(input_path, output_path, profile: str = "v19", pure_dvid: bool = False, log=None) -> dict:
    """调用官方 patch_vbios.py 生成软件覆盖 VBIOS。

    profile:
      * v19（默认）— 双口：J5 HDMI 2.0b + J1 原生 DisplayPort 1.4a（TU106 完整 DP PHY/PLL/LEVELS）
      * v17         — 仅 J5 HDMI 2.0b（不含 J1 原生 DP 修复）
      * v16         — 仅 J5 纯单链路 DVI-D（HDMI=0，上限 1080p60 基线）
    pure_dvid=True 等价于 profile="v16"（兼容旧调用）。
    """
    if pure_dvid:
        profile = "v16"
    profile = (profile or "v19").lower()
    if profile not in VBIOS_PROFILES:
        raise ValueError(f"不支持的补丁档位：{profile}（可选 v19 / v17 / v16）")
    mod = _vendor_module("patch_vbios")
    src = Path(input_path)
    res, stock = _validate_vbios(src)
    if res["embedded"]:
        _log(
            log,
            "检测到带 NVGI/IFR 头的整卡转储：文件 {} 字节，已在偏移 0x{:X} 处定位到内嵌的 "
            "{} 字节 PCI ROM（共 {} 处相同副本），后续自动按提取出的镜像打补丁，原始文件不改动。".format(
                res["file_size"], res["offset"], res["size"], len(res["offset_list"])
            ),
            "ok",
        )
    _log(log, f"输入 VBIOS：{src}（镜像 {len(stock)} 字节，SHA256={res['sha256']}）")
    if not res["exact_stock"]:
        _log(
            log,
            "提示：该 VBIOS 摘要与参考华硕 CMP 40HX 原版不同；补丁会逐字节严格校验，"
            "只有布局完全一致才会成功，否则自动拒绝修改。",
            "warn",
        )
    try:
        patched = mod.patch_vbios(stock, profile=profile)
    except (ValueError, AssertionError, IndexError, KeyError, struct.error) as exc:
        raise ValueError(
            f"补丁拒绝修改该 VBIOS（{exc}）。\n\n"
            "可能原因：不是华硕 CMP 40HX（CG161P REV 2.00）原版 VBIOS，或已被其他工具改过。"
            "强行修改可能变砖，本工具不做绕过。"
        ) from exc
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(patched)
    out_sha = hashlib.sha256(patched).hexdigest()
    diff = sum(1 for a, b in zip(stock, patched) if a != b)
    pinfo = VBIOS_PROFILES[profile]
    stock_sha = res["sha256"]
    # v3.2.1：两种原版 ROM（90.06.67.00.06 / 90.06.67.00.04）各有自己的 V19 参考输出；
    # V17 仅 90.06.67.00.06 支持。
    if profile == "v19":
        ref_sha = V19_BY_STOCK_SHA256.get(stock_sha)
    else:
        ref_sha = pinfo["ref_sha256"] if stock_sha == EXPECTED_STOCK_SHA256 else None
    verified = bool(ref_sha and out_sha == ref_sha)
    variant = pinfo["label"] + (" · 90.06.67.00.04 变体" if stock_sha == STOCK_04_SHA256 else "")
    _log(log, f"输出：{out}（{len(patched)} 字节，改动 {diff} 字节，{variant}）")
    _log(log, f"输出 SHA256：{out_sha}")
    if verified:
        _log(log, f"校验通过：与上游 {profile.upper()} 参考摘要完全一致（原版 ROM {res.get('stock_variant') or stock_sha[:12]}）。", "ok")
    elif ref_sha:
        _log(log, f"注意：输出摘要与参考 {profile.upper()} 不一致（可能输入并非参考原版），请谨慎使用。", "warn")
    else:
        _log(log, "提示：V16 为纯 DVI-D 基线档位，作者未提供参考摘要；已通过逐字节校验生成。", "warn")
    return {
        "output": out,
        "sha256": out_sha,
        "diff": diff,
        "verified": verified,
        "variant": variant,
        "profile": profile,
        "stock_sha256": stock_sha,
        "stock_variant": res.get("stock_variant") or "",
    }


# --------------------------------------------------------------------------- #
# ② UEFI 解锁器校验 / 自动构建
# --------------------------------------------------------------------------- #
def validate_efi_file(path) -> dict:
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"文件不存在：{p}")
    data = p.read_bytes()
    if len(data) < 8192:
        raise ValueError("文件过小，不是有效的 UEFI 应用程序（.efi）。")
    if data[:2] != b"MZ":
        raise ValueError("不是 PE/COFF 格式的 .efi 文件（缺少 MZ 头）。")
    if len(data) < 0x40:
        raise ValueError("DOS 头不完整，不是有效的 PE/COFF 文件。")
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 0x70 > len(data) or data[pe_off : pe_off + 4] != b"PE\x00\x00":
        raise ValueError("缺少 PE\\0\\0 签名，不是有效的 x86-64 UEFI 应用（.efi）。")
    machine = struct.unpack_from("<H", data, pe_off + 4)[0]
    if machine != 0x8664:
        raise ValueError(
            f"不是 x86-64 UEFI 应用（PE machine=0x{machine:04X}，应为 0x8664）。"
        )
    opt = pe_off + 24
    opt_magic = struct.unpack_from("<H", data, opt)[0]
    if opt_magic != 0x20B:
        raise ValueError("不是 PE32+（64 位）UEFI 应用（OptionalHeader Magic 应为 0x20B）。")
    subsystem = struct.unpack_from("<H", data, opt + 68)[0]
    if subsystem != 10:
        raise ValueError(
            f"不是 EFI 应用子系统（Subsystem={subsystem}，应为 10 = EFI_APPLICATION）。"
        )
    lname = p.name.lower()
    if any(tag in lname for tag in ("zero", "fixture", "logcheck", "readonly")):
        raise ValueError(
            "该文件名像是 ZERO / 测试 / 只读镜像，不能用于显示解锁。"
            "请使用打完 7-Gate 补丁后编译出的 cmp40-unlock-full.efi。"
        )
    markers = {
        "gen3_policy": EFI_POLICY_MARKERS[0] in data,
        "rebar_policy": EFI_POLICY_MARKERS[1] in data,
        "gen3_cfg_reader": ESP_GEN3_CFG.encode("utf-16le") in data,
        "rebar_cfg_reader": ESP_REBAR_CFG.encode("utf-16le") in data,
    }
    policy_ok = all(markers.values())
    devid_policy = EFI_DEVID_MARKER in data
    devid_cfg_reader = ESP_DEVID_CFG.encode("utf-16le") in data
    tpc_unlock = EFI_TPC_MARKER in data
    gates7 = EFI_7GATE_DIGEST in data
    silent = b"UNLOCKED (SS0" not in data  # 静默构建会优化掉 UNLOCKED 控制台字符串
    if devid_policy and devid_cfg_reader:
        if silent:
            variant = "v3.1.5 全功能静默版"
            variant_note = "7-Gate 显示 + J5 交权 + TPC +2 SM + DEVID 切换（2070 / 2060 SUPER）+ 默认静默"
        else:
            variant = "v3.1.5 带 DEVID 版"
            variant_note = "7-Gate 显示 + TPC +2 SM + DEVID 切换（2070 / 2060 SUPER，带控制台输出）"
    elif policy_ok:
        if silent:
            variant = "v3.1.0 静默版"
            variant_note = "7-Gate 显示解锁 + J5 交权（默认静默，不含 DEVID 切换）"
        else:
            variant = "v3.0.0 旧版（7-Gate）"
            variant_note = "7-Gate 显示解锁（带控制台状态码输出，不含 DEVID 切换）"
    else:
        variant = "策略标记不完整"
        variant_note = "未检测到 GEN3.CFG / REBAR.CFG 策略读取标记，可能不是完整解锁镜像"
    return {
        "path": p,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "policy_markers": policy_ok,
        "policy": markers,
        "devid_policy": devid_policy,
        "devid_cfg_reader": devid_cfg_reader,
        "devid_capable": bool(devid_policy and devid_cfg_reader),
        "tpc_unlock": tpc_unlock,
        "gates7": gates7,
        "silent": silent,
        "allinone": bool(devid_policy and devid_cfg_reader and silent),
        "variant": variant,
        "variant_note": variant_note,
    }


def bundled_efi_path(kind: str = "allinone") -> Path | None:
    """返回随工具内置的 EFI 路径（allinone / v310 / v300）；缺失或哈希不符返回 None。"""
    meta = BUNDLED_EFIS.get(kind)
    if not meta:
        return None
    p = resource_path(meta["file"])
    try:
        if not p.is_file():
            return None
        if hashlib.sha256(p.read_bytes()).hexdigest() != meta["sha256"]:
            return None
        return p
    except OSError:
        return None


def detect_installer_kind(path) -> dict:
    """只读识别官方 40HXInstaller.exe 版本能力（v3.1.0 带 -task；v3.1.5 带 -gen3-enable/-devid-swap）。

    另识别“旧版官方安装器”（legacy：有 -gen3-enable / GEN3.CFG，但无 -devid-swap / DEVID.CFG，
    只匹配原生 1F0B）：DEVID 切换为 1F07 / 1F06 后，它的 -gen3 会报
    "No NVIDIA CMP 40HX found via nvlddmkm RM escapes"，链路停在 Gen1（1.1）。
    """
    p = Path(path).expanduser()
    if not p.is_file():
        return {"exists": False, "kind": "missing", "sha256": "", "size": 0, "devid_aware": False}
    data = p.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    has_task = b"-task" in data
    has_gen3_enable = b"-gen3-enable" in data
    has_devid_swap = b"-devid-swap" in data
    devid_cfg = b"DEVID.CFG" in data
    if has_gen3_enable and has_devid_swap:
        kind = "v3.1.5"
        note = "v3.1.5+（-gen3-enable / -devid-swap / -devid / ReBAR；无 -task）"
        devid_aware = True
    elif has_task and b"-gen3" in data:
        kind = "v3.1.0"
        note = "v3.1.0（-task / -gen3；无 DEVID 切换）"
        devid_aware = False
    elif has_gen3_enable:
        kind = "legacy"
        note = INSTALLER_LEGACY_NOTE
        devid_aware = False
    else:
        kind = "unknown"
        note = "未识别的安装器版本（仍会复制到固定目录并尝试注册任务）"
        devid_aware = False
    return {
        "exists": True,
        "kind": kind,
        "note": note,
        "sha256": sha,
        "size": len(data),
        "has_task": has_task,
        "has_gen3_enable": has_gen3_enable,
        "has_devid_swap": has_devid_swap,
        "devid_cfg": devid_cfg,
        "devid_aware": bool(devid_aware and devid_cfg),
    }


def installer_devid_problem(kind: dict | None, live_dev: str | None) -> str | None:
    """DEVID 切换后的 1F07 / 1F06 只能由支持 DEVID 的安装器（v3.1.5）重训 Gen3；否则返回原因。"""
    dev = (live_dev or "").lower()
    if dev not in ("1f07", "1f06"):
        return None
    if (kind or {}).get("devid_aware"):
        return None
    note = (kind or {}).get("note") or "未识别版本"
    return (
        f"40HXInstaller.exe 是“{note}”，只匹配原生 1F0B；DEVID 切换（dev_{dev}，RTX 2070 / 2060 SUPER 模式）后 "
        "-gen3 会报 “No NVIDIA CMP 40HX found via nvlddmkm RM escapes”，PCIe 链路停在 Gen1（GPU-Z 显示 1.1）。"
        "请改用支持 DEVID 的官方安装器（v3.1.5 及以上；本工具已内置 v3.2.1，"
        "清空“1 · 一键运行”页“常用调优”区的安装器栏并重新“应用 Gen3 优化”即可自动部署内置版）。"
    )


def bundled_installer_path() -> Path | None:
    """返回随工具内置的 v3.1.5 官方 40HXInstaller.exe；缺失、大小/哈希不符或版本不符返回 None。"""
    meta = BUNDLED_INSTALLERS["v315"]
    p = resource_path(meta["file"])
    try:
        if not p.is_file() or p.stat().st_size != meta["size"]:
            return None
        if hashlib.sha256(p.read_bytes()).hexdigest() != meta["sha256"]:
            return None
        info = detect_installer_kind(p)
        if info.get("kind") != meta["kind"] or not info.get("devid_aware"):
            return None
        return p
    except OSError:
        return None


def bundled_installer_info() -> dict:
    """内置 40HXInstaller.exe 的状态（供 UI / 只读报告使用）。"""
    meta = BUNDLED_INSTALLERS["v315"]
    p = bundled_installer_path()
    if p is None:
        raw = resource_path(meta["file"])
        info = detect_installer_kind(raw)
        info.update(
            {
                "exists": False,
                "path": str(raw),
                "bundled": True,
                "label": meta["label"],
                "note": "内置 v3.1.5 官方安装器缺失、版本不符或 SHA256 校验失败",
            }
        )
        return info
    info = detect_installer_kind(p)
    info.update({"path": str(p), "bundled": True, "label": meta["label"]})
    return info


def deployed_installer_info() -> dict:
    """固定运行组件 C:\\ProgramData\\CMP40HX-Unlock\\Agent\\40HXInstaller.exe 的版本识别。"""
    return detect_installer_kind(INSTALLER_AGENT_DIR / "40HXInstaller.exe")


def read_gen3_status() -> dict:
    """只读解析 C:\\ProgramData\\40HXUnlock\\gen3_status.txt（Gen3 任务 / -gen3 每次运行后重写）。"""
    p = GEN3_STATUS_PATH
    empty = {"exists": False, "path": str(p), "state": "missing", "last_line": "", "text": "", "mtime": 0.0, "reached_gen": 0}
    try:
        if not p.is_file():
            return empty
        st = p.stat()
        text = p.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        return {**empty, "exists": None, "state": "error", "last_line": str(exc)}
    lines = [
        ln.strip()
        for ln in text.splitlines()
        if ln.strip() and not ln.strip().startswith("====")
    ]
    last = lines[-1] if lines else ""
    up = last.upper()
    if up.startswith("SUCCESS"):
        state = "success"
    elif up.startswith("FAILED"):
        state = "failed"
    elif not last:
        state = "empty"
    else:
        state = "other"
    m = re.search(r"reached PCIe Gen(\d)", last, re.IGNORECASE)
    reached_gen = int(m.group(1)) if m else 0
    return {
        "exists": True,
        "path": str(p),
        "state": state,
        "last_line": last,
        "text": text,
        "mtime": st.st_mtime,
        "reached_gen": reached_gen,
    }


def _find_bash() -> str | None:
    exe = shutil.which("bash")
    if exe:
        return exe
    for cand in (
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
        r"C:\Program Files (x86)\Git\bin\bash.exe",
    ):
        if Path(cand).is_file():
            return cand
    return None


def _find_cargo() -> str | None:
    exe = shutil.which("cargo")
    if exe:
        return exe
    cand = Path.home() / ".cargo" / "bin" / "cargo.exe"
    if cand.is_file():
        return str(cand)
    return None


def _detect_upstream_version(src: Path) -> str:
    """从 windows/efi-rust/Cargo.toml 的 [workspace.package].version 判断上游版本。"""
    cargo = src / "windows" / "efi-rust" / "Cargo.toml"
    try:
        text = cargo.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return "unknown"
    m = re.search(r'\[workspace\.package\][\s\S]*?\bversion\s*=\s*"([^"]+)"', text)
    return m.group(1).strip() if m else "unknown"


def _read_text_safe(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _git_apply_patch(src: Path, patch_file: Path, log=None) -> None:
    git = shutil.which("git") or "git"
    chk = subprocess.run(
        [git, "-C", str(src), "apply", "--check", str(patch_file)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=CREATE_NO_WINDOW,
    )
    if chk.returncode != 0:
        raise RuntimeError(
            f"补丁无法应用到该源码：{patch_file.name}\n" + decode_bytes(chk.stdout)
        )
    ap = subprocess.run(
        [git, "-C", str(src), "apply", str(patch_file)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=CREATE_NO_WINDOW,
    )
    if ap.returncode != 0:
        raise RuntimeError(f"git apply 失败（{patch_file.name}）：\n" + decode_bytes(ap.stdout))
    _log(log, f"已应用补丁：{patch_file.name}", "ok")


def _run_bash_build(build_sh: Path, script_to_run: Path, efi_rust: Path, cargo: str,
                    bash: str, py: str, log=None) -> None:
    env = os.environ.copy()
    env["PATH"] = str(Path(cargo).parent) + os.pathsep + env.get("PATH", "")
    env["PYTHON"] = py
    _log(
        log,
        f"开始编译（bash: {bash}, cargo: {cargo}, python: {py}, 脚本: {script_to_run.name}）……这可能需要几分钟。",
    )
    proc = subprocess.Popen(
        [bash, script_to_run.name],
        cwd=str(efi_rust),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=CREATE_NO_WINDOW,
    )
    assert proc.stdout is not None
    for raw in iter(proc.stdout.readline, b""):
        line = decode_bytes(raw).rstrip()
        if line:
            _log(log, line, "out")
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"cargo 构建失败（退出码 {rc}）。请查看上方编译日志定位原因。")


def build_efi_from_source(src_dir, log=None) -> Path:
    """对上游 Cyridd/cmpunlocker 源码打 7-Gate 补丁并编译 cmp40-unlock-full.efi。

    支持上游源码版本：
      * v3.1.0：依次应用 0001 资产暂存容错 / 0002 静默控制台特性 / 0003 7-Gate+J5 交权补丁，
        并以 `--features unlock,silent-console` 构建**默认静默**的显示解锁 EFI（无屏幕滚动输出）；
      * v3.0.0：应用旧版 7-Gate 补丁后按原脚本构建（会打印 CMPUNLOCKER 状态）。

    需要用户自行准备：Rust 工具链 + x86_64-unknown-uefi target、Git Bash、Python 3、
    以及上游要求放在 windows/tools/unlock40x/ 下的 5 个固件资产（本工具不附带任何
    NVIDIA 二进制文件）。
    """
    src = Path(src_dir).expanduser().resolve()
    efi_rust = src / "windows" / "efi-rust"
    build_sh = efi_rust / "build_installer_efi.sh"
    if not build_sh.is_file():
        raise RuntimeError(
            f"源码目录不正确：未找到 {build_sh}\n"
            "请选择 Cyridd/cmpunlocker（v3.0.0 / commit 00051c8，或 v3.1.0 tag）的检出目录。"
        )
    assets = src / "windows" / "tools" / "unlock40x"
    required = [
        "v67_payload.bin",
        "booter_ucode_prod.bin",
        "gsp_rm_boot_dbg.bin",
        "fwsec_40hx_prod.bin",
        "bl_gsp_tu102.bin",
    ]
    missing = [n for n in required if not (assets / n).is_file()]
    if missing:
        raise RuntimeError(
            "缺少上游构建所需的固件资产（本工具与仓库均不附带 NVIDIA 二进制文件）：\n  "
            + "\n  ".join(missing)
            + f"\n请按 {UPSTREAM_URL} 的 windows/README.md 准备到：\n  {assets}\n"
            "准备好后重新点击“打补丁并构建 EFI”。"
        )
    bash = _find_bash()
    if not bash:
        raise RuntimeError("未找到 bash。自动构建需要安装 Git for Windows（提供 Git Bash）。")
    cargo = _find_cargo()
    if not cargo:
        raise RuntimeError(
            "未找到 cargo。自动构建需要安装 Rust 工具链（https://rustup.rs）并执行："
            "rustup target add x86_64-unknown-uefi"
        )
    py = os.environ.get("CMP40HX_PYTHON") or shutil.which("python") or shutil.which("python3")
    if not py:
        raise RuntimeError(
            "未找到 Python 3。上游构建脚本的资产校验需要 Python 3，请安装并确保 python 在 PATH 中。"
        )

    version = _detect_upstream_version(src)
    if not (version.startswith("3.0") or version.startswith("3.1")):
        raise RuntimeError(
            f"不支持的 cmpunlocker 源码版本：{version or 'unknown'}（本工具支持 v3.0.0 与 v3.1.0）。"
        )
    _log(log, f"检测到 cmpunlocker 源码版本：v{version}")

    v31 = version.startswith("3.1")
    if v31:
        # 0001：Windows 受限令牌下 prepare_assets 的临时目录 DACL 兼容（不改变任何镜像字节）。
        prep = efi_rust / "app" / "prepare_assets.py"
        if "assets-staging-" not in _read_text_safe(prep):
            _git_apply_patch(src, vendor_dir() / "cmpunlocker-v3.1.0-0001-asset-staging.patch", log)
        else:
            _log(log, "源码已含 0001 资产暂存补丁，跳过。")
        # 0002：silent-console 特性（控制台输出从启动即关闭 + 保留安装器策略探测标记）。
        app_cargo = efi_rust / "app" / "Cargo.toml"
        console_rs = efi_rust / "app" / "src" / "console.rs"
        if not ("silent-console" in _read_text_safe(app_cargo) and "GEN3_POLICY_MARKER" in _read_text_safe(console_rs)):
            _git_apply_patch(src, vendor_dir() / "cmpunlocker-v3.1.0-0002-silent-console.patch", log)
        else:
            _log(log, "源码已含 0002 静默控制台补丁，跳过。")
        # 0003：新版 7-Gate 显示解锁（PDISP / DispPLL / 66-write UPHY）+ J5 GPIO/AUX0/I2C3 交权。
        app_gen3 = efi_rust / "app" / "src" / "gen3.rs"
        core_gen3 = efi_rust / "core" / "src" / "gen3.rs"
        core_txt = _read_text_safe(core_gen3)
        app_txt = _read_text_safe(app_gen3)
        if "run_display_probe" in core_txt:
            if "0x0000_d740" not in app_txt:
                raise RuntimeError(
                    "检测到旧版 7-Gate 补丁（缺少 J5 GPIO/AUX0/I2C3 显示交权），"
                    "v3.1.0 请使用干净的源码检出后重新点击“打补丁并构建 EFI”。"
                )
            _log(log, "源码已含 v3.1.0 7-Gate 显示解锁补丁（含 J5 交权），跳过 0003。")
        else:
            _git_apply_patch(src, vendor_dir() / "cmpunlocker-v3.1.0-0003-display-7gate.patch", log)

        # 用临时脚本在原构建命令基础上追加 silent-console 特性（其余 remap 参数保持上游原样）。
        script_text = decode_bytes(build_sh.read_bytes())
        tmp_script = None
        if "silent-console" not in script_text:
            new_text, n = re.subn(
                r"--features\s+unlock\b", "--features unlock,silent-console", script_text
            )
            if n == 0:
                raise RuntimeError(
                    "无法在 build_installer_efi.sh 中定位 `--features unlock`，无法启用静默控制台构建。"
                )
            tmp_script = efi_rust / "build_installer_efi_silent.sh"
            tmp_script.write_text(new_text, encoding="utf-8", newline="\n")
            _log(log, "已生成临时构建脚本 build_installer_efi_silent.sh（追加 --features unlock,silent-console）。")
        run_script = tmp_script or build_sh
        try:
            _run_bash_build(build_sh, run_script, efi_rust, cargo, bash, py, log)
        finally:
            if tmp_script is not None:
                with contextlib.suppress(OSError):
                    tmp_script.unlink()
    else:
        patch_file = vendor_dir() / "cmpunlocker-v3.0.0-pdisp-7gate.patch"
        core_gen3 = efi_rust / "core" / "src" / "gen3.rs"
        already = core_gen3.is_file() and "run_display_probe" in _read_text_safe(core_gen3)
        if already:
            _log(log, "源码中已检测到 7-Gate 显示解锁补丁（run_display_probe），跳过 git apply。")
        else:
            _log(log, f"检查补丁是否可应用：{patch_file.name}")
            _git_apply_patch(src, patch_file, log)
        _run_bash_build(build_sh, build_sh, efi_rust, cargo, bash, py, log)

    out = efi_rust / "target" / "x86_64-unknown-uefi" / "release" / "cmp40-unlock-full.efi"
    if not out.is_file():
        raise RuntimeError(f"构建结束但未找到输出文件：{out}")
    info = validate_efi_file(out)
    _log(
        log,
        f"构建产物校验通过：{info['size']} 字节，SHA256={info['sha256']}，"
        f"GEN3/REBAR 策略探测标记={'含' if info['policy_markers'] else '缺失'}",
        "ok",
    )
    if v31:
        _log(
            log,
            "v3.1.0 静默显示解锁 EFI 构建成功（默认无屏幕输出；文件日志仍写入 \\EFI\\40HX\\LOGS）。"
            "不同工具链/路径映射会导致摘要与社区包略有差异，属正常。",
            "ok",
        )
    _log(log, f"构建成功：{out}", "ok")
    return out


# --------------------------------------------------------------------------- #
# ③ 注册表覆盖（官方 PowerShell 脚本）
# --------------------------------------------------------------------------- #
def _run_ps1(script: Path, extra: list[str], timeout: int = 300) -> tuple[int, str]:
    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        *extra,
    ]
    p = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )
    return p.returncode, decode_bytes(p.stdout)


def _backup_display_keys(keys: list[dict], log=None) -> list[Path]:
    """导出全部候选显示类键（1F0B / 1F07 / 1F06），并写批次清单供回滚精确还原。"""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    files: list[Path] = []
    for key in keys:
        index = key["index"]
        out = BACKUP_DIR / f"display-class-{index}-{stamp}.reg"
        p = subprocess.run(
            ["reg.exe", "export", f"HKLM\\{CLASS_ROOT}\\{index}", str(out), "/y"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
        )
        if p.returncode != 0 or not out.is_file():
            raise RuntimeError(
                f"导出注册表备份失败（键 {index}）：" + decode_bytes(p.stdout)
            )
        files.append(out)
    manifest = BACKUP_DIR / "last-apply.json"
    manifest.write_text(
        json.dumps(
            {
                "time": stamp,
                "indices": [k["index"] for k in keys],
                "files": [str(f) for f in files],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    _log(log, f"已导出写入前注册表备份（{len(files)} 个候选键）：{', '.join(k['index'] for k in keys)}", "ok")
    return files


def backup_display_reg_key(index: str) -> Path:
    """兼容旧调用：导出单个显示类键备份。"""
    return _backup_display_keys([{"index": index}])[0]


def apply_registry(vbios_path, log=None, force_j5: bool = False) -> str:
    require_admin()
    vb = Path(vbios_path)
    if not vb.is_file():
        raise RuntimeError(f"找不到补丁后的 VBIOS：{vb}（请先完成第 ② 步）")
    try:
        vin = validate_vbios_file(vb)
    except ValueError as exc:
        raise RuntimeError(f"待写入的 VBIOS 镜像校验失败：{exc}")
    _log(log, f"待写入 VBIOS：{vb.name}（{vin['size']} 字节，SHA256={vin['sha256'][:16]}…）")
    env = detect_env()
    keys = env["cmp_display_keys"]
    if not keys:
        raise RuntimeError(
            "未在注册表中找到匹配 CMP 40HX 的显示类键（VEN_10DE&DEV_1F0B / 1F07 / 1F06）。\n"
            "请确认：1) NVIDIA 驱动（官方或魔改）已安装；2) CMP 40HX 已被系统正常识别（设备管理器可见）。"
            "若已开启 2070 模式，请先重启进入系统让设备 ID 变为 1F07 / 1F06 并装好对应驱动。"
        )
    key = _pick_cmp_key(env)
    _log(
        log,
        f"候选显示类键 {len(keys)} 个："
        + "、".join(f"{k['index']}(dev_{k.get('dev') or '?'}{' 在位' if k.get('live') else ''})" for k in keys)
        + f"；首选 {key['index']}",
    )
    _backup_display_keys(keys, log=log)
    args = ["-VbiosPath", str(vb), "-DevId", "auto"]
    if force_j5:
        args.append("-ForceConnectJ5")
        _log(log, "已启用强制连接 J5：将额外写入 DevicesConnected=0x100（DDC/EDID 读不到时的降级出图路径）。", "warn")
    rc, text = _run_ps1(vendor_dir() / "apply_registry_overrides.ps1", args)
    _emit_lines(text, log)
    if rc != 0:
        raise RuntimeError(f"apply_registry_overrides.ps1 执行失败（退出码 {rc}），详见日志。")
    _log(
        log,
        "注册表覆盖写入完成（vbios + 17 个 RM 键，含 RMPcieLinkSpeed=0x5，自动匹配当前 1F0B / 1F07 / 1F06 设备）"
        + ("（含 DevicesConnected=0x100）" if force_j5 else "") + "。",
        "ok",
    )
    return text


def _latest_display_backups() -> list[Path]:
    """返回最近一次应用前自动导出的备份文件列表（优先批次清单）。"""
    manifest = BACKUP_DIR / "last-apply.json"
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            files = [Path(x) for x in data.get("files", []) if Path(x).is_file()]
            if files:
                return files
        except Exception:
            pass
    try:
        cands = sorted(BACKUP_DIR.glob("display-class-*.reg"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return []
    if not cands:
        return []
    stamp = "-".join(cands[-1].stem.split("-")[-2:])
    group = [p for p in cands if p.stem.endswith(stamp)]
    return group or [cands[-1]]


def rollback_registry(log=None) -> str:
    """移除实验性注册表键，并用写入前自动备份还原原始值（含 vbios 等）。

    官方风格脚本只做“删除”会丢失原厂 vbios；本工具先导出全部候选键备份，
    回滚时对备份批次逐个 reg import 还原精确原始值。
    """
    require_admin()
    rc, text = _run_ps1(vendor_dir() / "rollback_registry_overrides.ps1", [])
    _emit_lines(text, log)
    if rc != 0:
        raise RuntimeError(f"rollback_registry_overrides.ps1 执行失败（退出码 {rc}），详见日志。")
    baks = _latest_display_backups()
    if baks:
        for bak in baks:
            _log(log, f"找到写入前备份：{bak.name}，正在用 reg import 还原……")
            p = subprocess.run(
                ["reg.exe", "import", str(bak)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
            )
            out = decode_bytes(p.stdout)
            _emit_lines(out, log)
            if p.returncode != 0:
                raise RuntimeError(
                    f"实验性注册表键已移除，但用备份还原原始值失败（reg import 退出码 {p.returncode}）：{bak}\n"
                    "请手动执行：reg import \"" + str(bak) + "\""
                )
        _log(log, f"已按写入前备份还原原始注册表值（{len(baks)} 个键，vbios / RMI2cValidatedPortMask 等）。", "ok")
        with contextlib.suppress(OSError):
            (BACKUP_DIR / "last-apply.json").rename(BACKUP_DIR / f"last-apply-{time.strftime('%Y%m%d-%H%M%S')}.json.restored")
    else:
        _log(log, "未找到写入前自动备份（可能不是通过本工具写入的）；仅移除了实验性键，原有 vbios 无法还原。", "warn")
    _log(log, "注册表已回滚。", "ok")
    return text


# --------------------------------------------------------------------------- #
# ④ ESP 部署与 UEFI 启动项
# --------------------------------------------------------------------------- #
def _logical_drive_letters() -> str:
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    return "".join(chr(65 + i) for i in range(26) if mask & (1 << i))


def _find_mounted_esp() -> str | None:
    for letter in _logical_drive_letters():
        root = Path(f"{letter}:\\")
        try:
            if (root / "EFI" / "Microsoft" / "Boot" / "bootmgfw.efi").is_file():
                return letter
        except OSError:
            continue
    return None


def _free_drive_letter() -> str:
    used = set(_logical_drive_letters())
    for letter in "ZYXWVUTSRQPONMLKJIHGFED":
        if letter not in used:
            return letter
    raise RuntimeError("没有可用的盘符用于临时挂载 ESP。")


@contextlib.contextmanager
def _esp_mounted(log=None):
    """上下文管理器：返回已挂载 ESP 的盘符字母；退出时仅卸载自己临时挂载的盘符。"""
    mounted = _find_mounted_esp()
    if mounted:
        letter = mounted
        own_mount = False
        _log(log, f"检测到已挂载的 ESP：{letter}:，直接使用。")
    else:
        letter = _free_drive_letter()
        own_mount = True
        p = subprocess.run(
            ["mountvol", f"{letter}:", "/S"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
        )
        if p.returncode != 0 or not Path(f"{letter}:\\").is_dir():
            raise RuntimeError(
                "挂载 EFI 系统分区（ESP）失败：" + decode_bytes(p.stdout).strip()
                + "\n请确认以管理员身份运行，且系统为 UEFI/GPT 启动。"
            )
        _log(log, f"已临时挂载 ESP 到 {letter}:")
    try:
        yield letter
    finally:
        if own_mount:
            subprocess.run(
                ["mountvol", f"{letter}:", "/D"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
            )


def deploy_efi(efi_path, log=None) -> str:
    """部署 EFI 到 ESP：先写同目录暂存文件并回读校验，再备份旧文件后原子替换。"""
    require_admin()
    info = validate_efi_file(efi_path)
    data = Path(efi_path).read_bytes()
    if hashlib.sha256(data).hexdigest() != info["sha256"]:
        raise RuntimeError("读取 EFI 源文件时内容发生变化，请重新选择。")
    with _esp_mounted(log) as letter:
        target_dir = Path(f"{letter}:\\EFI\\40HX-DIAG")
        target_dir.mkdir(parents=True, exist_ok=True)
        dst = target_dir / "40HX-DISP.EFI"
        stage = target_dir / f".40HX-DISP.stage-{os.getpid()}-{int(time.time())}"
        try:
            with open(stage, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            if hashlib.sha256(stage.read_bytes()).hexdigest() != info["sha256"]:
                raise RuntimeError("EFI 暂存文件回读 SHA256 不一致，未替换原文件（请检查 ESP 空间/磁盘）。")
            if dst.exists():
                bak = target_dir / ("40HX-DISP.EFI.bak-" + time.strftime("%Y%m%d-%H%M%S"))
                shutil.copyfile(dst, bak)
                _log(log, f"已备份旧 EFI 到 {bak}")
            os.replace(stage, dst)
        finally:
            if stage.exists():
                with contextlib.suppress(OSError):
                    stage.unlink()
        if hashlib.sha256(dst.read_bytes()).hexdigest() != info["sha256"]:
            raise RuntimeError("写入 ESP 后 SHA256 校验不一致，请检查 ESP 剩余空间或磁盘状态。")
        _log(
            log,
            f"已部署 EFI 到 ESP：{ESP_EFI_PATH}（{info['size']} 字节，SHA256 一致，{info.get('variant', '')}"
            + ("，含 DEVID 策略读取" if info.get("devid_capable") else "")
            + "；暂存校验 + 原子替换）",
            "ok",
        )
        return ESP_EFI_PATH


def _call_boot_helper(argv: list[str], log=None) -> tuple[int, str]:
    """以受控方式调用官方 uefi_boot_helper.main()，捕获其标准输出与异常。"""
    require_admin()
    helper = _vendor_module("uefi_boot_helper")
    old_argv = list(sys.argv)
    sys.argv = ["uefi_boot_helper.py", *argv]
    buf = io.StringIO()
    rc = 0
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try:
                helper.main()
            except SystemExit as exc:
                rc = exc.code if isinstance(exc.code, int) else 1
            except Exception as exc:  # ctypes / 权限 / 运行时错误
                rc = 1
                print(f"{type(exc).__name__}: {exc}", file=buf)
    finally:
        sys.argv = old_argv
    text = buf.getvalue()
    _emit_lines(text, log)
    if rc != 0:
        raise RuntimeError("UEFI 启动项操作失败：" + (text.strip() or f"退出码 {rc}"))
    return rc, text


def boot_status(log=None) -> str:
    _, text = _call_boot_helper(["--status"], log)
    return text


def arm_oneshot(log=None, efi_path: str = ESP_EFI_PATH, desc: str = ESP_DESC) -> str:
    _, text = _call_boot_helper(["--arm-oneshot", efi_path, desc], log)
    return text


def install_daily(log=None, efi_path: str = ESP_EFI_PATH, desc: str = ESP_DESC) -> str:
    _, text = _call_boot_helper(["--install-daily", efi_path, desc], log)
    return text


def cancel_next(log=None) -> str:
    _, text = _call_boot_helper(["--cancel-next"], log)
    return text


def remove_daily(log=None) -> str:
    """从 BootOrder 移除并删除本工具创建的日常解锁启动项（不动 Windows Boot Manager）。"""
    _, text = _call_boot_helper(["--remove-daily"], log)
    return text


def remove_deployed_efi(log=None) -> str:
    """删除部署到 ESP 的 \\EFI\\40HX-DIAG 目录（保留 \\EFI\\40HX\\LOGS 解锁日志）。"""
    require_admin()
    with _esp_mounted(log) as letter:
        target = Path(f"{letter}:\\EFI\\40HX-DIAG")
        if target.is_dir():
            shutil.rmtree(target)
            _log(log, f"已删除 ESP 上的 {ESP_EFI_PATH.rsplit(chr(92), 1)[0]} 目录（含 40HX-DISP.EFI 及其 .bak 备份）。", "ok")
        else:
            _log(log, "ESP 上没有 \\EFI\\40HX-DIAG 目录，无需删除。")
    return "removed"


# --------------------------------------------------------------------------- #
# ④b ESP 策略文件与 Windows 侧 PCIe Gen3 / 电源优化
# --------------------------------------------------------------------------- #
def parse_gen3_cfg(data: bytes | None) -> str:
    """解析 \\EFI\\40HX\\GEN3.CFG：enabled / disabled / invalid / missing。"""
    if data is None:
        return "missing"
    if data == GEN3_CFG_ENABLE:
        return "enabled"
    if data == GEN3_CFG_DISABLE:
        return "disabled"
    return "invalid"


def parse_rebar_cfg(data: bytes | None) -> str:
    """解析 \\EFI\\40HX\\REBAR.CFG：enabled / disabled / invalid / missing。"""
    if data is None:
        return "missing"
    if data == REBAR_CFG_ENABLE:
        return "enabled"
    if data == REBAR_CFG_DISABLE:
        return "disabled"
    return "invalid"


def parse_devid_cfg(data: bytes | None) -> str:
    """解析 \\EFI\\40HX\\DEVID.CFG：enabled（2070/2060S 模式）/ disabled / invalid / missing。"""
    if data is None:
        return "missing"
    if data == DEVID_CFG_ENABLE:
        return "enabled"
    if data == DEVID_CFG_DISABLE:
        return "disabled"
    return "invalid"


def read_esp_policy_files(log=None) -> dict:
    """只读读取 ESP 上 EFI 使用的 GEN3.CFG / REBAR.CFG / DEVID.CFG（需管理员挂载 ESP）。"""
    require_admin()
    with _esp_mounted(log) as letter:
        out: dict = {}
        for key, rel, parser in (
            ("gen3_cfg", ESP_GEN3_CFG, parse_gen3_cfg),
            ("rebar_cfg", ESP_REBAR_CFG, parse_rebar_cfg),
            ("devid_cfg", ESP_DEVID_CFG, parse_devid_cfg),
        ):
            p = Path(f"{letter}:{rel}")
            if p.is_file():
                raw = p.read_bytes()
                out[key] = {
                    "exists": True,
                    "state": parser(raw),
                    "raw_b64": base64.b64encode(raw).decode("ascii"),
                }
            else:
                out[key] = {"exists": False, "state": "missing", "raw_b64": None}
    return out


def write_esp_policy_files(gen3_enabled: bool = True, rebar_enabled: bool = False,
                           devid_swap: bool | None = None, log=None) -> dict:
    """写入 ESP 上 EFI 读取的 GEN3.CFG / REBAR.CFG（及可选 DEVID.CFG），逐字节回读校验。

    devid_swap 为 None 时不修改 DEVID.CFG（仅回读其当前状态）。
    """
    require_admin()
    contents = {
        "gen3_cfg": (ESP_GEN3_CFG, parse_gen3_cfg, GEN3_CFG_ENABLE if gen3_enabled else GEN3_CFG_DISABLE),
        "rebar_cfg": (ESP_REBAR_CFG, parse_rebar_cfg, REBAR_CFG_ENABLE if rebar_enabled else REBAR_CFG_DISABLE),
    }
    if devid_swap is not None:
        contents["devid_cfg"] = (
            ESP_DEVID_CFG,
            parse_devid_cfg,
            DEVID_CFG_ENABLE if devid_swap else DEVID_CFG_DISABLE,
        )
    out: dict = {}
    with _esp_mounted(log) as letter:
        dir_path = Path(f"{letter}:\\EFI\\40HX")
        dir_path.mkdir(parents=True, exist_ok=True)
        for key, (rel, parser, blob) in contents.items():
            p = Path(f"{letter}:{rel}")
            p.write_bytes(blob)
            got = p.read_bytes()
            if got != blob:
                raise RuntimeError(f"写入 {rel} 后回读内容不一致。")
            out[key] = {
                "exists": True,
                "state": parser(got),
                "raw_b64": base64.b64encode(blob).decode("ascii"),
            }
            _log(log, f"已写入 ESP 策略文件 {rel} = {blob.decode('ascii').strip()}", "ok")
        if "devid_cfg" not in out:
            p = Path(f"{letter}:{ESP_DEVID_CFG}")
            if p.is_file():
                raw = p.read_bytes()
                out["devid_cfg"] = {
                    "exists": True,
                    "state": parse_devid_cfg(raw),
                    "raw_b64": base64.b64encode(raw).decode("ascii"),
                }
            else:
                out["devid_cfg"] = {"exists": False, "state": "missing", "raw_b64": None}
    return out


def set_devid_swap(enabled: bool, log=None) -> dict:
    """仅写入/清除 ESP 的 \\EFI\\40HX\\DEVID.CFG 并回读校验（不触碰 GEN3/REBAR/注册表）。"""
    require_admin()
    blob = DEVID_CFG_ENABLE if enabled else DEVID_CFG_DISABLE
    with _esp_mounted(log) as letter:
        dir_path = Path(f"{letter}:\\EFI\\40HX")
        dir_path.mkdir(parents=True, exist_ok=True)
        p = Path(f"{letter}:{ESP_DEVID_CFG}")
        p.write_bytes(blob)
        got = p.read_bytes()
        if got != blob:
            raise RuntimeError(f"写入 {ESP_DEVID_CFG} 后回读内容不一致。")
        state = parse_devid_cfg(got)
    _log(
        log,
        f"DEVID 切换已{'开启（RTX 2070 / 2060 SUPER 模式：36 SM→1F07，34 SM→1F06）' if enabled else '关闭（恢复原生 1F0B）'}"
        f"：{ESP_DEVID_CFG} = {blob.decode('ascii').strip()}",
        "ok",
    )
    return {"exists": True, "state": state, "enabled": bool(enabled)}


def recover_native_mode(log=None) -> dict:
    """紧急恢复原生 1F0B：仅改 ESP 策略（GEN3.CFG=1、REBAR.CFG=0、DEVID.CFG=0）。

    不写注册表、不依赖显卡驱动（nvlddmkm 未运行、设备处于错误 28 时也能执行）；
    重启后解锁 EFI 按原生 1F0B 启动，原 1F0B 驱动即可重新接管显卡。
    """
    require_admin()
    esp = write_esp_policy_files(True, False, devid_swap=False, log=log)
    res = {
        "ok": True,
        "esp": esp,
        "gen3_cfg": (esp.get("gen3_cfg") or {}).get("state", "unknown"),
        "rebar_cfg": (esp.get("rebar_cfg") or {}).get("state", "unknown"),
        "devid_cfg": (esp.get("devid_cfg") or {}).get("state", "unknown"),
    }
    _log(
        log,
        "已写入恢复原生 1F0B 策略：GEN3.CFG=1 · REBAR.CFG=0 · DEVID.CFG=0（重启后设备恢复 1F0B，需对应 1F0B 驱动）",
        "ok",
    )
    return res


def _gen3_backup_path() -> Path | None:
    """返回最早一份 Gen3/电源环境备份（首次应用前的原始状态）。"""
    try:
        cands = sorted(BACKUP_DIR.glob("gen3-env-*.json"), key=lambda p: p.name)
    except OSError:
        return None
    return cands[0] if cands else None


def _capture_gen3_backup(key: dict | None, esp: dict | None) -> dict:
    key_index = key["index"] if key else None
    rm_link = _reg_query(f"{CLASS_ROOT}\\{key_index}", "RMPcieLinkSpeed") if key_index else None
    hb = _reg_query(POWER_KEY, "HiberbootEnabled")
    env = detect_env()
    # 记录全部 CMP 候选键的 RMPcieLinkSpeed 原值（DEVID 切换 / 多键并存时都要还原）
    all_links = []
    for k in env.get("cmp_display_keys") or []:
        if not k.get("cmp"):
            continue
        all_links.append(
            {
                "index": k["index"],
                "dev": k.get("dev"),
                "rm_link": k.get("rm_link"),
                "rm_link_present": k.get("rm_link") is not None,
            }
        )
    esp_bak = None
    if esp is not None:
        esp_bak = {k: v.get("raw_b64") for k, v in esp.items()}
    return {
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "key_index": key_index,
        "rm_link_present": rm_link is not None,
        "rm_link": rm_link,
        "all_links": all_links,
        "hiberboot": hb,
        "scheme": env.get("power_plan"),
        "aspm": env.get("aspm"),
        "esp": esp_bak,
    }


def _sync_linkspeed_keys(env: dict | None = None, log=None, value: int = GEN3_LINK_SPEED_DWORD) -> list[dict]:
    """把 RMPcieLinkSpeed 写入所有匹配 CMP 40HX 的显示类候选键（1F0B / 1F07 / 1F06）。

    仅写 cmp=True 的键（非 1F0B 需带 SUBSYS_88041043 或 CMP 40HX 描述），
    缺失或值不等于 value 时写入并回读。返回每个键的处理记录。
    """
    env = env or detect_env()
    out: list[dict] = []
    for k in env.get("cmp_display_keys") or []:
        if not k.get("cmp") or not k.get("index"):
            continue
        idx = k["index"]
        before = _reg_query(f"{CLASS_ROOT}\\{idx}", "RMPcieLinkSpeed")
        written = False
        if before != value:
            _set_reg_dword(f"{CLASS_ROOT}\\{idx}", "RMPcieLinkSpeed", value)
            written = True
        after = _reg_query(f"{CLASS_ROOT}\\{idx}", "RMPcieLinkSpeed")
        out.append(
            {
                "index": idx,
                "dev": k.get("dev"),
                "before": before,
                "after": after,
                "written": written,
                "ok": after == value,
            }
        )
        if written:
            _log(
                log,
                f"已同步 RMPcieLinkSpeed=0x{value:X} 到候选键 {idx}（dev_{k.get('dev') or '?'}，"
                f"原值 {before!r}）",
                "ok" if after == value else "err",
            )
    if out:
        _log(
            log,
            "CMP 候选键 RMPcieLinkSpeed 回读："
            + "，".join(
                f"{x['index']}(dev_{x['dev'] or '?'})="
                + (f"0x{int(x['after']):X}" if isinstance(x["after"], int) else str(x["after"]))
                for x in out
            ),
        )
    return out


def _clear_linkspeed_keys(env: dict | None = None, log=None) -> list[dict]:
    """Gen2-only 模式：移除所有 CMP 候选键上安装器写入的 RMPcieLinkSpeed=0x5。

    对齐上游 v3.2.1 `-gen2-enable` 的行为（删除安装器管理的 0x5，不改其它值）。
    """
    env = env or detect_env()
    out: list[dict] = []
    for k in env.get("cmp_display_keys") or []:
        if not k.get("cmp") or not k.get("index"):
            continue
        idx = k["index"]
        before = _reg_query(f"{CLASS_ROOT}\\{idx}", "RMPcieLinkSpeed")
        removed = False
        if before == GEN3_LINK_SPEED_DWORD:
            _delete_reg_value(f"{CLASS_ROOT}\\{idx}", "RMPcieLinkSpeed")
            removed = True
        after = _reg_query(f"{CLASS_ROOT}\\{idx}", "RMPcieLinkSpeed")
        out.append(
            {
                "index": idx,
                "dev": k.get("dev"),
                "before": before,
                "after": after,
                "removed": removed,
                "ok": after != GEN3_LINK_SPEED_DWORD,
            }
        )
        if removed:
            _log(log, f"仅 Gen2 模式：已移除候选键 {idx} 的 RMPcieLinkSpeed=0x5（原值 {before!r}）", "ok")
    if out:
        _log(
            log,
            "CMP 候选键 RMPcieLinkSpeed 回读："
            + "，".join(
                f"{x['index']}(dev_{x['dev'] or '?'})="
                + (f"0x{int(x['after']):X}" if isinstance(x["after"], int) else str(x["after"]))
                for x in out
            ),
        )
    return out


PCIE_PAUSED_KEY = r"SOFTWARE\CMP40HX\PCIePaused"
PCIE_SLOT_RE = re.compile(r"^[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[01][0-9a-fA-F][.]0$")


def pcie_pauses() -> list[dict]:
    """读取 v3.2.1 的 PCIe 暂停保护记录（HKLM\\SOFTWARE\\CMP40HX\\PCIePaused）。

    值名 = 显卡 BDF（如 0000:01:00.0），数据 = "RFC3339 原因"（上游在向驱动发
    SET_PCIE_SPEED 前写入 pending 标记，失败即暂停，直到用户执行 -pcie-resume）。
    返回 [{bdf, raw, time, reason, text}]；键不存在返回 []。
    """
    out: list[dict] = []
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, PCIE_PAUSED_KEY, 0, winreg.KEY_READ)
    except FileNotFoundError:
        return out
    except OSError:
        return out
    try:
        i = 0
        while True:
            try:
                name, val, _typ = winreg.EnumValue(key, i)
            except OSError:
                break
            i += 1
            if not PCIE_SLOT_RE.match(str(name)):
                continue
            raw = str(val or "").strip()
            if not raw:
                continue
            ts, _, reason = raw.partition(" ")
            bdf = str(name).lower()
            text = (
                f"已暂停 {bdf} 的 PCIe 请求（{reason or '原因未记录'}）。"
                "请先彻底断开显卡电源，恢复后执行“清除 PCIe 暂停”或 40HXInstaller.exe -pcie-resume " + bdf + "。"
            )
            out.append({"bdf": bdf, "raw": raw, "time": ts, "reason": reason, "text": text})
    finally:
        with contextlib.suppress(OSError):
            winreg.CloseKey(key)
    out.sort(key=lambda x: x["bdf"])
    return out


def resume_pcie(bdf: str, log=None) -> dict:
    """清除某个 BDF 的 PCIe 暂停记录（等价于 40HXInstaller.exe -pcie-resume <bdf>）。"""
    bdf = str(bdf or "").strip().lower()
    if not PCIE_SLOT_RE.match(bdf):
        raise ValueError(f"PCI 地址格式无效：{bdf!r}（应形如 0000:01:00.0）")
    removed = False
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, PCIE_PAUSED_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ)
    except FileNotFoundError:
        _log(log, f"PCIe 暂停记录不存在，无需清除：{bdf}")
        return {"ok": True, "bdf": bdf, "removed": False}
    try:
        with contextlib.suppress(FileNotFoundError):
            winreg.DeleteValue(key, bdf)
            removed = True
        with contextlib.suppress(Exception):
            winreg.FlushKey(key)
    finally:
        with contextlib.suppress(OSError):
            winreg.CloseKey(key)
    left = [x for x in pcie_pauses() if x["bdf"] == bdf]
    ok = not left
    _log(
        log,
        f"已清除 PCIe 暂停记录：{bdf}" if ok else f"清除 PCIe 暂停记录失败：{bdf}（仍存在）",
        "ok" if ok else "err",
    )
    return {"ok": ok, "bdf": bdf, "removed": removed}


def linkspeed_guard_mode(info: dict | None = None) -> str:
    """返回 RMPcieLinkSpeed 登录守护任务模式：installed / missing / broken / unknown。"""
    info = info if info is not None else get_linkspeed_guard_info()
    exists = info.get("exists")
    if exists is None:
        return "unknown"
    if exists is False:
        return "missing"
    args = (info.get("arguments") or "").lower()
    execute = (info.get("execute") or "").strip()
    if LINKSPEED_GUARD_SCRIPT.lower() in args and execute:
        return "installed"
    return "broken"


def install_linkspeed_guard(log=None) -> dict:
    """安装/更新 SYSTEM 登录守护任务 “40HX RMPcieLinkSpeed Guard”。

    每次登录 5 秒后运行 linkspeed_guard_run.ps1：若显示类键上的 RMPcieLinkSpeed
    缺失或被重置（驱动更新/重装、DEVID 键切换、系统重置）则写回 0x5。
    不依赖官方 40HXInstaller.exe，不触碰 vbios / GEN3.CFG / DEVID.CFG。
    """
    require_admin()
    INSTALLER_AGENT_DIR.mkdir(parents=True, exist_ok=True)
    script = INSTALLER_AGENT_DIR / LINKSPEED_GUARD_SCRIPT
    shutil.copyfile(vendor_dir() / LINKSPEED_GUARD_SCRIPT, script)
    rc, text = _run_ps1(
        vendor_dir() / "linkspeed_guard_install.ps1",
        ["-Action", "Install", "-Script", str(script), "-TaskName", LINKSPEED_GUARD_TASK_NAME],
        timeout=90,
    )
    _emit_lines(text, log)
    if rc != 0:
        raise RuntimeError(f"安装 RMPcieLinkSpeed 登录守护失败（退出码 {rc}）：{text.strip()}")
    info = get_linkspeed_guard_info()
    mode = linkspeed_guard_mode(info)
    if mode != "installed":
        raise RuntimeError(
            f"RMPcieLinkSpeed 登录守护回读校验失败：mode={mode} execute={info.get('execute')!r} "
            f"args={info.get('arguments')!r}"
        )
    _log(
        log,
        "已安装 RMPcieLinkSpeed 登录守护任务 “40HX RMPcieLinkSpeed Guard”：每次登录 5 秒后把缺失/"
        "被重置的 RMPcieLinkSpeed 写回 5（日志 C:\\ProgramData\\CMP40HX-Unlock\\logs\\linkspeed_guard.log）。",
        "ok",
    )
    info = dict(info)
    info["mode"] = mode
    return info


def remove_linkspeed_guard(log=None) -> dict:
    """移除 RMPcieLinkSpeed 登录守护任务（不动 Gen3 任务与注册表值）。"""
    require_admin()
    info = get_linkspeed_guard_info()
    if info.get("exists") is False:
        return {"removed": False, "exists": False}
    if info.get("exists") is None:
        raise RuntimeError("无法查询 RMPcieLinkSpeed 登录守护任务（PowerShell 不可用）。")
    rc, text = _run_ps1(
        vendor_dir() / "linkspeed_guard_install.ps1",
        ["-Action", "Remove", "-TaskName", LINKSPEED_GUARD_TASK_NAME],
        timeout=90,
    )
    _emit_lines(text, log)
    if rc != 0:
        raise RuntimeError(f"移除 RMPcieLinkSpeed 登录守护失败（退出码 {rc}）：{text.strip()}")
    chk = get_linkspeed_guard_info()
    if chk.get("exists") is not False:
        raise RuntimeError(f"移除后回读任务仍存在：{chk}")
    _log(log, f"已移除 RMPcieLinkSpeed 登录守护任务 “{LINKSPEED_GUARD_TASK_NAME}”。", "ok")
    return {"removed": True, "exists": False}


def _ensure_gen3_backup(key: dict | None, esp: dict | None, log=None) -> Path:
    """首次应用 Gen3/电源设置前写备份；已有备份则保留最初的原始状态。"""
    existing = _gen3_backup_path()
    if existing is not None:
        return existing
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    bak = BACKUP_DIR / f"gen3-env-{time.strftime('%Y%m%d-%H%M%S')}.json"
    data = _capture_gen3_backup(key, esp)
    bak.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    _log(log, f"已保存 Gen3/电源原始状态备份：{bak}", "ok")
    return bak


def _powercfg(args: list[str], timeout: int = 30) -> None:
    rc, text = _run_capture(["powercfg.exe", *args], timeout=timeout)
    if rc != 0:
        raise RuntimeError(f"powercfg {' '.join(args)} 失败（退出码 {rc}）：{text.strip()}")


def register_gen3_task(installer_exe=None, log=None) -> dict:
    """把官方 40HXInstaller.exe 复制到固定目录，并注册/修复 Gen3 SYSTEM 登录任务。

    installer_exe 为空时自动使用工具内置的 v3.1.5 官方安装器（SHA256 校验）。
    任务定义：AtLogOn + 15 秒延迟、SYSTEM、最高权限，动作
      "C:\\ProgramData\\CMP40HX-Unlock\\Agent\\40HXInstaller.exe" -gen3 -silent
    优先用 PowerShell 计划任务 cmdlet 直接注册（兼容 v3.1.0 与 v3.1.5 安装器）；
    若失败再退回安装器自带 CLI（v3.1.0: -task -y；v3.1.5: -gen3-enable），最后回读校验。
    """
    require_admin()
    raw = "" if installer_exe is None else str(installer_exe).strip()
    if not raw:
        src = bundled_installer_path()
        if src is None:
            raise RuntimeError(
                "未指定官方 40HXInstaller.exe，且工具内置的 v3.1.5 安装器缺失或 SHA256 校验失败（请重新获取完整 exe）。"
            )
    else:
        src = Path(raw).expanduser()
        if not src.is_file():
            raise RuntimeError(f"找不到官方 40HXInstaller.exe：{src}")
    src = src.resolve()
    src_hash = hashlib.sha256(src.read_bytes()).hexdigest()
    src_kind = detect_installer_kind(src)
    live_key = _pick_cmp_key()
    live_dev = (live_key or {}).get("dev") or ""
    problem = installer_devid_problem(src_kind, live_dev)
    if problem:
        # 旧版安装器只认 1F0B：DEVID 切换后的 1F07/1F06 上注册了任务也必然失败（Gen3 停在 Gen1）
        raise RuntimeError(problem)
    if not src_kind.get("devid_aware"):
        _log(
            log,
            f"注意：所选 40HXInstaller.exe 为{src_kind.get('note')}；当前设备 dev_{live_dev or '?'} 可识别，"
            "但切换到 DEVID 模式（1F07 / 1F06）后需改用 v3.1.5 安装器。",
            "warn",
        )
    stable_dir = INSTALLER_AGENT_DIR
    stable_dir.mkdir(parents=True, exist_ok=True)
    dst = stable_dir / "40HXInstaller.exe"
    if not dst.is_file() or hashlib.sha256(dst.read_bytes()).hexdigest() != src_hash:
        shutil.copyfile(src, dst)
    if hashlib.sha256(dst.read_bytes()).hexdigest() != src_hash:
        raise RuntimeError("复制官方 40HXInstaller.exe 到固定目录后 SHA256 不一致。")
    kind = detect_installer_kind(dst)
    _log(
        log,
        f"已部署固定运行组件：{dst}（SHA256={src_hash[:16]}…，识别为 {kind.get('note')}）",
        "ok",
    )

    # 1) 首选：PowerShell 直接注册任务（兼容所有安装器版本）。
    errors: list[str] = []
    try:
        rc, text = _run_ps1(
            vendor_dir() / "register_gen3_task.ps1",
            ["-Exe", str(dst), "-TaskName", GEN3_TASK_NAME],
            timeout=90,
        )
        _emit_lines(text, log)
        if rc != 0:
            errors.append(f"register_gen3_task.ps1 退出码 {rc}")
    except Exception as exc:
        errors.append(f"register_gen3_task.ps1 异常：{exc}")

    info = get_gen3_task_info()
    if info.get("exists") is not True or not info.get("execute") or (
        Path(info.get("execute") or "").resolve() != dst.resolve()
    ) or "-gen3" not in (info.get("arguments") or "").lower():
        # 2) 退回安装器自带 CLI。
        log_path = WORK_DIR / "logs" / f"official-gen3-task-{time.strftime('%Y%m%d-%H%M%S')}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if kind.get("kind") == "v3.1.0":
            cli = [str(dst), "-task", "-y", "-log", str(log_path)]
        elif kind.get("kind") == "v3.1.5":
            cli = [str(dst), "-gen3-enable", "-log", str(log_path)]
        else:
            cli = []
        if cli:
            _log(log, "PowerShell 注册未完成，尝试官方安装器 CLI：" + " ".join(cli[:2]), "warn")
            try:
                p = subprocess.run(
                    cli,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    timeout=180,
                    creationflags=CREATE_NO_WINDOW,
                )
                out = decode_bytes(p.stdout)
                if out.strip():
                    _emit_lines(out, log)
                if p.returncode != 0:
                    errors.append(f"安装器 CLI 退出码 {p.returncode}（日志 {log_path}）")
            except Exception as exc:
                errors.append(f"安装器 CLI 异常：{exc}")
            info = get_gen3_task_info()
        if info.get("exists") is not True:
            raise RuntimeError(
                f"未能注册计划任务 “{GEN3_TASK_NAME}”（PowerShell 与安装器 CLI 均未成功）。"
                + ("详情：" + "；".join(errors) if errors else "")
            )
        exe_now = info.get("execute") or ""
        try:
            same = bool(exe_now) and Path(exe_now).resolve() == dst.resolve()
        except OSError:
            same = False
        if not same or "-gen3" not in (info.get("arguments") or "").lower():
            # 3) 任务已存在但指向旧路径/参数：再次强制重写为固定组件动作。
            rc, text = _run_ps1(
                vendor_dir() / "register_gen3_task.ps1",
                ["-Exe", str(dst), "-TaskName", GEN3_TASK_NAME],
                timeout=90,
            )
            _emit_lines(text, log)
            info = get_gen3_task_info()
            exe_now = info.get("execute") or ""
            try:
                same = bool(exe_now) and Path(exe_now).resolve() == dst.resolve()
            except OSError:
                same = False
            if not same or "-gen3" not in (info.get("arguments") or "").lower():
                raise RuntimeError(
                    f"计划任务 “{GEN3_TASK_NAME}” 指向 {exe_now or '(空)'} / {info.get('arguments')!r}，"
                    f"而非固定运行组件 {dst} -gen3 -silent。"
                )
    if str(info.get("state") or "").lower() == "disabled":
        try:
            _run_ps1(vendor_dir() / "register_gen3_task.ps1", ["-Exe", str(dst), "-TaskName", GEN3_TASK_NAME], timeout=90)
            info = get_gen3_task_info()
        except Exception:
            pass
    _log(
        log,
        f"Gen3 登录任务已注册并回读校验：{info.get('execute')} {info.get('arguments')}（{info.get('state')}）",
        "ok",
    )
    info = dict(info)
    info["installer_kind"] = kind.get("kind")
    return info


def _deploy_agent_installer(installer_exe=None, log=None) -> Path:
    raw = "" if installer_exe is None else str(installer_exe).strip()
    if not raw:
        src = bundled_installer_path()
        if src is None:
            raise RuntimeError("未指定官方 40HXInstaller.exe，且工具内置的 v3.1.5 安装器缺失或 SHA256 校验失败。")
    else:
        src = Path(raw).expanduser()
        if not src.is_file():
            raise RuntimeError(f"找不到官方 40HXInstaller.exe：{src}")
    src = src.resolve()
    src_hash = hashlib.sha256(src.read_bytes()).hexdigest()
    Agent = INSTALLER_AGENT_DIR
    Agent.mkdir(parents=True, exist_ok=True)
    dst = Agent / "40HXInstaller.exe"
    if not dst.is_file() or hashlib.sha256(dst.read_bytes()).hexdigest() != src_hash:
        shutil.copyfile(src, dst)
        if hashlib.sha256(dst.read_bytes()).hexdigest() != src_hash:
            raise RuntimeError("复制 40HXInstaller.exe 到固定目录后 SHA256 不一致。")
        _log(log, f"已更新固定运行组件：{dst}", "ok")
    return dst


def gen3_task_mode(info: dict | None = None) -> str:
    """返回 Gen3 任务模式：missing / retry / official / broken。"""
    info = info if info is not None else get_gen3_task_info()
    if info.get("exists") is not True:
        return "missing"
    args = (info.get("arguments") or "").lower()
    if RETRY_WRAPPER_NAME in args:
        return "retry"
    if ("-gen3" in args or "-gen2-only" in args) and info.get("execute"):
        return "official"
    return "broken"


def gen3_task_target(info: dict | None = None) -> int:
    """返回登录任务的 PCIe 目标：3=Gen3，2=仅 Gen2，0=缺失/未知。

    识别官方任务（-gen3 -silent / -gen2-only -silent）与本工具的重试包装
    （gen3_retry_run.ps1 -TargetGen 3|2）。
    """
    info = info if info is not None else get_gen3_task_info()
    if info.get("exists") is not True:
        return 0
    args = (info.get("arguments") or "").lower()
    m = re.search(r"-targetgen\s+(\d+)", args)
    if m:
        return 2 if m.group(1) == "2" else 3
    if "-gen2-only" in args:
        return 2
    if "-gen3" in args:
        return 3
    return 0


def install_gen3_retry(log=None, target: int = 3) -> dict:
    """给 “40HX PCIe Gen3 Bring-up” 登录任务安装“成功即停”的自动重试包装。

    动作改为 powershell.exe -File C:\\ProgramData\\CMP40HX-Unlock\\Agent\\gen3_retry_run.ps1
    [-TargetGen 3|2]，脚本每次运行 `40HXInstaller.exe -gen3 -silent`（仅 Gen2 时用
    `-gen2-only -silent`），没到位每 ~5 秒再试；前 20 分钟快速重试，仍没成功则交给计划任务
    每 3 分钟继续重试（永久常驻，不放弃）；读到 gen3_status.txt 的 SUCCESS: 或日志达标立即停。
    触发器改为 AtStartup+45s / AtLogOn+15s / 唤醒 / 每 3 分钟重复；成功后仍定期复查，Gen3 回退会自动重应用。
    """
    require_admin()
    target = 2 if int(target) == 2 else 3
    info = get_gen3_task_info()
    if info.get("exists") is not True:
        raise RuntimeError(
            f"计划任务 “{GEN3_TASK_NAME}” 尚未注册。请先应用 Gen3 优化（指定官方 40HXInstaller.exe）再安装重试。"
        )
    exe = INSTALLER_AGENT_DIR / "40HXInstaller.exe"
    if not exe.is_file():
        # 固定目录还没有运行组件：若工具内置 v3.2.1，先部署它
        if bundled_installer_path() is not None:
            try:
                exe = _deploy_agent_installer(None, log=log)
            except Exception as exc:
                raise RuntimeError(f"部署内置 40HXInstaller.exe 失败：{exc}")
    if not exe.is_file():
        raise RuntimeError(
            f"固定运行组件不存在：{exe}。请先在“常用调优”区重新“应用 Gen3 优化”（默认自动部署内置 v3.2.1 安装器）。"
        )
    INSTALLER_AGENT_DIR.mkdir(parents=True, exist_ok=True)
    wrapper = INSTALLER_AGENT_DIR / RETRY_WRAPPER_NAME
    shutil.copyfile(vendor_dir() / RETRY_WRAPPER_NAME, wrapper)
    rc, text = _run_ps1(
        vendor_dir() / "gen3_retry_install.ps1",
        ["-Action", "Install", "-Exe", str(exe), "-Wrapper", str(wrapper), "-TaskName", GEN3_TASK_NAME,
         "-TargetGen", str(target)],
        timeout=90,
    )
    _emit_lines(text, log)
    if rc != 0:
        raise RuntimeError(f"安装 Gen3 自动重试失败（退出码 {rc}）：{text.strip()}")
    chk = get_gen3_task_info()
    if gen3_task_mode(chk) != "retry":
        raise RuntimeError(f"重试包装写入后回读校验失败：execute={chk.get('execute')!r} args={chk.get('arguments')!r}")
    goal = "仅 Gen2" if target == 2 else "Gen3"
    _log(
        log,
        f"已安装 PCIe 自动重试（目标：{goal}，常驻模式）：开机 / 登录 / 唤醒自动启动，前 20 分钟每 ~5 秒重试，"
        "之后计划任务每 3 分钟继续兜底重试（不放弃），达到目标即停本次；之后仍每 3 分钟复查，Gen3 回退会自动重应用"
        "（日志 C:\\ProgramData\\CMP40HX-Unlock\\logs\\gen3_retry.log）。",
        "ok",
    )
    return chk


def restore_gen3_retry(log=None) -> dict:
    """移除 Gen3 自动重试包装，把任务动作还原为官方形式（-gen3 -silent 或 -gen2-only -silent）。"""
    require_admin()
    exe = INSTALLER_AGENT_DIR / "40HXInstaller.exe"
    info = get_gen3_task_info()
    if info.get("exists") is not True:
        raise RuntimeError(f"计划任务 “{GEN3_TASK_NAME}” 不存在，无需还原。")
    if gen3_task_mode(info) != "retry":
        _log(log, "Gen3 登录任务当前不是自动重试包装，无需还原。", "warn")
        return info
    if not exe.is_file():
        raise RuntimeError(f"固定运行组件不存在：{exe}。无法还原任务动作。")
    target = gen3_task_target(info) or 3
    rc, text = _run_ps1(
        vendor_dir() / "gen3_retry_install.ps1",
        ["-Action", "Restore", "-Exe", str(exe), "-TaskName", GEN3_TASK_NAME, "-TargetGen", str(target)],
        timeout=90,
    )
    _emit_lines(text, log)
    if rc != 0:
        raise RuntimeError(f"还原官方 Gen3 任务动作失败（退出码 {rc}）：{text.strip()}")
    chk = get_gen3_task_info()
    if gen3_task_mode(chk) != "official":
        raise RuntimeError(f"还原后回读校验失败：execute={chk.get('execute')!r} args={chk.get('arguments')!r}")
    action = "-gen2-only -silent" if target == 2 else "-gen3 -silent"
    _log(log, f"已还原 PCIe 登录任务动作为官方形式（40HXInstaller.exe {action}）。", "ok")
    return chk


def gen3_report(include_esp: bool = True, log=None) -> dict:
    """只读检查 Windows 侧 PCIe Gen3 / 电源环境与 ESP 策略文件，返回问题清单。"""
    env = detect_env()
    issues: list[str] = []
    keys = env["cmp_display_keys"]
    gpu = _pick_cmp_key(env)
    if not keys:
        issues.append("未在注册表中找到 CMP 40HX 显示设备键（10DE:1F0B / 1F07 / 1F06）")
    link = gpu.get("rm_link") if gpu else None
    cmp_keys = [k for k in keys if k.get("cmp")] or ([gpu] if gpu else [])
    candidate_links: list[dict] = []
    for k in cmp_keys:
        val = k.get("rm_link")
        ok = val == GEN3_LINK_SPEED_DWORD
        candidate_links.append(
            {"index": k["index"], "dev": k.get("dev"), "rm_link": val, "ok": ok}
        )
        if val is None:
            issues.append(
                f"RMPcieLinkSpeed 缺失（键 {k['index']}，dev_{k.get('dev') or '?'}），应为 0x5"
            )
        elif int(val) != GEN3_LINK_SPEED_DWORD:
            issues.append(
                f"RMPcieLinkSpeed=0x{int(val):X}（键 {k['index']}，dev_{k.get('dev') or '?'}），应为 0x5"
            )

    task = (
        get_gen3_task_info()
        if include_esp
        else {"exists": None, "state": "", "execute": "", "arguments": ""}
    )
    task_mode = "missing"
    if include_esp:
        task_mode = gen3_task_mode(task)
        if task.get("exists") is None:
            issues.append("无法查询 Gen3 登录任务（PowerShell Get-ScheduledTask 失败）")
        elif task.get("exists") is False:
            issues.append(f"Gen3 登录任务未注册（{GEN3_TASK_NAME}）")
        elif task_mode == "retry":
            wrapper = INSTALLER_AGENT_DIR / RETRY_WRAPPER_NAME
            if not wrapper.is_file():
                issues.append(f"Gen3 自动重试脚本缺失：{wrapper}")
            elif not (INSTALLER_AGENT_DIR / "40HXInstaller.exe").is_file():
                issues.append("Gen3 自动重试缺少固定运行组件 40HXInstaller.exe")
        elif task_mode == "official":
            if "-gen3" not in (task.get("arguments") or "").lower():
                issues.append("Gen3 登录任务参数异常（应包含 -gen3）")
            exe = task.get("execute") or ""
            if not exe or not Path(exe).is_file():
                issues.append(f"Gen3 登录任务指向的程序不存在：{exe or '(空)'}")
        else:
            issues.append(f"Gen3 登录任务动作异常：execute={task.get('execute')!r} args={task.get('arguments')!r}")

    notes: list[str] = []
    scheme = env["power_plan"]
    if scheme is None:
        issues.append("无法读取当前电源计划")
    elif scheme != HIGH_PERF_GUID:
        notes.append(
            f"当前电源计划为“{POWER_SCHEME_NAMES.get(scheme, scheme)}”（高性能电源计划为可选项，v1.3.15 起默认不切换，不影响 Gen3；"
            "需要时可在“常用调优”区勾选“切换高性能电源计划”后单独应用）"
        )
    if env["fast_startup"] is True:
        issues.append("Windows 快速启动仍开启（HiberbootEnabled=1）")
    aspm = env["aspm"]
    if aspm is None:
        issues.append("无法读取 PCIe ASPM 节能设置")
    elif aspm["ac"] != 0 or aspm["dc"] != 0:
        issues.append(f"PCIe ASPM 尚未关闭（交流={aspm['ac']}，直流={aspm['dc']}）")

    esp = None
    if include_esp:
        if is_admin():
            try:
                esp = read_esp_policy_files(log=log)
            except Exception as exc:
                issues.append(f"读取 ESP 策略文件失败：{exc}")
            if esp is not None:
                st = esp["gen3_cfg"]["state"]
                if st != "enabled":
                    issues.append(f"ESP GEN3.CFG 状态={st}，应为 enabled（CMP40HX_GEN3_V1=1）")
                st2 = esp["rebar_cfg"]["state"]
                if st2 == "invalid":
                    issues.append("ESP REBAR.CFG 内容无效（应为 CMP40HX_REBAR_V1=0 或 =1）")
                st3 = esp.get("devid_cfg", {}).get("state", "missing")
                if st3 == "invalid":
                    issues.append("ESP DEVID.CFG 内容无效（应为 CMP40HX_DEVID_SWAP_V1=0 或 =1）")
        else:
            issues.append("未以管理员身份运行，未检查 ESP 上的 GEN3.CFG / REBAR.CFG / DEVID.CFG")

    guard = get_linkspeed_guard_info() if include_esp else None
    guard_mode = linkspeed_guard_mode(guard) if guard is not None else "skipped"
    if include_esp:
        if guard.get("exists") is None:
            issues.append("无法查询 RMPcieLinkSpeed 登录守护任务（PowerShell 不可用）")
        elif guard.get("exists") is False:
            issues.append(
                f"RMPcieLinkSpeed 登录守护未安装（{LINKSPEED_GUARD_TASK_NAME}）：重启/驱动更新后"
                "值被重置或 DEVID 键切换时不会自动写回"
            )
        elif guard_mode != "installed":
            issues.append(
                f"RMPcieLinkSpeed 登录守护动作异常：execute={guard.get('execute')!r} "
                f"args={guard.get('arguments')!r}"
            )

    devid_state = (esp or {}).get("devid_cfg", {}).get("state", "unknown")

    # 部署的/任务使用的 40HXInstaller.exe 是否认识当前（或 DEVID.CFG=1 重启后的）设备 ID
    live_dev = (gpu or {}).get("dev") or ""
    task_exe_txt = (task.get("execute") or "") if task_mode == "official" else ""
    if task_exe_txt and Path(task_exe_txt).is_file():
        installer_path = Path(task_exe_txt)
        installer_from_task = True
    else:
        installer_path = INSTALLER_AGENT_DIR / "40HXInstaller.exe"
        installer_from_task = False
    deployed_installer = detect_installer_kind(installer_path)
    deployed_installer["path"] = str(installer_path)
    bundled_installer = bundled_installer_info()
    if not deployed_installer.get("exists"):
        msg = f"固定运行组件 {installer_path} 不存在，Gen3 登录任务无法重训链路"
        if bundled_installer.get("exists"):
            msg += "（工具已内置 v3.1.5 官方安装器：重新“应用 Gen3 优化”会自动部署并注册任务）"
        issues.append(msg)
    else:
        target_dev = live_dev if live_dev in ("1f07", "1f06") else ("1f07" if devid_state == "enabled" else "")
        problem = installer_devid_problem(deployed_installer, target_dev)
        if problem:
            where = (
                "Gen3 登录任务指向的 40HXInstaller.exe"
                if installer_from_task
                else f"固定运行组件 {installer_path}"
            )
            if bundled_installer.get("exists"):
                problem += "（工具已内置 v3.1.5：重新“应用 Gen3 优化”即可以内置版覆盖）"
            issues.append(f"{where}：{problem}")

    # 上次 Gen3 重训结果（登录任务 / 手动 -gen3 每次运行后重写 gen3_status.txt）
    gen3_status = read_gen3_status()
    if gen3_status["state"] == "failed":
        msg = f"上次 Gen3 重训失败（{gen3_status['path']}）：{gen3_status['last_line']}"
        if "No NVIDIA CMP 40HX found" in gen3_status["last_line"]:
            msg += "（没找到 40HX：DEVID 切换后仍在用旧版 40HXInstaller.exe，它只认 1F0B）"
            if bundled_installer.get("exists"):
                msg += "；重新“应用 Gen3 优化”会用内置 v3.1.5 覆盖并重注册任务"
        issues.append(msg)

    report = {
        "ok": not issues,
        "issues": issues,
        "notes": notes,
        "gpu": gpu,
        "link": link,
        "candidate_links": candidate_links,
        "task": task,
        "task_mode": task_mode,
        "guard": guard,
        "guard_mode": guard_mode,
        "scheme": scheme,
        "fast_startup": env["fast_startup"],
        "aspm": aspm,
        "esp": esp,
        "devid_cfg": devid_state,
        "deployed_installer": deployed_installer,
        "bundled_installer": bundled_installer,
        "gen3_status": gen3_status,
        "info": env,
    }
    for issue in issues:
        _log(log, f"Gen3/电源/模式检测：{issue}", "warn")
    for note in notes:
        _log(log, f"Gen3/电源/模式检测：{note}", "info")
    if not issues:
        _log(
            log,
            "Gen3 环境正常：RMPcieLinkSpeed=0x5（全部 "
            + str(len(candidate_links))
            + " 个 CMP 候选键）、"
            + ("高性能电源、" if scheme == HIGH_PERF_GUID else "电源计划未切换（可选）、")
            + "快速启动关闭、ASPM 关闭、Gen3 登录任务与 ESP 策略文件正常、"
            "登录守护已安装（DEVID.CFG="
            + devid_state
            + "）。",
            "ok",
        )
    return report


def apply_gen3_environment(enable_rebar: bool = False, include_esp: bool = True,
                           installer_exe=None, devid_swap: bool | None = None,
                           guard: bool = True, apply_power_plan: bool = True, log=None) -> dict:
    """应用 Windows 侧 PCIe Gen3 / 电源优化与 ESP 策略文件，并逐项回读校验。

    写入：RMPcieLinkSpeed=0x5（所有匹配的 CMP 40HX 显示类候选键，1F0B / 1F07 / 1F06）、
    HiberbootEnabled=0、ASPM 交流/直流=0、
    ESP \\EFI\\40HX\\GEN3.CFG=1、REBAR.CFG=0（enable_rebar=True 时为 1）。
    apply_power_plan=True（默认，兼容旧调用）时才切换“高性能”电源计划并校验；
    为 False（v1.3.15 起 GUI 默认）时保持当前电源计划不变，其余 Gen3 项照常写入。
    devid_swap 不为 None 时同时写 DEVID.CFG=1 / 0（RTX 2070 / 2060 SUPER 模式开关）。
    首次应用前保存原始状态到 backups/gen3-env-*.json，可用 restore_gen3_settings 还原。
    installer_exe 为空时自动使用工具内置的 v3.1.5 官方 40HXInstaller.exe（兼容 1F0B / 1F07 / 1F06）：
    复制到固定目录并注册/修复 SYSTEM 登录任务，用于登录后驱动侧重训 PCIe Gen3。
    guard=True 时安装/更新 SYSTEM 登录守护任务 “40HX RMPcieLinkSpeed Guard”：
    每次登录 5 秒后把缺失或被重置的 RMPcieLinkSpeed 写回 5（不依赖官方安装器）。
    """
    require_admin()
    env = detect_env()
    keys = env["cmp_display_keys"]
    if not keys:
        raise RuntimeError(
            "未在注册表中找到 CMP 40HX 显示类键（10DE:1F0B / 1F07 / 1F06），无法写入 RMPcieLinkSpeed。"
        )
    key = _pick_cmp_key(env)
    key_path = f"{CLASS_ROOT}\\{key['index']}"
    _log(
        log,
        f"目标显示类键：{key['index']}（dev_{key.get('dev') or '?'}，{key.get('desc') or 'CMP 40HX'}）",
    )

    esp_before = None
    if include_esp:
        try:
            esp_before = read_esp_policy_files(log=log)
        except Exception as exc:
            _log(log, f"读取 ESP 原策略文件失败（继续应用，但无法备份其原内容）：{exc}", "warn")
    backup_path = _ensure_gen3_backup(key, esp_before, log=log)

    # 1) 注册表：RMPcieLinkSpeed=0x5（全部 CMP 候选键）与关闭快速启动
    _set_reg_dword(key_path, "RMPcieLinkSpeed", GEN3_LINK_SPEED_DWORD)
    _log(log, f"已写入 RMPcieLinkSpeed=0x{GEN3_LINK_SPEED_DWORD:X}（显示类键 {key['index']}）", "ok")
    links = _sync_linkspeed_keys(env, log=log, value=GEN3_LINK_SPEED_DWORD)
    _set_reg_dword(POWER_KEY, "HiberbootEnabled", 0)
    _log(log, "已写入 HiberbootEnabled=0（关闭 Windows 快速启动）", "ok")

    # 2) 电源计划（可选）：高性能；ASPM 始终关闭（PCIe ASPM 交流/直流=0）
    if apply_power_plan:
        _powercfg(["/setactive", HIGH_PERF_GUID])
        _log(log, "已切换电源计划：高性能", "ok")
    else:
        _log(log, "未勾选“同时切换电源计划为高性能”：保持当前电源计划不变", "info")
    _powercfg(["/setacvalueindex", "SCHEME_CURRENT", "SUB_PCIEXPRESS", "ASPM", "0"])
    _powercfg(["/setdcvalueindex", "SCHEME_CURRENT", "SUB_PCIEXPRESS", "ASPM", "0"])
    _powercfg(["/setactive", "SCHEME_CURRENT"])
    _log(log, "已关闭 PCIe ASPM（交流/直流=0）", "ok")

    # 3) ESP 策略文件
    esp_written = None
    if include_esp:
        esp_written = write_esp_policy_files(
            True, bool(enable_rebar), devid_swap=devid_swap, log=log
        )
        devid_txt = ""
        if devid_swap is not None:
            devid_txt = (
                "，DEVID.CFG=1（RTX 2070 / 2060 SUPER 模式，官方驱动；重启后生效）"
                if devid_swap
                else "，DEVID.CFG=0（原生 1F0B）"
            )
        _log(
            log,
            f"已设置 ESP 策略：GEN3.CFG=1，REBAR.CFG={'1（实验性开启，冷启动生效）' if enable_rebar else '0（关闭）'}"
            + devid_txt,
            "ok",
        )

    # 4) 官方安装器注册固定 Gen3 登录任务（installer_exe 为空 → 自动用内置 v3.1.5）
    task_info = None
    task_error = None
    installer_used = None
    raw_installer = "" if installer_exe is None else str(installer_exe).strip()
    if raw_installer:
        installer_used = Path(raw_installer).expanduser()
    else:
        installer_used = bundled_installer_path()
    if installer_used is not None:
        try:
            task_info = register_gen3_task(installer_used, log=log)
        except Exception as exc:
            task_error = exc
            _log(log, f"注册 Gen3 登录任务失败：{exc}", "err")
    else:
        _log(
            log,
            "未找到可用的官方 40HXInstaller.exe（工具内置 v3.1.5 缺失或 SHA256 校验失败，且未指定自定义安装器），"
            "不注册 Gen3 登录任务。",
            "warn",
        )

    # 4b) 可选：安装 RMPcieLinkSpeed 登录守护（不依赖官方安装器）
    guard_info = None
    guard_error = None
    if guard:
        try:
            guard_info = install_linkspeed_guard(log=log)
        except Exception as exc:
            guard_error = exc
            _log(log, f"安装 RMPcieLinkSpeed 登录守护失败（不影响本次写入）：{exc}", "warn")

    # 5) 回读校验（检查全部 CMP 候选键）
    issues: list[str] = []
    got_hb = _reg_query(POWER_KEY, "HiberbootEnabled")
    if got_hb != 0:
        issues.append(f"HiberbootEnabled 回读为 {got_hb!r}，应为 0")
    scheme = get_active_power_scheme()
    if apply_power_plan and scheme != HIGH_PERF_GUID:
        issues.append(f"活动电源计划回读为 {scheme}，应为高性能 {HIGH_PERF_GUID}")
    aspm = get_aspm_state()
    if aspm is None:
        issues.append("无法回读 PCIe ASPM 设置")
    elif aspm["ac"] != 0 or aspm["dc"] != 0:
        issues.append(f"PCIe ASPM 回读为 交流={aspm['ac']} 直流={aspm['dc']}，应为 0/0")
    if include_esp and esp_written is not None:
        if esp_written["gen3_cfg"]["state"] != "enabled":
            issues.append("GEN3.CFG 回读状态异常")
        want_rebar = "enabled" if enable_rebar else "disabled"
        if esp_written["rebar_cfg"]["state"] != want_rebar:
            issues.append("REBAR.CFG 回读状态异常")
        if devid_swap is not None:
            want_devid = "enabled" if devid_swap else "disabled"
            if esp_written.get("devid_cfg", {}).get("state") != want_devid:
                issues.append(f"DEVID.CFG 回读状态为 {esp_written.get('devid_cfg', {}).get('state')}，应为 {want_devid}")
    if issues:
        raise RuntimeError("Gen3 优化回读校验失败：" + "；".join(issues))
    if task_error is not None:
        raise task_error
    if task_info is None:
        _log(
            log,
            f"提示：尚未注册 Gen3 登录任务（{GEN3_TASK_NAME}）。仅写 RMPcieLinkSpeed=5 + 登录守护"
            "不会在每次重启后自动把链路重训到 Gen3（RMPcieLinkSpeed 只让驱动保留 Gen3 能力）；"
            "请清空安装器栏重新应用（默认部署内置 v3.1.5 安装器），或登录后手动运行"
            " 40HXInstaller.exe -gen3。",
            "warn",
        )
    _log(
        log,
        "Gen3 优化已应用并回读通过：RMPcieLinkSpeed=0x5"
        + (f"（{len(links)} 个 CMP 候选键）" if links else "")
        + " · GEN3.CFG=1 · "
        f"REBAR.CFG={'1' if enable_rebar else '0'} · "
        + ("高性能电源 · " if apply_power_plan else "电源计划未改动 · ")
        + "快速启动关闭 · ASPM 关闭"
        + (
            f" · DEVID.CFG={'1' if devid_swap else '0'}"
            if devid_swap is not None
            else ""
        )
        + (
            f" · LinkSpeed 守护={'已安装' if guard_info is not None else '未安装'}"
        )
        + "。",
        "ok",
    )
    return {
        "ok": True,
        "backup": str(backup_path),
        "esp": esp_written,
        "task": task_info,
        "task_missing": task_info is None,
        "enable_rebar": bool(enable_rebar),
        "devid_swap": devid_swap,
        "devid_state": (esp_written or {}).get("devid_cfg", {}).get("state", "unknown"),
        "links": links,
        "guard": guard_info,
        "guard_error": str(guard_error) if guard_error is not None else None,
        "apply_power_plan": bool(apply_power_plan),
    }


def apply_power_plan_high_perf(log=None) -> dict:
    """单独把当前电源计划切换为“高性能”并回读校验（不修改 Gen3 / 快速启动 / ASPM）。"""
    require_admin()
    _powercfg(["/setactive", HIGH_PERF_GUID])
    _powercfg(["/setactive", "SCHEME_CURRENT"])
    scheme = get_active_power_scheme()
    if scheme != HIGH_PERF_GUID:
        raise RuntimeError(f"电源计划回读为 {scheme}，应为高性能 {HIGH_PERF_GUID}")
    _log(log, "已单独切换电源计划：高性能（Gen3 / 快速启动 / ASPM 未改动）", "ok")
    return {"ok": True, "scheme": scheme}


def restore_gen3_settings(log=None) -> dict:
    """按首次应用前的 backups/gen3-env-*.json 还原 RMPcieLinkSpeed / 快速启动 / 电源 / ESP 策略。

    同时移除本工具安装的 RMPcieLinkSpeed 登录守护任务（避免还原后每次登录又被写回 0x5）。
    不删除官方 Gen3 登录任务与固定运行组件（它们属于用户自备的官方安装器）。
    成功后该备份重命名为 .restored，下次应用会重新记录新的原始状态。
    """
    require_admin()
    bak = _gen3_backup_path()
    if bak is None:
        try:
            ginfo = get_linkspeed_guard_info()
            if ginfo.get("exists") is True:
                remove_linkspeed_guard(log=log)
        except Exception as exc:
            _log(log, f"移除 RMPcieLinkSpeed 登录守护失败：{exc}", "warn")
        _log(log, "未找到 Gen3/电源环境备份，无需还原（可能从未通过本工具应用过）。", "warn")
        return {"restored": False, "reason": "no-backup"}
    try:
        data = json.loads(bak.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"读取 Gen3 备份失败：{bak}：{exc}")

    errors: list[str] = []
    all_links = data.get("all_links")
    if isinstance(all_links, list) and all_links:
        restored_n = 0
        for item in all_links:
            idx = item.get("index")
            if not idx:
                continue
            kp = f"{CLASS_ROOT}\\{idx}"
            try:
                if item.get("rm_link_present") and item.get("rm_link") is not None:
                    _set_reg_dword(kp, "RMPcieLinkSpeed", int(item["rm_link"]))
                else:
                    _delete_reg_value(kp, "RMPcieLinkSpeed")
                restored_n += 1
            except Exception as exc:
                errors.append(f"还原键 {idx} RMPcieLinkSpeed 失败：{exc}")
        _log(log, f"已按备份还原 {restored_n} 个 CMP 候选键的 RMPcieLinkSpeed", "ok")
    else:
        key_index = data.get("key_index")
        if key_index:
            key_path = f"{CLASS_ROOT}\\{key_index}"
            if data.get("rm_link_present"):
                _set_reg_dword(key_path, "RMPcieLinkSpeed", int(data.get("rm_link") or 0))
                _log(log, f"已还原 RMPcieLinkSpeed=0x{int(data.get('rm_link') or 0):X}", "ok")
            else:
                _delete_reg_value(key_path, "RMPcieLinkSpeed")
                _log(log, "已删除 RMPcieLinkSpeed（还原为缺失状态）", "ok")
    hb = data.get("hiberboot")
    if hb is None:
        _delete_reg_value(POWER_KEY, "HiberbootEnabled")
    else:
        _set_reg_dword(POWER_KEY, "HiberbootEnabled", int(hb))
    _log(log, f"已还原 HiberbootEnabled={hb}", "ok")

    scheme = data.get("scheme")
    if scheme:
        try:
            _powercfg(["/setactive", str(scheme)])
            _log(log, f"已还原电源计划：{POWER_SCHEME_NAMES.get(str(scheme).lower(), scheme)}", "ok")
        except Exception as exc:
            errors.append(str(exc))
    aspm = data.get("aspm")
    if isinstance(aspm, dict) and "ac" in aspm and "dc" in aspm:
        try:
            _powercfg(["/setacvalueindex", "SCHEME_CURRENT", "SUB_PCIEXPRESS", "ASPM", str(int(aspm["ac"]))])
            _powercfg(["/setdcvalueindex", "SCHEME_CURRENT", "SUB_PCIEXPRESS", "ASPM", str(int(aspm["dc"]))])
            _powercfg(["/setactive", "SCHEME_CURRENT"])
            _log(log, f"已还原 PCIe ASPM（交流={aspm['ac']}，直流={aspm['dc']}）", "ok")
        except Exception as exc:
            errors.append(str(exc))

    esp_bak = data.get("esp")
    if isinstance(esp_bak, dict):
        try:
            with _esp_mounted(log) as letter:
                for key, rel in (
                    ("gen3_cfg", ESP_GEN3_CFG),
                    ("rebar_cfg", ESP_REBAR_CFG),
                    ("devid_cfg", ESP_DEVID_CFG),
                ):
                    b64 = esp_bak.get(key)
                    p = Path(f"{letter}:{rel}")
                    if b64 is None:
                        if p.is_file():
                            p.unlink()
                            _log(log, f"已删除本工具写入的 {rel}", "ok")
                    else:
                        p.parent.mkdir(parents=True, exist_ok=True)
                        raw = base64.b64decode(b64)
                        p.write_bytes(raw)
                        _log(log, f"已还原原有 {rel}（{len(raw)} 字节）", "ok")
        except Exception as exc:
            errors.append(f"还原 ESP 策略文件失败：{exc}")

    try:
        ginfo = get_linkspeed_guard_info()
        if ginfo.get("exists") is True:
            remove_linkspeed_guard(log=log)
    except Exception as exc:
        errors.append(f"移除 RMPcieLinkSpeed 登录守护失败：{exc}")

    if errors:
        raise RuntimeError("还原 Gen3/电源设置时出现错误：" + "；".join(errors))
    with contextlib.suppress(OSError):
        bak.rename(bak.with_suffix(".json.restored"))
    _log(log, "已按首次备份还原 Gen3/电源设置。", "ok")
    return {"restored": True, "backup": str(bak)}


# --------------------------------------------------------------------------- #
# ⑤ 显示状态验证（官方只读脚本）
# --------------------------------------------------------------------------- #
def verify_display(log=None) -> str:
    mod = _vendor_module("verify_display_state")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            mod.check_nvapi()
            mod.check_qdc_and_scanline()
            mod.check_modes()
        except Exception as exc:
            print(f"\n[错误] {type(exc).__name__}: {exc}")
    text = buf.getvalue()
    _emit_lines(text, log)
    return text


def summarize_verify(text: str) -> str:
    mon = None
    timing = None
    scan = None
    maxres = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith('Monitor: name="') and mon is None:
            monitor_parts = s.split('"')
            mon = monitor_parts[1] if len(monitor_parts) > 1 else s
        elif s.startswith("Source :") and timing is None:
            timing = s.replace("Source : ", "当前输出：")
        elif s.startswith("ScanLine") and scan is None:
            scan = s
    parts = []
    if mon:
        parts.append(f"显示器：{mon}")
    if timing:
        parts.append(timing)
    if scan:
        parts.append(scan)
    if not parts:
        return "未读取到活动显示路径（可能尚未解锁或 CMP 40HX 当前无输出）。"
    return " | ".join(parts)


def open_path(path: Path) -> None:
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
    except Exception:
        subprocess.Popen(["notepad.exe", str(path)], creationflags=CREATE_NO_WINDOW)


class _NoticePopup:
    """置顶提示窗（独立线程 + tkinter；支持步骤 / 流动动画进度条 / 结果清单 / 自动关闭）。

    - progress 非 None 时显示“流动光带”动画进度条（不显示百分比数字，避免长时间停在
      同一数字被误认为卡死）；进度值只用于判断是否已完成（>=100 时显示满条）。
    - step 显示在进度条上方（当前步骤）；text 为下方说明文字。
    - items 非 None 时显示结果清单（每项 title / level / detail），用于安装完成后的
      各部分检查结果弹窗。
    """

    _PALETTES = {
        "warn": ("#b45309", "#fef3c7", "⚠", "#fde68a", "#f59e0b", "#b45309"),
        "info": ("#1d4ed8", "#dbeafe", "ℹ", "#bfdbfe", "#60a5fa", "#1d4ed8"),
        "ok": ("#15803d", "#dcfce7", "✔", "#bbf7d0", "#4ade80", "#15803d"),
        "err": ("#b91c1c", "#fee2e2", "✖", "#fecaca", "#f87171", "#b91c1c"),
    }

    def __init__(self, title: str, text: str, seconds: int = 0, icon: str = "info",
                 progress: int | None = None, daemon: bool = True,
                 step: str | None = None, items: list | None = None,
                 width: int = 600, button_text: str = "我知道了"):
        self.title = title
        self.text = text
        self.seconds = int(seconds or 0)
        self.icon = icon if icon in self._PALETTES else "info"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.closed = False
        self._daemon = bool(daemon)
        self._lock = threading.Lock()
        self._progress = None if progress is None else self._clamp(progress)
        self.step = str(step or "")
        self.items = list(items) if items else None
        self.button_text = str(button_text or "我知道了")
        self.width = max(480, int(width or 600))
        # seconds>0 时创建即开始自动关闭倒计时；也可用 set_close_after() 稍后指定
        self._close_at = (time.time() + self.seconds) if self.seconds > 0 else None

    @staticmethod
    def _clamp(value) -> int:
        try:
            return max(0, min(100, int(round(float(value)))))
        except Exception:
            return 0

    @property
    def progress(self):
        with self._lock:
            return self._progress

    def set_progress(self, percent=None, text: str | None = None, title: str | None = None,
                     step: str | None = None) -> None:
        """线程安全地更新进度值 / 当前步骤 / 说明文字 / 标题；界面线程下一次轮询时刷新。"""
        with self._lock:
            if percent is not None:
                self._progress = self._clamp(percent)
            if text is not None:
                self.text = str(text)
            if title is not None:
                self.title = str(title)
            if step is not None:
                self.step = str(step)

    def set_close_after(self, seconds: float | None) -> None:
        """设置多少秒后自动关闭；None 取消自动关闭。"""
        with self._lock:
            self._close_at = None if seconds is None else (time.time() + max(0.0, float(seconds)))

    def start(self) -> "_NoticePopup":
        self._thread = threading.Thread(target=self._run, daemon=self._daemon, name="40hx-notice")
        self._thread.start()
        return self

    def close(self) -> None:
        self.closed = True
        self._stop.set()

    def _fallback_messagebox(self) -> None:
        try:
            with self._lock:
                title, text, secs = self.title, self.text, self.seconds
                items = list(self.items or [])
            if items:
                tag = {"ok": "[成功]", "warn": "[提醒]", "fail": "[未通过]", "skip": "[跳过]"}
                text = text + "\n\n" + "\n".join(
                    f"{tag.get(str(it.get('level')), '[?]')} {it.get('title', '')}"
                    + (f"：{it.get('detail')}" if it.get("detail") else "") for it in items
                )
            flags = 0x00040000 | 0x00010000 | 0x00001000 | 0x00000001  # TOPMOST|SETFOREGROUND|SYSTEM_FOREGROUND|OK
            flags |= 0x30 if self.icon == "warn" else 0x40  # ICONWARNING / ICONINFORMATION
            u32 = ctypes.windll.user32
            fn = getattr(u32, "MessageBoxTimeoutW", None)
            # 无倒计时（如进度弹窗）时回退框最多显示 30 秒，避免阻塞/拖住进程退出
            timeout_s = secs if secs > 0 else 30
            if fn is not None:
                fn(0, text, title, flags, max(3, timeout_s) * 1000, 0)
            else:
                u32.MessageBoxW(0, text, title, flags)
        except Exception:
            pass

    @staticmethod
    def _apply_window_icon(root, tk) -> None:
        """标题栏左上角 + 任务栏图标统一使用 assets/icon.ico（失败再退回 icon.png）。"""
        try:
            set_app_user_model_id()
        except Exception:
            pass
        try:
            ico = resource_path("assets/icon.ico")
            if ico.is_file():
                root.iconbitmap(default=str(ico))
                return
        except Exception:
            pass
        try:
            png = resource_path("assets/icon.png")
            if png.is_file():
                img = tk.PhotoImage(file=str(png))
                root.iconphoto(True, img)
                root._cmp_icon_ref = img  # 挂在 root 上（同一线程对象）保持引用
        except Exception:
            pass

    def _run_ui(self) -> None:
        import tkinter as tk

        self._apply_window_icon_prepare()
        with self._lock:
            icon = self.icon
            progress = self._progress
            step = self.step
            items = list(self.items) if self.items else None
            button_text = self.button_text
        accent, soft, glyph, band1, band2, band3 = self._PALETTES.get(icon, self._PALETTES["info"])
        white = "#ffffff"
        ink = "#0f172a"
        muted = "#475569"
        border = "#e2e8f0"

        root = tk.Tk()
        # 不要把 Tk root 挂到 self 上：否则会被别的线程（主线程 / GC）回收，触发
        # Tcl_AsyncDelete: async handler deleted by the wrong thread 崩溃。root 只在弹窗线程内使用并销毁。
        self._apply_window_icon(root, tk)
        with self._lock:
            root.title(self.title)
        root.configure(bg=white)
        root.resizable(False, False)
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        tk.Frame(root, bg=accent, height=5).pack(fill="x")
        frm = tk.Frame(root, bg=white, padx=28, pady=22)
        frm.pack(fill="both", expand=True)
        wrap_w = max(380, self.width - 110)

        head = tk.Frame(frm, bg=white)
        head.pack(fill="x")
        badge = tk.Canvas(head, width=44, height=44, bg=white, highlightthickness=0, bd=0)
        badge.pack(side="left")
        badge.create_oval(2, 2, 42, 42, fill=soft, outline="")
        badge.create_text(22, 21, text=glyph, fill=accent, font=("Microsoft YaHei UI", 17, "bold"))
        lbl_head = tk.Label(head, text=self.title, font=("Microsoft YaHei UI", 15, "bold"),
                            bg=white, fg=ink, justify="left", anchor="w",
                            wraplength=max(320, wrap_w - 64))
        lbl_head.pack(side="left", padx=(12, 0), fill="x", expand=True)

        lbl_step = None
        lbl_text = None
        cv = None
        anim_items: list = []
        fill_line = None
        bar_w = max(420, self.width - 96)
        bar_h = 20
        x0 = x1 = y = 0

        def _build_rows(parent, rows) -> None:
            styles = {
                "ok": ("✔", "#15803d", "#dcfce7", "成功"),
                "warn": ("▲", "#b45309", "#fde68a", "提醒"),
                "fail": ("✖", "#b91c1c", "#fee2e2", "未通过"),
                "skip": ("–", "#64748b", "#e2e8f0", "跳过"),
            }
            for it in rows:
                lv = str(it.get("level") or "skip").lower()
                g, fg, badge_bg, label = styles.get(lv, styles["skip"])
                outer = tk.Frame(parent, bg="#f8fafc", highlightthickness=1, highlightbackground=border)
                outer.pack(fill="x", pady=(0, 5))
                line = tk.Frame(outer, bg="#f8fafc")
                line.pack(fill="x", padx=10, pady=5)
                tk.Label(line, text=label, font=("Microsoft YaHei UI", 9, "bold"), bg=badge_bg, fg=fg,
                         padx=8, pady=1).pack(side="right")
                tk.Label(line, text=g, font=("Microsoft YaHei UI", 12, "bold"), bg="#f8fafc", fg=fg,
                         width=2).pack(side="left")
                tk.Label(line, text=str(it.get("title") or ""), font=("Microsoft YaHei UI", 10, "bold"),
                         bg="#f8fafc", fg=ink, anchor="w").pack(side="left", padx=(2, 8))
                detail = str(it.get("detail") or "").strip()
                if detail and lv in ("warn", "fail"):
                    if len(detail) > 160:
                        detail = detail[:157] + "…"
                    tk.Label(outer, text=detail, font=("Microsoft YaHei UI", 9), bg="#f8fafc", fg=muted,
                             justify="left", anchor="w", wraplength=wrap_w - 24).pack(
                        fill="x", padx=(34, 10), pady=(0, 7))

        if items is not None:
            lbl_text = tk.Label(frm, text=self.text, font=("Microsoft YaHei UI", 11), justify="left",
                                bg=white, fg=muted, wraplength=wrap_w, anchor="w")
            lbl_text.pack(fill="x", anchor="w", pady=(14, 12))
            rows_box = tk.Frame(frm, bg=white)
            rows_box.pack(fill="x", pady=(0, 8))
            _build_rows(rows_box, items)
        else:
            if progress is not None:
                lbl_step = tk.Label(frm, text=step or "正在处理……",
                                    font=("Microsoft YaHei UI", 11, "bold"), bg=white, fg=accent,
                                    justify="left", anchor="w", wraplength=wrap_w)
                lbl_step.pack(fill="x", anchor="w", pady=(16, 9))
                cv = tk.Canvas(frm, width=bar_w, height=bar_h, bg=white, highlightthickness=0, bd=0)
                cv.pack(fill="x", anchor="w", pady=(0, 12))
                y = bar_h // 2
                x0, x1 = bar_h // 2, bar_w - bar_h // 2
                cv.create_line(x0, y, x1, y, width=bar_h - 6, capstyle=tk.ROUND, fill="#e2e8f0")
                fill_line = cv.create_line(x0, y, x1, y, width=bar_h - 6, capstyle=tk.ROUND,
                                           fill=band3, state="hidden")
                anim_items = [
                    cv.create_line(x0, y, x0 + 8, y, width=bar_h - 6, capstyle=tk.ROUND, fill=band1),
                    cv.create_line(x0, y, x0 + 8, y, width=bar_h - 6, capstyle=tk.ROUND, fill=band2),
                    cv.create_line(x0, y, x0 + 8, y, width=bar_h - 6, capstyle=tk.ROUND, fill=band3),
                ]
            lbl_text = tk.Label(frm, text=self.text, font=("Microsoft YaHei UI", 11), justify="left",
                                bg=white, fg=muted, wraplength=wrap_w, anchor="w")
            lbl_text.pack(fill="x", anchor="w", pady=(12, 16) if progress is not None else (14, 18))

        foot = tk.Frame(frm, bg=white)
        foot.pack(fill="x")
        tk.Button(foot, text=button_text, command=self.close, font=("Microsoft YaHei UI", 10, "bold"),
                  bg=accent, fg="#ffffff", activebackground=accent,
                  activeforeground="#ffffff", relief="flat", bd=0, padx=22, pady=7,
                  cursor="hand2", highlightthickness=0).pack(side="right")

        root.update_idletasks()
        w = max(int(root.winfo_reqwidth()), self.width)
        h = int(root.winfo_reqheight())
        try:
            sw = int(root.winfo_screenwidth())
            sh = int(root.winfo_screenheight())
            root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(24, (sh - h) // 2 - 40)}")
        except Exception:
            pass
        try:
            root.lift()
            root.focus_force()
        except Exception:
            pass

        anim_start = [time.time()]

        def _draw_bar(pct) -> None:
            if cv is None or fill_line is None:
                return
            pct_v = 0 if pct is None else max(0, min(100, int(pct)))
            done = pct_v >= 100
            cv._cmp_done = done
            if done:
                for item in anim_items:
                    cv.itemconfigure(item, state="hidden")
                cv.itemconfigure(fill_line, state="normal")
            else:
                cv.itemconfigure(fill_line, state="hidden")
                for item in anim_items:
                    cv.itemconfigure(item, state="normal")

        def _anim_tick() -> None:
            if cv is None or getattr(cv, "_cmp_done", False):
                return
            now = time.time() - anim_start[0]
            period = 2.2
            pos = (math.sin(now * 2.0 * math.pi / period) + 1.0) / 2.0  # 0..1 平滑往返
            total = (x1 - x0)
            band_len = min(170.0, max(70.0, total * 0.42))
            start = x0 + max(0.0, total - band_len) * pos
            b1 = band_len
            b2 = band_len * 0.56
            b3 = band_len * 0.24
            o2 = (b1 - b2) / 2.0
            o3 = (b1 - b3) / 2.0
            coords = (
                (anim_items[0], start, y, start + b1, y),
                (anim_items[1], start + o2, y, start + o2 + b2, y),
                (anim_items[2], start + o3, y, start + o3 + b3, y),
            )
            for item, ax, ay, bx, by in coords:
                cv.coords(item, ax, ay, bx, by)

        _draw_bar(progress)
        state = {"text": self.text, "title": self.title, "step": self.step, "progress": progress}

        def _poll() -> None:
            if self._stop.is_set() or self.closed:
                try:
                    root.destroy()
                except Exception:
                    pass
                return
            try:
                with self._lock:
                    txt, title, prog, stp, close_at = (
                        self.text, self.title, self._progress, self.step, self._close_at)
                if txt != state["text"] and lbl_text is not None:
                    lbl_text.configure(text=txt)
                    state["text"] = txt
                if title != state["title"]:
                    root.title(title)
                    lbl_head.configure(text=title)
                    state["title"] = title
                if lbl_step is not None and stp != state["step"]:
                    lbl_step.configure(text=stp or "正在处理……")
                    state["step"] = stp
                if prog is not None and prog != state["progress"]:
                    _draw_bar(prog)
                    state["progress"] = prog
                if close_at is not None and time.time() >= close_at:
                    self.close()
                    try:
                        root.destroy()
                    except Exception:
                        pass
                    return
                _anim_tick()
            except Exception:
                pass
            try:
                root.after(33, _poll)
            except Exception:
                pass

        root.after(33, _poll)
        root.mainloop()
        try:
            root.destroy()
        except Exception:
            pass

    def _apply_window_icon_prepare(self) -> None:
        try:
            set_app_user_model_id()
        except Exception:
            pass

    def _run(self) -> None:
        try:
            self._run_ui()
        except Exception:
            if not self.closed:
                self._fallback_messagebox()
        finally:
            # 在弹窗线程内回收 Tk 引用环（root <-> _poll 闭包）；否则主线程 GC 回收 root 时
            # 会触发 Tcl_AsyncDelete: async handler deleted by the wrong thread 导致进程崩溃
            try:
                import gc
                gc.collect()
            except Exception:
                pass


def popup_notice(title: str, text: str, seconds: int = 0, icon: str = "info",
                 progress: int | None = None, daemon: bool = True,
                 step: str | None = None, items: list | None = None,
                 width: int = 600, button_text: str = "我知道了"):
    """在用户桌面弹出置顶提示窗（不阻塞调用方；seconds>0 时自动关闭）。

    progress 非 None 时显示流动动画进度条（不显示百分比数字）；step 为进度条上方当前步骤文本；
    items 非 None 时显示结果清单（[{'title','level','detail'}]，用于安装结果弹窗）。
    daemon=False 时该线程会拖住进程直到弹窗关闭（供 --resume 后台进程在重启前持续显示进度）。
    返回句柄对象（调用 .close() 可立即关闭；可用 set_progress(percent, text, step, title) 更新）；
    创建失败时回退到系统 MessageBox，极端情况下返回 None，不影响主流程。
    """
    if os.environ.get("CMP40HX_NO_POPUP") == "1":
        return None
    try:
        return _NoticePopup(title, text, seconds=seconds, icon=icon,
                            progress=progress, daemon=daemon, step=step, items=items,
                            width=width, button_text=button_text).start()
    except Exception:
        return None


RESULT_GROUP_DEFS = (
    ("efi", "解锁固件与启动项",
     ("efi_deployed", "boot_entry", "cfg_sm", "cfg_audio", "cfg_devid", "cfg_rebar", "cfg_display",
      "efi_log", "efi_backup", "esp", "audio_result")),
    ("device", "显卡与官方驱动", ("device_live",)),
    ("display", "显示解锁配置", ("display_registry", "display_dpplus", "display")),
    ("compute", "算力解锁", ("compute",)),
    ("pcie", "PCIe 链路与任务", ("pcie", "registry_link", "task_gen3", "pcie_pause")),
    ("power", "电源保护设置", ("power",)),
    ("runtime", "内置文件与运行目录", ("pkg_core", "runtime_copy")),
)


def result_report_rows(res: dict) -> list[dict]:
    """把 verify_all 结果按“部分”汇总为结果弹窗清单（成功 / 提醒 / 未通过 / 跳过）。"""
    items = list(res.get("items") or [])
    used: set = set()
    rank = {"skip": 0, "ok": 1, "warn": 2, "fail": 3}

    def _lv(rows: list) -> tuple:
        lv = max((str(x.get("level") or "skip") for x in rows), key=lambda s: rank.get(s, 0))
        detail = ""
        if lv in ("fail", "warn"):
            bad = [x for x in rows if x.get("level") == lv]
            detail = "；".join(f"{x.get('title')}: {x.get('detail')}" for x in bad[:2])
        return lv, detail

    rows: list[dict] = []
    for _gid, title, ids in RESULT_GROUP_DEFS:
        got = [x for x in items if x.get("id") in ids]
        if not got:
            continue
        used.update(x.get("id") for x in got)
        lv, detail = _lv(got)
        rows.append({"title": title, "level": lv, "detail": detail})
    rest = [x for x in items if x.get("id") not in used]
    if rest:
        lv, detail = _lv(rest)
        rows.append({"title": "其他检查", "level": lv, "detail": detail})
    return rows


def popup_result_report(res: dict, log=None) -> "_NoticePopup | None":
    """第二次重启进入桌面后校验完成时弹出：逐项显示各部分是否修改成功。"""
    if os.environ.get("CMP40HX_NO_POPUP") == "1":
        return None
    rows = result_report_rows(res)
    counts = res.get("counts") or {}
    passed = bool(res.get("passed"))
    nf = int(counts.get("fail", 0) or 0)
    nw = int(counts.get("warn", 0) or 0)
    if passed and not nw:
        title, icon = "安装完成 · 全部修改成功", "ok"
        text = "以下各部分均已生效（重启后自动校验通过）。"
    elif passed:
        title, icon = "安装完成 · 各部分已生效", "warn"
        text = f"核心部分全部成功，另有 {nw} 项提醒（详见下方及桌面安装日志）。"
    else:
        title, icon = f"安装结果 · {nf} 项未通过", "err"
        text = "标红的项目未通过，请查看详情并按建议处理，或重新运行“一键执行”。"
    _log(log, f"在桌面弹出安装结果：{title}（成功 {counts.get('ok', 0)} / 提醒 {nw} / 未通过 {nf}）")
    return popup_notice(title, text, icon=icon, items=rows, width=620,
                        daemon=False, seconds=300, button_text="关闭")


def popup_resume_failure(message: str, advice: str = "", log=None,
                         title: str = "显卡驱动自动安装失败",
                         heading: str = "第二次重启后自动安装 NVIDIA 官方显卡驱动时失败，安装流程已停止。") -> "_NoticePopup | None":
    """第二次重启续跑阶段失败时弹窗提醒（非后台 daemon，保持到用户关闭或 5 分钟自动关闭）。"""
    if os.environ.get("CMP40HX_NO_POPUP") == "1":
        return None
    msg = str(message or "未知错误")
    fix = str(advice or "请重新运行“一键执行”；若仍失败，请查看桌面上的安装日志。")
    items = [
        {"title": "失败原因", "level": "fail", "detail": msg},
        {"title": "处理建议", "level": "warn", "detail": fix},
    ]
    lp = install_log_path()
    text = heading + ("\n本次安装日志：" + str(lp) if lp else "") + "\n请按下面建议处理后重新运行工具。"
    _log(log, f"在桌面弹出失败提醒：{title}（{msg[:120]}）")
    return popup_notice(title, text, icon="err", items=items, width=620,
                        daemon=False, seconds=300, button_text="关闭")


def shutdown_restart(delay_seconds: int = 5, notice: str | None = None, notice_title: str = "请不要关闭电脑") -> None:
    """发出定时重启命令；notice 非空时同时在桌面弹出置顶提示（自动在重启前关闭）。"""
    subprocess.Popen(
        ["shutdown.exe", "/r", "/t", str(delay_seconds), "/c", "CMP40HX 解锁：即将重启"],
        creationflags=CREATE_NO_WINDOW,
    )
    if notice:
        popup_notice(notice_title, notice, seconds=max(3, int(delay_seconds) - 1), icon="warn")


# =========================================================================== #
# v3.2.1 上游整合层（2026-12：官方 FULL EFI / 官方显示栈 / 高刷恒频补丁 /
#                    电源保护 / 三级校验 / 一键续跑 / dry-run）
# 说明：以下定义在运行时覆盖本文件前部的旧版同名实现，保留旧常量与旧解析器
#       以兼容自检；新逻辑全部使用官方 40HXInstaller v3.2.1。
# =========================================================================== #
APP_VERSION = "1.7.0"

V330_DIR_REL = "assets/vendor/v330"
V321_DIR_REL = V330_DIR_REL  # 兼容旧引用名
ESP_EFI_PATH = r"\EFI\40HX\40HXUNLK.EFI"
ESP_DESC = "40HX Unlock"
ESP_LEGACY_EFI_DIR = r"\EFI\40HX-DIAG"
ESP_LEGACY_EFI_PATH = r"\EFI\40HX-DIAG\40HX-DISP.EFI"
ESP_LEGACY_DESC = "40HX Display Unlock Test"
ESP_DISPLAY_CFG = r"\EFI\40HX\DISPLAY.CFG"
DISPLAY_CFG_ENABLED = b"CMP40HX_DISPLAY_V1=1\n"
DISPLAY_CFG_DISABLED = b"CMP40HX_DISPLAY_V1=0\n"
ESP_SM_CFG = r"\EFI\40HX\SM.CFG"
SM_CFG_ENABLE = b"CMP40HX_SM_UNLOCK_V1=1\n"
SM_CFG_DISABLE = b"CMP40HX_SM_UNLOCK_V1=0\n"
ESP_AUDIO_CFG = r"\EFI\40HX\AUDIO.CFG"
AUDIO_CFG_ENABLE = b"CMP40HX_AUDIO_V1=1\n"
AUDIO_CFG_DISABLE = b"CMP40HX_AUDIO_V1=0\n"
EFI_AUDIO_MARKER = b"CMPUNLOCKER-AUDIO: POLICY file="
EFI_AUDIO_CHAIN_MARKER = b"CMPUNLOCKER-HDA-CHAIN"
# v3.3.0：EFI 磁盘日志开关（NOLOG.CFG）：=1 禁用 EFI 写 ESP 日志（S4 / 快速启动安全），=0 或缺失 = 记录日志
ESP_NOLOG_CFG = r"\EFI\40HX\NOLOG.CFG"
NOLOG_CFG_DISABLE = b"CMP40HX_NOLOG_V1=1\n"   # 禁用 EFI 磁盘日志
NOLOG_CFG_ENABLE = b"CMP40HX_NOLOG_V1=0\n"    # 恢复 EFI 磁盘日志
EFI_NOLOG_MARKER = b"CMPUNLOCKER-NOLOG: POLICY file="
# 旧版独立音频链（40HX HDA → 40HXHDA.EFI）：仅保留用于清理 / 迁移与历史日志解析
ESP_AUDIO_EFI = r"\EFI\40HX\40HXHDA.EFI"
AUDIO_BOOT_DESC = "40HX HDA"
AUDIO_LOG_ESP = r"\EFI\40HX\HDAEXP.TXT"
AUDIO_EFI_FILE = None
EXPECTED_AUDIO_SHA256 = "74841d615347acbb97e82d6c5b2b6a48dd60693bffe7d2c8df254d3789b62505"
AUDIO_EFI_SIZE = 103936
# v3.3.0 新显示配置：ASUS RTX 2070 软件 VBIOS（用户自备 222744.rom；328,192 字节 Option ROM 或 1,047,040 字节整卡）
RTX2070_ROM_SIZE = 328192
RTX2070_DUMP_SIZE = 1047040
DISPLAY_BACKUP_NAME = "CMP40HXDisplayBackupV1"
DISPLAY_PROFILE = {
    "AdapterType": 1,
    "EnableMsHybrid": 0,
    "EnableGpuFirmware": 0,
    "RmDisableGspLoad": 1,
    "RmDpuHdcpOffload": 0,
    "RmDisableHdcp22": 1,
    "RMHdcpOffload": 0,
    "RMDisableDispNotifyCfgCmd": 1,
    "RMEnableIMP": 0,
    "RmDisableDisplayMux": 17,
    "RMDisableOptimalPowerForPadlinkPll": 1,
    "RMDisableDispClkDisablement": 1,
    "RmDispLowPowerFeatures": 0,
    "RmDispInitLatencyDispclkOptimization": 0,
    "RMI2cValidatedPortMask": 1023,
    "RMI2cRevalidateDdcPortWAR": 1,
}
DISPLAY_HAZARD_KEYS = ("RmDisableGsp", "RmDisableDisplay", "EdidLock", "DevicesConnected", "DisableDynamicPstate")

EXPECTED_V19_LEN = 327168
EXPECTED_V19_STRIPE_SHA256 = "3f9435842bc75e8aaa243b75a7258d61c7b392f77d865c9c9bddd2842aa83a7a"
# 0.06 变体 J1 DP++ 镜像 + 显存恒频补丁（12 字节 + ROM[3] 校验和）
EXPECTED_V19_DPPLUS_STRIPE_SHA256 = "45b1069f7ca046dd01798b36798c478d041cdf063005a5e584ae247fb28e7690"
STRIPE_PS0_OFF = 0x2BB70
STRIPE_PS3_OFF = 0x2BC33
STRIPE_SUM_OFF = 0x4E1FF
STRIPE_PS0_ORIG = bytes((0x95, 0x01, 0x95, 0x41, 0x65, 0x00))
STRIPE_PS3_ORIG = bytes((0x89, 0x13, 0x89, 0x53, 0xE2, 0x04))
STRIPE_FAST = bytes((0x59, 0x1B, 0x59, 0x5B, 0xD6, 0x06))

OC_ROOT = INSTALLER_STATE_DIR
OC_INSTALL_DIR = OC_ROOT / "install"
OC_DRIVER_DIR = OC_ROOT / "driver"
OC_ONE_DIR = OC_ROOT / "oneclick"
OC_STATE_FILE = OC_ONE_DIR / "state.json"
OC_RESULT_FILE = OC_ONE_DIR / "result.txt"
OC_RESUME_TASK_NAME = "40HX OneClick Resume"
OC_GLOBAL_LOCK_NAME = "Global\\40HXUnlockOneClick"
OFFICIAL_DRIVER_URL = (
    "https://us.download.nvidia.com/Windows/621.40/"
    "621.40-desktop-win10-win11-64bit-international-dch-whql.exe"
)
OFFICIAL_DRIVER_FILENAME = "621.40-desktop-win10-win11-64bit-international-dch-whql.exe"
POWER_SNAP_DIR = WORK_DIR / "power"
POWER_SNAP_FILE = POWER_SNAP_DIR / "snapshot.json"
DRIVER_MIN_BYTES = 50 * 1024 * 1024

BUNDLED_EFIS = {
    "v330": {
        "file": "assets/vendor/v330/efi/40HXUNLK-v3.3.0-full.efi",
        "sha256": "09877371bd0e4c01bf14a0a0667611b3bc191b6d613b24cfeb3a2e1230740dc4",
        "size": 547840,
        "label": "v3.3.0 官方 FULL EFI（算力 / RT / Gen3 + ASUS 显示配置 + DEVID + HDA 音频 + NOLOG）",
    },
    # 自编译 v3.3.0 FULL EFI（本地补丁：SM.CFG / --no-sm-unlock 运行时切换 +2 SM 解锁；其余与官方 3.3.0 一致，含音频与 NOLOG）
    "v330_sm": {
        "file": "assets/vendor/v330/efi/40HXUNLK-v3.3.0-sm.efi",
        "sha256": "313db4d98f7acc43a21565e6d64c5f84b8ac7efab5047b1b0df26a486df6ccbc",
        "size": 551424,
        "label": "v3.3.0 FULL EFI（自编译 · SM 解锁可切换：SM.CFG；含官方音频 / NOLOG）",
    },
}
BUNDLED_INSTALLERS = {
    "v330": {
        "file": "assets/vendor/v330/40HXInstaller.exe",
        "sha256": "e079df60cfb490b91674021588a7e423492f90988868fee668eed193bec1cc34",
        "size": 8523776,
        "kind": "v3.3.0",
        "label": "v3.3.0 安装器（官方：RTX 2070 / V19 / DP++ 显示 · HDA 音频 · NOLOG · DEVID · ReBAR · -gen3 / -gen2-only / -gen3-disable）",
    },
}
BUNDLED_CHECK = {
    "file": "assets/vendor/v330/40HXCheck.exe",
    "sha256": "3d3b639f9ac18cd7a68900326476be51c2c775bbb28f4df54526df2d85bfd766",
    "size": 7583232,
}
BUNDLED_UNINSTALLER = {
    "file": "assets/vendor/v330/40HXUninstaller.exe",
    "sha256": "33d059497c8f75e092250403fa4f43f47d94282266df607891e46bf311caf364",
    "size": 3815936,
}
BUNDLED_V19 = {
    "file": "assets/vendor/v330/v19/cmp40hx_v19.bin",
    "sha256": "dfe7ed94af32ba160c79ca43cbbfd66d9cb77dbb5741d1772b27299b0f838e84",
    "size": 327168,
}
# 兼容旧键名 / 旧代码引用（v321 → 3.3.0 对应版本）
BUNDLED_EFIS["v321"] = BUNDLED_EFIS["v330"]
BUNDLED_EFIS["v320"] = BUNDLED_EFIS["v330"]
BUNDLED_EFIS["v321_sm"] = BUNDLED_EFIS["v330_sm"]
BUNDLED_INSTALLERS["v321"] = BUNDLED_INSTALLERS["v330"]
BUNDLED_INSTALLERS["v320"] = BUNDLED_INSTALLERS["v330"]


def vendor_v330_dir() -> Path:
    return vendor_dir() / "v330"


def vendor_v321_dir() -> Path:
    return vendor_v330_dir()


vendor_v320_dir = vendor_v321_dir


def _vendor_module(name: str):
    """加载上游 vendor 模块；显示脚本优先使用 v3.3.0 版本。"""
    vd = str(vendor_dir())
    dv = str(vendor_dir() / "v330" / "display")
    for d in (vd, dv):
        if d not in sys.path:
            sys.path.append(d)
    with contextlib.suppress(ValueError):
        sys.path.remove(dv)
    sys.path.insert(0, dv)
    return importlib.import_module(name)


def _verify_bundled(meta: dict) -> Path | None:
    p = resource_path(meta["file"])
    try:
        if not p.is_file():
            return None
        if meta.get("size") is not None and p.stat().st_size != meta["size"]:
            return None
        if hashlib.sha256(p.read_bytes()).hexdigest() != meta["sha256"]:
            return None
        return p
    except OSError:
        return None


def _norm_efi_kind(kind: str = "v330") -> str:
    """规范化 EFI 种类名：v330 / v330_sm（兼容 v321 / sm / custom 等旧写法）。"""
    k = str(kind or "v330")
    if k in ("v330", "v321", "v320", "allinone", "full", "official"):
        return "v330"
    if k in ("v330_sm", "v321_sm", "v321_audio", "sm", "custom", "custom_audio"):
        return "v330_sm"
    return k


def bundled_efi_path(kind: str = "v330") -> Path | None:
    """返回内置 v3.3.0 FULL EFI（缺失或哈希不符返回 None）。

    kind="v330"/"official"/"full" → 官方原版；kind="v330_sm"/"sm"/"custom" → 自编译 SM 可切换版。
    """
    meta = BUNDLED_EFIS.get(_norm_efi_kind(kind))
    if not meta:
        return None
    return _verify_bundled(meta)


def bundled_installer_path() -> Path | None:
    """返回内置官方 v3.3.0 40HXInstaller.exe（缺失/哈希/版本不符返回 None）。"""
    meta = BUNDLED_INSTALLERS["v330"]
    p = _verify_bundled(meta)
    if p is None:
        return None
    info = detect_installer_kind(p)
    if info.get("kind") != "v3.3.0":
        return None
    return p


def bundled_check_path() -> Path | None:
    return _verify_bundled(BUNDLED_CHECK)


def bundled_uninstaller_path() -> Path | None:
    return _verify_bundled(BUNDLED_UNINSTALLER)


def bundled_v19_path() -> Path | None:
    return _verify_bundled(BUNDLED_V19)


# --------------------------------------------------------------------------- #
# SM 解锁切换（自编译 v3.2.1 FULL EFI + ESP \EFI\40HX\SM.CFG）
# --------------------------------------------------------------------------- #
def efi_meta_for_mode(sm_unlock: bool, audio_unlock: bool = False) -> dict:
    """按用户选择的功能选 EFI（v3.3.0）：

    sm_unlock=True → 官方原版（36 SM）；False → 自编译 SM 可切换版（SM.CFG=0 → 保持 34 SM）。
    音频 / NOLOG 不再影响 EFI 选择：官方与自编译版均内置（分别由 AUDIO.CFG / NOLOG.CFG 控制）。
    """
    return BUNDLED_EFIS["v330"] if sm_unlock else BUNDLED_EFIS["v330_sm"]


def efi_kind_for_mode(sm_unlock: bool, audio_unlock: bool = False) -> str:
    return "v330" if sm_unlock else "v330_sm"


def custom_sm_efi_sha() -> str:
    return str(BUNDLED_EFIS.get("v330_sm", {}).get("sha256") or "")


def custom_audio_efi_sha() -> str:
    # v3.3.0 起音频已并入官方 FULL EFI，不再有独立音频版 EFI
    return ""


def official_efi_sha() -> str:
    return str(BUNDLED_EFIS.get("v330", {}).get("sha256") or "")


def parse_sm_cfg(raw) -> str:
    if raw is None:
        return "missing"
    if raw == SM_CFG_ENABLE:
        return "enabled"
    if raw == SM_CFG_DISABLE:
        return "disabled"
    return "invalid"


def parse_audio_cfg(raw) -> str:
    if raw is None:
        return "missing"
    if raw == AUDIO_CFG_ENABLE:
        return "enabled"
    if raw == AUDIO_CFG_DISABLE:
        return "disabled"
    return "invalid"


def parse_nolog_cfg(raw) -> str:
    """NOLOG.CFG 解析：disabled=EFI 磁盘日志已禁用（=1）；enabled=日志开启（=0）；missing=未写入（默认开启）；invalid=内容无效。"""
    if raw is None:
        return "missing"
    if raw == NOLOG_CFG_DISABLE:
        return "disabled"
    if raw == NOLOG_CFG_ENABLE:
        return "enabled"
    return "invalid"


def runtime_efi_info() -> dict:
    """检测固定运行目录里的 40HXUNLK.EFI 属于官方版 / 自编译 SM 版 / 自编译音频版。"""
    p = OC_INSTALL_DIR / "data" / "files" / "40HXUNLK.EFI"
    out = {"path": str(p), "exists": p.is_file(), "mode": "missing", "sha256": ""}
    if not out["exists"]:
        return out
    try:
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return out
    out["sha256"] = sha
    if sha and sha == custom_sm_efi_sha():
        out["mode"] = "custom"
    elif sha and sha == official_efi_sha():
        out["mode"] = "official"
    else:
        out["mode"] = "unknown"
    return out


def runtime_sm_unlock_mode() -> bool | None:
    """从运行目录 EFI 推断当前模式：True=官方/开 SM，False=自编译/可关 SM，None=未知。"""
    mode = runtime_efi_info().get("mode")
    if mode == "custom":
        return False
    if mode == "official":
        return True
    return None


def current_efi_mode(sm_unlock: bool | None = None) -> bool:
    """解析本次应使用的 EFI 模式（显式参数 > 运行目录现有 EFI > 官方默认开 SM）。"""
    if sm_unlock is not None:
        return bool(sm_unlock)
    det = runtime_sm_unlock_mode()
    return True if det is None else det


def write_sm_policy(sm_unlock: bool, log=None) -> dict:
    """写 ESP \\EFI\\40HX\\SM.CFG（1=开 +2 SM / 0=保持 34 SM）并逐字节回读。"""
    require_admin()
    blob = SM_CFG_ENABLE if sm_unlock else SM_CFG_DISABLE
    with _esp_mounted(log) as letter:
        dir_path = Path(f"{letter}:\\EFI\\40HX")
        dir_path.mkdir(parents=True, exist_ok=True)
        p = Path(f"{letter}:{ESP_SM_CFG}")
        p.write_bytes(blob)
        got = p.read_bytes()
        if got != blob:
            raise RuntimeError(f"写入 {ESP_SM_CFG} 后回读内容不一致。")
    _log(
        log,
        f"已写入 ESP 策略文件 {ESP_SM_CFG} = {blob.decode('ascii').strip()}（"
        + ("SM 解锁开启：健康卡 36 SM / 2304 CUDA；官方或自编译 EFI 均生效" if sm_unlock
           else "SM 解锁关闭：保持 34 SM / 2176 CUDA（需自编译 v3.2.1 FULL EFI）")
        + "）",
        "ok",
    )
    return {"exists": True, "enabled": bool(sm_unlock), "state": parse_sm_cfg(blob)}


def bundled_installer_info() -> dict:
    meta = BUNDLED_INSTALLERS["v330"]
    p = bundled_installer_path()
    raw = resource_path(meta["file"])
    if p is None:
        info = detect_installer_kind(raw)
        info.update(
            {
                "exists": False,
                "path": str(raw),
                "bundled": True,
                "label": meta["label"],
                "note": "内置 v3.3.0 官方安装器缺失、版本不符或 SHA256 校验失败",
            }
        )
        return info
    info = detect_installer_kind(p)
    info.update({"path": str(p), "bundled": True, "label": meta["label"]})
    return info


# 启动完整性检查项（v1.4.5）：这些文件缺失/哈希不符时，启动兜底会提示用户
# 关闭杀毒软件 / 加排除 / 重新解压完整发布包。
STARTUP_REQUIRED_SCRIPTS = (
    ("assets/vendor/v330/display/verify_display_state.py", "显示状态验证脚本 verify_display_state.py"),
    ("assets/vendor/v330/display/patch_vbios.py", "VBIOS 补丁脚本 patch_vbios.py"),
)


def startup_integrity_report() -> dict:
    """启动前只读检查关键组件是否齐全且 SHA256 匹配。

    典型失败场景：
    - 杀毒软件把 40HXInstaller.exe 误报为 Trojan:Script/Wacatac.B!ml 并隔离
      （单文件 exe 启动时解压到 %TEMP%\\_MEI*，隔离后运行时缺文件）；
    - 临时目录被清理策略清空 / 解压被拦截导致组件不完整。
    """
    items: list[dict] = []
    specs = (
        ("installer", "官方安装器 40HXInstaller.exe（v3.3.0）", BUNDLED_INSTALLERS["v330"]),
        ("check", "官方状态检查器 40HXCheck.exe", BUNDLED_CHECK),
        ("uninstaller", "官方卸载器 40HXUninstaller.exe", BUNDLED_UNINSTALLER),
        ("efi", "官方 FULL EFI 40HXUNLK-v3.3.0-full.efi", BUNDLED_EFIS["v330"]),
        ("efi_sm", "自编译 FULL EFI（SM 解锁可切换）40HXUNLK-v3.3.0-sm.efi", BUNDLED_EFIS["v330_sm"]),
        ("v19", "官方原版 V19 镜像 cmp40hx_v19.bin", BUNDLED_V19),
    )
    for key, label, meta in specs:
        p = resource_path(meta["file"])
        it = {
            "id": key,
            "label": label,
            "rel": meta["file"],
            "path": str(p),
            "sha256": meta.get("sha256", ""),
            "size": meta.get("size"),
            "state": "ok",
            "detail": "",
        }
        try:
            if not p.is_file():
                it["state"] = "missing"
                it["detail"] = "文件不存在（可能被杀毒软件隔离/删除，或发布包未完整解压）"
            else:
                st = p.stat()
                if meta.get("size") is not None and st.st_size != meta["size"]:
                    it["state"] = "size"
                    it["detail"] = f"大小不符：{st.st_size} 字节（应为 {meta['size']} 字节）"
                else:
                    got = hashlib.sha256(p.read_bytes()).hexdigest()
                    if got != meta["sha256"]:
                        it["state"] = "hash"
                        it["detail"] = f"SHA256 不符：{got[:16]}…（应为 {meta['sha256'][:16]}…）"
        except OSError as exc:
            it["state"] = "error"
            it["detail"] = f"读取失败：{exc}"
        items.append(it)
    for rel, label in STARTUP_REQUIRED_SCRIPTS:
        p = resource_path(rel)
        ok = p.is_file()
        items.append(
            {
                "id": rel,
                "label": label,
                "rel": rel,
                "path": str(p),
                "sha256": "",
                "size": p.stat().st_size if ok else None,
                "state": "ok" if ok else "missing",
                "detail": "" if ok else "文件不存在（可能被杀毒软件隔离/删除，或发布包未完整解压）",
            }
        )
    bad = [it for it in items if it["state"] != "ok"]
    assets_dir = resource_path("assets")
    return {
        "ok": not bad,
        "items": items,
        "bad": bad,
        "assets_dir": str(assets_dir),
        "assets_exists": assets_dir.is_dir(),
    }


def startup_integrity_log_text(report: dict) -> str:
    """把启动完整性报告格式化为可写入日志的文本。"""
    lines = [
        f"time={time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"version={APP_VERSION}",
        f"ok={report.get('ok')}",
        f"assets_dir={report.get('assets_dir')} exists={report.get('assets_exists')}",
    ]
    for it in report.get("items") or []:
        detail = f"  detail={it['detail']}" if it.get("detail") else ""
        lines.append(f"[{it['state']}] {it['rel']} -> {it['path']}{detail}")
    return "\n".join(lines) + "\n"


def detect_installer_kind(path) -> dict:
    """识别 40HXInstaller.exe：v3.3.0 / v3.2.1 / v3.2.0 / v3.1.5 / v3.1.0 / legacy / unknown。"""
    p = Path(path).expanduser()
    base = {
        "exists": False, "kind": "missing", "sha256": "", "size": 0,
        "devid_aware": False, "display_aware": False, "note": "", "has_task": False,
        "has_gen3_enable": False, "has_devid_swap": False, "devid_cfg": False,
        "has_gen2": False, "has_gsp": False, "has_pcie_resume": False,
        "has_dpplus": False, "gen2_aware": False, "gsp_aware": False,
        "has_audio": False, "has_nolog": False, "has_rtx2070": False,
    }
    if not p.is_file():
        return base
    data = p.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    has_task = b"-task" in data
    has_gen3_enable = b"-gen3-enable" in data
    has_devid_swap = b"-devid-swap" in data
    has_display = b"-display-enable-swap" in data and b"-display-status" in data
    devid_cfg = b"DEVID.CFG" in data
    display_cfg = b"DISPLAY.CFG" in data
    # v3.2.1 新能力特征：Gen2-only / V19 GSP 配置 / PCIe 暂停恢复
    has_gen2 = b"-gen2-only" in data
    has_gsp = b"-display-enable-swap-gsp" in data
    has_pcie_resume = b"-pcie-resume" in data
    # 上游 7d56b33 起：J1 DP++（-display-enable-dpplus / -display-enable-dpplus-gsp）
    has_dpplus = b"-display-enable-dpplus" in data and b"-display-enable-dpplus-gsp" in data
    # v3.3.0：HDA 音频（-audio / -noaudio）、NOLOG.CFG、RTX 2070 软件 VBIOS（222744.rom）
    has_audio = b"-audio" in data and b"-noaudio" in data and b"AUDIO.CFG" in data
    has_nolog = b"NOLOG.CFG" in data and b"CMP40HX_NOLOG_V1" in data
    has_rtx2070 = b"222744" in data or b"RTX 2070" in data
    if has_display and display_cfg and devid_cfg and has_dpplus and has_audio and has_nolog:
        kind = "v3.3.0"
        note = ("v3.3.0 官方安装器（RTX 2070 / V19 / DP++ 显示 · HDA 音频 · NOLOG.CFG · DEVID · ReBAR · "
                "-gen3 / -gen2-only / -gen3-disable；已移除 -gen3-enable / -gen2-enable / -task）")
        devid_aware = True
        display_aware = True
    elif has_display and display_cfg and devid_cfg and has_gen2 and has_gsp and has_pcie_resume:
        kind = "v3.2.1"
        note = (
            ("v3.2.1+DP++ 安装器（上游 7d56b33 自编译：J1 DP++ / 内置 V19 生成 / V19 GSP / Gen2-only / PCIe 恢复 / "
             "-display-enable / -devid-swap / -gen3-enable）" if has_dpplus else
             "v3.2.1 官方安装器（内置 V19 生成 / V19 GSP / Gen2-only / PCIe 恢复 / "
             "-display-enable / -devid-swap / -gen3-enable）")
        )
        devid_aware = True
        display_aware = True
    elif has_display and display_cfg and devid_cfg:
        kind = "v3.2.0"
        note = "v3.2.0 官方安装器（-display-enable / -display-enable-swap / -display-disable / -devid-swap / -gen3-enable；无 Gen2-only / V19 GSP）"
        devid_aware = True
        display_aware = True
    elif has_gen3_enable and has_devid_swap:
        kind = "v3.1.5"
        note = "v3.1.5+（-gen3-enable / -devid-swap；无官方显示配置）"
        devid_aware = True
        display_aware = False
    elif has_task and b"-gen3" in data:
        kind = "v3.1.0"
        note = "v3.1.0（-task / -gen3；无 DEVID 切换）"
        devid_aware = False
        display_aware = False
    elif has_gen3_enable:
        kind = "legacy"
        note = INSTALLER_LEGACY_NOTE
        devid_aware = False
        display_aware = False
    else:
        kind = "unknown"
        note = "未识别的安装器版本"
        devid_aware = False
        display_aware = False
    return {
        "exists": True, "kind": kind, "note": note, "sha256": sha, "size": len(data),
        "has_task": has_task, "has_gen3_enable": has_gen3_enable,
        "has_devid_swap": has_devid_swap, "devid_cfg": devid_cfg,
        "has_gen2": has_gen2, "has_gsp": has_gsp, "has_pcie_resume": has_pcie_resume,
        "has_dpplus": has_dpplus, "has_audio": has_audio, "has_nolog": has_nolog,
        "has_rtx2070": has_rtx2070,
        "gen2_aware": bool(has_gen2 and display_aware),
        "gsp_aware": bool(has_gsp and display_aware),
        "devid_aware": bool(devid_aware and devid_cfg),
        "display_aware": bool(display_aware),
    }


def installer_devid_problem(kind: dict | None, live_dev: str | None) -> str | None:
    dev = (live_dev or "").lower()
    if dev not in ("1f07", "1f06"):
        return None
    k = (kind or {}).get("kind")
    if (kind or {}).get("devid_aware") and k in ("v3.3.0", "v3.2.1", "v3.2.0", "v3.1.5"):
        return None
    note = (kind or {}).get("note") or "未识别版本"
    return (
        f"40HXInstaller.exe 是“{note}”，不支持 DEVID 切换后的 1F07 / 1F06（-gen3 会报 "
        "No NVIDIA CMP 40HX found）。请使用本工具内置的 v3.3.0 官方安装器（或清空安装器栏）。"
    )


def validate_efi_file(path) -> dict:
    """校验 UEFI 解锁器并识别是否为官方 v3.2.1 FULL EFI。"""
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"文件不存在：{p}")
    data = p.read_bytes()
    if len(data) < 8192:
        raise ValueError("文件过小，不是有效的 UEFI 应用程序（.efi）。")
    if data[:2] != b"MZ":
        raise ValueError("不是 PE/COFF 格式的 .efi 文件（缺少 MZ 头）。")
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 0x70 > len(data) or data[pe_off : pe_off + 4] != b"PE\x00\x00":
        raise ValueError("缺少 PE\\0\\0 签名，不是有效的 x86-64 UEFI 应用（.efi）。")
    if struct.unpack_from("<H", data, pe_off + 4)[0] != 0x8664:
        raise ValueError("不是 x86-64 UEFI 应用（PE machine 应为 0x8664）。")
    opt = pe_off + 24
    if struct.unpack_from("<H", data, opt)[0] != 0x20B:
        raise ValueError("不是 PE32+（64 位）UEFI 应用。")
    if struct.unpack_from("<H", data, opt + 68)[0] != 10:
        raise ValueError("不是 EFI 应用子系统（Subsystem 应为 10）。")
    if any(tag in p.name.lower() for tag in ("zero", "fixture", "logcheck", "readonly")):
        raise ValueError("该文件名像是 ZERO / 测试 / 只读镜像，不能用于显示解锁。")
    markers = {
        "display_cfg_reader": ESP_DISPLAY_CFG.encode("utf-16le") in data,
        "display_policy": b"CMPUNLOCKER-DISPLAY: POLICY file=" in data,
        "fuse_display_v2": b"FUSE_DISPLAY_V2 READY devid=" in data,
        "image_v330": (b"version=3.3.0" in data) or (b"image_version=3.3.0" in data),
        "image_v321": (b"version=3.2.1" in data) or (b"image_version=3.2.1" in data),
        "image_v320": (b"version=3.2.0" in data) or (b"image_version=3.2.0" in data),
        "rebar_cfg_reader": ESP_REBAR_CFG.encode("utf-16le") in data,
        "devid_cfg_reader": ESP_DEVID_CFG.encode("utf-16le") in data,
        "devid_policy": EFI_DEVID_MARKER in data,
        "sm_cfg_reader": ESP_SM_CFG.encode("utf-16le") in data,
        "sm_unlock_policy": EFI_SM_MARKER in data,
        "audio_cfg_reader": ESP_AUDIO_CFG.encode("utf-16le") in data,
        "audio_policy": EFI_AUDIO_MARKER in data,
        "audio_chain": EFI_AUDIO_CHAIN_MARKER in data,
        "nolog_cfg_reader": ESP_NOLOG_CFG.encode("utf-16le") in data,
        "nolog_policy": EFI_NOLOG_MARKER in data,
    }
    image_v33x = markers["image_v330"]
    image_v32x = markers["image_v321"] or markers["image_v320"]
    official_full_330 = bool(
        image_v33x
        and all(markers[k] for k in ("display_cfg_reader", "display_policy", "fuse_display_v2"))
        and markers["audio_policy"]
        and markers["nolog_policy"]
    )
    official_full = official_full_330 or bool(
        all(markers[k] for k in ("display_cfg_reader", "display_policy", "fuse_display_v2"))
        and image_v32x
    )
    custom_sm = bool(
        (official_full_330 and markers["sm_cfg_reader"] and markers["sm_unlock_policy"])
        or (official_full and image_v32x and markers["sm_cfg_reader"] and markers["sm_unlock_policy"])
    )
    custom_audio = bool(
        official_full and image_v32x and not image_v33x and custom_sm
        and markers["audio_cfg_reader"] and markers["audio_policy"] and markers["audio_chain"]
    )
    legacy_policy = (
        EFI_POLICY_MARKERS[0] in data and EFI_POLICY_MARKERS[1] in data
    )
    gates7 = markers["fuse_display_v2"] or (EFI_7GATE_DIGEST in data)
    tpc_unlock = (b"FUSE_SHADOWS" in data) or (EFI_TPC_MARKER in data)
    silent = b"UNLOCKED (SS0" not in data
    if official_full_330:
        if custom_sm:
            variant = "v3.3.0 自编译 FULL（SM 解锁可切换：SM.CFG）"
            variant_note = ("基于上游官方 v3.3.0 源码的本地修改版（非上游官方发布）：SM.CFG=0 时跳过 TPC +2 SM 解锁保持 34 SM；"
                            "音频（AUDIO.CFG）、NOLOG.CFG、显示 / DEVID / ReBAR 与官方 3.3.0 一致")
        else:
            variant = "v3.3.0 官方 FULL（算力/RT/Gen3 + 显示配置 + DEVID + HDA 音频 + NOLOG）"
            variant_note = "上游官方 v3.3.0 FULL EFI；音频由 AUDIO.CFG 控制、EFI 日志由 NOLOG.CFG 控制"
    elif official_full:
        if markers["image_v321"] and custom_audio:
            variant = "v3.2.1 自编译 FULL（SM 解锁可切换 + 音频输出合并：SM.CFG / AUDIO.CFG）"
            variant_note = "旧版 v3.2.1 自编译音频版 EFI（建议升级到 v3.3.0）"
        elif markers["image_v321"] and custom_sm:
            variant = "v3.2.1 自编译 FULL（SM 解锁可切换：SM.CFG）"
            variant_note = "旧版 v3.2.1 自编译 SM EFI（建议升级到 v3.3.0）"
        elif markers["image_v321"]:
            variant = "v3.2.1 官方 FULL（旧版，建议升级到 v3.3.0）"
            variant_note = "上游官方 v3.2.1 FULL EFI；音频需升级到 v3.3.0 官方 FULL（AUDIO.CFG）"
        else:
            variant = "v3.2.0 官方 FULL（旧版，建议升级到 v3.3.0）"
            variant_note = "上游官方 v3.2.0 FULL EFI"
    elif legacy_policy or gates7:
        variant = "旧版 / 自编译 EFI（非 v3.2.1 / v3.3.0，不推荐）"
        variant_note = "缺少 v3.2.1 / v3.3.0 的 DISPLAY.CFG / FUSE_DISPLAY_V2 标记，可能与官方 40HXCheck / Uninstaller 不兼容"
    else:
        variant = "策略标记不完整"
        variant_note = "未检测到 7-Gate / DISPLAY.CFG 策略标记，可能不是完整解锁镜像"
    return {
        "path": p,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "policy_markers": bool(official_full or legacy_policy or gates7),
        "policy": markers,
        "display_cfg_reader": markers["display_cfg_reader"],
        "official_full": bool(official_full),
        "official_v330": bool(official_full_330),
        "custom_build": bool(custom_sm),
        "sm_toggle_capable": bool(custom_sm),
        "audio_capable": bool(official_full_330 or custom_audio),
        "nolog_capable": bool(markers["nolog_cfg_reader"] and markers["nolog_policy"]),
        "audio_cfg_reader": markers["audio_cfg_reader"],
        "audio_policy": markers["audio_policy"],
        "nolog_cfg_reader": markers["nolog_cfg_reader"],
        "nolog_policy": markers["nolog_policy"],
        "sm_cfg_reader": markers["sm_cfg_reader"],
        "devid_policy": markers["devid_policy"],
        "devid_cfg_reader": markers["devid_cfg_reader"],
        "devid_capable": bool(official_full or (markers["devid_policy"] and markers["devid_cfg_reader"])),
        "tpc_unlock": bool(tpc_unlock),
        "gates7": bool(gates7),
        "silent": bool(silent and not official_full),
        "allinone": bool(official_full),
        "variant": variant,
        "variant_note": variant_note,
    }


# =========================================================================== #
# v3.2.1 整合层 · 第二部分：恒频补丁 / 官方显示栈 / ESP 策略 / 电源保护 /
#                            三级校验 / 一键续跑 / dry-run / 回滚
# =========================================================================== #
import tempfile  # noqa: E402  (整合层追加，置于文件尾部)

_LEGACY_ESP_EFI_PATH = ESP_LEGACY_EFI_PATH
_LEGACY_ESP_LEGACY_DESC = ESP_LEGACY_DESC
_legacy_restore_gen3_settings = restore_gen3_settings


# --------------------------------------------------------------------------- #
# 基础工具：注册表二进制 / 官方安装器调用 / 全局互斥锁
# --------------------------------------------------------------------------- #
def _reg_query_binary(path: str, name: str):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
            data, typ = winreg.QueryValueEx(k, name)
        if typ == winreg.REG_BINARY and isinstance(data, (bytes, bytearray)):
            return bytes(data)
        return None
    except OSError:
        return None


def _set_reg_binary(path: str, name: str, data: bytes) -> None:
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_BINARY, bytes(data))


def _official_log_tail(lines: int = 6, name: str = "40HX_installer.log") -> str:
    cands = []
    for env_key in ("TEMP", "TMP"):
        base = os.environ.get(env_key)
        if base:
            cands.append(Path(base) / name)
    sysroot = os.environ.get("SystemRoot") or r"C:\Windows"
    cands.append(Path(sysroot) / "SystemTemp" / name)
    cands.append(Path(sysroot) / "Temp" / name)
    for lp in cands:
        try:
            if lp.is_file():
                raw = decode_bytes(lp.read_bytes())
                txt = [ln.strip() for ln in raw.splitlines() if ln.strip()]
                if txt:
                    return " | ".join(txt[-lines:])
        except OSError:
            continue
    return ""


def install_runtime_copy(log=None, sm_unlock: bool | None = None, audio_unlock: bool | None = None) -> Path:
    """把 v3.3.0 运行文件复制到固定目录 C:\\ProgramData\\40HXUnlock\\install。

    与上游布局一致：bin\\40HX*.exe · data\\files\\40HXUNLK.EFI · data\\v19\\cmp40hx_v19.bin。
    v3.3.0 起音频 / NOLOG 不再影响 EFI 选择（官方与自编译版均内置，由 AUDIO.CFG / NOLOG.CFG 控制）：
      sm_unlock=True → 官方 FULL EFI；False → 自编译 SM 可切换 FULL EFI；None → 沿用运行目录现有模式。
    每个源文件先做 SHA256 校验，复制后再回读校验。
    """
    require_admin()
    mode = current_efi_mode(sm_unlock)
    efi_meta = efi_meta_for_mode(mode)
    efi_label = "官方 v3.3.0 FULL EFI" if mode else "自编译 v3.3.0 FULL EFI（SM 解锁可切换）"
    checks = [
        (BUNDLED_INSTALLERS["v330"], "bin/40HXInstaller.exe"),
        (BUNDLED_CHECK, "bin/40HXCheck.exe"),
        (BUNDLED_UNINSTALLER, "bin/40HXUninstaller.exe"),
        (efi_meta, "data/files/40HXUNLK.EFI"),
        (BUNDLED_V19, "data/v19/cmp40hx_v19.bin"),
    ]
    OC_INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    for meta, rel in checks:
        src = _verify_bundled(meta)
        if src is None:
            raise RuntimeError(
                f"内置 v3.3.0 运行文件缺失或 SHA256 校验失败：{meta['file']}（请重新获取完整程序）。"
            )
        if meta is efi_meta:
            vinfo = validate_efi_file(src)
            if not vinfo.get("official_v330"):
                raise RuntimeError("内置 v3.3.0 FULL EFI 缺少 v3.3.0 策略标记，拒绝部署。")
            if mode is False and not vinfo.get("sm_toggle_capable"):
                raise RuntimeError("内置自编译 SM EFI 缺少 SM.CFG 策略标记，拒绝部署。")
            if not vinfo.get("audio_capable"):
                raise RuntimeError("内置 v3.3.0 FULL EFI 缺少音频策略标记，拒绝部署。")
        dst = OC_INSTALL_DIR / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        need_copy = True
        if dst.is_file():
            try:
                need_copy = hashlib.sha256(dst.read_bytes()).hexdigest() != meta["sha256"]
            except OSError:
                need_copy = True
        if need_copy:
            shutil.copyfile(src, dst)
            if hashlib.sha256(dst.read_bytes()).hexdigest() != meta["sha256"]:
                raise RuntimeError(f"复制 {rel} 到固定运行目录后 SHA256 校验不一致。")
    # 清理旧版可能残留的无效 EFI 载荷（上面已覆盖为所选模式，此处无需额外处理）
    # 收紧固定运行目录权限（失败不影响安装）
    try:
        icacls = os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32", "icacls.exe")
        if os.path.isfile(icacls):
            subprocess.run(
                [
                    icacls, str(OC_INSTALL_DIR), "/inheritance:r", "/grant:r",
                    "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-32-545:(OI)(CI)RX",
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
                creationflags=CREATE_NO_WINDOW,
            )
    except Exception:
        pass
    _log(log, f"v3.3.0 运行副本已就绪：{OC_INSTALL_DIR}（安装器 / 检查器 / 卸载器 / {efi_label} / V19）")
    return OC_INSTALL_DIR / "bin" / "40HXInstaller.exe"


def _official_installer(installer_exe=None, deploy: bool = True, log=None) -> Path:
    """返回可用的 v3.3.0 官方安装器路径；缺省使用内置（哈希校验）并部署到固定目录。"""
    if installer_exe:
        p = Path(str(installer_exe)).expanduser()
        if not p.is_file():
            raise RuntimeError(f"找不到官方 40HXInstaller.exe：{p}")
        info = detect_installer_kind(p)
        if info.get("kind") not in ("v3.3.0", "v3.2.1", "v3.2.0"):
            raise RuntimeError(
                f"所选 40HXInstaller.exe 不是 v3.3.0 / v3.2.1 / v3.2.0（识别为 {info.get('kind')}：{info.get('note')}）。\n"
                "本工具 v1.7.0 的显示 / DEVID / 音频 / RTX 2070 流程需要 v3.3.0 官方安装器"
                "（-display-enable / -display-enable-swap / -devid-swap / -audio / NOLOG.CFG；RTX 2070 配置需 v3.3.0）。"
            )
        return p.resolve()
    src = bundled_installer_path()
    if src is None:
        raise RuntimeError(
            "内置 v3.3.0 官方 40HXInstaller.exe 缺失、版本不符或 SHA256 校验失败；"
            "请重新获取完整的本工具程序（或清空安装器栏并确认程序完整）。"
        )
    if deploy:
        return install_runtime_copy(log=log)
    return src


def _run_official(args, installer_exe=None, deploy: bool = True, timeout: int = 300, log=None) -> tuple[int, str]:
    """调用官方 40HXInstaller.exe，记录日志到 WORK_DIR\\logs\\official-*.log。

    当前运行副本为自编译 SM 可切换 EFI 时，自动追加 `-efi <运行副本 EFI>`，保证官方安装器的
    efiFileCurrent / verifyFuseImages 比对一致。
    """
    exe = _official_installer(installer_exe, deploy=deploy, log=log)
    extra = []
    rt = runtime_efi_info()
    if rt.get("mode") == "custom" and not any(str(a).lower() == "-efi" for a in args):
        extra = ["-efi", rt["path"]]
    cmd = [str(exe), *[str(a) for a in args], *extra]
    _log(log, "运行官方安装器：" + " ".join(cmd))
    rc = -1
    out = ""
    try:
        p = subprocess.run(
            cmd,
            cwd=str(exe.parent),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        rc = p.returncode
        out = decode_bytes(p.stdout)
    except subprocess.TimeoutExpired:
        rc = -2
        out = f"官方安装器超过 {timeout} 秒未结束，已终止。"
    except Exception as exc:
        rc = -1
        out = f"{type(exc).__name__}: {exc}"
    if out.strip():
        _emit_lines(out.strip(), log)
    try:
        log_dir = WORK_DIR / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        lp = log_dir / f"official-{time.strftime('%Y%m%d-%H%M%S')}.log"
        lp.write_text(
            "cmd: " + " ".join(cmd) + f"\nrc: {rc}\n\n" + out + "\n\ntail: " + _official_log_tail(8),
            encoding="utf-8",
        )
    except OSError:
        pass
    return rc, out


def _run_official_ok(args, what: str, installer_exe=None, deploy: bool = False, timeout: int = 300, log=None) -> str:
    rc, out = _run_official(args, installer_exe=installer_exe, deploy=deploy, timeout=timeout, log=log)
    if rc != 0:
        tail = _official_log_tail(6)
        raise RuntimeError(f"{what} 失败（官方退出码 {rc}）" + (f"：{tail}" if tail else "。"))
    return out


@contextlib.contextmanager
def _global_lock(wait_ms: int = 0):
    """Windows 全局命名互斥锁 Global\\40HXUnlockOneClick（与上游一致，防一键/续跑并发）。"""
    acquired = False
    handle = None
    k32 = None
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        k32.WaitForSingleObject.restype = ctypes.c_uint32
        k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k32.ReleaseMutex.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = k32.CreateMutexW(None, False, OC_GLOBAL_LOCK_NAME)
        if handle:
            r = k32.WaitForSingleObject(handle, int(wait_ms))
            acquired = r in (0x00000000, 0x00000080)
        yield acquired
    finally:
        if handle and k32 is not None:
            if acquired:
                with contextlib.suppress(Exception):
                    k32.ReleaseMutex(handle)
            with contextlib.suppress(Exception):
                k32.CloseHandle(handle)


# --------------------------------------------------------------------------- #
# 高刷闪屏修复：显存恒频补丁（V19 就地改 12 字节 + 重算 ROM[3] 校验和）
# --------------------------------------------------------------------------- #
def vbios_state(data) -> dict:
    """识别注册表 vbios 镜像状态（标准 V19 / J1 DP++ 镜像 / 显存恒频修复版 / 其他）。

    v3.2.1 起原版 V19 有两种（90.06.67.00.06 → dfe7ed94…；90.06.67.00.04 → b295b4ac…）。
    上游 7d56b33 起新增 J1 DP++ 镜像（被动 DP→HDMI 转接线）：在标准 V19 上改 8 个块（24 字节），
    0.06 → 8664544f…；0.04 → 46842511…。
    显存恒频补丁只适用于 0.06 变体（标准 V19 → 3f943584…；J1 DP++ → 45b1069f…）；
    0.04 原版返回 original=True 且 stripe_capable=False。
    """
    if data is None:
        return {"present": False, "length": 0, "sha": "", "is_v19": False,
                "patched": False, "original": False, "dpplus": False,
                "variant": "", "stripe_capable": False}
    d = bytes(data)
    sha = hashlib.sha256(d).hexdigest()
    base = len(d) == EXPECTED_V19_LEN and sha in (EXPECTED_V19_SHA256, EXPECTED_V19_DPPLUS_SHA256)
    base_any = len(d) == EXPECTED_V19_LEN and sha in (
        EXPECTED_V19_SHA256, V19_04_SHA256, EXPECTED_V19_DPPLUS_SHA256, V19_04_DPPLUS_SHA256)
    patched = len(d) == EXPECTED_V19_LEN and sha in (
        EXPECTED_V19_STRIPE_SHA256, EXPECTED_V19_DPPLUS_STRIPE_SHA256)
    original = base_any
    is_dpplus = len(d) == EXPECTED_V19_LEN and sha in (
        EXPECTED_V19_DPPLUS_SHA256, V19_04_DPPLUS_SHA256, EXPECTED_V19_DPPLUS_STRIPE_SHA256)
    variant = (
        "0.04" if sha in (V19_04_SHA256, V19_04_DPPLUS_SHA256)
        else ("0.06" if (sha in (EXPECTED_V19_SHA256, EXPECTED_V19_STRIPE_SHA256,
                                 EXPECTED_V19_DPPLUS_SHA256, EXPECTED_V19_DPPLUS_STRIPE_SHA256)) else "")
    )
    return {"present": True, "length": len(d), "sha": sha,
            "is_v19": bool(original or patched), "patched": patched, "original": original,
            "dpplus": is_dpplus, "variant": variant,
            "stripe_capable": bool(patched or sha in (EXPECTED_V19_SHA256, EXPECTED_V19_DPPLUS_SHA256))}


def _stripe_recompute(b: bytearray) -> None:
    s = sum(b[0x2BA00:STRIPE_SUM_OFF]) & 0xFF
    b[STRIPE_SUM_OFF] = (256 - s) & 0xFF
    if (sum(b[0x2BA00:0x4E200]) & 0xFF) != 0:
        raise ValueError("ROM[3] 校验和复核未通过")


def stripe_fix_bytes(data: bytes) -> bytes:
    """返回显存恒频修复版 V19（幂等）；输入必须是原版 V19 或 J1 DP++ 镜像（哈希锁定）。"""
    d = bytes(data)
    if len(d) != EXPECTED_V19_LEN:
        raise ValueError(f"V19 长度不符：{len(d)} 字节（应为 {EXPECTED_V19_LEN}）")
    sha = hashlib.sha256(d).hexdigest()
    if sha in (EXPECTED_V19_STRIPE_SHA256, EXPECTED_V19_DPPLUS_STRIPE_SHA256):
        return d
    if sha in (V19_04_SHA256, V19_04_DPPLUS_SHA256):
        raise ValueError("90.06.67.00.04 变体的 V19 / J1 DP++ 镜像不支持显存恒频补丁（仅 90.06.67.00.06 变体支持），已跳过")
    if sha == EXPECTED_V19_SHA256:
        expect = EXPECTED_V19_STRIPE_SHA256
    elif sha == EXPECTED_V19_DPPLUS_SHA256:
        expect = EXPECTED_V19_DPPLUS_STRIPE_SHA256
    else:
        raise ValueError("vbios 不是原版 V19 / J1 DP++ 镜像（SHA256 不符），拒绝应用显存恒频补丁")
    if d[STRIPE_PS0_OFF:STRIPE_PS0_OFF + 6] != STRIPE_PS0_ORIG or d[STRIPE_PS3_OFF:STRIPE_PS3_OFF + 6] != STRIPE_PS3_ORIG:
        raise ValueError("原版 V19 的 PS[0] / PS[3] 显存档字节不符，拒绝补丁")
    b = bytearray(d)
    b[STRIPE_PS0_OFF:STRIPE_PS0_OFF + 6] = STRIPE_FAST
    b[STRIPE_PS3_OFF:STRIPE_PS3_OFF + 6] = STRIPE_FAST
    _stripe_recompute(b)
    out = bytes(b)
    if hashlib.sha256(out).hexdigest() != expect:
        raise ValueError(f"显存恒频补丁结果哈希异常（预期 {expect[:8]}…）")
    return out


def stripe_undo_bytes(data: bytes) -> bytes:
    """返回原版 V19 / J1 DP++ 镜像（把显存恒频补丁还原；幂等）。"""
    d = bytes(data)
    if len(d) != EXPECTED_V19_LEN:
        raise ValueError(f"V19 长度不符：{len(d)} 字节（应为 {EXPECTED_V19_LEN}）")
    sha = hashlib.sha256(d).hexdigest()
    if sha in (EXPECTED_V19_SHA256, EXPECTED_V19_DPPLUS_SHA256):
        return d
    if sha == EXPECTED_V19_STRIPE_SHA256:
        expect = EXPECTED_V19_SHA256
    elif sha == EXPECTED_V19_DPPLUS_STRIPE_SHA256:
        expect = EXPECTED_V19_DPPLUS_SHA256
    else:
        raise ValueError("vbios 既不是原版 V19 / J1 DP++ 镜像也不是显存恒频修复版，拒绝反向还原")
    if d[STRIPE_PS0_OFF:STRIPE_PS0_OFF + 6] != STRIPE_FAST or d[STRIPE_PS3_OFF:STRIPE_PS3_OFF + 6] != STRIPE_FAST:
        raise ValueError("修复版 V19 的 PS[0] / PS[3] 显存档字节不符，拒绝反向还原")
    b = bytearray(d)
    b[STRIPE_PS0_OFF:STRIPE_PS0_OFF + 6] = STRIPE_PS0_ORIG
    b[STRIPE_PS3_OFF:STRIPE_PS3_OFF + 6] = STRIPE_PS3_ORIG
    _stripe_recompute(b)
    out = bytes(b)
    if hashlib.sha256(out).hexdigest() != expect:
        raise ValueError("原版 V19 还原结果哈希异常")
    return out


def _cmp_class_indices() -> list[str]:
    return [k["index"] for k in _enum_display_class_keys() if k.get("cmp") and k.get("index")]


def apply_stripe_fix(log=None, key_index=None) -> dict:
    """把 40HX 显示类键上的 V19 vbios 就地改为显存恒频修复版并回读校验。"""
    require_admin()
    indices = [key_index] if key_index else _cmp_class_indices()
    if not indices:
        raise RuntimeError("找不到 40HX 显示类注册表键，无法应用显存恒频修复。")
    changed = 0
    present = 0
    rows: list[dict] = []
    for idx in indices:
        path = f"{CLASS_ROOT}\\{idx}"
        raw = _reg_query_binary(path, "vbios")
        st = vbios_state(raw)
        if not st["present"]:
            rows.append({"index": idx, "state": "missing"})
            continue
        present += 1
        if st["patched"]:
            rows.append({"index": idx, "state": "patched", "sha": st["sha"]})
            continue
        if not st.get("stripe_capable"):
            rows.append({"index": idx, "state": "unsupported", "sha": st["sha"]})
            _log(
                log,
                f"显示类键 {idx} 的 V19 / J1 DP++ 镜像为 {st.get('variant') or '未知'} 变体，不支持显存恒频补丁（仅 90.06.67.00.06 变体支持），已跳过。",
                "warn",
            )
            continue
        new = stripe_fix_bytes(raw)
        _set_reg_binary(path, "vbios", new)
        back = _reg_query_binary(path, "vbios")
        if vbios_state(back)["patched"] is not True:
            raise RuntimeError(f"写入显存恒频修复版 vbios 后回读校验失败（键 {idx}）")
        changed += 1
        rows.append({"index": idx, "state": "changed", "sha": vbios_state(back)["sha"]})
        _log(log, f"已对显示类键 {idx} 应用显存恒频修复（V19 12 字节 + ROM[3] 校验和，回读一致）。", "ok")
    if present == 0:
        raise RuntimeError(
            "未找到已写入 V19 vbios 的 40HX 显示类键：请先启用官方显示配置（-display-enable / -display-enable-swap）。"
        )
    if changed == 0:
        if any(r.get("state") == "unsupported" for r in rows):
            _log(log, "当前 V19 为 90.06.67.00.04 变体，不支持显存恒频补丁；保留原版 V19。", "warn")
        else:
            _log(log, "显示类键 vbios 已是显存恒频修复版，无需重复写入。")
    return {"changed": changed, "present": present, "keys": rows}


def undo_stripe_fix(log=None, key_index=None) -> dict:
    """把已打显存恒频补丁的 vbios 还原为原版 V19（官方 -display-disable / 切 DEVID / 卸载前必须）。"""
    require_admin()
    indices = [key_index] if key_index else _cmp_class_indices()
    reverted = 0
    rows: list[dict] = []
    for idx in indices:
        path = f"{CLASS_ROOT}\\{idx}"
        raw = _reg_query_binary(path, "vbios")
        st = vbios_state(raw)
        if not st["present"] or not st["patched"]:
            continue
        orig = stripe_undo_bytes(raw)
        _set_reg_binary(path, "vbios", orig)
        back = vbios_state(_reg_query_binary(path, "vbios"))
        if not back["original"]:
            raise RuntimeError(f"还原原版 V19 后回读校验失败（键 {idx}）")
        reverted += 1
        rows.append({"index": idx, "sha": back["sha"]})
        _log(log, f"已把显示类键 {idx} 的显存恒频补丁还原为原版 V19 / J1 DP++ 镜像（否则官方 -display-disable 会拒绝还原）。")
    return {"reverted": reverted, "keys": rows}


# --------------------------------------------------------------------------- #
# 官方显示配置（-display-enable / -display-enable-swap / -display-disable）
# --------------------------------------------------------------------------- #
def expected_display_cfg(dev_id: str) -> bytes:
    dev = (dev_id or "").lower()
    return DISPLAY_CFG_ENABLED if dev == "1f0b" else f"CMP40HX_DISPLAY_V2={dev.upper()}\n".encode("ascii")


def display_cfg_state(raw: bytes | None) -> dict:
    """解析 \\EFI\\40HX\\DISPLAY.CFG。state: missing/disabled/enabled/invalid。"""
    if raw is None:
        return {"exists": False, "state": "missing", "text": "", "dev": None}
    txt = decode_bytes(raw)
    flat = re.sub(r"\s+", " ", txt).strip()
    c = txt.replace("\r\n", "\n")
    if c == DISPLAY_CFG_ENABLED.decode("ascii"):
        return {"exists": True, "state": "enabled", "text": flat, "dev": "1f0b"}
    if c == DISPLAY_CFG_DISABLED.decode("ascii"):
        return {"exists": True, "state": "disabled", "text": flat, "dev": None}
    m = re.fullmatch(r"CMP40HX_DISPLAY_V2=([0-9A-Fa-f]{4})\n?", c)
    if m:
        return {"exists": True, "state": "enabled", "text": flat, "dev": m.group(1).lower()}
    return {"exists": True, "state": "invalid", "text": flat, "dev": None}


def display_backup_info(key_index: str) -> dict:
    """读取 CMP40HXDisplayBackupV1（官方显示配置恢复备份，REG_BINARY JSON）。"""
    empty = {"present": False, "valid": False, "device": "", "has_device": False,
             "field_count": 0, "issues": []}
    raw = _reg_query_binary(f"{CLASS_ROOT}\\{key_index}", DISPLAY_BACKUP_NAME)
    if raw is None:
        return empty
    try:
        obj = json.loads(raw.decode("utf-8"))
        if not isinstance(obj, dict):
            raise ValueError
    except Exception:
        return {**empty, "present": True, "issues": ["备份 JSON 无法解析"]}
    device = "1F0B"
    has_device = False
    raw_dev = obj.get("$device")
    if raw_dev is not None:
        has_device = True
        s = str(raw_dev)
        try:
            b = base64.b64decode(s, validate=True)
            if 4 <= len(b) <= 8:
                cand = b.decode("ascii", errors="ignore").rstrip("\x00")
                if re.fullmatch(r"[0-9A-Fa-f]{4}", cand):
                    s = cand
        except Exception:
            pass
        device = s.strip().upper() or "1F0B"
    issues: list[str] = []
    missing = [n for n in DISPLAY_PROFILE if n not in obj]
    if missing:
        issues.append("备份 JSON 缺少字段: " + ",".join(missing[:4]))
    if device not in ("1F0B", "1F06", "1F07"):
        issues.append("备份设备标识异常: " + device)
    return {"present": True, "valid": not issues, "device": device,
            "has_device": has_device, "field_count": len(obj), "issues": issues}


def display_profile_for(gsp: bool = False) -> dict:
    """返回官方显示配置期望的 RM 显示键集合。

    默认 V19 配置关闭 GSP（EnableGpuFirmware=0、RmDisableGspLoad=1）；
    v3.2.1 的“V19 启用 GSP”配置（仅 1F07 / 1F06）设置 EnableGpuFirmware=1 并移除 RmDisableGspLoad。
    """
    prof = dict(DISPLAY_PROFILE)
    if gsp:
        prof["EnableGpuFirmware"] = 1
        prof.pop("RmDisableGspLoad", None)
    return prof


def _display_gsp_active(key_index: str) -> bool:
    """从显示类键当前值推断 GSP 策略：EnableGpuFirmware=1 或缺少 RmDisableGspLoad 视为 GSP 开。"""
    path = f"{CLASS_ROOT}\\{key_index}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
            def qv(name):
                try:
                    return winreg.QueryValueEx(k, name)[0]
                except OSError:
                    return None
            return bool(qv("EnableGpuFirmware") == 1 or qv("RmDisableGspLoad") is None)
    except OSError:
        return False


def display_key_checks(key_index: str, expected_dev: str | None = None, gsp: bool = False) -> list[str]:
    """核对官方 16 显示键 + vbios + 备份 + 冲突键；返回问题列表（空=通过）。"""
    path = f"{CLASS_ROOT}\\{key_index}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
            def qv(name):
                try:
                    return winreg.QueryValueEx(k, name)
                except FileNotFoundError:
                    return None, None
                except OSError:
                    return None, None
            issues: list[str] = []
            raw = _reg_query_binary(path, "vbios")
            vb = vbios_state(raw)
            if not vb["present"]:
                issues.append("缺少 vbios（V19 软件覆盖）")
            elif not vb["is_v19"]:
                issues.append(f"vbios 非 V19（{vb['length']} B, {vb['sha'][:12]}…）")
            for name, want in display_profile_for(gsp).items():
                val, typ = qv(name)
                if val is None:
                    issues.append(f"缺少 {name}（应为 {want}）")
                    continue
                if typ != winreg.REG_DWORD:
                    issues.append(f"{name} 类型异常")
                    continue
                if int(val) != int(want):
                    issues.append(f"{name}={int(val)}（应为 {want}）")
            if gsp:
                val, _ = qv("RmDisableGspLoad")
                if val is not None:
                    issues.append("V19 启用 GSP 时应移除 RmDisableGspLoad（当前仍存在）")
            for hname in DISPLAY_HAZARD_KEYS:
                val, _ = qv(hname)
                if val is not None:
                    issues.append(f"残留冲突键 {hname}")
    except OSError as exc:
        return [f"读取显示注册表失败: {exc}"]
    bk = display_backup_info(key_index)
    if not bk["present"]:
        issues.append("缺少官方显示恢复备份 CMP40HXDisplayBackupV1（未启用官方显示配置或旧版残留）")
    elif not bk["valid"]:
        issues.extend("显示恢复备份异常: " + x for x in bk["issues"])
    elif expected_dev and bk["device"] != expected_dev.upper():
        issues.append(f"显示恢复备份设备不符：期望 {expected_dev.upper()}，备份 {bk['device']}")
    return issues


def remove_legacy_display_values(key_index: str) -> int:
    """清理旧版 / 无官方备份的显示键（有 vbios 全清；无 vbios 只清冲突键）。"""
    path = f"{CLASS_ROOT}\\{key_index}"
    vb = vbios_state(_reg_query_binary(path, "vbios"))
    if vb["present"]:
        names = ["vbios", DISPLAY_BACKUP_NAME, *DISPLAY_PROFILE.keys(), *DISPLAY_HAZARD_KEYS]
    else:
        names = ["RmDisableGsp", "RmDisableDisplay", "EdidLock", "DisableDynamicPstate"]
    count = 0
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_SET_VALUE) as k:
            for n in names:
                try:
                    winreg.DeleteValue(k, n)
                    count += 1
                except OSError:
                    pass
    except OSError:
        return 0
    return count


def _key_index_for_dev(dev: str) -> str | None:
    dev = (dev or "").lower()
    for item in live_cmp_device_map():
        if item.get("dev") == dev and item.get("index"):
            return item["index"]
    for k in _enum_display_class_keys():
        if k.get("dev") == dev and k.get("cmp"):
            return k["index"]
    return None


def _read_display_cfg(log=None) -> dict:
    """读取 ESP 上 DISPLAY.CFG（需管理员）；失败返回 exists=False 并带 error。"""
    try:
        with _esp_mounted(log) as letter:
            p = Path(f"{letter}:{ESP_DISPLAY_CFG}")
            raw = p.read_bytes() if p.is_file() else None
    except Exception as exc:
        return {"exists": False, "state": "error", "text": f"(无法读取 ESP: {exc})", "dev": None, "error": str(exc)}
    return display_cfg_state(raw)


def reset_display_policy(log=None, installer_exe=None) -> dict:
    """复位显示策略：Undo 恒频补丁 → 官方 -display-disable → 清理旧版残留 → 核对 DISPLAY.CFG。"""
    require_admin()
    notes: list[str] = []
    try:
        u = undo_stripe_fix(log=None)
        if u["reverted"] > 0:
            notes.append(f"已先把显存恒频补丁还原为原版 V19（{u['reverted']} 个键），否则官方 -display-disable 会拒绝还原")
    except Exception as exc:
        notes.append(f"还原原版 V19 失败: {exc}")
    managed_before = [k["index"] for k in _enum_display_class_keys()
                      if k.get("cmp") and display_backup_info(k["index"])["present"]]
    exe = None
    try:
        exe = _official_installer(installer_exe, deploy=False, log=log) if installer_exe else bundled_installer_path()
    except Exception:
        exe = None
    disable_code = None
    if exe is not None:
        disable_code, _ = _run_official(["-display-disable", "-silent"], installer_exe=exe, deploy=False,
                                        timeout=180, log=log)
        notes.append("官方 -display-disable 超时" if disable_code == -2 else f"官方 -display-disable 退出码 {disable_code}")
    else:
        notes.append("未找到官方 v3.2.1 安装器，跳过 -display-disable")
    keys_after = [k for k in _enum_display_class_keys() if k.get("cmp")]
    managed_left = [k["index"] for k in keys_after if display_backup_info(k["index"])["present"]]
    legacy_removed = 0
    for k in keys_after:
        if k["index"] in managed_before or k["index"] in managed_left:
            continue
        legacy_removed += remove_legacy_display_values(k["index"])
    if legacy_removed > 0:
        notes.append(f"已清理旧版 / 无官方备份的显示注册表值 {legacy_removed} 项")
    cfg_blocking = False
    cfg_path = None
    try:
        with _esp_mounted(log) as letter:
            p = Path(f"{letter}:{ESP_DISPLAY_CFG}")
            if p.is_file():
                raw = p.read_bytes()
                st = display_cfg_state(raw)
                if raw != DISPLAY_CFG_DISABLED:
                    cfg_blocking = True
                    notes.append("DISPLAY.CFG 仍非关闭值: " + st["text"])
    except Exception as exc:
        cfg_blocking = True
        notes.append(f"无法挂载 ESP 检查 DISPLAY.CFG: {exc}")
    ok = (not managed_left) and (not cfg_blocking)
    for n in notes:
        if exe is not None or "失败" in n:
            pass
    return {"ok": ok, "notes": notes, "managed_left": managed_left,
            "cfg_blocking": cfg_blocking, "disable_exit": disable_code}


def resolve_v19_for_write(v19_path=None, dump_path=None, log=None,
                          dpplus: bool = False) -> tuple[Path, str, str]:
    """返回 (V19 文件路径, SHA256, 来源说明)。

    - 都未指定：使用内置原版 V19（90.06.67.00.06 变体，dfe7ed94…）；
    - ``dump_path``：原始 ASUS VBIOS dump（90.06.67.00.06 / 90.06.67.00.04，327168 字节裸 ROM 或
      1047040 字节整卡 dump）或已生成的 V19；原始 dump 会调用上游 patch_vbios.py 在本地生成标准 V19
      （不需要用户安装 Python），并校验输出哈希；
    - ``dpplus=True`` 时还会接受已生成的 J1 DP++ 镜像（0.06 → 8664544f… / 0.04 → 46842511…）；
      传标准 V19 或原厂 ROM 时由官方 -display-enable-dpplus 在安装器内部生成 DP++ 镜像；
    - ``v19_path``：兼容旧调用，等价于 ``dump_path``。
    """
    dpplus = bool(dpplus)
    if dump_path or v19_path:
        src = Path(dump_path or v19_path)
        if not src.is_file():
            raise RuntimeError(f"找不到原始 VBIOS dump / V19 文件：{src}")
        data = src.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if len(data) == EXPECTED_V19_LEN and sha in EXPECTED_V19_SHA256S:
            variant = "90.06.67.00.04" if sha == V19_04_SHA256 else "90.06.67.00.06"
            return src, sha, f"自定义 V19（{src.name}，{variant} 变体）"
        if len(data) == EXPECTED_V19_LEN and sha in EXPECTED_V19_DPPLUS_SHA256S:
            if not dpplus:
                raise RuntimeError(
                    "所选文件是 J1 DP++ 镜像；只有勾选“J1 DP++（被动 DP→HDMI 转接线）”时才可使用"
                    "（或改选标准 V19 / 原厂 ROM）。"
                )
            variant = "90.06.67.00.04" if sha == V19_04_DPPLUS_SHA256 else "90.06.67.00.06"
            return src, sha, f"自定义 J1 DP++ 镜像（{src.name}，{variant} 变体）"
        # 原始 ASUS ROM / 整卡 dump：用上游 patch_vbios.py 生成标准 V19
        out = WORK_DIR / "v19" / f"v19_{sha[:12]}.bin"
        generated = False
        if not (out.is_file() and hashlib.sha256(out.read_bytes()).hexdigest() in EXPECTED_V19_SHA256S):
            _log(log, f"检测到原始 ASUS VBIOS dump：{src}（{len(data)} 字节），调用上游 patch_vbios.py 生成 V19……")
            res = patch_vbios(src, out, profile="v19", log=log)
            if res.get("sha256") not in EXPECTED_V19_SHA256S:
                raise RuntimeError(
                    f"生成的 V19 哈希不在上游校验清单内（{res.get('sha256')}），拒绝写入。"
                )
            generated = True
        out_sha = hashlib.sha256(out.read_bytes()).hexdigest()
        variant = "90.06.67.00.04" if out_sha == V19_04_SHA256 else "90.06.67.00.06"
        return out, out_sha, (
            f"由原始 ASUS dump 自动生成 V19（{src.name} → {out.name}，{variant} 变体"
            + ("，本次生成" if generated else "，复用已生成文件") + "）"
        )
    v19 = bundled_v19_path()
    if v19 is None:
        raise RuntimeError("找不到内置 V19 vbios（cmp40hx_v19.bin）；内置文件缺失或校验失败。")
    return v19, EXPECTED_V19_SHA256, "内置原版 V19（90.06.67.00.06 变体）"


def display_action_for(dev_id: str, gsp: bool = False, dpplus: bool = False,
                       rtx2070: bool = False) -> str:
    """按设备与选项返回官方显示解锁参数（v3.3.0 -display-enable*）。

    - 标准 V19：1F0B → -display-enable；1F07/1F06 → -display-enable-swap
    - GSP 开（仅 1F07/1F06）→ -display-enable-swap-gsp
    - J1 DP++（被动 DP→HDMI 转接线）：1F0B/1F06/1F07 → -display-enable-dpplus（GSP 关）
      或 -display-enable-dpplus-gsp（仅 1F07/1F06 且 GSP 开）
    - ASUS RTX 2070 软件 VBIOS（v3.3.0，需 222744.rom）：gsp 开 → -display-enable-gsp；
      gsp 关 → -display-enable-nogsp（显式关闭 GSP，与界面勾选一致）
    """
    dev = (dev_id or "").lower()
    gsp = bool(gsp)
    dpplus = bool(dpplus)
    if rtx2070:
        return "-display-enable-gsp" if gsp else "-display-enable-nogsp"
    if gsp and dev == "1f0b":
        raise ValueError("“V19 启用 GSP”仅支持已切换的 1F07 / 1F06（请先完成 2070 / 2060S 模式切换并装好官方驱动）。")
    if dpplus:
        return "-display-enable-dpplus-gsp" if gsp else "-display-enable-dpplus"
    if dev == "1f0b":
        return "-display-enable"
    return "-display-enable-swap-gsp" if gsp else "-display-enable-swap"


def display_enable(v19_path=None, dev_id=None, log=None, installer_exe=None,
                   gsp: bool = False, dump_path=None, dpplus: bool = False,
                   rtx2070_rom=None) -> dict:
    """调用官方显示解锁参数（标准 V19 / GSP / J1 DP++ / RTX 2070 配置文件），
    随后打显存恒频补丁（仅 V19 0.06 变体：标准 V19 或 J1 DP++ 镜像；RTX 2070 不适用）。"""
    require_admin()
    exe = _official_installer(installer_exe, deploy=True, log=log)
    gsp = bool(gsp)
    dpplus = bool(dpplus)
    rtx = bool(rtx2070_rom)
    if dev_id is None:
        key = _pick_cmp_key()
        if key is None:
            raise RuntimeError("找不到当前在位的 40HX 显示类键，无法启用官方显示配置。")
        dev = (key.get("dev") or "1f0b").lower()
    else:
        dev = str(dev_id).lower()
    if rtx:
        rom = Path(str(rtx2070_rom)).expanduser()
        if not rom.is_file():
            raise RuntimeError(f"找不到 ASUS RTX 2070 VBIOS 文件：{rom}")
        try:
            rom_size = rom.stat().st_size
        except OSError as exc:
            raise RuntimeError(f"无法读取 ASUS RTX 2070 VBIOS 文件：{rom}（{exc}）") from exc
        if rom_size not in (RTX2070_ROM_SIZE, RTX2070_DUMP_SIZE):
            raise RuntimeError(
                f"ASUS RTX 2070 VBIOS 文件大小不符：{rom_size} 字节（应为 {RTX2070_ROM_SIZE} 字节 Option ROM "
                f"或 {RTX2070_DUMP_SIZE} 字节整卡 dump，如 TechPowerUp 的 222744.rom；请下载原版 VBIOS，不要用 V19 镜像）。"
            )
        if dpplus:
            raise RuntimeError("RTX 2070 软件 VBIOS 与 J1 DP++（旧版 V19）不能同时启用，请只选一个。")
        if not detect_installer_kind(exe).get("has_rtx2070"):
            raise RuntimeError("当前 40HXInstaller.exe 不支持 ASUS RTX 2070 软件 VBIOS 配置（需要 v3.3.0 安装器）。")
    try:
        action = display_action_for(dev, gsp=gsp, dpplus=dpplus, rtx2070=rtx)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    if dpplus and not detect_installer_kind(exe).get("has_dpplus"):
        raise RuntimeError(
            "当前 40HXInstaller.exe 不支持 J1 DP++（缺少 -display-enable-dpplus 参数）。"
            "请使用工具内置新版安装器（上游 7d56b33 起），或取消勾选“J1 DP++”。"
        )
    if rtx:
        v19 = rom
        v19_sha = ""
        v19_src = f"ASUS RTX 2070 软件 VBIOS 源文件（{rom.name}，{rom.stat().st_size} 字节）"
        payload = str(rom)
    else:
        v19, v19_sha, v19_src = resolve_v19_for_write(v19_path, dump_path, log=log, dpplus=dpplus)
        payload = str(v19)
    rc, _ = _run_official([action, payload, "-silent"], installer_exe=exe, deploy=False, timeout=180, log=log)
    if rc != 0:
        tail = _official_log_tail(6)
        raise RuntimeError(
            f"官方 {action} 失败（退出码 {rc}）" + (f"：{tail}" if tail else "。")
            + "\n请确认：设备为 ASUS CMP 40HX（SUBSYS 8804）、已装好并运行对应驱动（1F0B 用魔改驱动，1F07/1F06 用官方驱动）、"
            + ("已部署 v3.3.0 FULL EFI。" if not rtx else "已部署 v3.3.0 FULL EFI，且 ROM 为原版 ASUS RTX 2070 EVO V2（222744.rom）。")
        )
    idx = _key_index_for_dev(dev)
    if not idx:
        raise RuntimeError(f"官方 {action} 已返回成功，但找不到设备 {dev.upper()} 的显示类注册表键，无法写入显存恒频修复。")
    fix = {"changed": 0, "skipped": True} if rtx else apply_stripe_fix(log=log, key_index=idx)
    issues = display_key_checks(idx, expected_dev=dev, gsp=gsp)
    if dpplus and not rtx:
        vb_now = vbios_state(_reg_query_binary(f"{CLASS_ROOT}\\{idx}", "vbios"))
        if not vb_now.get("dpplus"):
            issues.append("J1 DP++ 镜像未生效（vbios 不是 DP++ 镜像，可能使用了不支持 DP++ 的旧版安装器）")
    if issues:
        raise RuntimeError("官方显示配置回读校验失败：" + "；".join(issues[:6]))
    _log(
        log,
        f"官方 {action} 已启用（设备 {dev.upper()}，Class 键 {idx}，GSP {'开启' if gsp else '关闭'}，"
        f"J1 DP++ {'开启' if dpplus else '关闭'}，"
        + ("RTX 2070 VBIOS " if rtx else "V19 ") + f"来源：{v19_src}）："
        + ("RTX 2070 软件 VBIOS + 显示键 + 备份 CMP40HXDisplayBackupV1 + DISPLAY.CFG 已写入并回读一致。"
           if rtx else
           f"{'J1 DP++ ' if dpplus else ''}V19 vbios + 显示键 + 备份 CMP40HXDisplayBackupV1 + DISPLAY.CFG 已写入并回读一致；"
           f"显存恒频修复改写 {fix['changed']} 个键。"),
        "ok",
    )
    return {"action": action, "dev": dev, "key_index": idx, "stripe_fix": fix, "exit_code": rc,
            "v19": str(v19), "v19_sha256": v19_sha, "v19_source": v19_src,
            "gsp": gsp, "dpplus": dpplus, "rtx2070": rtx}


def display_disable(log=None, installer_exe=None) -> dict:
    """还原官方显示配置：先 Undo 显存恒频补丁，再调用官方 -display-disable。"""
    require_admin()
    undo_stripe_fix(log=log)
    exe = _official_installer(installer_exe, deploy=True, log=log)
    rc, _ = _run_official(["-display-disable", "-silent"], installer_exe=exe, deploy=False, timeout=180, log=log)
    if rc != 0:
        tail = _official_log_tail(6)
        raise RuntimeError(f"官方 -display-disable 失败（退出码 {rc}）" + (f"：{tail}" if tail else "。"))
    _log(log, "官方显示配置已还原（-display-disable：按 CMP40HXDisplayBackupV1 还原显示键并写 DISPLAY.CFG=0）。", "ok")
    return {"exit_code": rc}


def display_status(log=None) -> str:
    _, out = _run_official(["-display-status"], deploy=True, timeout=60, log=log)
    return out


def apply_registry(vbios_path=None, log=None, force_j5: bool = False, installer_exe=None,
                   gsp: bool = False, dpplus: bool = False, rtx2070_rom=None) -> str:
    """（覆盖旧版）用官方 v3.3.0 显示配置写入 V19 / RTX 2070 配置 + 显示键 + 备份 + DISPLAY.CFG + 恒频补丁。

    ``vbios_path``：可选，原始 ASUS VBIOS dump（内置 V19 生成）或已生成的 V19（勾选 DP++ 时也可是 DP++ 镜像）；
    留空使用内置原版 V19。``gsp``：仅 1F07 / 1F06 可用（-display-enable-swap-gsp）。
    ``dpplus``：J1 被动 DP→HDMI 转接线（-display-enable-dpplus / -display-enable-dpplus-gsp）。
    ``rtx2070_rom``：可选，原版 ASUS RTX 2070 EVO V2 VBIOS（222744.rom / 328,192 字节 Option ROM 或整卡 dump），
    启用 v3.3.0 的 RTX 2070 软件 VBIOS（自动 PCIe 调速 + J1 DP++ + J5 HDMI-A + 0dB 风扇；不适用显存恒频补丁）。
    """
    require_admin()
    env = detect_env()
    if not env["cmp_display_keys"]:
        raise RuntimeError(
            "未在注册表中找到匹配 CMP 40HX 的显示类键（VEN_10DE&DEV_1F0B / 1F07 / 1F06）。\n"
            "请确认：1) NVIDIA 驱动（官方或魔改）已安装；2) CMP 40HX 已被系统正常识别（设备管理器可见）。"
            "若已开启 2070 模式，请先重启进入系统让设备 ID 变为 1F07 / 1F06 并装好对应驱动。"
        )
    key = _pick_cmp_key(env)
    _log(log, f"目标显示类键：{key['index']}（dev_{key.get('dev') or '?'}，{key.get('desc') or 'CMP 40HX'}）")
    if rtx2070_rom:
        _log(log, f"使用 ASUS RTX 2070 软件 VBIOS 源文件：{rtx2070_rom}（v3.3.0 自动 PCIe 调速 / J1 DP++ / J5 HDMI-A）")
    elif vbios_path:
        _log(log, f"使用自定义 V19 来源：{vbios_path}（原始 ASUS dump 会由上游 v3.3.0 patch_vbios.py 生成 V19）")
    if force_j5:
        _log(log, "提示：v3.3.0 官方显示配置会删除 DevicesConnected 冲突键，不再支持强制连接 J5（已忽略）。", "warn")
    reset = reset_display_policy(log=log, installer_exe=installer_exe)
    for n in reset["notes"]:
        _log(log, n)
    if not reset["ok"]:
        raise RuntimeError(
            "无法复位已有显示策略（官方备份残留: "
            + (",".join(reset["managed_left"]) or "无")
            + f"；DISPLAY.CFG 仍启用={reset['cfg_blocking']}）。请先运行“回滚全部改动”或手动执行 40HXInstaller.exe -display-disable 后再试。"
        )
    en = display_enable(log=log, installer_exe=installer_exe, gsp=bool(gsp), dpplus=bool(dpplus),
                        dump_path=(None if rtx2070_rom else (vbios_path or None)),
                        rtx2070_rom=rtx2070_rom)
    return (
        f"device={en['dev']} action={en['action']} key={en['key_index']} "
        f"v19={str(en.get('v19_sha256') or '')[:12]} gsp={'on' if en['gsp'] else 'off'} "
        f"dpplus={'on' if en['dpplus'] else 'off'} rtx2070={'on' if en.get('rtx2070') else 'off'}"
    )


def rollback_registry(log=None, installer_exe=None) -> str:
    """（覆盖旧版）还原官方显示配置并清理旧版遗留显示键。"""
    require_admin()
    reset = reset_display_policy(log=log, installer_exe=installer_exe)
    for n in reset["notes"]:
        _log(log, n)
    if not reset["ok"]:
        _log(
            log,
            "显示策略复位未完全成功：官方备份残留=" + (",".join(reset["managed_left"]) or "无")
            + f"，DISPLAY.CFG 启用={reset['cfg_blocking']}（可重启后重试或手动执行 40HXInstaller.exe -display-disable）。",
            "warn",
        )
    else:
        _log(log, "官方显示配置与旧版残留已还原/清理。", "ok")
    return "reset=" + ("ok" if reset["ok"] else "partial")


# --------------------------------------------------------------------------- #
# 固件启动项（40HX Unlock）与 ESP 策略文件（v3.2.1：无 GEN3.CFG）
# --------------------------------------------------------------------------- #
def _bcd_firmware_raw() -> str:
    rc, text = _run_capture(["bcdedit.exe", "/enum", "firmware"], timeout=25)
    return text if rc == 0 else ""


def unlock_boot_entry() -> dict:
    raw = _bcd_firmware_raw()
    if not raw:
        return {"present": False, "guid": "", "path": "", "loadoptions": ""}
    for block in re.split(r"\r?\n[ \t]*\r?\n", raw):
        if "40HX Unlock" not in block:
            continue
        gm = re.search(r"\{[0-9a-fA-F-]{36}\}", block)
        if not gm:
            continue
        p = re.search(r"(?m)^\s*path\s+(\S.*?)\s*$", block)
        lo = re.search(r"(?m)^\s*loadoptions\s+(\S.*?)\s*$", block)
        return {"present": True, "guid": gm.group(0),
                "path": p.group(1).strip() if p else "",
                "loadoptions": lo.group(1).strip() if lo else ""}
    return {"present": False, "guid": "", "path": "", "loadoptions": ""}


def boot_display_order() -> list[str]:
    rc, out = _run_capture(["bcdedit.exe", "/enum", "{fwbootmgr}"], timeout=25)
    if rc != 0 or not out:
        return []
    order: list[str] = []
    in_order = False
    for ln in out.splitlines():
        if re.match(r"^\s*displayorder\b", ln, re.IGNORECASE):
            in_order = True
            m = re.search(r"\{[0-9a-fA-F-]{36}\}|\{bootmgr\}", ln)
            if m:
                order.append(m.group(0))
            continue
        if in_order:
            m = re.match(r"^\s+(\{[0-9a-fA-F-]{36}\}|\{bootmgr\})\s*$", ln)
            if m:
                order.append(m.group(1))
            else:
                break
        # 中文系统输出“显示顺序”时同样识别
        if re.match(r"^\s*(显示顺序|displayorder)\b", ln, re.IGNORECASE):
            in_order = True
    return order


def set_boot_entry_first(guid: str) -> bool:
    if not guid:
        return False
    rc, _ = _run_capture(["bcdedit.exe", "/set", "{fwbootmgr}", "displayorder", guid, "/addfirst"], timeout=25)
    if rc != 0:
        return False
    order = boot_display_order()
    return bool(order) and order[0].lower() == guid.lower()


# --------------------------------------------------------------------------- #
# 音频输出（HDA 暴露链，2026-12-31 实机验证）：启动项 / 部署 / 日志解析
#
# 40HXHDA.EFI 链路（每次开机）：复核 7 项门槛 → 向 BAR0+0x8A15C 写一次 0x4000000F（易失）
#   → 用 --return-to-bootloader 调用 \EFI\40HX\40HXUNLK.EFI 解锁 → 解锁后若 10DE:10F9 音频设备
#   可见，则临时把根端口非预取窗口向下扩 1 MiB 并给 fn1 BAR0 分配地址、打开内存解码+总线主控
#   → 启动 Windows。全部易失（重启/断电恢复），不改 VBIOS / 熔丝。
# --------------------------------------------------------------------------- #
def _audio_boot_helper():
    h = _vendor_module("uefi_boot_helper")
    h.enable_sysenv_priv()
    return h


def _boot_slots_order(h) -> list[int]:
    bo = h.read_var("BootOrder")
    if not bo or len(bo) % 2:
        return []
    return list(struct.unpack(f"<{len(bo) // 2}H", bo))


def _boot_slot_desc_path(h, slot: int) -> tuple[str, str]:
    try:
        raw = h.read_var(f"Boot{slot:04X}")
        if raw is None:
            return "", ""
        _attrs, desc, fpl = h.parse_load_option(raw)
        return (desc or ""), (fpl or b"").decode("utf-16le", errors="ignore").replace("\x00", "").lower()
    except Exception:
        return "", ""


def _audio_boot_slots(h) -> list[int]:
    """描述为 “40HX HDA” 或路径含 40HXHDA.EFI 的 Boot#### 槽位。"""
    slots: list[int] = []
    for slot in range(0x100):
        desc, path = _boot_slot_desc_path(h, slot)
        if desc == AUDIO_BOOT_DESC or "40hxhda.efi" in path:
            slots.append(slot)
    return slots


def _unlock_boot_slots(h) -> list[int]:
    slots: list[int] = []
    for slot in range(0x100):
        desc, path = _boot_slot_desc_path(h, slot)
        if desc == ESP_DESC or "40hxunlk.efi" in path:
            slots.append(slot)
    return slots


def audio_boot_state() -> dict:
    """读取音频启动链状态（只读；非管理员 / 读不到时 available=False）。"""
    out = {"available": False, "slots": [], "in_order": [], "first": False,
           "unlock_first": False, "order": []}
    try:
        h = _audio_boot_helper()
        order = _boot_slots_order(h)
        a_slots = _audio_boot_slots(h)
        u_slots = _unlock_boot_slots(h)
        out.update({
            "available": True, "slots": a_slots, "order": order,
            "in_order": [s for s in order if s in a_slots],
            "first": bool(order) and order[0] in a_slots,
            "unlock_first": bool(order) and order[0] in u_slots,
        })
    except Exception:
        pass
    return out


def _write_boot_order(h, order: list[int], prev: list[int]) -> None:
    packed = struct.pack(f"<{len(order)}H", *order)
    h.write_var("BootOrder", packed)
    if h.read_var("BootOrder") != packed:
        with contextlib.suppress(Exception):
            h.write_var("BootOrder", struct.pack(f"<{len(prev)}H", *prev) if prev else b"")
        raise RuntimeError("写入 BootOrder 后回读不一致，已尝试还原原顺序。")


def remove_audio_boot_entries(log=None) -> list[int]:
    """（迁移 / 清理）删除旧版独立音频启动项 “40HX HDA”（含 BootOrder 外槽位），并把 40HX Unlock 放回第一。

    新版音频输出已并入自编译音频版 FULL EFI（AUDIO.CFG=1），不再需要独立启动项。
    """
    h = _audio_boot_helper()
    order = _boot_slots_order(h)
    slots = _audio_boot_slots(h)
    if not slots:
        return []
    for slot in slots:
        h.write_var(f"Boot{slot:04X}", b"")
        if h.read_var(f"Boot{slot:04X}") is not None:
            raise RuntimeError(f"Boot{slot:04X}（旧版音频启动项）删除后仍存在")
    kept = [x for x in order if x not in set(slots)]
    if kept != order:
        _write_boot_order(h, kept, order)
    bn = h.read_var("BootNext")
    if bn and len(bn) == 2 and struct.unpack("<H", bn)[0] in slots:
        h.write_var("BootNext", b"")
    # 把 40HX Unlock 放回第一，避免第一启动项变成 Windows Boot Manager / 其它项
    u_slots = _unlock_boot_slots(h)
    if len(kept) > 1 and u_slots and kept[0] not in u_slots:
        target = next((s for s in kept if s in u_slots), None)
        if target is not None:
            _write_boot_order(h, [target] + [x for x in kept if x != target], kept)
    _log(log, "已移除旧版独立音频启动项：" + ", ".join(f"Boot{x:04X}" for x in slots) + "；“40HX Unlock” 恢复为第一启动项。", "ok")
    return slots


def _current_sm_choice_from_esp() -> bool | None:
    """读取 ESP 上现有 SM.CFG（1=开 +2 SM / 0=保持 34 SM）；读不到返回 None。"""
    try:
        with _esp_mounted(None) as letter:
            p = Path(f"{letter}:{ESP_SM_CFG}")
            st = parse_sm_cfg(p.read_bytes() if p.is_file() else None)
        if st == "enabled":
            return True
        if st == "disabled":
            return False
    except Exception:
        pass
    return None


def _audio_deploy_state() -> dict:
    """只读读取音频输出部署状态：AUDIO.CFG 状态 + ESP 上 EFI 是否支持音频（v3.3.0 内置）+ 旧版启动项。"""
    out = {
        "available": False, "cfg": "missing", "cfg_raw": None, "audio_capable": False,
        "efi_sha": "", "audio_efi": False, "legacy_slots": [], "legacy_first": False,
    }
    try:
        st_b = audio_boot_state()
        out["legacy_slots"] = list(st_b.get("slots") or [])
        out["legacy_first"] = bool(st_b.get("first"))
    except Exception:
        pass
    try:
        with _esp_mounted(None) as letter:
            p_cfg = Path(f"{letter}:{ESP_AUDIO_CFG}")
            raw_cfg = p_cfg.read_bytes() if p_cfg.is_file() else None
            efi_p = Path(f"{letter}:{ESP_EFI_PATH}")
            efi_b = efi_p.read_bytes() if efi_p.is_file() else b""
            sha = hashlib.sha256(efi_b).hexdigest() if efi_b else ""
    except Exception:
        return out
    kind = _classify_esp_efi_kind(sha)
    capable = bool(efi_b and EFI_AUDIO_MARKER in efi_b)
    out.update({
        "available": True, "cfg_raw": raw_cfg, "cfg": parse_audio_cfg(raw_cfg),
        "efi_sha": sha, "audio_capable": capable,
        # 兼容旧字段名：audio_efi 现在表示“当前 EFI 支持内置音频（v3.3.0）”
        "audio_efi": capable,
        "efi_kind": kind, "efi_label": ESP_EFI_KIND_LABELS.get(kind, "旧版或未知 EFI"),
    })
    return out


def parse_audio_log_result(text: str) -> dict:
    """解析 HDAEXP.TXT 最近一次音频结果：返回 {found, result, summary, block}。"""
    out = {"found": False, "result": "", "summary": "", "block": ""}
    if not text:
        return out
    idx = text.rfind("CMPUNLOCKER-HDA-")
    if idx < 0:
        return out
    block = text[idx:]
    out["found"] = True
    out["block"] = block
    m = re.search(r"(?m)^RESULT: ([A-Z_]+)(.*)$", block)
    out["result"] = m.group(1) if m else ""
    m2 = re.search(r"(?m)^EXPOSE_SUMMARY\s+(.+)$", block)
    out["summary"] = m2.group(1).strip() if m2 else ""
    return out


def audio_output_status() -> str:
    """给界面 / 日志用的一句话状态（按 ESP 上实际部署的 EFI + AUDIO.CFG 判断）。"""
    st = _audio_deploy_state()
    if not st.get("available"):
        return "无法读取（需要管理员）"
    cfg = st.get("cfg")
    capable = bool(st.get("audio_capable"))
    legacy = st.get("legacy_slots") or []
    if cfg == "enabled":
        if not capable:
            base = "AUDIO.CFG=1，但 ESP 上的 EFI 不支持内置音频（请升级到 v3.3.0 FULL EFI）"
        else:
            base = f"已启用（AUDIO.CFG=1 · {st.get('efi_kind') == 'custom_sm' and '自编译 SM' or '官方'} v3.3.0 FULL EFI 内置音频；重启后生效）"
        if legacy:
            base += f"；旧版 “40HX HDA” 启动项仍在（Boot{legacy[0]:04X}）"
        return base
    if legacy:
        return f"旧版独立音频链仍启用（Boot{legacy[0]:04X}；建议重新一键执行迁移）"
    if cfg == "invalid":
        return "AUDIO.CFG 内容无效（请重新启用音频输出）"
    if cfg == "disabled":
        return "未启用（AUDIO.CFG=0；可点“启用音频输出”开启）"
    if capable:
        return "未启用（AUDIO.CFG 未写入，默认关闭；可点“启用音频输出”开启）"
    kind = st.get("efi_kind") or "missing"
    if kind == "missing":
        return "未启用（ESP 上未找到 40HXUNLK.EFI；请先部署 EFI 或一键执行）"
    return f"未启用（ESP 上为{st.get('efi_label') or '旧版或未知 EFI'}，不支持内置音频）"


def enable_audio_output(log=None) -> dict:
    """启用音频输出：部署 v3.3.0 FULL EFI（官方或自编译 SM 版）+ AUDIO.CFG=1（并入 “40HX Unlock” 主启动项）。"""
    require_admin()
    sm_choice = _current_sm_choice_from_esp()
    deploy_efi(None, log=log, sm_unlock=sm_choice, audio_unlock=True)
    removed = remove_audio_boot_entries(log=log)
    be = unlock_boot_entry()
    if be["present"]:
        order = boot_display_order()
        if not order or order[0].lower() != be["guid"].lower():
            if not set_boot_entry_first(be["guid"]):
                _log(log, "提示：bcdedit 置顶 40HX Unlock 未成功，请重启后检查启动顺序。", "warn")
    st = state_load()
    if st:
        st["audio_unlock"] = True
        state_save(st)
    _log(log, "音频输出已启用：已部署 v3.3.0 FULL EFI 并写 AUDIO.CFG=1；重启后每次开机在 “40HX Unlock” 内"
              "完成 音频暴露 → 解锁 → 给 10DE:10F9 分配资源 → Windows（全部易失，重启 / 断电自动复原）。", "ok")
    return {"enabled": True, "removed_legacy": removed}


def disable_audio_output(log=None) -> dict:
    """关闭音频输出：按当前 SM 选择部署 v3.3.0 EFI（官方或自编译 SM 版）+ AUDIO.CFG=0，并清理旧版独立音频启动项。"""
    require_admin()
    sm_choice = _current_sm_choice_from_esp()
    deploy_efi(None, log=log, sm_unlock=sm_choice, audio_unlock=False)
    removed = remove_audio_boot_entries(log=log)
    be = unlock_boot_entry()
    if be["present"]:
        order = boot_display_order()
        if not order or order[0].lower() != be["guid"].lower():
            if not set_boot_entry_first(be["guid"]):
                _log(log, "提示：bcdedit 置顶 40HX Unlock 未成功，请重启后检查启动顺序。", "warn")
    st = state_load()
    if st:
        st["audio_unlock"] = False
        state_save(st)
    _log(log, "音频输出已关闭：已写 AUDIO.CFG=0；下次开机回到 “40HX Unlock → Windows”"
              "（不再执行音频暴露；本次开机内的音频仍有效到重启）。", "ok")
    return {"enabled": False, "removed_legacy": removed}


# --------------------------------------------------------------------------- #
# 只升级 EFI：旧版 EFI → 有声版（自编译音频版 FULL EFI + AUDIO.CFG=1）
# 只写 ESP 上的 EFI（40HXUNLK.EFI 与 40HX 自己的 bootx64.efi）与 AUDIO.CFG；
# 不运行官方安装器，不动启动项 / BootOrder、REBAR.CFG、SM.CFG、显示配置与注册表。
# --------------------------------------------------------------------------- #
ESP_EFI_KIND_LABELS = {
    "official": "v3.3.0 官方 FULL EFI（含 HDA 音频 / NOLOG）",
    "custom_sm": "v3.3.0 自编译 FULL EFI（SM 解锁可切换；含音频 / NOLOG）",
    "legacy": "旧版 EFI（v3.2.1 或更早）",
    "unknown": "未知 EFI",
    "missing": "未找到 EFI",
}
# 旧版（v3.2.1）EFI 的 SHA256：仅用于识别“旧版”提示升级（audio / sm / official）
_LEGACY_EFI_SHAS = {
    "627fa2c011786562064f837a6f47c98db3143bb5ac4ae01295cd14e1f849f648": "官方 v3.2.1 FULL EFI（旧版）",
    "ecefa104d1509dbb85dd3ad965694da5fd12c80e91d4c476a278b507ed7d8b0a": "自编译 v3.2.1 SM FULL EFI（旧版）",
    "39ae5df6c34bf15517004792d1a43d5d4faf7f32c1b1ecc54f0f4182d680f242": "自编译 v3.2.1 音频 FULL EFI（旧版）",
}


def _classify_esp_efi_kind(sha: str) -> str:
    """按 SHA256 识别 ESP 上已部署 EFI：official / custom_sm / legacy / unknown / missing（均为 v3.3.0 命名）。"""
    if not sha:
        return "missing"
    if sha == custom_sm_efi_sha():
        return "custom_sm"
    if sha == official_efi_sha():
        return "official"
    if sha in _LEGACY_EFI_SHAS:
        return "legacy"
    return "unknown"


def _esp_efi_state_at(root: Path) -> dict:
    """只读：按 ESP 根目录（如 Z: / 测试临时目录）读取当前部署的 EFI、bootx64 与策略文件。"""
    root = Path(root)
    efi = root / ESP_EFI_PATH.lstrip("\\")
    boot = root / "EFI" / "Boot" / "bootx64.efi"
    efi_b = efi.read_bytes() if efi.is_file() else b""
    boot_b = boot.read_bytes() if boot.is_file() else b""
    sha = hashlib.sha256(efi_b).hexdigest() if efi_b else ""
    bsha = hashlib.sha256(boot_b).hexdigest() if boot_b else ""
    kind = _classify_esp_efi_kind(sha)
    au = root / ESP_AUDIO_CFG.lstrip("\\")
    sm = root / ESP_SM_CFG.lstrip("\\")
    nl = root / ESP_NOLOG_CFG.lstrip("\\")
    au_raw = au.read_bytes() if au.is_file() else None
    sm_raw = sm.read_bytes() if sm.is_file() else None
    nl_raw = nl.read_bytes() if nl.is_file() else None
    label = _LEGACY_EFI_SHAS.get(sha) if kind == "legacy" else ESP_EFI_KIND_LABELS.get(kind, "未知 EFI")
    return {
        "available": True,
        "efi_exists": bool(efi_b),
        "sha256": sha,
        "size": len(efi_b),
        "kind": kind,
        "label": label or ESP_EFI_KIND_LABELS.get(kind, "未知 EFI"),
        "boot_exists": bool(boot_b),
        "boot_sha256": bsha,
        "audio_cfg": parse_audio_cfg(au_raw),
        "audio_cfg_raw": au_raw,
        "sm_cfg": parse_sm_cfg(sm_raw),
        "sm_cfg_raw": sm_raw,
        "nolog_cfg": parse_nolog_cfg(nl_raw),
        "nolog_cfg_raw": nl_raw,
        "audio_capable": bool(efi_b and EFI_AUDIO_MARKER in efi_b),
        "nolog_capable": bool(efi_b and EFI_NOLOG_MARKER in efi_b),
    }


def esp_efi_state() -> dict:
    """只读：ESP 上当前部署的 EFI / bootx64 / AUDIO.CFG / SM.CFG / NOLOG.CFG（供界面显示与确认框）。"""
    return _esp_efi_state()


def _esp_efi_state() -> dict:
    """只读：挂载 ESP 读取当前部署的 EFI / bootx64 / 策略文件（失败返回 available=False）。"""
    out = {
        "available": False, "efi_exists": False, "sha256": "", "size": 0,
        "kind": "missing", "label": ESP_EFI_KIND_LABELS["missing"],
        "boot_exists": False, "boot_sha256": "",
        "audio_cfg": "missing", "audio_cfg_raw": None,
        "sm_cfg": "missing", "sm_cfg_raw": None,
        "nolog_cfg": "missing", "nolog_cfg_raw": None,
        "audio_capable": False, "nolog_capable": False,
    }
    try:
        with _esp_mounted(None) as letter:
            out.update(_esp_efi_state_at(Path(f"{letter}:")))
    except Exception:
        pass
    return out


def classify_deployment(efi_exists: bool, boot_entry_present: bool, esp_available: bool) -> dict:
    """纯逻辑：由「ESP 有解锁 EFI / 有 40HX Unlock 启动项 / 能否读取 ESP」判定是否已安装。

    installed: True=已安装（修改界面）False=未安装（安装界面）None=无法判断（非管理员 / 挂载失败）。
    partial: 只检测到 EFI 或只检测到启动项（异常：部署不完整）。
    """
    efi = bool(efi_exists)
    boot = bool(boot_entry_present)
    notes: list[str] = []
    if efi or boot:
        partial = efi != boot
        if partial:
            notes.append(
                "检测到残留部署（只找到 " + ("解锁 EFI" if efi else "“40HX Unlock” 启动项")
                + "，缺少" + ("“40HX Unlock” 启动项" if efi else "解锁 EFI") + "）"
            )
        return {"installed": True, "partial": partial, "notes": notes}
    if esp_available:
        notes.append("ESP 上没有 40HXUNLK.EFI，也没有 “40HX Unlock” 启动项")
        return {"installed": False, "partial": False, "notes": notes}
    notes.append("无法读取 ESP（需要管理员权限），无法判断是否已安装")
    return {"installed": None, "partial": False, "notes": notes}


def deployment_mode(state: dict | None) -> str:
    """由 deployment_state() 结果给出界面模式：modify / install / unknown。"""
    inst = (state or {}).get("installed")
    if inst is True:
        return "modify"
    if inst is False:
        return "install"
    return "unknown"


def deployment_state() -> dict:
    """只读：汇总是否已经安装 40HX 解锁部署（供界面决定「安装界面 / 修改界面」）。

    需要管理员权限（挂载 ESP 读文件 + bcdedit 读固件启动项）；读不到时 installed=None。
    """
    out: dict = {
        "installed": None, "partial": False, "available": False, "notes": [],
        "efi_exists": False, "efi_sha256": "", "efi_size": 0,
        "efi_kind": "missing", "efi_label": ESP_EFI_KIND_LABELS["missing"],
        "boot_exists": False, "boot_sha256": "",
        "audio_cfg": "missing", "sm_cfg": "missing", "rebar_cfg": "missing", "devid_cfg": "missing",
        "nolog_cfg": "missing", "audio_capable": False, "nolog_capable": False,
        "boot_entry_present": False, "boot_entry_first": False, "boot_guid": "",
        "boot_order": [],
        "dpplus": None, "gsp": None, "stripe_fix": None, "display_dev": "", "display_key": "",
    }
    # 1) ESP 上的解锁 EFI / bootx64 / 策略文件
    try:
        with _esp_mounted(None) as letter:
            root = Path(f"{letter}:")
            st = _esp_efi_state_at(root)
            rb = root / ESP_REBAR_CFG.lstrip("\\")
            dv = root / ESP_DEVID_CFG.lstrip("\\")
            st["rebar_cfg"] = parse_rebar_cfg(rb.read_bytes() if rb.is_file() else None)
            st["devid_cfg"] = parse_devid_cfg(dv.read_bytes() if dv.is_file() else None)
        out.update({
            "available": True,
            "efi_exists": st["efi_exists"], "efi_sha256": st["sha256"], "efi_size": st["size"],
            "efi_kind": st["kind"], "efi_label": st["label"],
            "boot_exists": st["boot_exists"], "boot_sha256": st["boot_sha256"],
            "audio_cfg": st["audio_cfg"], "sm_cfg": st["sm_cfg"],
            "rebar_cfg": st["rebar_cfg"], "devid_cfg": st["devid_cfg"],
            "nolog_cfg": st.get("nolog_cfg", "missing"),
            "audio_capable": bool(st.get("audio_capable")),
            "nolog_capable": bool(st.get("nolog_capable")),
        })
    except Exception:
        pass
    # 2) 固件启动项 “40HX Unlock” 及 BootOrder 是否置顶
    try:
        be = unlock_boot_entry()
        out["boot_entry_present"] = bool(be.get("present"))
        out["boot_guid"] = be.get("guid") or ""
        if out["boot_entry_present"]:
            order = boot_display_order() or []
            out["boot_order"] = order
            out["boot_entry_first"] = bool(
                order and order[0].lower() == (be.get("guid") or "").lower()
            )
    except Exception:
        pass
    # 2b) 当前显示配置（J1 DP++ 镜像 / GSP / 显存恒频）：只读注册表，读不到为 None
    try:
        cmp_keys = [k for k in _enum_display_class_keys() if k.get("cmp")]
        if cmp_keys:
            k0 = cmp_keys[0]
            vb = vbios_state(_reg_query_binary(f"{CLASS_ROOT}\\{k0['index']}", "vbios"))
            out["dpplus"] = bool(vb.get("dpplus"))
            out["stripe_fix"] = bool(vb.get("patched"))
            out["gsp"] = bool(_display_gsp_active(str(k0["index"])))
            out["display_dev"] = str(k0.get("dev") or "")
            out["display_key"] = str(k0["index"])
    except Exception:
        pass
    cls = classify_deployment(out["efi_exists"], out["boot_entry_present"], out["available"])
    out["installed"] = cls["installed"]
    out["partial"] = cls["partial"]
    out["notes"] = cls["notes"]
    return out


def deployment_state_summary(st: dict) -> str:
    """给界面「当前部署状态」卡的只读文本摘要（多行）。"""
    st = st or {}
    if not st.get("available"):
        return ("无法读取 ESP / 固件启动项（需要管理员权限），无法判断是否已安装。")
    def _cfg(v) -> str:
        return {"enabled": "启用", "disabled": "关闭", "missing": "未写入", "invalid": "内容无效"}.get(
            str(v or "missing"), str(v)
        )
    lines = []
    if st.get("efi_exists"):
        lines.append(
            f"解锁 EFI：{st.get('efi_label') or '未知'}（{int(st.get('efi_size') or 0):,} 字节 · "
            f"SHA256 {str(st.get('efi_sha256') or '')[:12]}…）"
        )
    else:
        lines.append("解锁 EFI：ESP 上没有 \\EFI\\40HX\\40HXUNLK.EFI")
    lines.append(
        "策略文件：AUDIO.CFG=" + _cfg(st.get("audio_cfg"))
        + " · SM.CFG=" + _cfg(st.get("sm_cfg"))
        + " · REBAR.CFG=" + _cfg(st.get("rebar_cfg"))
        + " · DEVID.CFG=" + _cfg(st.get("devid_cfg"))
        + " · NOLOG.CFG=" + {
            "disabled": "已禁用 EFI 日志", "enabled": "已开启", "missing": "未写入", "invalid": "内容无效",
        }.get(str(st.get("nolog_cfg") or "missing"), str(st.get("nolog_cfg")))
    )
    if st.get("boot_entry_present"):
        top = "BootOrder 第 1 位" if st.get("boot_entry_first") else "未在 BootOrder 第 1 位"
        lines.append(f"固件启动项：“40HX Unlock” 已注册（{top}）")
    else:
        lines.append("固件启动项：未注册 “40HX Unlock”")
    if st.get("dpplus") is not None or st.get("gsp") is not None:
        def _yn(v) -> str:
            return "开" if v else "关"
        dev_txt = f"（设备 {str(st.get('display_dev') or '').upper() or '?'}，Class 键 {st.get('display_key') or '?'}）"
        lines.append(
            "显示配置：J1 DP++=" + (_yn(st.get("dpplus")) if st.get("dpplus") is not None else "?")
            + " · GSP=" + (_yn(st.get("gsp")) if st.get("gsp") is not None else "?")
            + " · 显存恒频=" + (_yn(st.get("stripe_fix")) if st.get("stripe_fix") is not None else "?")
            + dev_txt
        )
    for n in st.get("notes") or []:
        lines.append("提示：" + str(n))
    return "\n".join(lines)


# ── 功能注册表：可在“功能重设（不重装驱动）”里修改的功能，逐项在这里声明 ────────────
# 以后新增选项：在 REAPPLY_FEATURES 里加一条 FeatureSpec 即可 ——
#   plan_reapply / reapply_features（core）与“功能重设”卡片（app.py）都按这张表自动生成：
#   复选框、悬停提示、预填当前值（read）、差异判断、执行分支、确认框影响说明、自检清单。
# channel 决定“改哪里”（执行通道）：
#   "efi"     → 重写 ESP 上的解锁 EFI（deploy_efi，关键字名 deploy_arg）并写对应策略文件
#               （cfg_name，如 AUDIO.CFG / SM.CFG）；kind_on / kind_off 指定勾选 / 不勾选时
#               期望的 EFI 类型（"" = 不指定，交给表中靠后的 efi 功能决定）。
#   "policy"  → 只重写 ESP 策略文件（write_esp_policy_files，关键字名 policy_arg）。
#   "display" → 重写显示配置（apply_registry，关键字名 apply_arg）；gate(val, st) 可做额外
#               生效判断并给出提示（如 1F0B 下 GSP 按关处理）。
#   "manual"  → 不能在“不重装驱动”里改（例如要换驱动模式的 DEVID）：只在面板里灰色只读提示
#               （where = 应去的卡片），不参与 plan_reapply / reapply_features 的 targets。
# read(st) 返回当前状态 True / False，读不到返回 None（界面预填跳过；display 通道视为未知 → 需重写）。


class FeatureSpec:
    """功能注册表条目（字段含义见 REAPPLY_FEATURES 顶部说明）。"""

    __slots__ = (
        "key", "label", "hint", "channel", "state_key", "cfg_state_key", "cfg_name",
        "deploy_arg", "policy_arg", "apply_arg", "kind_on", "kind_off", "gate",
        "default", "attr", "impact_label", "impact_on", "impact_off", "short", "where", "read",
    )

    def __init__(self, key: str, label: str, hint: str = "", channel: str = "efi", *,
                 state_key: str = "", cfg_state_key: str = "", cfg_name: str = "",
                 deploy_arg: str = "", policy_arg: str = "", apply_arg: str = "",
                 kind_on: str = "", kind_off: str = "", gate=None, default: bool = False,
                 attr: str = "", impact_label: str = "", impact_on: str = "", impact_off: str = "",
                 short: str = "", where: str = "", read=None):
        self.key = key
        self.label = label
        self.hint = hint
        self.channel = channel
        self.state_key = state_key or key
        self.cfg_state_key = cfg_state_key or self.state_key
        self.cfg_name = cfg_name
        self.deploy_arg = deploy_arg
        self.policy_arg = policy_arg
        self.apply_arg = apply_arg
        self.kind_on = kind_on
        self.kind_off = kind_off
        self.gate = gate
        self.default = bool(default)
        self.attr = attr
        self.impact_label = impact_label or label
        self.impact_on = impact_on
        self.impact_off = impact_off
        self.short = short or label
        self.where = where
        self.read = read

    def __repr__(self) -> str:
        return f"FeatureSpec({self.key!r}, channel={self.channel!r})"


def _read_cfg_bool(st: dict, key: str) -> bool | None:
    """策略文件状态（enabled / disabled / missing / invalid）→ True / False / None。"""
    v = st.get(key)
    if v not in ("enabled", "disabled"):
        return None
    return v == "enabled"


def _gate_reapply_gsp(val: bool, st: dict) -> tuple[bool, str]:
    """V19 GSP 只在 1F07 / 1F06（2070 / 2060S 模式）下有效；其他设备按关处理并给出提示。"""
    dev = str(st.get("display_dev") or "").lower()
    if val and dev not in ("1f07", "1f06"):
        return False, (
            "V19 启用 GSP 只在 2070 / 2060S 模式（1F07 / 1F06）下有效；当前设备为 "
            + (dev.upper() if dev else "未知") + "，本次按 GSP 关处理"
        )
    return val, ""


REAPPLY_FEATURES: tuple[FeatureSpec, ...] = (
    # ── 可在“功能重设”里改的功能 ───────────────────────────────────────────────
    FeatureSpec(
        key="audio", attr="ro_audio",
        label="解锁音频输出（HDA 暴露 · 10DE:10F9）",
        hint="勾选 = AUDIO.CFG=1（v3.3.0 FULL EFI 内置 HDA 音频步骤，官方 / 自编译 SM 版均支持；DP / HDMI 可出声）；"
             "不勾 = AUDIO.CFG=0",
        channel="efi", state_key="audio_cfg", cfg_name="AUDIO.CFG",
        deploy_arg="audio_unlock",
        impact_label="音频输出（HDA 暴露）",
        impact_on="开 → AUDIO.CFG=1（v3.3.0 EFI 内置音频）",
        impact_off="关 → AUDIO.CFG=0",
        read=lambda st: bool(st.get("audio_capable", True) and st.get("audio_cfg") == "enabled"),
    ),
    FeatureSpec(
        key="dpplus", attr="ro_dpplus",
        label="J1 DP++（被动 DP→HDMI 转接线）",
        hint="勾选 = 显示配置写入 J1 DP++ 镜像（V19 改 8 个块）；只适合显示器插 J1 DP 口并用无源 DP→HDMI 转接线 / 转接头；"
             "原生 DP 显示器或接 J5 不要勾",
        channel="display", state_key="dpplus", apply_arg="dpplus", short="J1 DP++",
        impact_label="J1 DP++",
        impact_on="开（写 J1 DP++ 镜像）", impact_off="关（标准 V19）",
        read=lambda st: None if st.get("dpplus") is None else bool(st.get("dpplus")),
    ),
    FeatureSpec(
        key="gsp", attr="ro_gsp",
        label="V19 启用 GSP（仅 2070 / 2060S 模式）",
        hint="勾选 = 显示配置带 GSP（EnableGpuFirmware=1，移除 RmDisableGspLoad）；仅 1F07 / 1F06 有效，1F0B 下按 GSP 关处理",
        channel="display", state_key="gsp", apply_arg="gsp", gate=_gate_reapply_gsp, short="GSP",
        impact_label="V19 GSP",
        impact_on="开（仅 1F07 / 1F06 有效）", impact_off="关",
        read=lambda st: None if st.get("gsp") is None else bool(st.get("gsp")),
    ),
    FeatureSpec(
        key="sm_unlock", attr="ro_sm",
        label="开启 SM 解锁（34 → 36 SM）",
        hint="勾选 = SM.CFG=1（2304 CUDA，36 SM，官方 FULL EFI）；不勾 = SM.CFG=0（34 SM，2176 CUDA，自编译 SM 版）",
        channel="efi", state_key="sm_cfg", cfg_name="SM.CFG",
        deploy_arg="sm_unlock", kind_on="official", kind_off="custom_sm",
        impact_label="SM 解锁",
        impact_on="开（SM.CFG=1，36 SM）", impact_off="关（SM.CFG=0，34 SM）",
        default=True,
        read=lambda st: _read_cfg_bool(st, "sm_cfg"),
    ),
    FeatureSpec(
        key="rebar", attr="ro_rebar",
        label="ReBAR（实验性）",
        hint="勾选 = REBAR.CFG=1；不勾 = REBAR.CFG=0（默认）；部分主板打开后可能黑屏",
        channel="policy", state_key="rebar_cfg", cfg_name="REBAR.CFG",
        policy_arg="rebar_enabled",
        impact_label="ReBAR",
        impact_on="开（REBAR.CFG=1）", impact_off="关（REBAR.CFG=0）",
        read=lambda st: _read_cfg_bool(st, "rebar_cfg"),
    ),
    # ── 不在重设范围（灰色只读提示）：需换驱动模式 / 动启动项 / 动电源与计划任务 / 装或卸驱动 ──
    FeatureSpec(
        key="devid", channel="manual",
        label="DEVID 切换（1F0B / 1F07 / 1F06 模式）",
        hint="切换 2070 / 2060S 模式要换显示驱动与 DEVID.CFG，超出“不重装驱动”的范围",
        where="常用调优 → DEVID 切换",
    ),
    FeatureSpec(
        key="boot", channel="manual",
        label="启动项 / BootOrder（一次性试跑 · 设为日常解锁）",
        hint="启动项与 BootOrder 属于固件启动项管理，不在重设范围",
        where="部署与启动项",
    ),
    FeatureSpec(
        key="rtx2070", channel="manual",
        label="ASUS RTX 2070 软件 VBIOS（需自备 222744.rom，自动 PCIe 调速）",
        hint="RTX 2070 配置需要原版 222744.rom 并重写显示注册表，不在“不重装驱动”的自动重设范围",
        where="注册表覆盖 → RTX 2070 VBIOS",
    ),
    FeatureSpec(
        key="tune", channel="manual",
        label="旧 PCIe 设置清理 · 电源计划 · 计划任务 · EFI 日志（NOLOG.CFG）",
        hint="PCIe 清理 / 电源计划 / 计划任务 / EFI 日志不在重设范围",
        where="常用调优",
    ),
    FeatureSpec(
        key="driver", channel="manual",
        label="安装 / 重装 / 卸载驱动",
        hint="驱动安装与卸载属于安装 / 还原流程，不在重设范围",
        where="安装界面 / 还原与清理",
    ),
)


def reapply_modifiable_features() -> list[FeatureSpec]:
    """注册表里可在“功能重设”里改的功能（channel 不是 manual 的条目）。"""
    return [f for f in REAPPLY_FEATURES if f.channel != "manual"]


def reapply_manual_features() -> list[FeatureSpec]:
    """注册表里“不在重设范围”的只读提示条目（channel == "manual"）。"""
    return [f for f in REAPPLY_FEATURES if f.channel == "manual"]


def reapply_feature_current(feat: FeatureSpec, st: dict):
    """按注册表条目读当前状态：True / False；读不到返回 None（界面预填跳过）。"""
    st = st or {}
    if feat.read is not None:
        v = feat.read(st)
        return None if v is None else bool(v)
    v = st.get(feat.state_key)
    return None if v is None else bool(v)


def plan_reapply(targets: dict, st: dict) -> dict:
    """纯逻辑：按功能注册表比较“目标功能”与“当前部署状态”，给出“功能重设（不重装驱动）”要做哪些改动。

    targets: {功能 key: 目标 True/False}，key 为注册表里可重设的条目（audio / dpplus / gsp / sm_unlock / rebar）。
    """
    st = st or {}
    feats = reapply_modifiable_features()
    out = {f.key: bool(targets.get(f.key, f.default)) for f in feats}
    warnings: list[str] = []
    effective: dict = {}
    need_policy: dict = {}

    # 1) EFI 类型：按注册表顺序取第一个给出 kind_on / kind_off 的 efi 功能（audio 在前，勾选时为音频版）
    want_kind = "missing"
    for f in feats:
        if f.channel != "efi":
            continue
        kind = f.kind_on if out[f.key] else f.kind_off
        if kind:
            want_kind = kind
            break

    # 2) 解锁 EFI 与各 efi 功能对应策略文件（AUDIO.CFG / SM.CFG …）是否与目标一致
    need_efi = str(st.get("efi_kind") or "missing") != want_kind
    for f in feats:
        if f.channel == "efi":
            want_cfg = "enabled" if out[f.key] else "disabled"
            if st.get(f.cfg_state_key) != want_cfg:
                need_efi = True

    # 3) policy 通道：只重写策略文件（REBAR.CFG …）
    for f in feats:
        if f.channel == "policy":
            need_policy[f.key] = bool(reapply_feature_current(f, st)) != out[f.key]

    # 4) display 通道：先过 gate（如 1F0B 下 GSP 按关处理），再与当前显示配置比较
    display_known = True
    need_display = False
    for f in feats:
        if f.channel != "display":
            continue
        val = out[f.key]
        if f.gate is not None:
            val, w = f.gate(val, st)
            if w:
                warnings.append(w)
        effective[f.key] = bool(val)
        cur = reapply_feature_current(f, st)
        if cur is None:
            display_known = False
            need_display = True
        elif cur != bool(val):
            need_display = True

    res = dict(out)
    res.update({
        "want_kind": want_kind,
        "gsp_effective": bool(effective.get("gsp", False)),
        "need_efi": bool(need_efi),
        "need_rebar": bool(need_policy.get("rebar", False)),
        "need_policy": need_policy,
        "need_display": bool(need_display),
        "display_known": display_known,
        "effective": effective,
        "warnings": warnings,
        "noop": not (need_efi or any(need_policy.values()) or need_display),
    })
    return res


def reapply_features(targets: dict, log=None) -> dict:
    """功能重设（不重装驱动）：按功能注册表与目标功能，只重写有差异的 ESP 解锁 EFI / 策略文件与显示配置。

    执行通道按注册表条目的 channel 决定：
      efi     → deploy_efi(...)（重写 \\EFI\\40HX\\40HXUNLK.EFI 及 40HX 的 bootx64.efi，并写 AUDIO.CFG / SM.CFG）
      policy  → write_esp_policy_files(...)（REBAR.CFG 等）
      display → apply_registry(...)（仅当目标与当前显示配置不同：J1 DP++ / GSP）
    不安装 / 不重装驱动，不改 DEVID，不动电源计划 / 计划任务 / 启动项顺序。重启后生效。
    """
    require_admin()
    st = deployment_state()
    if not st.get("available"):
        raise RuntimeError("无法读取 ESP（请以管理员身份运行本工具后重试）。")
    if not st.get("efi_exists"):
        raise RuntimeError("ESP 上没有已部署的 40HXUNLK.EFI：请先在“安装界面”完成首次安装，再来重设功能。")
    plan = plan_reapply(targets, st)
    for w in plan.get("warnings") or []:
        _log(log, "提示：" + w, "warn")
    res = {"plan": plan, "efi_changed": False, "rebar_changed": False, "display_changed": False,
           "policy_changed": []}
    if plan["noop"]:
        _log(log, "功能重设：当前部署已经与所选目标一致，无需改动。", "ok")
        return res

    feats = reapply_modifiable_features()
    efi_feats = [f for f in feats if f.channel == "efi"]
    policy_feats = [f for f in feats if f.channel == "policy"]
    display_feats = [f for f in feats if f.channel == "display"]

    # 1) 解锁 EFI + efi 功能对应策略文件：deploy_efi 要求部署时 REBAR.CFG=0，如当前为 1 先写 0，稍后按目标写回
    if plan["need_efi"]:
        if st.get("rebar_cfg") == "enabled":
            write_esp_policy_files(rebar_enabled=False, devid_swap=None, log=log)
        deploy_kw = {f.deploy_arg: plan[f.key] for f in efi_feats if f.deploy_arg}
        deploy_efi(None, log=log, **deploy_kw)
        res["efi_changed"] = True

    # 2) policy 通道（REBAR.CFG 等）：差异项，或 EFI 重写前被临时清零、需按目标写回
    policy_apply = [
        f for f in policy_feats
        if plan["need_policy"].get(f.key) or (res["efi_changed"] and plan[f.key])
    ]
    if policy_apply:
        policy_kw = {f.policy_arg: plan[f.key] for f in policy_apply if f.policy_arg}
        write_esp_policy_files(devid_swap=None, log=log, **policy_kw)
        res["rebar_changed"] = any(f.key == "rebar" for f in policy_apply)
        res["policy_changed"] = [f.key for f in policy_apply]

    # 3) 显示配置（J1 DP++ / GSP）：仅当目标与当前不同（或读不到当前状态）时重写
    if plan["need_display"]:
        display_kw = {f.apply_arg: plan["effective"].get(f.key, False) for f in display_feats if f.apply_arg}
        apply_registry(None, log=log, **display_kw)
        res["display_changed"] = True

    parts = []
    if res["efi_changed"]:
        kind_desc = {
            "official": "（官方 v3.3.0 FULL，SM.CFG=1）",
            "custom_sm": "（自编译 v3.3.0 SM 版，SM.CFG=0）",
        }.get(plan["want_kind"], "")
        parts.append("解锁 EFI" + kind_desc)
        parts.append("AUDIO.CFG=" + ("1" if plan.get("audio") else "0"))
        parts.append("SM.CFG=" + ("1" if plan.get("sm_unlock") else "0"))
    for f in policy_apply:
        parts.append(f"{f.cfg_name}={'1' if plan[f.key] else '0'}")
    if res["display_changed"]:
        parts.append("显示配置（" + " / ".join(
            f"{f.short} {'开' if plan['effective'].get(f.key) else '关'}" for f in display_feats
        ) + "）")
    _log(log, "功能重设完成（不重装驱动）：已重写 " + "、".join(parts or ["无"]) + "；重启后生效。", "ok")
    return res


def _write_esp_file_verified(dst: Path, data: bytes, expected_sha: str, what: str, log=None) -> None:
    """写 ESP 文件：同目录暂存并回读校验 SHA256，再原子替换并复核。"""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    stage = dst.parent / f".{dst.name}.stage-{os.getpid()}-{int(time.time())}"
    try:
        with open(stage, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if hashlib.sha256(stage.read_bytes()).hexdigest() != expected_sha:
            raise RuntimeError(f"写入 {what} 暂存文件回读校验失败，未替换原文件（请检查 ESP 剩余空间）。")
        os.replace(stage, dst)
    finally:
        if stage.exists():
            with contextlib.suppress(OSError):
                stage.unlink()
    got = dst.read_bytes() if dst.is_file() else b""
    if hashlib.sha256(got).hexdigest() != expected_sha:
        raise RuntimeError(f"写入 {what} 后回读 SHA256 不一致，请检查 ESP 剩余空间或磁盘状态。")


def _upgrade_esp_efi_at(root: Path, target_path: Path, log=None) -> dict:
    """只升级 EFI 的核心实现（root = ESP 根目录）：只替换 EFI 文件并写 AUDIO.CFG=1。"""
    root = Path(root)
    target_path = Path(target_path)
    tdata = target_path.read_bytes()
    tsha = hashlib.sha256(tdata).hexdigest()
    st0 = _esp_efi_state_at(root)
    far_kind = "custom_sm" if st0.get("sm_cfg") == "disabled" else "official"
    res = {
        "changed": False, "already": False,
        "previous_kind": st0["kind"], "previous_label": st0["label"], "previous_sha256": st0["sha256"],
        "target_kind": far_kind, "target_label": ESP_EFI_KIND_LABELS.get(far_kind, ""), "target_sha256": tsha,
        "wrote": [], "boot_updated": False, "boot_skipped": False,
        "sm_cfg": st0["sm_cfg"], "audio_cfg": st0["audio_cfg"],
    }
    if not st0["efi_exists"]:
        raise RuntimeError(
            "ESP 上未找到 " + ESP_EFI_PATH + "；请先部署 EFI（“仅部署 EFI / 一键执行”）后再用“只升级 EFI”。"
        )
    efi_dst = root / ESP_EFI_PATH.lstrip("\\")
    boot_dst = root / "EFI" / "Boot" / "bootx64.efi"
    cfg_dst = root / ESP_AUDIO_CFG.lstrip("\\")
    known = {x for x in (official_efi_sha(), custom_sm_efi_sha(), custom_audio_efi_sha(), *_LEGACY_EFI_SHAS) if x}
    need_efi = st0["sha256"] != tsha
    # 只在 bootx64.efi 本身是 40HX 解锁 EFI（旧版 / 本版）时才同步替换；若是别的启动器（如 Windows
    # Boot Manager）或缺失，保持原样不动，避免破坏原有引导。
    need_boot = bool(st0["boot_exists"] and st0["boot_sha256"] in known and st0["boot_sha256"] != tsha)
    skip_boot = bool(st0["boot_exists"] and st0["boot_sha256"] == tsha)
    if not need_boot and not skip_boot:
        res["boot_skipped"] = True
    need_cfg = st0["audio_cfg"] != "enabled"

    if not (need_efi or need_boot or need_cfg):
        res["already"] = True
        _log(log, f"ESP 上的解锁 EFI 已是 v3.3.0（SHA256 {tsha[:12]}…）且 AUDIO.CFG=1，无需升级。", "ok")
        return res

    if need_efi:
        _write_esp_file_verified(efi_dst, tdata, tsha, ESP_EFI_PATH, log)
        res["wrote"].append(ESP_EFI_PATH)
    if need_boot:
        _write_esp_file_verified(boot_dst, tdata, tsha, "\\EFI\\Boot\\bootx64.efi", log)
        res["wrote"].append("\\EFI\\Boot\\bootx64.efi")
        res["boot_updated"] = True
    if need_cfg:
        cfg_sha = hashlib.sha256(AUDIO_CFG_ENABLE).hexdigest()
        _write_esp_file_verified(cfg_dst, AUDIO_CFG_ENABLE, cfg_sha, ESP_AUDIO_CFG, log)
        res["wrote"].append(ESP_AUDIO_CFG)

    st1 = _esp_efi_state_at(root)
    if st1["sha256"] != tsha or st1["audio_cfg"] != "enabled":
        raise RuntimeError("只升级 EFI 后回读校验失败，请重试或改用“仅部署 EFI”。")
    if need_boot and st1["boot_sha256"] != tsha:
        raise RuntimeError("只升级 EFI 后 bootx64.efi 回读校验失败，请重试或改用“仅部署 EFI”。")
    res.update({
        "changed": True,
        "audio_cfg": st1["audio_cfg"],
        "sm_cfg": st1["sm_cfg"],
        "boot_updated": res["boot_updated"] and st1["boot_sha256"] == tsha,
        "boot_skipped": st1["boot_sha256"] != tsha,
    })
    _log(
        log,
        f"只升级 EFI 完成：{st0['label']}（{st0['sha256'][:12] or '无'}…） → "
        + ("自编译" if res["target_kind"] == "custom_sm" else "官方")
        + f" v3.3.0 FULL EFI（{tsha[:12]}…），AUDIO.CFG=1；"
        + ("已同步 \\EFI\\Boot\\bootx64.efi；" if res["boot_updated"] else "未改 \\EFI\\Boot\\bootx64.efi；")
        + "未改动启动项 / BootOrder / REBAR.CFG / SM.CFG / 显示配置 / 注册表。",
        "ok",
    )
    return res


def upgrade_efi_only(log=None) -> dict:
    """只升级 ESP 上的解锁 EFI 到 v3.3.0 FULL（内置音频）+ AUDIO.CFG=1。

    适合旧版本（v3.2.1 官方 / 自编译 SM / 音频版等）用户只换 EFI 直接升级到 v3.3.0 有声版：
    只写 \\EFI\\40HX\\40HXUNLK.EFI、属于 40HX 的 \\EFI\\Boot\\bootx64.efi 与 AUDIO.CFG=1；
    按 ESP 现有 SM.CFG 决定官方 / 自编译 SM 版（SM.CFG=0 → 自编译 SM 版，否则官方版）；
    不运行官方安装器，不改启动项 / BootOrder、REBAR.CFG / DEVID.CFG / 显示配置与注册表。
    """
    require_admin()
    with _esp_mounted(log) as letter:
        root = Path(f"{letter}:")
        st0 = _esp_efi_state_at(root)
        kind = "v330_sm" if st0.get("sm_cfg") == "disabled" else "v330"
        target = bundled_efi_path(kind)
        if target is None:
            raise RuntimeError("内置 v3.3.0 FULL EFI 缺失或 SHA256 校验失败，无法升级。")
        tinfo = validate_efi_file(target)
        if not (tinfo.get("official_v330") and tinfo.get("audio_capable") and tinfo.get("audio_cfg_reader")):
            raise RuntimeError("内置 v3.3.0 FULL EFI 缺少音频策略标记，拒绝升级。")
        res = _upgrade_esp_efi_at(root, Path(target), log=log)
    if res.get("changed"):
        st = state_load()
        if st:
            st["audio_unlock"] = True
            state_save(st)
    return res


# --------------------------------------------------------------------------- #
# 实用工具：OpenCL 注册表修复（魔改 / 精简驱动让 OpenCL 被系统发现）
# --------------------------------------------------------------------------- #
def _driverstore_repository() -> Path:
    return Path(os.environ.get("SystemRoot") or r"C://Windows") / "System32" / "DriverStore" / "FileRepository"


def find_opencl_dlls() -> dict:
    """在 DriverStore\\FileRepository 里找最新的 nvopencl64.dll / nvopencl32.dll。

    与社区 fix_opencl.bat 同一思路（按修改时间取最新）；只进入以 nv 开头的驱动目录，
    避免遍历整个 FileRepository 太慢。返回 {"dll64", "dll32", "found"}。
    """
    out = {"dll64": "", "dll32": "", "found": False}
    root = _driverstore_repository()
    if not root.is_dir():
        return out
    best: dict[str, tuple[float, str]] = {}
    try:
        tops = [d.path for d in os.scandir(root) if d.is_dir() and d.name.lower().startswith("nv")]
    except OSError:
        return out
    for top in tops:
        for dirpath, _dirs, files in os.walk(top):
            for fn in files:
                low = fn.lower()
                if low not in ("nvopencl64.dll", "nvopencl32.dll"):
                    continue
                fp = os.path.join(dirpath, fn)
                try:
                    mt = os.path.getmtime(fp)
                except OSError:
                    continue
                cur = best.get(low)
                if cur is None or mt > cur[0]:
                    best[low] = (mt, fp)
    out["dll64"] = best.get("nvopencl64.dll", (0.0, ""))[1]
    out["dll32"] = best.get("nvopencl32.dll", (0.0, ""))[1]
    out["found"] = bool(out["dll64"])
    return out


def _opencl_value_exists(key_path: str, name: str) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as k:
            winreg.QueryValueEx(k, name)
            return True
    except OSError:
        return False


def _set_reg_dword_create(key_path: str, name: str, value: int) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, int(value) & 0xFFFFFFFF)


def opencl_status() -> dict:
    """只读：最新 nvopencl64/32.dll 是否已登记到 Khronos\\OpenCL\\Vendors（64 位 / WOW6432Node）。"""
    info = find_opencl_dlls()
    info["registered64"] = bool(info["dll64"]) and _opencl_value_exists(OPENCL_KEY_64, info["dll64"])
    info["registered32"] = bool(info["dll32"]) and _opencl_value_exists(OPENCL_KEY_32, info["dll32"])
    info["ok"] = bool(info["dll64"] and info["registered64"])
    return info


def opencl_status_text() -> str:
    info = opencl_status()
    if not info["found"]:
        return "未找到 nvopencl64.dll（需先装带 OpenCL 的 NVIDIA 驱动）"
    if info["ok"]:
        extra = "，32 位已登记" if info["registered32"] else ("，32 位未登记" if info["dll32"] else "")
        return f"已登记（{Path(info['dll64']).parent.name}{extra}）"
    return "未登记（Khronos\\OpenCL\\Vendors 里没有最新 nvopencl64.dll）"


def repair_opencl(log=None) -> dict:
    """把最新的 nvopencl64.dll（及同目录 nvopencl32.dll）登记到 Khronos OpenCL Vendors 注册表。

    只写两条注册表值（数据 0 = 启用），不改任何文件、不装驱动；重启后生效。
    """
    require_admin()
    info = find_opencl_dlls()
    if not info["dll64"]:
        raise RuntimeError(
            "未在 DriverStore\\FileRepository 找到 nvopencl64.dll：请确认已安装带 OpenCL 组件的 NVIDIA 驱动。"
        )
    _set_reg_dword_create(OPENCL_KEY_64, info["dll64"], 0)
    if not _opencl_value_exists(OPENCL_KEY_64, info["dll64"]):
        raise RuntimeError("写入 64 位 OpenCL 注册表后回读失败。")
    _log(log, f"已写入 64 位 OpenCL 注册表：HKLM\\{OPENCL_KEY_64} → {info['dll64']} = 0", "ok")
    if info["dll32"]:
        _set_reg_dword_create(OPENCL_KEY_32, info["dll32"], 0)
        if not _opencl_value_exists(OPENCL_KEY_32, info["dll32"]):
            raise RuntimeError("写入 32 位 OpenCL 注册表后回读失败。")
        _log(log, f"已写入 32 位 OpenCL 注册表：HKLM\\{OPENCL_KEY_32} → {info['dll32']} = 0", "ok")
    else:
        _log(log, "未找到 nvopencl32.dll（只写 64 位）。", "info")
    after = opencl_status()
    if not after["ok"]:
        raise RuntimeError("OpenCL 注册表写入后复核未通过。")
    _log(log, "OpenCL 注册表修复完成：重启后 OpenCL 程序（GPU 计算 / 渲染软件等）应能识别 NVIDIA 显卡。", "ok")
    return after


# --------------------------------------------------------------------------- #
# 实用工具：功耗上限（nvidia-smi -pl；与社区 220W 开关同源，平台无关）
# --------------------------------------------------------------------------- #
def _nvidia_smi_exe() -> str:
    p = Path(os.environ.get("SystemRoot") or r"C://Windows") / "System32" / "nvidia-smi.exe"
    return str(p) if p.is_file() else "nvidia-smi"


def power_limit_status() -> dict:
    """只读：nvidia-smi 查询每张卡的当前 / 默认 / 最大 / 最小功耗上限，以及开机任务是否存在。"""
    rc, out = _run_capture(
        [_nvidia_smi_exe(),
         "--query-gpu=index,name,power.limit,power.default_limit,power.max_limit,power.min_limit",
         "--format=csv,noheader,nounits"],
        timeout=25,
    )
    gpus: list[dict] = []
    for line in (out or "").splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 6:
            continue
        try:
            gpus.append({
                "index": int(parts[0]),
                "name": parts[1],
                "limit": float(parts[2]),
                "default": float(parts[3]),
                "max": float(parts[4]),
                "min": float(parts[5]),
            })
        except ValueError:
            continue
    task = _get_task_info(POWER_LIMIT_TASK_NAME)
    return {"ok": rc == 0 and bool(gpus), "gpus": gpus, "raw": (out or "").strip(), "task": task}


def _nvidia_smi_set_limit(watts: float, gpu_index: int | None = None) -> None:
    argv = [_nvidia_smi_exe()]
    if gpu_index is not None:
        argv += ["-i", str(gpu_index)]
    argv += ["-pl", str(int(round(watts)))]
    rc, out = _run_capture(argv, timeout=30)
    if rc != 0:
        raise RuntimeError(
            f"nvidia-smi {' '.join(argv[1:])} 失败（退出码 {rc}）：{(out or '').strip()[:200]}"
        )


def power_limit_text() -> str:
    st = power_limit_status()
    if not st["ok"]:
        return "未检测到 NVIDIA 显卡 / nvidia-smi 不可用"
    parts = [
        f"GPU{g['index']} {g['name']}：当前 {g['limit']:.0f}W / 默认 {g['default']:.0f}W / 最大 {g['max']:.0f}W"
        for g in st["gpus"]
    ]
    task_on = st["task"].get("exists") is True
    return "；".join(parts) + (" · 开机自动保持：已开启" if task_on else " · 开机自动保持：未开启")


def install_power_limit_task(watts: int = POWER_LIMIT_WATTS, log=None) -> dict:
    """注册开机任务 “40HX Power Limit 220W”：开机 +20 秒由 SYSTEM 跑 nvidia-smi -pl <watts>。"""
    require_admin()
    INSTALLER_AGENT_DIR.mkdir(parents=True, exist_ok=True)
    runner = INSTALLER_AGENT_DIR / POWER_LIMIT_RUN_SCRIPT
    shutil.copyfile(vendor_dir() / POWER_LIMIT_RUN_SCRIPT, runner)
    rc, text = _run_ps1(
        vendor_dir() / "power_limit_install.ps1",
        ["-Action", "Install", "-Watts", str(int(watts)), "-TaskName", POWER_LIMIT_TASK_NAME,
         "-Runner", str(runner), "-DelaySeconds", "20"],
        timeout=90,
    )
    _emit_lines(text, log)
    if rc != 0:
        raise RuntimeError(f"注册功耗上限开机任务失败（退出码 {rc}）：{(text or '').strip()[:200]}")
    info = _get_task_info(POWER_LIMIT_TASK_NAME)
    if info.get("exists") is not True:
        raise RuntimeError(f"功耗上限任务 “{POWER_LIMIT_TASK_NAME}” 写入后回读不存在。")
    return info


def remove_power_limit_task(log=None) -> bool:
    """移除开机任务 “40HX Power Limit 220W”；不存在返回 False。"""
    info = _get_task_info(POWER_LIMIT_TASK_NAME)
    if info.get("exists") is not True:
        return False
    rc, text = _run_ps1(
        vendor_dir() / "power_limit_install.ps1",
        ["-Action", "Remove", "-TaskName", POWER_LIMIT_TASK_NAME],
        timeout=60,
    )
    _emit_lines(text, log)
    if rc != 0:
        raise RuntimeError(f"移除功耗上限开机任务失败（退出码 {rc}）：{(text or '').strip()[:200]}")
    if _get_task_info(POWER_LIMIT_TASK_NAME).get("exists") is True:
        raise RuntimeError(f"功耗上限任务 “{POWER_LIMIT_TASK_NAME}” 移除后仍存在。")
    return True


def set_power_limit(watts: int = POWER_LIMIT_WATTS, persist: bool = True, log=None) -> dict:
    """把显卡功耗上限设为 watts（默认 220W），并可选注册开机任务保持（重启后自动重新设置）。"""
    require_admin()
    st = power_limit_status()
    if not st["ok"]:
        raise RuntimeError("nvidia-smi 没有读到 NVIDIA 显卡（请确认驱动已装好）：" + (st.get("raw") or "")[:160])
    watts = int(watts)
    for g in st["gpus"]:
        if watts > int(g["max"]):
            raise RuntimeError(f"功耗上限 {watts}W 超过显卡允许的最大值 {int(g['max'])}W。")
        if watts < int(g["min"]):
            raise RuntimeError(f"功耗上限 {watts}W 低于显卡允许的最小值 {int(g['min'])}W。")
    for g in st["gpus"]:
        _nvidia_smi_set_limit(watts, g["index"])
    after = power_limit_status()
    for g in after["gpus"]:
        if abs(g["limit"] - watts) > 0.5:
            raise RuntimeError(f"GPU{g['index']} 功耗上限写入后回读为 {g['limit']:.0f}W，不是 {watts}W。")
    _log(log, f"已把 {len(after['gpus'])} 张显卡的功耗上限设为 {watts}W（回读确认）。", "ok")
    task_info: dict = {}
    if persist:
        task_info = install_power_limit_task(watts, log=log)
        _log(log, f"已注册开机任务 “{POWER_LIMIT_TASK_NAME}”（开机 +20 秒自动重新设为 {watts}W）。", "ok")
    return {"watts": watts, "gpus": after["gpus"], "task": task_info}


def restore_power_limit(log=None) -> dict:
    """把每张显卡功耗上限恢复为驱动默认值（nvidia-smi 的 power.default_limit），并移除开机任务。"""
    require_admin()
    st = power_limit_status()
    if not st["ok"]:
        raise RuntimeError("nvidia-smi 没有读到 NVIDIA 显卡（请确认驱动已装好）：" + (st.get("raw") or "")[:160])
    for g in st["gpus"]:
        _nvidia_smi_set_limit(int(round(g["default"])), g["index"])
    after = power_limit_status()
    for g in after["gpus"]:
        if abs(g["limit"] - g["default"]) > 0.5:
            raise RuntimeError(f"GPU{g['index']} 恢复默认功耗后回读为 {g['limit']:.0f}W（默认 {g['default']:.0f}W）。")
    _log(log, "已把功耗上限恢复为驱动默认值：" + "、".join(f"GPU{g['index']} {g['limit']:.0f}W" for g in after["gpus"]), "ok")
    removed = remove_power_limit_task(log=log)
    if removed:
        _log(log, f"已移除开机任务 “{POWER_LIMIT_TASK_NAME}”。", "ok")
    return {"gpus": after["gpus"], "task_removed": removed}


def _legacy_boot_entries() -> list[dict]:
    """旧版（v1.3.x）自建启动项：描述 40HX Display Unlock Test / 路径含 40HX-DIAG。"""
    raw = _bcd_firmware_raw()
    out: list[dict] = []
    if not raw:
        return out
    for block in re.split(r"\r?\n[ \t]*\r?\n", raw):
        gm = re.search(r"\{[0-9a-fA-F-]{36}\}", block)
        if not gm:
            continue
        if ("40HX Display Unlock Test" in block) or ("40HX-DIAG" in block.upper()):
            out.append({"guid": gm.group(0)})
    return out


def remove_legacy_efi_entries(log=None) -> int:
    """移除旧版 v1.3.x 的一次性 / 日常启动项与 \\EFI\\40HX-DIAG 目录（保留 40HX Unlock）。"""
    removed = 0
    leftovers: list[str] = []
    for e in _legacy_boot_entries():
        rc, _ = _run_capture(["bcdedit.exe", "/delete", e["guid"], "/f"], timeout=25)
        if rc == 0:
            removed += 1
        else:
            leftovers.append(e["guid"])
    if removed:
        order = [g for g in boot_display_order() if g not in leftovers]
        if order:
            _run_capture(["bcdedit.exe", "/set", "{fwbootmgr}", "displayorder", *order], timeout=25)
        _log(log, f"已移除旧版 EFI 启动项 {removed} 个。")
    with contextlib.suppress(Exception):
        with _esp_mounted(log) as letter:
            legacy = Path(f"{letter}:{ESP_LEGACY_EFI_DIR}")
            if legacy.is_dir():
                shutil.rmtree(legacy)
                _log(log, f"已清理旧版 ESP 目录 {ESP_LEGACY_EFI_DIR}。")
            g3 = Path(f"{letter}:{ESP_GEN3_CFG}")
            if g3.is_file():
                g3.unlink()
                _log(log, "已移除旧版残留的 \\EFI\\40HX\\GEN3.CFG（v3.2.1 FULL EFI 不再读取）。")
    return removed


def _current_audio_choice_from_esp() -> bool:
    """读取 ESP 上现有 AUDIO.CFG（enabled→True，其余 False）；读不到按 False。"""
    try:
        with _esp_mounted(None) as letter:
            p = Path(f"{letter}:{ESP_AUDIO_CFG}")
            raw = p.read_bytes() if p.is_file() else None
        return parse_audio_cfg(raw) == "enabled"
    except Exception:
        return False


def deploy_efi(efi_path=None, log=None, sm_unlock: bool | None = None, audio_unlock: bool | None = None) -> str:
    """按用户选择的功能刷入并部署 v3.3.0 FULL EFI 到双路径并注册 40HX Unlock 启动项。

    sm_unlock=True → 官方 v3.3.0 FULL EFI + SM.CFG=1；False → 自编译 SM 可切换 FULL EFI + SM.CFG=0；
    audio_unlock=True/False → AUDIO.CFG=1/0（两者均内置 HDA 音频与 NOLOG，音频不再改变 EFI 选择）；
    并清理旧版独立 “40HX HDA” 音频启动项。
    sm_unlock=None 时沿用 ESP 现有 SM.CFG（读不到按运行目录模式）；audio_unlock=None 沿用 ESP 现有 AUDIO.CFG。
    """
    require_admin()
    if audio_unlock is None:
        audio = _current_audio_choice_from_esp()
    else:
        audio = bool(audio_unlock)
    if sm_unlock is None:
        mode = current_efi_mode(_current_sm_choice_from_esp())
    else:
        mode = bool(sm_unlock)
    efi_kind = efi_kind_for_mode(mode)
    bundled_efi = bundled_efi_path(efi_kind)
    if bundled_efi is None:
        label = "官方" if mode else "自编译 SM 可切换"
        raise RuntimeError(f"内置 {label} v3.3.0 FULL EFI 缺失或 SHA256 校验失败，无法部署。")
    exp = validate_efi_file(bundled_efi)
    if not exp.get("official_v330"):
        raise RuntimeError("内置 v3.3.0 FULL EFI 缺少 v3.3.0 策略标记，拒绝部署。")
    if mode and exp.get("custom_build"):
        raise RuntimeError("官方模式却解析到自编译 EFI，内置资产异常。")
    if (not mode) and not exp.get("sm_toggle_capable"):
        raise RuntimeError("自编译 SM EFI 缺少 SM.CFG 策略标记，拒绝部署。")
    if not exp.get("audio_capable"):
        raise RuntimeError("内置 v3.3.0 FULL EFI 缺少音频策略标记，拒绝部署。")
    if efi_path and str(efi_path).strip():
        info = validate_efi_file(efi_path)
        if not info.get("official_v330"):
            raise ValueError(
                "只支持上游官方 v3.3.0 FULL EFI 或本工具内置的自编译 FULL EFI（v3.3.0 SM 可切换版）。"
            )
        if info["sha256"] != exp["sha256"]:
            want = "官方 v3.3.0 FULL EFI" if mode else "自编译 SM 可切换 v3.3.0 FULL EFI"
            raise ValueError(
                f"所选 EFI 与当前选择期望的 {want} 不一致；请使用内置 EFI 或在界面切换 SM 解锁选项。"
            )
    exe = install_runtime_copy(log=log, sm_unlock=mode, audio_unlock=audio)
    rc = -1
    last_err = ""
    for attempt in (1, 2, 3):
        rc, _ = _run_official(["-y", "-silent", "-lang", "zh"], installer_exe=exe, deploy=False, timeout=300, log=log)
        try:
            with _esp_mounted(log) as letter:
                e_a = Path(f"{letter}:{ESP_EFI_PATH}")
                e_b = Path(f"{letter}:\\EFI\\Boot\\bootx64.efi")
                if not e_a.is_file():
                    raise RuntimeError(f"未部署 {ESP_EFI_PATH}（安装器退出码 {rc}；日志：{_official_log_tail(3)}）")
                if hashlib.sha256(e_a.read_bytes()).hexdigest() != exp["sha256"]:
                    raise RuntimeError("ESP 上的 40HXUNLK.EFI 哈希与所选 v3.3.0 FULL EFI 不一致")
                if not e_b.is_file():
                    raise RuntimeError("未部署 \\EFI\\Boot\\bootx64.efi")
                if hashlib.sha256(e_b.read_bytes()).hexdigest() != exp["sha256"]:
                    raise RuntimeError("ESP 上的 \\EFI\\Boot\\bootx64.efi 哈希与所选 v3.3.0 FULL EFI 不一致")
                # 写入 SM.CFG（1=开 +2 SM / 0=保持 34 SM）与 AUDIO.CFG（1=启用音频 / 0=关闭）
                sm_blob = SM_CFG_ENABLE if mode else SM_CFG_DISABLE
                p_sm = Path(f"{letter}:{ESP_SM_CFG}")
                p_sm.write_bytes(sm_blob)
                if p_sm.read_bytes() != sm_blob:
                    raise RuntimeError("写入 SM.CFG 后回读内容不一致")
                a_blob = AUDIO_CFG_ENABLE if audio else AUDIO_CFG_DISABLE
                p_au = Path(f"{letter}:{ESP_AUDIO_CFG}")
                p_au.write_bytes(a_blob)
                if p_au.read_bytes() != a_blob:
                    raise RuntimeError("写入 AUDIO.CFG 后回读内容不一致")
                rb = Path(f"{letter}:{ESP_REBAR_CFG}")
                rb_raw = rb.read_bytes() if rb.is_file() else b""
                if rb_raw != REBAR_CFG_DISABLE:
                    raise RuntimeError(
                        "REBAR.CFG 未处于默认关闭值 CMP40HX_REBAR_V1=0（当前："
                        + (re.sub(r"\s+", " ", decode_bytes(rb_raw)).strip() or "缺失") + "）"
                    )
                # 清理旧版残留
                legacy = Path(f"{letter}:{ESP_LEGACY_EFI_DIR}")
                if legacy.is_dir():
                    shutil.rmtree(legacy)
                g3 = Path(f"{letter}:{ESP_GEN3_CFG}")
                if g3.is_file():
                    g3.unlink()
            be = unlock_boot_entry()
            if not be["present"]:
                raise RuntimeError(f"未注册 “40HX Unlock” 固件启动项（日志：{_official_log_tail(3)}）")
            break
        except Exception as exc:
            last_err = str(exc)
            if attempt < 3:
                _log(log, f"部署 EFI 第 {attempt} 次未通过：{exc}；2 秒后重试……", "warn")
                time.sleep(2)
    else:
        raise RuntimeError("部署 v3.3.0 FULL EFI / 启动项失败：" + last_err)
    # 旧版独立音频启动项（40HX HDA → 40HXHDA.EFI）迁移清理：音频已内置在 v3.3.0 FULL EFI
    try:
        remove_audio_boot_entries(log=log)
    except Exception as exc:
        _log(log, f"清理旧版独立音频启动项失败（可稍后运行“关闭音频输出”清理）：{exc}", "warn")
    be = unlock_boot_entry()
    efi_label = "官方 v3.3.0 FULL EFI" if mode else "自编译 v3.3.0 FULL EFI（SM 解锁可切换）"
    _log(
        log,
        f"{efi_label} 已部署到 {ESP_EFI_PATH} 与 \\EFI\\Boot\\bootx64.efi（哈希校验一致；"
        f"SM.CFG={'1 开启 SM 解锁' if mode else '0 保持 34 SM'}；"
        f"AUDIO.CFG={'1 启用音频输出' if audio else '0 关闭音频'}；REBAR.CFG=0）；"
        f"固件启动项 40HX Unlock 已注册（{be['guid']}）",
        "ok",
    )
    return ESP_EFI_PATH


def boot_status(log=None) -> str:
    """（覆盖旧版）显示 40HX Unlock 启动项、显示顺序与旧版残留。"""
    raw = _bcd_firmware_raw()
    be = unlock_boot_entry()
    order = boot_display_order()
    lines = ["== 固件启动项状态 =="]
    if not raw:
        lines.append("无法读取固件启动项（bcdedit 需要管理员权限）。")
    else:
        if be["present"]:
            first = bool(order) and order[0].lower() == be["guid"].lower()
            lines.append(f"40HX Unlock：已注册 {be['guid']}  path={be['path'] or '?'}  第一启动项={'是' if first else '否'}")
        else:
            lines.append("40HX Unlock：未注册（请运行“部署 EFI / 启动项”）")
        try:
            audio_txt = audio_output_status()
        except Exception as exc:
            audio_txt = f"无法读取（{exc}）"
        lines.append("音频输出（HDA 暴露）：" + audio_txt)
        if order:
            lines.append("固件显示顺序：" + " → ".join(order[:6]))
        legacy = _legacy_boot_entries()
        if legacy:
            lines.append(f"旧版残留启动项：{len(legacy)} 个（可用“清理旧启动项”移除）")
    text = "\n".join(lines)
    _emit_lines(text, log)
    return text


def arm_oneshot(log=None, efi_path: str = None, desc: str = None) -> str:
    """（覆盖旧版）v3.2.1 不再使用一次性启动项：确保官方 40HX Unlock 已部署并置顶。"""
    require_admin()
    be = unlock_boot_entry()
    if not be["present"]:
        deploy_efi(None, log=log)
        be = unlock_boot_entry()
    try:
        remove_audio_boot_entries(log=log)
    except Exception as exc:
        _log(log, f"清理旧版独立音频启动项失败：{exc}", "warn")
    be = unlock_boot_entry()
    order = boot_display_order()
    if be["present"] and (not order or order[0].lower() != be["guid"].lower()):
        if set_boot_entry_first(be["guid"]):
            _log(log, "已把 40HX Unlock 设为第一固件启动项（开机自动解锁，无需手动选单）。", "ok")
    return boot_status(log=log)


def install_daily(log=None, efi_path: str = None, desc: str = None) -> str:
    """（覆盖旧版）v3.2.1 的 40HX Unlock 已是持久启动项；此处确保部署 + 置顶。"""
    return arm_oneshot(log=log)


def cancel_next(log=None) -> str:
    """（覆盖旧版）无一次性启动项可取消；清理旧版残留一次性项。"""
    n = 0
    with contextlib.suppress(Exception):
        n = remove_legacy_efi_entries(log=log)
    return f"v3.2.1 使用持久启动项 “40HX Unlock”，无需取消下一次启动项（旧版残留清理 {n} 项）。"


def remove_daily(log=None) -> str:
    """（覆盖旧版）清理旧版 v1.3.x 自建的启动项（不动 40HX Unlock）。"""
    n = 0
    with contextlib.suppress(Exception):
        n = remove_legacy_efi_entries(log=log)
    return f"已清理旧版启动项 {n} 个（40HX Unlock 由官方安装器管理，保持不变）。"


def remove_deployed_efi(log=None) -> str:
    """（覆盖旧版）只清理旧版 \\EFI\\40HX-DIAG 目录；v3.2.1 FULL EFI 卸载请用“回滚 / 卸载”。"""
    require_admin()
    with _esp_mounted(log) as letter:
        target = Path(f"{letter}:{ESP_LEGACY_EFI_DIR}")
        if target.is_dir():
            shutil.rmtree(target)
            _log(log, f"已删除旧版 ESP 目录 {ESP_LEGACY_EFI_DIR}。", "ok")
        else:
            _log(log, "ESP 上没有旧版 \\EFI\\40HX-DIAG 目录，无需清理。")
    return "removed"


def read_esp_policy_files(log=None) -> dict:
    """（覆盖旧版）只读读取 ESP 上的 DISPLAY.CFG / REBAR.CFG / DEVID.CFG（及旧版 GEN3.CFG 是否残留）。"""
    require_admin()
    with _esp_mounted(log) as letter:
        out: dict = {}
        p = Path(f"{letter}:{ESP_DISPLAY_CFG}")
        raw = p.read_bytes() if p.is_file() else None
        st = display_cfg_state(raw)
        out["display_cfg"] = {"exists": st["exists"], "state": st["state"],
                              "text": st["text"], "dev": st.get("dev"),
                              "raw_b64": base64.b64encode(raw).decode("ascii") if raw is not None else None}
        for key, rel, parser in (
            ("rebar_cfg", ESP_REBAR_CFG, parse_rebar_cfg),
            ("devid_cfg", ESP_DEVID_CFG, parse_devid_cfg),
        ):
            p = Path(f"{letter}:{rel}")
            if p.is_file():
                raw = p.read_bytes()
                out[key] = {"exists": True, "state": parser(raw),
                            "raw_b64": base64.b64encode(raw).decode("ascii")}
            else:
                out[key] = {"exists": False, "state": "missing", "raw_b64": None}
        g3 = Path(f"{letter}:{ESP_GEN3_CFG}")
        out["legacy_gen3_cfg"] = {"exists": g3.is_file(), "state": "deprecated" if g3.is_file() else "missing"}
    return out


def write_esp_policy_files(gen3_enabled: bool = True, rebar_enabled: bool = False,
                           devid_swap: bool | None = None, log=None) -> dict:
    """（覆盖旧版）写 REBAR.CFG / DEVID.CFG 并逐字节回读；删除旧版 GEN3.CFG（v3.2.1 不使用）。

    DISPLAY.CFG 由官方 -display-enable(-swap) / -display-disable 管理，此处只回读不进写。
    """
    require_admin()
    contents: dict = {
        "rebar_cfg": (ESP_REBAR_CFG, parse_rebar_cfg, REBAR_CFG_ENABLE if rebar_enabled else REBAR_CFG_DISABLE),
    }
    if devid_swap is not None:
        contents["devid_cfg"] = (ESP_DEVID_CFG, parse_devid_cfg,
                                 DEVID_CFG_ENABLE if devid_swap else DEVID_CFG_DISABLE)
    out: dict = {}
    with _esp_mounted(log) as letter:
        dir_path = Path(f"{letter}:\\EFI\\40HX")
        dir_path.mkdir(parents=True, exist_ok=True)
        for key, (rel, parser, blob) in contents.items():
            p = Path(f"{letter}:{rel}")
            p.write_bytes(blob)
            got = p.read_bytes()
            if got != blob:
                raise RuntimeError(f"写入 {rel} 后回读内容不一致。")
            out[key] = {"exists": True, "state": parser(got), "raw_b64": base64.b64encode(blob).decode("ascii")}
            _log(log, f"已写入 ESP 策略文件 {rel} = {blob.decode('ascii').strip()}", "ok")
        g3 = Path(f"{letter}:{ESP_GEN3_CFG}")
        if g3.is_file():
            g3.unlink()
            _log(log, "已移除旧版遗留的 \\EFI\\40HX\\GEN3.CFG（v3.2.1 FULL EFI 始终执行 Fuse，不再读取）。")
        out["gen3_cfg"] = {"exists": False, "state": "deprecated", "raw_b64": None}
        if "devid_cfg" not in out:
            p = Path(f"{letter}:{ESP_DEVID_CFG}")
            if p.is_file():
                raw = p.read_bytes()
                out["devid_cfg"] = {"exists": True, "state": parse_devid_cfg(raw),
                                    "raw_b64": base64.b64encode(raw).decode("ascii")}
            else:
                out["devid_cfg"] = {"exists": False, "state": "missing", "raw_b64": None}
        p = Path(f"{letter}:{ESP_DISPLAY_CFG}")
        raw = p.read_bytes() if p.is_file() else None
        st = display_cfg_state(raw)
        out["display_cfg"] = {"exists": st["exists"], "state": st["state"], "text": st["text"]}
    return out


def set_devid_swap(enabled: bool, log=None, installer_exe=None) -> dict:
    """（覆盖旧版）先复位显示策略，再调用官方 -devid-swap / -nodevid-swap 并精确回读 DEVID.CFG。"""
    require_admin()
    exe = _official_installer(installer_exe, deploy=True, log=log)
    reset = reset_display_policy(log=log, installer_exe=exe)
    for n in reset["notes"]:
        _log(log, n)
    if not reset["ok"]:
        raise RuntimeError(
            "无法复位现有显示策略（官方备份残留: "
            + (",".join(reset["managed_left"]) or "无")
            + f"；DISPLAY.CFG 仍启用={reset['cfg_blocking']}）。官方要求切 DEVID 前显示未受管；请先运行“回滚全部改动”。"
        )
    action = "-devid-swap" if enabled else "-nodevid-swap"
    _run_official_ok([action, "-silent"], f"官方 {action}", installer_exe=exe, deploy=False, timeout=180, log=log)
    with _esp_mounted(log) as letter:
        p = Path(f"{letter}:{ESP_DEVID_CFG}")
        raw = p.read_bytes() if p.is_file() else None
    want = DEVID_CFG_ENABLE if enabled else DEVID_CFG_DISABLE
    if raw != want:
        cur = (re.sub(r"\s+", " ", decode_bytes(raw)).strip() if raw else "缺失")
        raise RuntimeError(f"DEVID.CFG 未生效（期望 {want.decode().strip()}，实际 {cur}）。")
    state = parse_devid_cfg(raw)
    _log(
        log,
        ("DEVID.CFG 已生效：CMP40HX_DEVID_SWAP_V1=1（关闭时需完全关机后再开机走 40HX Unlock，设备变为 1F07 / 1F06）"
         if enabled else
         "DEVID.CFG 已生效：CMP40HX_DEVID_SWAP_V1=0（完全关机后再开机走 40HX Unlock，设备恢复原生 1F0B）"),
        "ok",
    )
    return {"exists": True, "state": state, "enabled": bool(enabled)}


def recover_native_mode(log=None, installer_exe=None) -> dict:
    """紧急恢复原生 1F0B：复位显示策略 + 官方 -nodevid-swap；失败时直接写 ESP 兜底。"""
    require_admin()
    notes: list[str] = []
    try:
        reset = reset_display_policy(log=log, installer_exe=installer_exe)
        for n in reset["notes"]:
            notes.append(n)
        if not reset["ok"]:
            notes.append("显示策略复位未完全成功（官方备份残留或 DISPLAY.CFG 仍启用），继续写 DEVID.CFG=0")
        exe = _official_installer(installer_exe, deploy=True, log=log)
        rc, _ = _run_official(["-nodevid-swap", "-silent"], installer_exe=exe, deploy=False, timeout=120, log=log)
        if rc != 0:
            notes.append(f"官方 -nodevid-swap 退出码 {rc}，改用 ESP 兜底写入")
    except Exception as exc:
        notes.append(f"官方流程失败（{exc}），改用 ESP 兜底写入")
    out: dict = {}
    with _esp_mounted(log) as letter:
        dir_path = Path(f"{letter}:\\EFI\\40HX")
        dir_path.mkdir(parents=True, exist_ok=True)
        written = {}
        for rel, blob in (
            (ESP_DEVID_CFG, DEVID_CFG_DISABLE),
            (ESP_REBAR_CFG, REBAR_CFG_DISABLE),
        ):
            p = Path(f"{letter}:{rel}")
            if p.is_file():
                cur = p.read_bytes()
                if cur != blob:
                    p.write_bytes(blob)
                    written[rel] = "rewritten"
            else:
                p.write_bytes(blob)
                written[rel] = "written"
            if p.read_bytes() != blob:
                raise RuntimeError(f"写 {rel} 后回读不一致。")
        dp = Path(f"{letter}:{ESP_DISPLAY_CFG}")
        if dp.is_file():
            st = display_cfg_state(dp.read_bytes())
            if st["state"] == "enabled":
                dp.write_bytes(DISPLAY_CFG_DISABLED)
                written[ESP_DISPLAY_CFG] = "disabled"
        g3 = Path(f"{letter}:{ESP_GEN3_CFG}")
        if g3.is_file():
            g3.unlink()
        out = {"devid_cfg": "disabled", "rebar_cfg": "disabled", "written": written}
    for n in notes:
        _log(log, n, "warn" if ("失败" in n or "未完全" in n) else "info")
    _log(
        log,
        "已写入恢复原生 1F0B 策略：DEVID.CFG=0 · REBAR.CFG=0 · DISPLAY.CFG=0（完全关机后再开机走 40HX Unlock，设备恢复 1F0B，需对应 1F0B 驱动）",
        "ok",
    )
    return {"ok": True, "esp": out, "devid_cfg": "disabled", "notes": notes}


def _deploy_agent_installer(installer_exe=None, log=None) -> Path:
    """（覆盖旧版）固定运行组件统一改为 C:\\ProgramData\\40HXUnlock\\install\\bin\\40HXInstaller.exe。"""
    if installer_exe:
        exe = _official_installer(installer_exe, deploy=False, log=log)
        dst = OC_INSTALL_DIR / "bin" / "40HXInstaller.exe"
        dst.parent.mkdir(parents=True, exist_ok=True)
        src_hash = hashlib.sha256(exe.read_bytes()).hexdigest()
        if not dst.is_file() or hashlib.sha256(dst.read_bytes()).hexdigest() != src_hash:
            shutil.copyfile(exe, dst)
        return dst
    return install_runtime_copy(log=log)


# --------------------------------------------------------------------------- #
# 电源保护：快照 / 切回用户原方案 + 关闭睡眠·休眠·快速启动·ASPM / 还原
# --------------------------------------------------------------------------- #
def get_power_settings() -> dict:
    """只读读取当前电源方案、睡眠超时（秒）、ASPM、快速启动、休眠状态。"""
    res: dict = {"active_guid": "", "active_name": "", "standby_ac": None, "standby_dc": None,
                 "aspm_ac": None, "aspm_dc": None, "hiberboot": None, "hibernate": None}

    def _q(sub: str, setting: str):
        rc, out = _run_capture(["powercfg.exe", "/q", "SCHEME_CURRENT", sub, setting], timeout=20)
        if rc != 0:
            return None, None
        vals = re.findall(r"0x([0-9a-fA-F]{8})\s*$", out, re.M)
        if len(vals) < 2:
            return None, None
        return int(vals[-2], 16), int(vals[-1], 16)

    rc, out = _run_capture(["powercfg.exe", "/getactivescheme"], timeout=20)
    if rc == 0:
        m = re.search(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})(?:\s*\(([^)]*)\))?", out)
        if m:
            res["active_guid"] = m.group(1).lower()
            if m.group(2):
                res["active_name"] = m.group(2).strip()
    res["standby_ac"], res["standby_dc"] = _q("SUB_SLEEP", "STANDBYIDLE")
    res["aspm_ac"], res["aspm_dc"] = _q("SUB_PCIEXPRESS", "ASPM")
    hb = _reg_query(POWER_KEY, "HiberbootEnabled")
    if hb is not None:
        res["hiberboot"] = int(hb)
    hz = _reg_query(r"SYSTEM\CurrentControlSet\Control\Power", "HibernateEnabled")
    if hz is not None:
        res["hibernate"] = int(hz)
    return res


def snapshot_power(log=None, force: bool = False) -> dict:
    """保存当前电源方案 .pow + /q 文本 + 关键值快照；已有快照默认保留最早一份。"""
    if POWER_SNAP_FILE.is_file() and not force:
        try:
            return json.loads(POWER_SNAP_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    cur = get_power_settings()
    POWER_SNAP_DIR.mkdir(parents=True, exist_ok=True)
    pow_path = ""
    guid = cur.get("active_guid") or ""
    if guid:
        p = POWER_SNAP_DIR / f"power-scheme-{guid}.pow"
        rc, _ = _run_capture(["powercfg.exe", "/export", str(p), guid], timeout=30)
        if rc == 0 and p.is_file():
            pow_path = str(p)
        rc, q = _run_capture(["powercfg.exe", "/q", guid], timeout=30)
        if rc == 0 and q.strip():
            (POWER_SNAP_DIR / "power-scheme.txt").write_text(q, encoding="utf-8")
    data = dict(cur)
    data["created"] = time.strftime("%Y-%m-%d %H:%M:%S")
    data["pow"] = pow_path
    try:
        POWER_SNAP_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        _log(log, f"写入电源快照失败（不影响安装）：{exc}", "warn")
    _log(
        log,
        "已保存电源快照：原活动方案 "
        + (cur.get("active_name") or guid or "未知")
        + ("（已导出 .pow）" if pow_path else "")
        + f"，睡眠 AC/DC={cur.get('standby_ac')}/{cur.get('standby_dc')}，ASPM={cur.get('aspm_ac')}/{cur.get('aspm_dc')}，"
        f"快速启动={cur.get('hiberboot')}，休眠={cur.get('hibernate')}",
    )
    return data


def apply_protective_power(snap: dict | None = None, log=None,
                           switch_to_high_perf: bool = False) -> dict:
    """切回安装前原电源方案；关闭 ASPM、睡眠（从不）、快速启动、休眠。"""
    snap = snap if snap is not None else snapshot_power(log=log)
    notes: list[str] = []
    guid = str(snap.get("active_guid") or "").lower()
    if guid:
        cur = get_active_power_scheme() or ""
        if cur != guid:
            rc, lst = _run_capture(["powercfg.exe", "/list"], timeout=20)
            if rc == 0 and guid in (lst or "").lower():
                rc2, _ = _run_capture(["powercfg.exe", "/setactive", guid], timeout=20)
                if rc2 == 0:
                    notes.append("已切回安装前的电源方案（" + (snap.get("active_name") or guid) + "），不保留上游切换的“高性能”")
                else:
                    notes.append("切回安装前电源方案失败，可在电源选项里手动选回")
            else:
                notes.append("安装前的电源方案已不存在（" + guid + "），保留当前活动方案")
    if switch_to_high_perf:
        with contextlib.suppress(Exception):
            _powercfg(["/setactive", HIGH_PERF_GUID])
            notes.append("已按选项切换为高性能电源计划")
    try:
        _powercfg(["/setacvalueindex", "SCHEME_CURRENT", "SUB_PCIEXPRESS", "ASPM", "0"])
        _powercfg(["/setdcvalueindex", "SCHEME_CURRENT", "SUB_PCIEXPRESS", "ASPM", "0"])
        _powercfg(["/setactive", "SCHEME_CURRENT"])
        notes.append("PCIe ASPM 已关闭（AC/DC=0，原值已记录，回滚会还原）")
    except Exception as exc:
        notes.append(f"PCIe ASPM 修改失败：{exc}")
    ok_ac = ok_dc = False
    rc, _ = _run_capture(["powercfg.exe", "/change", "standby-timeout-ac", "0"], timeout=20)
    ok_ac = rc == 0
    rc, _ = _run_capture(["powercfg.exe", "/change", "standby-timeout-dc", "0"], timeout=20)
    ok_dc = rc == 0
    notes.append("睡眠已设为“从不”" if (ok_ac or ok_dc) else "睡眠设置修改失败（请手动把“睡眠”设为“从不”）")
    try:
        _set_reg_dword(POWER_KEY, "HiberbootEnabled", 0)
        notes.append("快速启动已关闭")
    except Exception as exc:
        notes.append(f"快速启动关闭失败：{exc}")
    hib = False
    rc, _ = _run_capture(["powercfg.exe", "/h", "off"], timeout=30)
    if rc == 0:
        hib = True
    if not hib:
        try:
            _set_reg_dword(r"SYSTEM\CurrentControlSet\Control\Power", "HibernateEnabled", 0)
            hib = True
        except Exception:
            pass
    notes.append("休眠已关闭" if hib else "休眠关闭失败（请在电源选项里手动关闭休眠）")
    for n in notes:
        _log(log, n, "ok" if ("已" in n and "失败" not in n) else ("warn" if "失败" in n else "info"))
    return {"notes": notes, "ok": not any("失败" in n for n in notes)}


def restore_power(snap: dict | None = None, log=None) -> dict:
    """按快照还原电源方案（睡眠秒值 / ASPM / 快速启动 / 休眠 on|off）。"""
    if snap is None:
        try:
            snap = json.loads(POWER_SNAP_FILE.read_text(encoding="utf-8")) if POWER_SNAP_FILE.is_file() else None
        except Exception:
            snap = None
    if not snap:
        _log(log, "未找到电源备份快照，无需还原电源设置。", "warn")
        return {"restored": False, "reason": "no-snapshot"}
    errors: list[str] = []
    target = "SCHEME_CURRENT"
    guid = str(snap.get("active_guid") or "").lower()
    if guid:
        rc, lst = _run_capture(["powercfg.exe", "/list"], timeout=20)
        if rc == 0 and guid in (lst or "").lower():
            target = guid
    touched = False

    def setv(kind: str, sub: str, setting: str, val):
        nonlocal touched
        if val is None:
            return
        _powercfg([f"/set{kind}valueindex", target, sub, setting, str(int(val))])
        touched = True

    try:
        setv("ac", "SUB_SLEEP", "STANDBYIDLE", snap.get("standby_ac"))
        setv("dc", "SUB_SLEEP", "STANDBYIDLE", snap.get("standby_dc"))
        setv("ac", "SUB_PCIEXPRESS", "ASPM", snap.get("aspm_ac"))
        setv("dc", "SUB_PCIEXPRESS", "ASPM", snap.get("aspm_dc"))
        if touched or target != "SCHEME_CURRENT":
            _powercfg(["/setactive", target])
    except Exception as exc:
        errors.append(f"还原电源方案数值失败：{exc}")
    hib = snap.get("hibernate")
    if hib is not None:
        try:
            cur_h = get_power_settings().get("hibernate")
            if int(hib) == 1 and cur_h != 1:
                _run_capture(["powercfg.exe", "/h", "on"], timeout=30)
            elif int(hib) == 0 and cur_h != 0:
                _run_capture(["powercfg.exe", "/h", "off"], timeout=30)
        except Exception as exc:
            errors.append(f"还原休眠状态失败：{exc}")
    try:
        hb = snap.get("hiberboot")
        if hb is not None:
            _set_reg_dword(POWER_KEY, "HiberbootEnabled", int(hb))
        if hib is not None:
            _set_reg_dword(r"SYSTEM\CurrentControlSet\Control\Power", "HibernateEnabled", int(hib))
    except Exception as exc:
        errors.append(f"还原快速启动/休眠注册表失败：{exc}")
    for e in errors:
        _log(log, e, "err")
    if not errors:
        _log(log, "已按快照还原电源设置（原方案 / 睡眠超时 / ASPM / 快速启动 / 休眠）。", "ok")
    return {"restored": True, "target": target, "errors": errors}


# --------------------------------------------------------------------------- #
# Gen3 环境（v3.2.1：-gen3-enable + RMPcieLinkSpeed + 登录任务 + 重试包装）
# --------------------------------------------------------------------------- #
def cleanup_legacy_pcie(log=None) -> dict:
    """v3.3.0 起不再使用 Gen3 登录任务与 RMPcieLinkSpeed=0x5：
    调用官方 -gen3-disable（移除旧 40HX PCIe Gen3 Bring-up / Gen2 任务与安装器写入的 0x5），
    并兜底删除本工具旧版安装的 LinkSpeed 守护 / 自动重试任务。不改电源、显示与 EFI 策略。
    """
    require_admin()
    notes: list[str] = []
    errors: list[str] = []
    exe = bundled_installer_path()
    if exe is not None:
        rc, _out = _run_official(["-gen3-disable", "-silent"], installer_exe=exe, deploy=False, timeout=120, log=log)
        if rc == 0:
            notes.append("官方 -gen3-disable 已清理旧 PCIe 登录任务与 RMPcieLinkSpeed=0x5")
        else:
            errors.append(f"官方 -gen3-disable 退出码 {rc}")
    else:
        errors.append("内置安装器缺失，无法调用 -gen3-disable")
    for name in (GEN3_TASK_NAME, LINKSPEED_GUARD_TASK_NAME):
        try:
            info = _get_task_info(name)
            if info.get("exists") is True and _unregister_task(name):
                notes.append(f"已移除旧任务 {name}")
        except Exception as exc:
            errors.append(f"移除旧任务 {name} 失败：{exc}")
    # 兜底：旧版写入的 RMPcieLinkSpeed=0x5（官方只删安装器管理的值；这里把仍等于 0x5 的候选键也清掉）
    removed_vals = 0
    try:
        env = detect_env()
        for k in env.get("cmp_display_keys") or []:
            if not k.get("cmp"):
                continue
            if k.get("rm_link") == GEN3_LINK_SPEED_DWORD:
                idx = k.get("index")
                if idx:
                    with contextlib.suppress(Exception):
                        _delete_reg_value(f"{CLASS_ROOT}\\{idx}", "RMPcieLinkSpeed")
                        removed_vals += 1
    except Exception as exc:
        errors.append(f"清理 RMPcieLinkSpeed 失败：{exc}")
    if removed_vals:
        notes.append(f"已移除 {removed_vals} 个候选键上的 RMPcieLinkSpeed=0x5")
    for n in notes:
        _log(log, n, "ok")
    for e in errors:
        _log(log, e, "warn")
    return {"ok": not errors, "notes": notes, "errors": errors}


def register_gen3_task(installer_exe=None, log=None, target: int = 3) -> dict:
    """（v1.7.0 兼容入口）v3.3.0 起不再注册 PCIe Gen3 登录任务：改为清理旧 PCIe 设置。"""
    _log(log, "提示：v3.3.0 起上游不再使用 Gen3 登录任务（自动 PCIe 调速由 ASUS RTX 2070 软件 VBIOS 提供）；"
              "本次改为清理旧 PCIe 设置。", "warn")
    res = cleanup_legacy_pcie(log=log)
    return {"exists": False, "mode": "removed", "cleanup": res, "target": 3, "installer_kind": "v3.3.0"}


def apply_gen3_environment(enable_rebar: bool = False, include_esp: bool = True,
                           installer_exe=None, devid_swap: bool | None = None,
                           guard: bool = True, apply_power_plan: bool = False,
                           pcie_mode: str = "gen3", log=None) -> dict:
    """（覆盖旧版，v1.7.0 / 上游 v3.3.0 语义）应用电源保护 + 清理旧 PCIe 设置。

    v3.3.0 不再写 RMPcieLinkSpeed=0x5、不再注册 Gen3 登录任务（官方安装 / 显示命令也会自动清理它们）：
      • 自动 PCIe Gen1/Gen2/Gen3 调速由 ASUS RTX 2070 软件 VBIOS 配置提供（需 222744.rom，见“注册表覆盖”）；
      • 未使用 RTX 2070 配置时可用“手动 Gen3 / 仅 Gen2 请求”做一次性调速；
      • 本函数：清理旧 PCIe 任务 / 0x5 值（-gen3-disable）→ 写 REBAR/DEVID 策略 → 电源保护（快速启动/ASPM/睡眠/休眠）
        → 可选切高性能电源计划。
    pcie_mode 参数保留兼容（gen2 / gen3 不再产生不同写入）。
    """
    require_admin()
    env = detect_env()
    keys = env["cmp_display_keys"]
    key = _pick_cmp_key(env) if keys else None
    if key:
        _log(log, f"目标显示类键：{key['index']}（dev_{key.get('dev') or '?'}，{key.get('desc') or 'CMP 40HX'}）")
    snap = snapshot_power(log=log)
    esp_before = None
    if include_esp:
        try:
            esp_before = read_esp_policy_files(log=log)
        except Exception as exc:
            _log(log, f"读取 ESP 原策略文件失败（继续应用，但无法备份其原内容）：{exc}", "warn")
    backup_path = _ensure_gen3_backup(key, esp_before, log=log)
    legacy = cleanup_legacy_pcie(log=log)
    esp_written = None
    if include_esp:
        esp_written = write_esp_policy_files(True, bool(enable_rebar), devid_swap=devid_swap, log=log)
    prep = apply_protective_power(snap, log=log, switch_to_high_perf=bool(apply_power_plan))
    hb = _reg_query(POWER_KEY, "HiberbootEnabled")
    aspm = get_aspm_state()
    issues: list[str] = []
    if hb != 0:
        issues.append(f"HiberbootEnabled 回读为 {hb!r}，应为 0")
    if aspm is None or aspm["ac"] != 0 or aspm["dc"] != 0:
        issues.append(f"PCIe ASPM 回读异常：{aspm}")
    if issues:
        raise RuntimeError("电源保护回读校验失败：" + "；".join(issues))
    _log(
        log,
        "电源保护已应用并回读通过：快速启动关闭 · ASPM 关闭 · 睡眠从不 · 休眠关闭 · "
        + ("高性能电源 · " if apply_power_plan else "原电源方案不变 · ")
        + f"REBAR.CFG={'1' if enable_rebar else '0'} · "
        + ("DEVID.CFG=" + ("1" if devid_swap else "0") + " · " if devid_swap is not None else "")
        + "旧 PCIe 登录任务 / RMPcieLinkSpeed 已清理（v3.3.0 不再使用 Gen3 登录任务；"
        + "自动调速请用 RTX 2070 软件 VBIOS 配置，或手动 Gen3 请求）",
        "ok",
    )
    return {
        "ok": True, "backup": str(backup_path) if backup_path else "", "esp": esp_written,
        "task": None, "task_missing": True, "enable_rebar": bool(enable_rebar),
        "devid_swap": devid_swap,
        "devid_state": (esp_written or {}).get("devid_cfg", {}).get("state", "unknown"),
        "links": [], "guard": None, "guard_error": None,
        "apply_power_plan": bool(apply_power_plan), "power_notes": prep.get("notes", []),
        "pcie_mode": "manual", "task_target": 3, "legacy_cleanup": legacy,
    }


def restore_gen3_settings(log=None) -> dict:
    """（覆盖旧版）按备份还原 RMPcieLinkSpeed / 电源快照 / 移除旧版 GEN3.CFG、Gen3 任务与 LinkSpeed 守护。"""
    require_admin()
    bak = _gen3_backup_path()
    errors: list[str] = []
    restored_links = 0
    if bak is not None:
        try:
            data = json.loads(bak.read_text(encoding="utf-8"))
        except Exception as exc:
            raise RuntimeError(f"读取备份失败：{bak}：{exc}")
        all_links = data.get("all_links")
        if isinstance(all_links, list) and all_links:
            for item in all_links:
                idx = item.get("index")
                if not idx:
                    continue
                kp = f"{CLASS_ROOT}\\{idx}"
                try:
                    if item.get("rm_link_present") and item.get("rm_link") is not None:
                        _set_reg_dword(kp, "RMPcieLinkSpeed", int(item["rm_link"]))
                    else:
                        _delete_reg_value(kp, "RMPcieLinkSpeed")
                    restored_links += 1
                except Exception as exc:
                    errors.append(f"还原键 {idx} RMPcieLinkSpeed 失败：{exc}")
        else:
            idx = data.get("key_index")
            if idx:
                kp = f"{CLASS_ROOT}\\{idx}"
                if data.get("rm_link_present"):
                    _set_reg_dword(kp, "RMPcieLinkSpeed", int(data.get("rm_link") or 0))
                else:
                    _delete_reg_value(kp, "RMPcieLinkSpeed")
                restored_links += 1
        hb = data.get("hiberboot")
        if hb is not None:
            with contextlib.suppress(Exception):
                _set_reg_dword(POWER_KEY, "HiberbootEnabled", int(hb))
    power_res = {"restored": False}
    if POWER_SNAP_FILE.is_file():
        try:
            power_res = restore_power(log=log)
            errors.extend(power_res.get("errors") or [])
        except Exception as exc:
            errors.append(f"还原电源快照失败：{exc}")
    with contextlib.suppress(Exception):
        with _esp_mounted(log) as letter:
            g3 = Path(f"{letter}:{ESP_GEN3_CFG}")
            if g3.is_file():
                g3.unlink()
                _log(log, "已移除旧版遗留的 \\EFI\\40HX\\GEN3.CFG。", "ok")
    for name in (GEN3_TASK_NAME, LINKSPEED_GUARD_TASK_NAME):
        try:
            if _get_task_info(name).get("exists") is True:
                _unregister_task(name)
                _log(log, f"已移除旧任务 {name}。", "ok")
        except Exception as exc:
            errors.append(f"移除旧任务 {name} 失败：{exc}")
    if errors:
        _log(log, "还原 PCIe/电源设置时出现错误：" + "；".join(errors), "warn")
    if bak is None and not power_res.get("restored"):
        _log(log, "未找到 PCIe/电源环境备份，无需还原（可能从未通过本工具应用过）。", "warn")
        return {"restored": False, "reason": "no-backup"}
    if bak is not None:
        with contextlib.suppress(OSError):
            bak.rename(bak.with_suffix(".json.restored"))
    _log(log, f"已按备份还原 PCIe/电源设置（RMPcieLinkSpeed {restored_links} 个键、电源快照）。", "ok")
    return {"restored": True, "backup": str(bak) if bak else ""}


def gen3_report(include_esp: bool = True, log=None) -> dict:
    """（覆盖旧版，v1.7.0）只读检测 PCIe / 电源 / 模式环境（v3.3.0：不要求 Gen3 登录任务）。"""
    env = detect_env()
    issues: list[str] = []
    notes: list[str] = []
    task_info = get_gen3_task_info()
    mode = gen3_task_mode(task_info)
    task_target = gen3_task_target(task_info) or 3
    gen2_only = task_target == 2
    links: list[dict] = []
    legacy_links = 0
    for k in env.get("cmp_display_keys") or []:
        if not k.get("cmp"):
            continue
        val = k.get("rm_link")
        links.append({"index": k["index"], "dev": k.get("dev"), "rm_link": val, "ok": val != GEN3_LINK_SPEED_DWORD})
        if val == GEN3_LINK_SPEED_DWORD:
            legacy_links += 1
    if legacy_links:
        notes.append(f"检测到旧版 RMPcieLinkSpeed=0x5 仍在（{legacy_links} 个键；v3.3.0 不再需要，可点“清理旧 PCIe 设置”）")
    if mode in ("official", "retry"):
        notes.append(f"检测到旧版 PCIe 登录任务 “{GEN3_TASK_NAME}”（v3.3.0 不再需要，可点“清理旧 PCIe 设置”）")
    pauses = pcie_pauses()
    for p in pauses:
        issues.append(p["text"])
    scheme = get_active_power_scheme()
    hb = _reg_query(POWER_KEY, "HiberbootEnabled")
    if hb != 0:
        issues.append(f"快速启动 HiberbootEnabled={hb!r}（应为 0）")
    aspm = get_aspm_state()
    if aspm is None or aspm["ac"] != 0 or aspm["dc"] != 0:
        issues.append(f"PCIe ASPM 未关闭：{aspm}")
    pw = get_power_settings()
    for label, val in (("交流睡眠超时", pw.get("standby_ac")), ("直流睡眠超时", pw.get("standby_dc"))):
        if val not in (0, None):
            issues.append(f"{label}={val} 秒（应为 0=从不）")
    if pw.get("hibernate") not in (0, None):
        notes.append("休眠仍开启（建议关闭，避免误休眠丢失易失解锁）")
    guard = linkspeed_guard_mode()
    if guard == "installed":
        notes.append("检测到旧版 RMPcieLinkSpeed 登录守护（v3.3.0 不再需要，可点“清理旧 PCIe 设置”）")
    esp: dict = {}
    devid_state = "unknown"
    if include_esp:
        try:
            esp = read_esp_policy_files(log=log)
            devid_state = (esp.get("devid_cfg") or {}).get("state", "missing")
            if (esp.get("rebar_cfg") or {}).get("state") != "disabled":
                notes.append("REBAR.CFG 非默认关闭值 0（实验性 ReBAR 开启）")
            if (esp.get("legacy_gen3_cfg") or {}).get("exists"):
                notes.append("ESP 上仍残留旧版 GEN3.CFG（v3.3.0 不使用，可删除）")
            dc = esp.get("display_cfg") or {}
            if dc.get("state") == "enabled":
                notes.append("官方显示配置已启用：DISPLAY.CFG=" + str(dc.get("text") or ""))
        except Exception as exc:
            notes.append(f"无法读取 ESP 策略文件：{exc}")
    ok = not issues
    for x in issues:
        _log(log, f"PCIe/电源检测：{x}", "warn")
    for x in notes:
        _log(log, f"PCIe/电源检测：{x}")
    if ok:
        _log(
            log,
            "PCIe / 电源环境正常：快速启动关闭、ASPM 关闭、睡眠从不"
            + ("；存在旧版 PCIe 遗留（可清理）" if (legacy_links or mode in ("official", "retry") or guard == "installed") else "")
            + "（v3.3.0 自动调速请用 RTX 2070 软件 VBIOS 配置或手动 Gen3 请求）。",
            "ok",
        )
    return {
        "ok": ok, "issues": issues, "notes": notes, "scheme": scheme,
        "power_plan": scheme, "task_mode": mode, "guard_mode": guard,
        "pcie_mode": "manual", "task_target": task_target,
        "pcie_pauses": pauses,
        "devid_cfg": devid_state, "rebar_cfg": (esp.get("rebar_cfg") or {}).get("state", "missing"),
        "display_cfg": (esp.get("display_cfg") or {}).get("state", "missing"),
        "esp": esp, "links": links, "info": env,
        "task": task_info, "power": pw,
        "legacy_links": legacy_links,
    }


def nolog_cfg_state() -> str:
    """读取 ESP 上 NOLOG.CFG（disabled=EFI 磁盘日志已禁用 / enabled=开启 / missing=未写入（默认开启）/ invalid）。"""
    try:
        with _esp_mounted(None) as letter:
            p = Path(f"{letter}:{ESP_NOLOG_CFG}")
            raw = p.read_bytes() if p.is_file() else None
        return parse_nolog_cfg(raw)
    except Exception:
        return "unknown"


def set_nolog_cfg(disable_logs: bool, log=None) -> dict:
    """写 ESP \\EFI\\40HX\\NOLOG.CFG：disable_logs=True → CMP40HX_NOLOG_V1=1（禁用 EFI 磁盘日志，
    适合使用休眠 / 快速启动的机器，避免 EFI 写 ESP 日志导致 FAT32 损坏）；False → =0（恢复日志）。"""
    require_admin()
    blob = NOLOG_CFG_DISABLE if disable_logs else NOLOG_CFG_ENABLE
    with _esp_mounted(log) as letter:
        dir_path = Path(f"{letter}:\\EFI\\40HX")
        dir_path.mkdir(parents=True, exist_ok=True)
        p = Path(f"{letter}:{ESP_NOLOG_CFG}")
        p.write_bytes(blob)
        got = p.read_bytes()
        if got != blob:
            raise RuntimeError(f"写入 {ESP_NOLOG_CFG} 后回读内容不一致。")
    state = parse_nolog_cfg(blob)
    _log(
        log,
        f"已写入 ESP 策略文件 {ESP_NOLOG_CFG} = {blob.decode('ascii').strip()}（"
        + ("EFI 磁盘日志已禁用：冷启动仍可在控制台看到检查点，不再写 LOGS\\ 与 HDAEXP.TXT；需看显示日志时改回开启并冷启动"
           if disable_logs else "EFI 磁盘日志已恢复（默认）；冷启动后生成新的 EFI 日志") + "）",
        "ok",
    )
    return {"exists": True, "disable_logs": bool(disable_logs), "state": state}


def run_check_benchmark(log=None) -> dict:
    """调用 v3.3.0 内置 40HXCheck.exe -json -benchmark：PCIe 带宽 / 完整性 / 链路 / 算力 / ReBAR 诊断。"""
    exe = bundled_check_path()
    if exe is None:
        raise RuntimeError("内置 40HXCheck.exe 缺失或 SHA256 校验失败。")
    rc, out = _run_capture([str(exe), "-json", "-benchmark"], timeout=300)
    data = None
    txt = (out or "").strip()
    start = txt.find("{")
    if start >= 0:
        try:
            data = json.loads(txt[start:])
        except Exception:
            data = None
    if not isinstance(data, dict):
        raise RuntimeError(f"40HXCheck.exe -json -benchmark 未返回有效 JSON（退出码 {rc}）：{txt[-300:]}")
    gpus = data.get("gpus") or []
    if not gpus and data.get("gpu"):
        gpus = [data["gpu"]]
    lines: list[str] = []
    rows: list[dict] = []
    for i, g in enumerate(gpus):
        pcie = g.get("pcie") or {}
        comp = g.get("compute") or {}
        rebar = g.get("rebar") or {}
        bm = pcie.get("benchmark") or {}
        before = pcie.get("before_load") or {}
        load = pcie.get("under_load") or {}
        row = {
            "bdf": g.get("bdf") or "",
            "sm_count": g.get("sm_count"), "rt_cores": g.get("rt_cores"),
            "desktop": g.get("desktop") or "",
            "before_gen": before.get("gen"), "before_width": before.get("width"),
            "load_gen": load.get("gen"), "load_width": load.get("width"),
            "max_gen": pcie.get("max_link_speed_gen") or pcie.get("link_speed_gen"),
            "h2d": bm.get("h2d_gb_per_s"), "d2h": bm.get("d2h_gb_per_s"),
            "verified_bytes": bm.get("verified_bytes"),
            "bench_error": bm.get("error") or "",
            "dp4a_tops": comp.get("dp4a_tops"), "wmma_tflops": comp.get("wmma_fp16_tflops"),
            "rebar_mib": rebar.get("bar1_mib") if isinstance(rebar, dict) else None,
            "unlocked": comp.get("unlocked"),
        }
        rows.append(row)
        link_txt = ""
        if row["load_gen"]:
            link_txt = f"负载下 PCIe Gen{row['load_gen']} x{row['load_width'] or '?'}"
        elif row["before_gen"]:
            link_txt = f"PCIe Gen{row['before_gen']} x{row['before_width'] or '?'}"
        bench_txt = ""
        if row["bench_error"]:
            bench_txt = f"基准失败：{row['bench_error']}"
        elif row["h2d"] or row["d2h"]:
            bench_txt = (f"带宽 上行 {row['h2d']:.2f} GB/s / 下行 {row['d2h']:.2f} GB/s"
                         + (f"；完整性校验 {int(row['verified_bytes']):,} 字节" if row["verified_bytes"] else ""))
        parts = [f"GPU#{i + 1}" + (f"（{row['bdf']}）" if row["bdf"] else ""), link_txt, bench_txt]
        if row["dp4a_tops"] is not None:
            parts.append(f"INT8 {row['dp4a_tops']:.2f} TOPS")
        if row["wmma_tflops"] is not None:
            parts.append(f"FP16 WMMA {row['wmma_tflops']:.2f} TFLOPS")
        if row["sm_count"]:
            parts.append(f"{row['sm_count']} SM")
        if row["rt_cores"] is not None:
            parts.append(f"{row['rt_cores']} RT")
        if row["rebar_mib"]:
            parts.append(f"ReBAR {row['rebar_mib']} MiB")
        lines.append(" · ".join(p for p in parts if p))
    summary = "；".join(lines) if lines else "40HXCheck 未返回 GPU 信息"
    for ln in lines:
        _log(log, "PCIe 基准：" + ln, "ok")
    if not lines:
        _log(log, "PCIe 基准：未获取到 GPU 结果（" + str(data.get("notes") or "")[:200] + "）", "warn")
    return {"ok": bool(rows), "summary": summary, "rows": rows, "json": data, "exit_code": rc}


# --------------------------------------------------------------------------- #
# 三级校验（通过 / 提醒 / 未通过）：对应上游 40hx-verify-core
# --------------------------------------------------------------------------- #
def _boot_time_epoch() -> float:
    try:
        k32 = ctypes.windll.kernel32
        k32.GetTickCount64.restype = ctypes.c_ulonglong
        return time.time() - (k32.GetTickCount64() / 1000.0)
    except Exception:
        return 0.0


def _vitem(item_id: str, title: str, level: str, detail: str, fix: str = "") -> dict:
    return {"id": item_id, "title": title, "level": level, "detail": detail, "fix": fix}


def _latest_efi_log(letter: str) -> dict | None:
    d = Path(f"{letter}:\\EFI\\40HX\\LOGS")
    try:
        files = sorted(d.glob("L*.LOG"), key=lambda p: p.stat().st_mtime, reverse=True) if d.is_dir() else []
    except OSError:
        return None
    if not files:
        return None
    f = files[0]
    try:
        raw = decode_bytes(f.read_bytes())
        mt = f.stat().st_mtime
    except OSError:
        return None
    n = re.sub(r"\s+", " ", raw)
    gates = len(re.findall(r"FUSE_GATE\s", n))
    result_ok = "CMPUNLOCKER-FUSE: RESULT Ok((" in n
    fuse_full = "CMPUNLOCKER-FUSE: FULL=true" in n
    m = re.search(r"tpc_unlk=(\d+)\s+sms=(\d+)\s+devid_swap=(\w+)\s+devid=([0-9a-fA-F]+)", n)
    tpc, sm, swap, devid = -1, -1, False, ""
    if m:
        tpc = int(m.group(1))
        sm = int(m.group(2))
        swap = m.group(3).lower() == "true"
        devid = m.group(4).lower()
    vm = re.search(r"LOG_FORMAT version=2 image_version=([0-9A-Za-z._-]+)", n) or re.search(r"image_version=([0-9A-Za-z._-]+)", n)
    version = vm.group(1) if vm else ""
    disp_ready, disp_dev, disp_sms, disp_swap = False, "", -1, False
    dm = re.search(r"FUSE_DISPLAY_V2 READY devid=([0-9A-Fa-f]+)\s+sms=(\d+)\s+swap=(true|false)", n)
    if dm:
        disp_ready = True
        disp_dev = dm.group(1).lower()
        disp_sms = int(dm.group(2))
        disp_swap = dm.group(3).lower() == "true"
    smm = re.search(r"CMPUNLOCKER-SM: POLICY .*?requested=(true|false)", n)
    sm_req = (smm.group(1).lower() == "true") if smm else None
    return {
        "name": f.name, "mtime": mt, "gates": gates, "result_ok": result_ok,
        "fuse_full": fuse_full, "version": version, "tpc_unlk": tpc, "sm": sm,
        "sm_policy_req": sm_req,
        "devid_swap": swap, "devid": devid,
        "gpu_tls": "gpu_tls=true" in n, "port_tls": "port_tls=true" in n,
        "display_ready": disp_ready, "display_devid": disp_dev, "display_sms": disp_sms,
        "display_swap": disp_swap, "display_ran": "FUSE_DISPLAY ran=true " in n,
        "rebar_skipped": "CMPUNLOCKER-REBAR: SKIPPED" in n,
    }


def _gen3_status_fresh() -> dict:
    st = read_gen3_status()
    bt = _boot_time_epoch()
    fresh = bool(st.get("exists") and st.get("state") == "success"
                 and (not bt or float(st.get("mtime") or 0) >= bt - 120))
    reached = int(st.get("reached_gen") or 0)
    return {**st, "fresh_success": fresh, "success": st.get("state") == "success", "reached_gen": reached}


def _gen3_target_met(gs: dict, target: int = 3) -> bool:
    """本次开机状态文件成功且达到目标代数（Gen2-only 时 Gen2 即算达标）。"""
    if not gs.get("fresh_success"):
        return False
    if int(target or 3) <= 2:
        return True
    # 状态文件若明确写的是 "reached PCIe Gen2 or higher"（Gen2-only 任务写的），不算 Gen3 达标
    return int(gs.get("reached_gen") or 0) != 2


def _check_json(headless_json: bool = True) -> dict | None:
    exe = bundled_check_path()
    if exe is None:
        p = OC_INSTALL_DIR / "bin" / "40HXCheck.exe"
        exe = p if p.is_file() else None
    if exe is None:
        return None
    try:
        rc, out = _run_capture([str(exe), "-json"], timeout=90)
    except Exception:
        return None
    if not out or not out.strip():
        return None
    txt = out.strip()
    i = txt.find("{")
    if i > 0:
        txt = txt[i:]
    try:
        data = json.loads(txt)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _nvidia_smi_info() -> dict:
    exe = shutil.which("nvidia-smi.exe") or shutil.which("nvidia-smi")
    if not exe:
        cand = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32" / "nvidia-smi.exe"
        exe = str(cand) if cand.is_file() else None
    if not exe:
        return {"available": False}
    rc, out = _run_capture([exe, "--query-gpu=name,driver_version,display_active", "--format=csv,noheader"], timeout=30)
    if rc != 0 or not out.strip():
        return {"available": False}
    parts = [x.strip() for x in out.splitlines()[0].split(",")]
    if len(parts) < 3:
        return {"available": False}
    return {"available": True, "name": parts[0], "driver": parts[1], "display_active": parts[-1]}


def _pending_reboot() -> bool:
    checks = [
        (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending", None),
        (r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired", None),
    ]
    for path, _ in checks:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path):
                return True
        except OSError:
            pass
    val = _reg_query(r"SYSTEM\CurrentControlSet\Control\Session Manager", "PendingFileRenameOperations")
    return bool(val)


def _detect_route() -> str:
    env = detect_env()
    devs = env.get("cmp_devids") or []
    if any(d in ("1f07", "1f06") for d in devs):
        return "A"
    if "1f0b" in devs:
        return "B"
    st = state_load()
    if st and st.get("route") in ("A", "B"):
        return st["route"]
    return "B"


def _verify_target(route: str, env: dict | None = None) -> dict | None:
    env = env or detect_env()
    pref = ("1f07", "1f06") if route == "A" else ("1f0b",)
    live_by_index = {x["index"]: x for x in (env.get("live_cmp") or []) if x.get("index")}
    for dev in pref:
        for k in env.get("cmp_display_keys") or []:
            if k.get("dev") != dev:
                continue
            lv = live_by_index.get(k.get("index"))
            if lv is not None or k.get("live"):
                return {"dev": dev, "index": k["index"], "desc": k.get("desc") or "",
                        "live": lv or {}, "key": k}
    return None


def verify_all(route: str | None = None, pre_reboot: bool = False, log=None,
               do_check: bool | None = None, audio_unlock: bool | None = None) -> dict:
    """综合校验（只读）：返回三级结果（pass / warn / fail）与条目清单。

    audio_unlock=None 时自动判断（音频链在第一启动项 → 按启用音频校验）；True/False 则按一键流程的勾选校验。
    """
    route = (route or "auto").lower()
    if route not in ("a", "b"):
        route = _detect_route().lower()
    route = route.upper()
    env = detect_env()
    items: list[dict] = []
    boot_t = _boot_time_epoch()

    # 1) 内置资产 / 运行副本
    missing_assets = [m["file"] for m in (BUNDLED_INSTALLERS["v330"], BUNDLED_CHECK, BUNDLED_UNINSTALLER,
                                          BUNDLED_EFIS["v330"], BUNDLED_EFIS["v330_sm"], BUNDLED_V19)
                      if _verify_bundled(m) is None]
    exp_efi = bundled_efi_path("v330")
    exp_efi_sm = bundled_efi_path("v330_sm")
    exp_efi_audio = None
    if missing_assets:
        items.append(_vitem("pkg_core", "内置文件完整性", "fail",
                            "以下内置文件缺失或 SHA256 不符：" + "、".join(missing_assets),
                            "请重新获取完整的本工具程序（不要在压缩包里直接运行，确认杀毒软件未隔离文件）。"))
    else:
        items.append(_vitem("pkg_core", "内置文件完整性", "ok",
                            "v3.3.0 安装器 / 检查器 / 卸载器 / FULL EFI（官方 + 自编译 SM 可切换）/ V19 哈希全部匹配"))
    rt_inst = OC_INSTALL_DIR / "bin" / "40HXInstaller.exe"
    if rt_inst.is_file():
        rt_bad = []
        rt_efi = runtime_efi_info()
        if rt_efi.get("mode") not in ("official", "custom"):
            rt_bad.append("data/files/40HXUNLK.EFI 哈希既不是官方也不是自编译 SM 版本")
        for meta, rel in ((BUNDLED_INSTALLERS["v330"], "bin/40HXInstaller.exe"),
                          (BUNDLED_CHECK, "bin/40HXCheck.exe"),
                          (BUNDLED_UNINSTALLER, "bin/40HXUninstaller.exe"),
                          (BUNDLED_V19, "data/v19/cmp40hx_v19.bin")):
            p = OC_INSTALL_DIR / rel
            if not p.is_file():
                rt_bad.append("缺少 " + rel)
            elif hashlib.sha256(p.read_bytes()).hexdigest() != meta["sha256"]:
                rt_bad.append("哈希不符 " + rel)
        if rt_bad:
            items.append(_vitem("runtime_copy", "固定运行目录", "fail", "；".join(rt_bad),
                                "运行“一键安装 / 修复”重建固定运行目录。"))
        else:
            rt_mode_txt = {"custom": "自编译 SM 可切换", "official": "官方 v3.3.0"}.get(
                rt_efi.get("mode"), rt_efi.get("mode") or "?")
            items.append(_vitem("runtime_copy", "固定运行目录", "ok",
                                f"{OC_INSTALL_DIR} 完整（不依赖本工具所在位置；EFI：{rt_mode_txt}）"))
    else:
        items.append(_vitem("runtime_copy", "固定运行目录", "warn",
                            f"尚未建立 {OC_INSTALL_DIR}", "运行“一键安装 / 修复”可建立固定运行目录。"))

    target = _verify_target(route, env)
    gpus = env.get("live_cmp") or []
    ti = get_gen3_task_info()
    pcie_target = 3
    pcie_goal = "Gen3"

    # 2) ESP / EFI / 策略文件 / 启动项
    esp_letter = None
    try:
        with _esp_mounted(log) as letter:
            esp_letter = letter
    except Exception as exc:
        items.append(_vitem("esp", "EFI 系统分区", "fail", f"无法挂载 ESP：{exc}",
                            "请确认 UEFI 启动；若开启 BitLocker，请先暂停保护后再试。"))
    efi_log_info = None
    sm_off_expected = False
    sm_cfg_state = "missing"
    deployed_efi_mode = ""
    audio_cfg_raw = None
    audio_cfg_state = "missing"
    audio_log_raw = None
    audio_log_mtime = 0.0
    audio_expected = False
    if esp_letter:
        items.append(_vitem("esp", "EFI 系统分区", "ok", f"已挂载到 {esp_letter}: 并读取"))
        try:
            with _esp_mounted(log) as letter:
                e_a = Path(f"{letter}:{ESP_EFI_PATH}")
                e_b = Path(f"{letter}:\\EFI\\Boot\\bootx64.efi")
                e_bak = Path(f"{letter}:\\EFI\\Boot\\bootx64.efi.40hx.bak")
                sha_a = hashlib.sha256(e_a.read_bytes()).hexdigest() if e_a.is_file() else ""
                sha_b = hashlib.sha256(e_b.read_bytes()).hexdigest() if e_b.is_file() else ""
                exp_sha_off = validate_efi_file(exp_efi)["sha256"] if exp_efi else ""
                exp_sha_custom = validate_efi_file(exp_efi_sm)["sha256"] if exp_efi_sm else ""
                if sha_a and exp_sha_custom and sha_a == exp_sha_custom:
                    exp_sha, deployed_efi_mode = exp_sha_custom, "custom"
                elif sha_a and exp_sha_off and sha_a == exp_sha_off:
                    exp_sha, deployed_efi_mode = exp_sha_off, "official"
                else:
                    exp_sha = exp_sha_off or exp_sha_custom
                sm_p = Path(f"{letter}:{ESP_SM_CFG}")
                sm_raw = sm_p.read_bytes() if sm_p.is_file() else None
                sm_cfg_state = parse_sm_cfg(sm_raw)
                sm_off_expected = (deployed_efi_mode == "custom") or (sm_cfg_state == "disabled")
                esp_issues = []
                if not sha_a:
                    esp_issues.append(f"缺少 {ESP_EFI_PATH}")
                if not sha_b:
                    esp_issues.append("缺少 \\EFI\\Boot\\bootx64.efi")
                if exp_sha and not deployed_efi_mode:
                    esp_issues.append(f"{ESP_EFI_PATH} 哈希不符（{sha_a[:12]}…，既不是官方 / 自编译 SM / 自编译音频版本）")
                if deployed_efi_mode and exp_sha:
                    if sha_a and sha_a != exp_sha:
                        esp_issues.append(f"{ESP_EFI_PATH} 哈希不符（{sha_a[:12]}…）")
                    if sha_b and sha_b != exp_sha:
                        esp_issues.append(f"\\EFI\\Boot\\bootx64.efi 哈希不符（{sha_b[:12]}…）")
                if esp_issues:
                    items.append(_vitem("efi_deployed", "解锁 EFI 部署", "fail", "；".join(esp_issues),
                                        "运行“一键安装 / 修复”或“部署 EFI / 启动项”重装 v3.3.0 FULL EFI。"))
                elif exp_sha:
                    efi_desc = {
                        "custom": "自编译 v3.3.0 FULL EFI（SM 解锁可切换；含音频 / NOLOG）",
                        "official": "上游官方 v3.3.0 FULL EFI（含音频 / NOLOG）",
                    }.get(deployed_efi_mode, "v3.3.0 FULL EFI")
                    items.append(_vitem("efi_deployed", "解锁 EFI 部署", "ok",
                                        f"双路径均已部署且哈希一致（{exp_sha[:12]}…，{efi_desc}）"))
                if deployed_efi_mode == "custom":
                    if sm_cfg_state == "disabled":
                        items.append(_vitem("cfg_sm", "SM 解锁策略 (SM.CFG)", "ok",
                                            "CMP40HX_SM_UNLOCK_V1=0（自编译 EFI：跳过 +2 SM 解锁，保持 34 SM / 2176 CUDA）"))
                    elif sm_cfg_state == "enabled":
                        items.append(_vitem("cfg_sm", "SM 解锁策略 (SM.CFG)", "warn",
                                            "CMP40HX_SM_UNLOCK_V1=1（自编译 EFI：+2 SM 解锁开启，健康卡 36 SM / 2304 CUDA）",
                                            "如需保持 34 SM：把 SM.CFG 改为 0 或重新运行一键安装并取消“开启 SM 解锁”。"))
                    else:
                        cur = re.sub(r"\s+", " ", decode_bytes(sm_raw)).strip() if sm_raw else "（缺失）"
                        items.append(_vitem("cfg_sm", "SM 解锁策略 (SM.CFG)", "fail",
                                            f"已部署自编译 EFI，但 SM.CFG 期望 CMP40HX_SM_UNLOCK_V1=0，实际：{cur}",
                                            "运行“一键安装 / 修复”自动修正（或改回“SM 解锁开启”使用官方 EFI）。"))
                elif deployed_efi_mode == "official":
                    if sm_cfg_state == "disabled":
                        items.append(_vitem("cfg_sm", "SM 解锁策略 (SM.CFG)", "fail",
                                            "SM.CFG=0 但 ESP 上是官方 v3.3.0 FULL EFI（官方固件不支持关闭 +2 SM，仍会解锁到 36 SM）",
                                            "如要关闭 +2 SM 保持 34 SM：取消“开启 SM 解锁”后重新运行一键安装；"
                                            "如要开启：把 SM.CFG 改回 =1 或重新运行一键安装。"))
                    elif sm_cfg_state == "enabled":
                        items.append(_vitem("cfg_sm", "SM 解锁策略 (SM.CFG)", "ok",
                                            "CMP40HX_SM_UNLOCK_V1=1（官方 EFI：+2 SM 解锁开启，健康卡 36 SM / 2304 CUDA）"))
                    else:
                        cur = re.sub(r"\s+", " ", decode_bytes(sm_raw)).strip() if sm_raw else "（缺失）"
                        items.append(_vitem("cfg_sm", "SM 解锁策略 (SM.CFG)", "warn",
                                            f"官方 EFI 模式下 SM.CFG 异常：{cur}（官方固件忽略该文件，仍会解锁 +2 SM）",
                                            "运行“一键安装 / 修复”会写回 CMP40HX_SM_UNLOCK_V1=1。"))
                items.append(_vitem("efi_backup", "原 bootx64 备份", "ok" if e_bak.is_file() else "warn",
                                    "已保留 bootx64.efi.40hx.bak（卸载时自动还原）" if e_bak.is_file()
                                    else "未找到 .40hx.bak（若本机原本就用该 EFI 可忽略）"))
                d_raw = Path(f"{letter}:{ESP_DEVID_CFG}").read_bytes() if Path(f"{letter}:{ESP_DEVID_CFG}").is_file() else None
                r_raw = Path(f"{letter}:{ESP_REBAR_CFG}").read_bytes() if Path(f"{letter}:{ESP_REBAR_CFG}").is_file() else None
                disp_p = Path(f"{letter}:{ESP_DISPLAY_CFG}")
                disp_raw = disp_p.read_bytes() if disp_p.is_file() else None
                # 必须在挂载上下文内读取 EFI 日志：退出 with 后临时挂载会卸载，之后再读会误判为“没有日志”。
                efi_log_info = _latest_efi_log(letter)
                a_cfg_p = Path(f"{letter}:{ESP_AUDIO_CFG}")
                audio_cfg_raw = a_cfg_p.read_bytes() if a_cfg_p.is_file() else None
                audio_cfg_state = parse_audio_cfg(audio_cfg_raw)
                a_log_p = Path(f"{letter}:{AUDIO_LOG_ESP}")
                if a_log_p.is_file():
                    audio_log_raw = a_log_p.read_bytes()
                    audio_log_mtime = a_log_p.stat().st_mtime
            exp_dev_raw = DEVID_CFG_ENABLE if route == "A" else DEVID_CFG_DISABLE
            if d_raw == exp_dev_raw:
                items.append(_vitem("cfg_devid", "DEVID 切换策略 (DEVID.CFG)", "ok",
                                    exp_dev_raw.decode().strip() + ("（自动：36SM→RTX 2070 / 34SM→RTX 2060 SUPER）"
                                                                    if route == "A" else "（保留原生 1F0B）")))
            else:
                cur = re.sub(r"\s+", " ", decode_bytes(d_raw)).strip() if d_raw else "（缺失）"
                items.append(_vitem("cfg_devid", "DEVID 切换策略 (DEVID.CFG)", "fail",
                                    f"期望 {exp_dev_raw.decode().strip()}，实际：{cur}",
                                    "运行“一键安装 / 修复”自动修正。"))
            if r_raw == REBAR_CFG_DISABLE:
                items.append(_vitem("cfg_rebar", "ReBAR 策略 (REBAR.CFG)", "ok",
                                    "CMP40HX_REBAR_V1=0（实验性 ReBAR 保持关闭）"))
            else:
                cur = re.sub(r"\s+", " ", decode_bytes(r_raw)).strip() if r_raw else "（缺失）"
                items.append(_vitem("cfg_rebar", "ReBAR 策略 (REBAR.CFG)", "warn",
                                    "REBAR.CFG 非默认关闭值：" + cur, "默认不需要 ReBAR；运行一键安装会恢复为实验性关闭。"))
            if target is not None:
                tdv = target["dev"]
                exp_disp_raw = expected_display_cfg(tdv)
                if disp_raw == exp_disp_raw:
                    items.append(_vitem("cfg_display", "显示策略 (DISPLAY.CFG)", "ok",
                                        exp_disp_raw.decode().strip() + ("（原生 1F0B ASUS 显示解锁）" if tdv == "1f0b"
                                                                          else "（DEVID 切换后 ASUS 显示解锁）")))
                else:
                    cur = re.sub(r"\s+", " ", decode_bytes(disp_raw)).strip() if disp_raw else "（缺失）"
                    items.append(_vitem("cfg_display", "显示策略 (DISPLAY.CFG)", "fail",
                                        f"期望 {exp_disp_raw.decode().strip()}，实际：{cur}",
                                        "运行“一键安装 / 修复”（官方 -display-enable / -display-enable-swap 会写入 V19 + DISPLAY.CFG）。"))
            elif pre_reboot:
                items.append(_vitem("cfg_display", "显示策略 (DISPLAY.CFG)", "skip",
                                    "等待重启切换 DEVID 并安装官方驱动后由 -display-enable-swap 写入（重启后自动续跑）"))
            else:
                cur = re.sub(r"\s+", " ", decode_bytes(disp_raw)).strip() if disp_raw else "缺失"
                items.append(_vitem("cfg_display", "显示策略 (DISPLAY.CFG)", "fail",
                                    f"没有已绑定驱动的目标设备，无法确定 DISPLAY.CFG 期望值（当前：{cur}）",
                                    "安装 / 修复驱动后重新运行一键安装或校验。"))
        except Exception as exc:
            items.append(_vitem("efi_deployed", "解锁 EFI 部署", "fail", f"读取 ESP 失败：{exc}",
                                "请重新运行校验；仍失败请挂载 ESP 检查文件系统。"))
        be = unlock_boot_entry()
        order = boot_display_order()
        a_st = audio_boot_state()
        legacy_audio = list(a_st.get("slots") or [])
        audio_expected = (audio_unlock is True) or (
            audio_unlock is None and audio_cfg_state == "enabled"
        )
        audio_issues = []
        audio_supported = deployed_efi_mode in ("official", "custom")
        cur_efi_name = {"custom": "自编译 SM 可切换版", "official": "官方版"}.get(deployed_efi_mode, "未知/旧版")
        if audio_expected:
            if not audio_supported:
                audio_issues.append("音频输出需要 v3.3.0 FULL EFI（当前部署：" + cur_efi_name + "）")
            if audio_cfg_state != "enabled":
                cur_a = re.sub(r"\s+", " ", decode_bytes(audio_cfg_raw)).strip() if audio_cfg_raw else "（缺失）"
                audio_issues.append("AUDIO.CFG 期望 CMP40HX_AUDIO_V1=1，实际：" + cur_a)
            if legacy_audio:
                audio_issues.append("仍存在旧版独立音频启动项 “40HX HDA”（" + ", ".join(f"Boot{x:04X}" for x in legacy_audio[:2]) + "）")
            if audio_issues:
                items.append(_vitem("cfg_audio", "音频输出策略 (AUDIO.CFG)", "fail", "；".join(audio_issues),
                                    "运行“一键安装 / 修复”（勾选“解锁音频输出”）或点“启用音频输出”：会部署 v3.3.0 FULL EFI、写 AUDIO.CFG=1 并清理旧版 “40HX HDA” 启动项。"))
            else:
                items.append(_vitem("cfg_audio", "音频输出策略 (AUDIO.CFG)", "ok",
                                    "AUDIO.CFG=CMP40HX_AUDIO_V1=1；已部署 v3.3.0 FULL EFI（内置 HDA 音频；开机在 “40HX Unlock” 内完成音频暴露与资源分配）"))
        elif legacy_audio:
            items.append(_vitem("cfg_audio", "音频输出策略 (AUDIO.CFG)", "fail",
                                "未启用音频输出，但仍有旧版 “40HX HDA” 独立音频启动项（" + ", ".join(f"Boot{x:04X}" for x in legacy_audio[:2]) + "）",
                                "运行“一键安装 / 修复”（不勾选音频）或点“关闭音频输出”清理旧启动项。"))
        elif audio_cfg_state == "enabled":
            items.append(_vitem("cfg_audio", "音频输出策略 (AUDIO.CFG)", "fail",
                                "AUDIO.CFG=1，但当前未启用音频输出（可能上次取消勾选后没有重新执行）",
                                "重新运行“一键安装 / 修复”（不勾选“解锁音频输出”）或点“关闭音频输出”写回 AUDIO.CFG=0。"))
        elif audio_cfg_state == "invalid":
            items.append(_vitem("cfg_audio", "音频输出策略 (AUDIO.CFG)", "warn",
                                "AUDIO.CFG 内容无效（" + (re.sub(r"\s+", " ", decode_bytes(audio_cfg_raw)).strip() or "空") + "）",
                                "点“关闭音频输出”或重新运行一键安装写回标准值。"))
        elif audio_supported:
            items.append(_vitem("cfg_audio", "音频输出策略 (AUDIO.CFG)", "ok",
                                "音频输出未启用（AUDIO.CFG=" + ("CMP40HX_AUDIO_V1=0" if audio_cfg_state == "disabled" else "缺失，默认关闭") + "；v3.3.0 EFI 会跳过音频步骤）"))
        else:
            items.append(_vitem("cfg_audio", "音频输出策略 (AUDIO.CFG)", "ok",
                                "音频输出未启用（当前 EFI 为旧版，不支持内置音频；升级到 v3.3.0 FULL EFI 后可启用）"))
        if be["present"]:
            b_issues = []
            if be["path"] and not re.fullmatch(r"\\EFI\\40HX\\40HXUNLK\.EFI", be["path"], re.IGNORECASE):
                b_issues.append("启动项路径异常：" + be["path"])
            if "experimental-rebar" in (be["loadoptions"] or ""):
                b_issues.append("启动项带有 --experimental-rebar（默认应为 norebar）")
            is_first = bool(order) and order[0].lower() == be["guid"].lower()
            if not b_issues and is_first:
                items.append(_vitem("boot_entry", "固件启动项", "ok",
                                    f"40HX Unlock 已注册且为第一启动项（{be['guid']}）"))
            elif not b_issues:
                hint_txt = ("当前第一启动项是旧版独立音频链；请重新运行“一键安装 / 修复”或点“关闭音频输出”迁移清理。"
                            if a_st.get("first") else
                            f"运行“部署 EFI / 启动项”会自动置顶；或手动：bcdedit /set {{fwbootmgr}} displayorder {be['guid']} /addfirst")
                items.append(_vitem("boot_entry", "固件启动项", "fail",
                                    f"40HX Unlock 已注册，但不是第一启动项（当前第一：{order[0] if order else '未知'}）",
                                    hint_txt))
            else:
                items.append(_vitem("boot_entry", "固件启动项", "fail", "；".join(b_issues),
                                    "运行“部署 EFI / 启动项”重写。"))
        else:
            items.append(_vitem("boot_entry", "固件启动项", "fail", "未找到 “40HX Unlock” 固件启动项（或无法读取 bcdedit）",
                                "运行“一键安装 / 修复”或“部署 EFI / 启动项”。"))
        ti = get_gen3_task_info()
        legacy_task = ti.get("exists") is True
        try:
            legacy_guard = get_linkspeed_guard_info().get("exists") is True
        except Exception:
            legacy_guard = False
        if legacy_task or legacy_guard:
            parts_t = []
            if legacy_task:
                parts_t.append(f"计划任务 “{GEN3_TASK_NAME}” 仍存在")
            if legacy_guard:
                parts_t.append(f"旧守护 “{LINKSPEED_GUARD_TASK_NAME}” 仍存在")
            items.append(_vitem("task_gen3", "旧版 PCIe 登录任务", "warn",
                                "；".join(parts_t) + "（v3.3.0 起不再需要 Gen3 登录任务）",
                                "运行“一键安装 / 修复”或“清理旧 PCIe 设置”（40HXInstaller.exe -gen3-disable）清理。"))
        else:
            items.append(_vitem("task_gen3", "旧版 PCIe 登录任务", "ok",
                                "未发现旧版 Gen3 任务 / LinkSpeed 守护（v3.3.0 不需要：自动调速由 RTX 2070 软件 VBIOS 提供，或手动请求 -gen3）"))
        if not pre_reboot:
            lf = efi_log_info
            if lf is None:
                items.append(_vitem("efi_log", "EFI 运行日志", "fail",
                                    "ESP 上没有 EFI 日志（可能本次没有经过 40HX Unlock 启动）",
                                    "重启并在启动菜单选 40HX Unlock（一键安装会把它设为第一启动项）。"))
            else:
                l_issues = []
                if boot_t and lf["mtime"] < boot_t - 120:
                    l_issues.append(f"最新日志 {lf['name']} 早于本次开机时间，说明本次开机没有经过 40HX Unlock")
                if not lf["result_ok"]:
                    l_issues.append("EFI 未报告 CMPUNLOCKER-FUSE: RESULT Ok(())")
                if not lf["fuse_full"]:
                    l_issues.append("EFI 未以 FULL 模式运行 Fuse（CMPUNLOCKER-FUSE: FULL=true 缺失）")
                if lf["version"] and lf["version"] not in ("3.2.0", "3.2.1", "3.3.0"):
                    l_issues.append(f"EFI 日志版本为 {lf['version']}，不是 v3.3.0（ESP 可能仍是旧 EFI）")
                elif not lf["version"]:
                    l_issues.append("EFI 日志缺少 LOG_FORMAT image_version（可能是旧版合并 EFI）")
                if lf["gates"] < 4:
                    l_issues.append(f"FUSE_GATE 数量异常：{lf['gates']}（v3.2.1 至少 4 条）")
                if not lf["gpu_tls"] or not lf["port_tls"]:
                    l_issues.append("TLS 结果异常（gpu_tls/port_tls 非 true）")
                exp_disp_swap = route == "A"
                if route == "A":
                    if not lf["devid_swap"]:
                        l_issues.append("EFI 未执行 DEVID swap（devid_swap=false）")
                    if lf["devid"] not in ("1f07", "1f06"):
                        l_issues.append(f"DEVID 结果异常：devid={lf['devid']}")
                    if lf["sm"] == 36 and lf["devid"] != "1f07":
                        l_issues.append(f"36 SM 应映射 1F07，实际 {lf['devid']}")
                    if lf["sm"] == 34 and lf["devid"] != "1f06":
                        l_issues.append(f"34 SM 应映射 1F06，实际 {lf['devid']}")
                    if 0 <= lf["sm"] < 34:
                        l_issues.append(f"SM 数异常：{lf['sm']}")
                else:
                    if lf["devid_swap"]:
                        l_issues.append("EFI 执行了 DEVID swap（方案 B 应保持关闭）")
                    if lf["devid"] != "1f0b":
                        l_issues.append(f"DEVID 结果异常：devid={lf['devid']}")
                    if 0 <= lf["sm"] < 34:
                        l_issues.append(f"SM 数异常：{lf['sm']}")
                if sm_off_expected:
                    if lf["sm"] == 36:
                        l_issues.append("SM.CFG=0 期望保持 34 SM，但本次开机实际为 36 SM（可能未走自编译 SM EFI，或尚未重启生效）")
                    elif lf["sm"] == 34 and lf["tpc_unlk"] == 0 and lf.get("sm_policy_req") is not False:
                        if lf.get("sm_policy_req") is None:
                            l_issues.append("本次开机未记录 CMPUNLOCKER-SM 策略行，但期望保持 34 SM（可能仍为官方 EFI 且本卡 TPC 本身有缺陷）")
                else:
                    if lf["sm"] == 34 and lf.get("sm_policy_req") is False:
                        l_issues.append("本次开机按 SM.CFG=0 保持 34 SM，但当前期望开启 SM 解锁（请重新运行一键安装或检查 ESP）")
                if lf["gates"] != 7:
                    l_issues.append(f"本次开机 FUSE_GATE={lf['gates']}（启用 ASUS 显示解锁应为 7 条；4 条说明 DISPLAY.CFG 未生效或仍为旧 EFI）")
                if not lf["display_ready"]:
                    l_issues.append("EFI 日志缺少 FUSE_DISPLAY_V2 READY（ASUS 显示配置未在本次开机运行）")
                else:
                    if not lf["display_ran"]:
                        l_issues.append("FUSE_DISPLAY 未确认 ran=true（PDISP 探测未成功）")
                    if lf["display_devid"] != lf["devid"] or lf["display_swap"] != exp_disp_swap:
                        l_issues.append(f"显示 READY 身份不一致：display devid={lf['display_devid']} swap={lf['display_swap']}"
                                        f"（EFI devid={lf['devid']}，期望 swap={exp_disp_swap}）")
                    if lf["display_sms"] >= 0 and lf["sm"] >= 0 and lf["display_sms"] != lf["sm"]:
                        l_issues.append(f"显示 READY 的 SM 数不一致：{lf['display_sms']} vs {lf['sm']}")
                if lf["sm"] == 36 and lf["tpc_unlk"] == 1:
                    sm_note = "36 SM（+2 SM 解锁成功）"
                elif lf["sm"] == 34 and lf.get("sm_policy_req") is False:
                    sm_note = "34 SM（SM.CFG=0：已关闭 +2 SM 解锁，保持 34 SM；规格等同 2060 SUPER）"
                elif lf["sm"] == 34:
                    sm_note = "34 SM（本卡 2 个 TPC 已熔断，属硬件差异，规格等同 2060 SUPER）"
                else:
                    sm_note = f"{lf['sm']} SM"
                log_text = (f"{lf['name']} @ {time.strftime('%m-%d %H:%M:%S', time.localtime(lf['mtime']))}；"
                            f"v{lf['version'] or '?'}；FUSE 门={lf['gates']}；{sm_note}；"
                            f"devid_swap={lf['devid_swap']} devid={lf['devid']}；显示 READY={lf['display_ready']}；"
                            f"TLS {lf['gpu_tls']}/{lf['port_tls']}")
                if not l_issues:
                    items.append(_vitem("efi_log", "EFI 运行日志", "ok", log_text))
                else:
                    items.append(_vitem("efi_log", "EFI 运行日志", "fail", log_text + "；" + "；".join(l_issues),
                                        "确认已重启并走 40HX Unlock 启动、ESP 已部署 v3.2.1 FULL EFI 且 DISPLAY.CFG 生效；仍失败请重新运行“一键安装 / 修复”。"))

    if audio_expected:
        if pre_reboot:
            items.append(_vitem("audio_result", "音频输出（HDA 暴露）", "skip",
                                "重启前预检不检查（重启后首次开机生效，重启后自动校验）"))
        elif audio_log_raw is None:
            items.append(_vitem("audio_result", "音频输出（HDA 暴露）", "fail",
                                "ESP 上没有音频日志 HDAEXP.TXT（本次开机没有经过音频版 EFI，或音频步骤没运行）",
                                "确认已重新运行“一键安装 / 修复”（勾选“解锁音频输出”）并重启；仍失败请查看 \\EFI\\40HX\\HDAEXP.TXT。"))
        else:
            parsed_a = parse_audio_log_result(audio_log_raw.decode("utf-8", errors="replace"))
            res_code = parsed_a.get("result") or "（无结果行）"
            fresh_a = (not boot_t) or (audio_log_mtime >= boot_t - 120)
            a_detail = (f"HDAEXP.TXT @ {time.strftime('%m-%d %H:%M:%S', time.localtime(audio_log_mtime))}；结果 {res_code}"
                        + (f"；{parsed_a['summary']}" if parsed_a.get("summary") else ""))
            if not fresh_a:
                items.append(_vitem("audio_result", "音频输出（HDA 暴露）", "fail",
                                    a_detail + "；日志早于本次开机（本次开机没有走音频版 EFI）",
                                    "重启后生效；若重启后仍无日志，确认 ESP 上部署的是自编译音频版 FULL EFI 且 AUDIO.CFG=1、“40HX Unlock” 为第一启动项。"))
            elif res_code == "EXPOSED_AND_ASSIGNED":
                items.append(_vitem("audio_result", "音频输出（HDA 暴露）", "ok",
                                    a_detail + "（10DE:10F9 音频设备已暴露并分配资源，Windows 应出现 NVIDIA High Definition Audio）"))
            else:
                items.append(_vitem("audio_result", "音频输出（HDA 暴露）", "fail", a_detail,
                                    "音频步骤本次未成功（只影响当次开机，易失已恢复）：确认 ESP 上是自编译音频版 FULL EFI 且 AUDIO.CFG=1 后重启重试；仍失败请把 HDAEXP.TXT 发给作者。"))

    # 3) 设备 / 驱动 / 注册表 / 显示键
    expect_ids = ("1f07", "1f06") if route == "A" else ("1f0b",)
    pending_setup = pre_reboot and route == "A" and (target is None or target["dev"] == "1f0b")
    if pre_reboot:
        dev_txt = ",".join(sorted({g["dev"] for g in gpus})) or "未检测到"
        items.append(_vitem("device_live", "显卡设备", "skip",
                            f"重启前预检：当前设备 {dev_txt}（重启后按 {'/'.join(expect_ids)} 校验）"))
        items.append(_vitem("efi_log", "EFI 运行日志", "skip", "重启前预检不检查（重启后自动校验）"))
        items.append(_vitem("compute", "算力解锁", "skip", "重启前预检不测试（重启后自动校验）"))
        items.append(_vitem("pcie", f"PCIe {pcie_goal} 链路", "skip", "重启前预检不测试（重启后自动校验）"))
        items.append(_vitem("display", "DP 显示输出", "skip", "重启前预检不检查（重启后自动校验）"))
    else:
        if not gpus:
            items.append(_vitem("device_live", "显卡设备", "fail",
                                "未检测到 CMP 40HX（PCI 10DE:1F0B / 1F06 / 1F07）",
                                "检查显卡是否插好、驱动是否安装；若刚升级驱动 / 系统，重启后再校验。"))
        else:
            sel = next((g for e in expect_ids for g in gpus if g.get("dev") == e and g.get("present") is not False), None)
            all_ids = ",".join(sorted({g["dev"] for g in gpus}))
            if sel is None:
                want_txt = "1F07 (RTX 2070) 或 1F06 (RTX 2060 SUPER)" if route == "A" else "1F0B（原生 CMP 40HX）"
                items.append(_vitem("device_live", "显卡设备 ID", "fail",
                                    f"当前在位显卡 ID：{all_ids}，方案 {route} 期望 {want_txt}",
                                    "DEVID 切换尚未生效或未回退：重启并确保走 40HX Unlock；或重新运行“一键安装 / 修复”。"))
            else:
                ok_dev = sel.get("present") is not False and bool(sel.get("started")) and sel.get("problem") in (0, None)
                bound = bool(sel.get("index"))
                desc = ""
                if sel.get("index"):
                    for k in _enum_display_class_keys():
                        if k.get("index") == sel["index"]:
                            desc = k.get("desc") or ""
                            break
                if route == "A":
                    name_ok = (sel["dev"] == "1f07" and "RTX 2070" in desc.upper()) or (
                        sel["dev"] == "1f06" and "RTX 2060 SUPER" in desc.upper())
                else:
                    name_ok = bool(desc) and ("MICROSOFT BASIC" not in desc.upper()) and ("基本显示" not in desc)
                if ok_dev and bound and name_ok:
                    items.append(_vitem("device_live", "显卡设备与驱动", "ok",
                                        f"{desc or sel['dev'].upper()}（{sel['dev'].upper()}，Class 键 {sel['index']}，状态 {sel.get('status') or 'OK'}）"))
                elif not bound:
                    items.append(_vitem("device_live", "显卡设备与驱动", "fail",
                                        f"设备 {sel['dev'].upper()} 未绑定显示驱动",
                                        "安装 NVIDIA 官方驱动（621.40 / 621.47）" if route == "A"
                                        else "请安装 RainCandy 等魔改驱动（支持 1F0B）后重新校验。"))
                elif not ok_dev:
                    items.append(_vitem("device_live", "显卡设备与驱动", "fail",
                                        f"设备状态异常：{cm_problem_label(sel.get('problem'))}（{sel.get('status') or '?'}）",
                                        "在设备管理器卸载设备（勾选删除驱动）后重启，再重装驱动。"))
                else:
                    items.append(_vitem("device_live", "显卡设备与驱动", "warn",
                                        f"设备可用但名称不符预期：{desc or '?'}（{sel['dev'].upper()}）",
                                        "可能是驱动未正确匹配；方案 A 应显示为 RTX 2070 / RTX 2060 SUPER。"))
    if target is None:
        if pending_setup:
            items.append(_vitem("registry_link", "PCIe / 显示注册表", "skip",
                                "等待重启切换 DEVID 并安装官方驱动后写入（重启后会自动续跑）"))
            items.append(_vitem("display_registry", "显示解锁注册表 (V19)", "skip",
                                "等待重启切换 DEVID 并安装官方驱动后写入（重启后会自动续跑）"))
        else:
            items.append(_vitem("registry_link", "PCIe / 显示注册表", "fail",
                                "找不到在位 40HX 的已绑定 Class 注册表键（设备未装驱动？）",
                                "安装对应驱动后重新运行校验 / 一键安装。"))
            items.append(_vitem("display_registry", "显示解锁注册表 (V19)", "fail",
                                "无 Class 键可检查", "安装驱动后重新运行校验 / 一键安装。"))
    else:
        idx = target["index"]
        link = _reg_query(f"{CLASS_ROOT}\\{idx}", "RMPcieLinkSpeed")
        if link == GEN3_LINK_SPEED_DWORD:
            items.append(_vitem("registry_link", "旧版 PCIe 注册表", "warn",
                                f"Class 键 {idx} 仍有旧版 RMPcieLinkSpeed=0x5（v3.3.0 不再使用）",
                                "运行“清理旧 PCIe 设置”或重新一键安装（官方 -gen3-disable 会清掉 0x5）。"))
        else:
            cur = "缺失" if link is None else f"0x{int(link):x}"
            items.append(_vitem("registry_link", "PCIe 注册表", "ok",
                                f"Class 键 {idx} 无旧版 RMPcieLinkSpeed=0x5（当前 {cur}）"))
        vb = vbios_state(_reg_query_binary(f"{CLASS_ROOT}\\{idx}", "vbios"))
        gsp_eff = _display_gsp_active(idx)
        d_issues = display_key_checks(idx, expected_dev=target["dev"], gsp=gsp_eff)
        bk = display_backup_info(idx)
        img_txt = "J1 DP++ 镜像（被动 DP→HDMI 转接线）" if vb["dpplus"] else "V19"
        if vb["is_v19"] and not d_issues:
            if vb["patched"]:
                items.append(_vitem("display_registry", "显示解锁注册表 (V19)", "ok",
                                    f"{img_txt} vbios 显存恒频修复版（{EXPECTED_V19_LEN} B, {vb['sha'][:12]}…）+ 16 官方显示键"
                                    f"（GSP {'开' if gsp_eff else '关'}）+ 恢复备份（设备 {bk['device']}）+ 冲突键清理 全部一致"
                                    f"（P 状态切换不再触发显存跳频白条纹）"))
            else:
                items.append(_vitem("display_registry", "显示解锁注册表 (V19)", "warn",
                                    f"{img_txt} vbios 原版未打显存恒频修复（{EXPECTED_V19_LEN} B, {vb['sha'][:12]}…）",
                                    "144/120Hz 操作时可能出现局部白条纹；运行“一键安装 / 修复”会自动补写修复。"))
            if vb["dpplus"]:
                items.append(_vitem("display_dpplus", "J1 DP++ 显示镜像", "ok",
                                    "当前 vbios 为 J1 DP++ 镜像（适合 J1 接被动式 DP→HDMI 转接线/转接头）；"
                                    "若使用原生 DP 显示器、有源转换器或 J5，请在“一键运行”取消勾选 J1 DP++ 后重新安装"))
        else:
            why = []
            if not vb["is_v19"]:
                why.append("未写入 vbios" if not vb["present"] else f"vbios 非 V19 / J1 DP++（{vb['length']} B, {vb['sha'][:12]}…）")
            if d_issues:
                why.extend(d_issues[:6])
            items.append(_vitem("display_registry", "显示解锁注册表 (V19)", "fail",
                                f"Class 键 {idx}：" + "；".join(why),
                                "运行“一键安装 / 修复”（官方 -display-enable* 写入备份 + 16 显示键 + V19 / J1 DP++ + DISPLAY.CFG）；仅 ASUS CMP 40HX（SUBSYS 8804）适用。"))

    # 4) 运行态：算力 / Gen3 / 显示输出
    checks: dict = {"route": route, "pre_reboot": bool(pre_reboot)}
    if not pre_reboot:
        if do_check is None:
            do_check = is_admin()
        cj = _check_json() if do_check else None
        checks["check_json"] = cj
        gs = _gen3_status_fresh()
        checks["gen3_status"] = {"exists": gs.get("exists"), "state": gs.get("state"),
                                 "fresh_success": gs["fresh_success"], "reached_gen": gs.get("reached_gen"),
                                 "target": pcie_target, "text": (gs.get("text") or "").strip()}
        if cj:
            comp = cj.get("compute") if isinstance(cj.get("compute"), dict) else {}
            if comp.get("unlocked") is True:
                parts = []
                if comp.get("dp4a_tops"):
                    parts.append(f"dp4a {round(float(comp['dp4a_tops']), 1)} TOPS")
                if comp.get("wmma_fp16_tflops"):
                    parts.append(f"FP16 WMMA {round(float(comp['wmma_fp16_tflops']), 1)} TFLOPS")
                items.append(_vitem("compute", "算力解锁", "ok", "计算解锁生效（" + "，".join(parts) + "）" if parts else "计算解锁生效"))
            else:
                verdict = (cj.get("verdict") or {}).get("status") if isinstance(cj.get("verdict"), dict) else ""
                items.append(_vitem("compute", "算力解锁", "fail",
                                    "计算未解锁或未测到" + (f"；verdict={verdict}" if verdict else ""),
                                    "确认已走 40HX Unlock 启动、EFI 已部署、驱动为官方 621.40/621.47（方案 A）或魔改驱动（方案 B）。"))
            g0 = (cj.get("gpus") or [{}])[0] if isinstance(cj.get("gpus"), list) and cj.get("gpus") else {}
            pcie = g0.get("pcie") if isinstance(g0, dict) and isinstance(g0.get("pcie"), dict) else {}

            def _link_of(d) -> tuple[int, int]:
                if isinstance(d, dict):
                    return int(d.get("gen") or 0), int(d.get("width") or 0)
                return 0, 0

            gen, width = _link_of(pcie.get("under_load"))
            load_state = "负载下"
            if not gen:
                gen, width = _link_of(pcie.get("before_load"))
                load_state = "当前"
            if not gen:
                gen = int(pcie.get("link_speed_gen") or 0)
                width = int(pcie.get("link_width") or 0)
                load_state = "当前"
            max_gen = int(pcie.get("max_link_speed_gen") or 0)
            verdict_status = (cj.get("verdict") or {}).get("status") if isinstance(cj.get("verdict"), dict) else ""
            try:
                if pcie.get("logon_target_gen") is not None:
                    checks["logon_target_gen"] = int(pcie.get("logon_target_gen") or 0)
            except (TypeError, ValueError):
                pass
            if gen >= 3 and width == 16:
                items.append(_vitem("pcie", "PCIe 链路", "ok",
                                    f"{load_state} PCIe Gen{gen} x{width}（verdict={verdict_status or '?'}）"))
            elif gen >= 1:
                items.append(_vitem("pcie", "PCIe 链路", "warn",
                                    f"{load_state} PCIe Gen{gen} x{width}（最高支持 Gen{max_gen or '?'}；Gen1 空闲正常）",
                                    "需要 Gen3 自动调速：在“注册表覆盖”配置 ASUS RTX 2070 软件 VBIOS（需 222744.rom）；"
                                    "或管理员手动运行 40HXInstaller.exe -gen3（一次性请求）；Gen3 不稳可用 -gen2-only。"))
            else:
                items.append(_vitem("pcie", "PCIe 链路", "warn", "40HXCheck 未报告 PCIe 链路速度",
                                    "确认 NVIDIA 驱动已运行后重新校验。"))
            rebar = cj.get("rebar") if isinstance(cj.get("rebar"), dict) else None
            if rebar is not None:
                items.append(_vitem("rebar", "ReBAR 状态", "ok",
                                    "实验性 ReBAR=" + ("开" if rebar.get("enabled") else "关（默认）")
                                    + (f"，BAR1={int(rebar.get('bar1_mib') or 0)} MiB" if rebar.get("bar1_mib") is not None else "")))
        else:
            if gs["fresh_success"]:
                items.append(_vitem("compute", "算力解锁", "warn",
                                    "无法运行 40HXCheck.exe（缺少文件或非管理员），仅凭状态文件判断",
                                    "以管理员身份运行校验获取完整结果。"))
            else:
                items.append(_vitem("compute", "算力解锁", "fail",
                                    "无法运行 40HXCheck.exe（缺少文件或非管理员）",
                                    "以管理员身份运行校验，或重新运行“一键安装 / 修复”。"))
            items.append(_vitem("pcie", "PCIe 链路", "skip",
                                "无法运行 40HXCheck.exe，跳过 PCIe 链路读数（v3.3.0 不以 Gen3 为必过项）",
                                "以管理员身份运行校验查看当前链路。"))
        pauses = pcie_pauses()
        checks["pcie_pauses"] = pauses
        if pauses:
            pcie_item = next((x for x in items if x["id"] == "pcie"), None)
            lvl = "warn" if (pcie_item and pcie_item["level"] == "ok") else "fail"
            items.append(_vitem("pcie_pause", "PCIe 暂停保护", lvl,
                                "；".join(p["text"] for p in pauses),
                                "先彻底断开显卡电源（拔电源线，等待 30 秒）再开机；恢复后运行“清除 PCIe 暂停”，或管理员执行 40HXInstaller.exe -pcie-resume <BDF>。"))
        smi = _nvidia_smi_info()
        checks["nvidia_smi"] = smi
        if smi.get("available"):
            if str(smi.get("display_active", "")).lower().startswith("enabled"):
                items.append(_vitem("display", "DP 显示输出", "ok",
                                    f"nvidia-smi display_active=Enabled（{smi['name']}，驱动 {smi['driver']}）"))
            else:
                items.append(_vitem("display", "DP 显示输出", "warn",
                                    f"nvidia-smi display_active={smi.get('display_active')}（驱动已工作，但显卡当前没有点亮显示器）",
                                    "把主屏 DP 线插到 40HX 的 J1 口（不是 DVI/HDMI 口），断电重插紧并清洁触点，再重启。"))
        else:
            items.append(_vitem("display", "DP 显示输出", "warn", "nvidia-smi 不可用，无法判断显示输出",
                                "确认 NVIDIA 驱动已装好；主屏 DP 线接 40HX 的 J1 口后重启。"))

    # 5) 电源 / 待重启
    pw = get_power_settings()
    checks["power"] = pw
    p_issues = []
    if pw.get("standby_ac") is not None and int(pw["standby_ac"]) != 0:
        p_issues.append(f"交流睡眠超时={pw['standby_ac']} 秒（应 0=从不）")
    if pw.get("hiberboot") is not None and int(pw["hiberboot"]) != 0:
        p_issues.append("快速启动仍开启")
    if pw.get("hibernate") is not None and int(pw["hibernate"]) != 0:
        p_issues.append("休眠仍开启")
    if not p_issues:
        items.append(_vitem("power", "电源设置", "ok",
                            "睡眠=从不、快速启动=关、休眠=关（避免待机丢失易失解锁）；活动电源方案："
                            + (pw.get("active_name") or pw.get("active_guid") or "未知")))
    else:
        items.append(_vitem("power", "电源设置", "warn", "；".join(p_issues),
                            "运行“一键安装 / 修复”自动修正，或手动：powercfg /change standby-timeout-ac 0；powercfg /h off。"))
    if _pending_reboot():
        items.append(_vitem("pending_reboot", "待重启项", "warn", "系统存在挂起的重启 / 文件替换（Windows 更新或驱动安装）",
                            "建议先重启一次，再运行校验确认。"))

    checks["sm_unlock"] = {
        "cfg_state": sm_cfg_state,
        "deployed_efi": deployed_efi_mode,
        "expected_off": bool(sm_off_expected),
    }
    checks["audio"] = {
        "cfg_state": audio_cfg_state,
        "expected": bool(audio_expected),
        "deployed_efi_supports_audio": deployed_efi_mode in ("official", "custom"),
    }
    fails = [x for x in items if x["level"] == "fail"]
    warns = [x for x in items if x["level"] == "warn"]
    oks = [x for x in items if x["level"] == "ok"]
    skips = [x for x in items if x["level"] == "skip"]
    passed = len(fails) == 0
    status = "fail" if fails else ("warn" if warns else "pass")
    if passed and not warns:
        headline = "校验通过：安装完整，全部功能就绪"
    elif passed:
        headline = "校验通过（有提醒项）：核心功能就绪，请查看下方提醒"
    else:
        headline = "校验未通过：存在需要修复的问题"
    tag_map = {"ok": "[通过]", "warn": "[提醒]", "fail": "[未通过]", "skip": "[跳过]"}
    lines = [f"方案 {route}{'（重启前预检）' if pre_reboot else ''} | {headline}"]
    for it in items:
        lines.append(f"{tag_map.get(it['level'], '[?]')} {it['title']}：{it['detail']}")
        if it.get("fix") and it["level"] in ("warn", "fail"):
            lines.append("        建议：" + it["fix"])
    lines.append("说明：PCIe 链路读数仅供参考；v3.3.0 的自动 Gen1/Gen2/Gen3 调速由 ASUS RTX 2070 软件 VBIOS 提供（需 222744.rom），也可手动 -gen3 / -gen2-only。")
    lines.append("说明：v3.3.0 显示解锁由官方 -display-enable / -display-enable-swap 写入（CMP40HXDisplayBackupV1 + 显示键 + V19 / RTX 2070 + DISPLAY.CFG）；EFI 日志 FUSE_DISPLAY_V2 READY 确认本次开机 PDISP 已运行。")
    lines.append(f"统计：通过 {len(oks)} 项，提醒 {len(warns)} 项，未通过 {len(fails)} 项，跳过 {len(skips)} 项")
    for ln in lines[:1]:
        _log(log, ln, "ok" if passed else "err")
    for it in items:
        lv = {"ok": "ok", "warn": "warn", "fail": "err", "skip": "info"}.get(it["level"], "info")
        _log(log, f"{tag_map.get(it['level'], '[?]')} {it['title']}：{it['detail']}", lv)
        if it.get("fix") and it["level"] in ("warn", "fail"):
            _log(log, "        建议：" + it["fix"], "warn")
    return {
        "schema": "40hx-oneclick-verify/v1", "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "route": route, "pre_reboot": bool(pre_reboot), "status": status, "passed": passed,
        "headline": headline,
        "counts": {"ok": len(oks), "warn": len(warns), "fail": len(fails), "skip": len(skips),
                   "ok_count": len(oks), "warn_count": len(warns), "fail_count": len(fails), "skip_count": len(skips)},
        "items": items, "lines": lines, "checks": checks,
        "failures": fails, "warnings": warns,
    }


def verify_json(result: dict) -> str:
    """把 verify_all 结果导出为 40hx-oneclick-verify/v1 JSON 文本。"""
    return json.dumps(result, ensure_ascii=False, indent=2)


def verify_save_json(result: dict, path=None) -> Path:
    p = Path(path) if path else (OC_ONE_DIR / "last-verify.json")
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(verify_json(result), encoding="utf-8")
    except OSError:
        pass
    return p


# --------------------------------------------------------------------------- #
# 一键安装 / 修复（方案 A 官方驱动 / 方案 B 保留现有驱动）与续跑
# --------------------------------------------------------------------------- #
def state_load() -> dict | None:
    try:
        if OC_STATE_FILE.is_file():
            data = json.loads(OC_STATE_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
    except Exception:
        return None
    return None


def state_save(state: dict) -> None:
    try:
        OC_ONE_DIR.mkdir(parents=True, exist_ok=True)
        state = dict(state)
        state["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        tmp = OC_STATE_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, OC_STATE_FILE)
    except OSError:
        pass


def driver_dir_hint() -> str:
    return str(OC_DRIVER_DIR)


def driver_manual_hint() -> str:
    return (
        "请下载 NVIDIA 官方驱动（Win10/11 64bit DCH WHQL，621.40 及以上；支持 RTX 2070 / 2060 SUPER），\n"
        f"  放到：系统“下载”文件夹（{user_downloads_dir()}）或 {OC_DRIVER_DIR}\\（程序目录的 drivers\\ 也可）\n"
        "  官方驱动下载页：https://www.nvidia.cn/geforce/drivers/\n"
        "  也可以在启动时选择 2070 / 2060S 模式后让工具自动下载：下载前会先查询 NVIDIA 官网的最新版链接，"
        "查询不到时改用内置备用地址（保存到“下载”文件夹，实时显示速度）。"
    )


def _driver_package_ok(path) -> bool:
    try:
        p = Path(path)
        if not p.is_file():
            return False
        if p.stat().st_size < DRIVER_MIN_BYTES:
            return False
        with open(p, "rb") as fh:
            return fh.read(2) == b"MZ"
    except OSError:
        return False


# v1.4.7：NVIDIA 官方驱动自动下载（启动时 2070 / 2060S 模式可选）
# 内置备用镜像（先查官网最新版，查询失败时依次尝试：621.40 美国/国际/国内站 → 621.47 美国/国内站）
OFFICIAL_DRIVER_MIRRORS: tuple[str, ...] = (
    OFFICIAL_DRIVER_URL,
    "https://international.download.nvidia.com/Windows/621.40/"
    "621.40-desktop-win10-win11-64bit-international-dch-whql.exe",
    "https://cn.download.nvidia.cn/Windows/621.40/"
    "621.40-desktop-win10-win11-64bit-international-dch-whql.exe",
    "https://us.download.nvidia.com/Windows/621.47/"
    "621.47-desktop-win10-win11-64bit-international-dch-whql.exe",
    "https://cn.download.nvidia.cn/Windows/621.47/"
    "621.47-desktop-win10-win11-64bit-international-dch-whql.exe",
)


# 下载前先查询 NVIDIA 官方“最新驱动”链接（官网驱动搜索使用同一接口；失败则回退内置镜像）
NVIDIA_DRIVER_LOOKUP_ENDPOINTS: tuple[str, ...] = (
    "https://gfwsl.geforce.cn/services_toolkit/services/com/nvidia/services/AjaxDriverService.php",
    "https://gfwsl.geforce.com/services_toolkit/services/com/nvidia/services/AjaxDriverService.php",
)
# psid / pfid（NVIDIA 官网菜单数据：GeForce RTX 20 Series = 107；RTX 2070 = 880；RTX 2060 SUPER = 902）
NVIDIA_DRIVER_LOOKUP_PRODUCTS: tuple[tuple[int, int, str], ...] = (
    (107, 880, "GeForce RTX 2070"),
    (107, 902, "GeForce RTX 2060 SUPER"),
)
NVIDIA_DRIVER_LOOKUP_OS: tuple[int, ...] = (135, 57)  # Windows 11 → Windows 10 64-bit
MIN_DRIVER_VERSION: tuple[int, int] = (621, 40)
DRIVER_LOOKUP_TTL = 6 * 3600
DRIVER_LOOKUP_FAIL_TTL = 10 * 60
_DRIVER_LOOKUP_LOCK = threading.Lock()
_DRIVER_LOOKUP_CACHE: dict = {"key": "", "ts": 0.0, "data": None}


class DriverDownloadCancelled(Exception):
    """用户取消 NVIDIA 驱动下载。"""


def driver_version_tuple(text: str) -> tuple[int, int] | None:
    """从版本号 / 文件名里提取 (主版本, 次版本)，例如 621.47 → (621, 47)。"""
    m = re.search(r"(\d+)\.(\d+)", str(text or ""))
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)))


def is_supported_driver_filename(name: str) -> bool:
    """是否为受支持的 NVIDIA 官方桌面驱动安装包（Win10/11 64bit DCH WHQL，版本 ≥ 621.40）。"""
    low = str(name or "").strip().lower()
    if not low.endswith(".exe"):
        return False
    if not ("win10-win11-64bit" in low and "dch" in low and "whql" in low):
        return False
    ver = driver_version_tuple(low)
    return bool(ver and ver >= MIN_DRIVER_VERSION)


def _driver_mirror_variants(url: str) -> list[str]:
    """同一文件在 NVIDIA 官方各下载站的地址（原地址 → 美国站 → 国际站 → 国内站）。"""
    m = re.match(r"^https?://([^/]+)(/.+)$", str(url or ""))
    if not m:
        return []
    path = m.group(2)
    hosts = ("us.download.nvidia.com", "international.download.nvidia.com", "cn.download.nvidia.cn")
    out: list[str] = []
    for h in hosts:
        u = f"https://{h}{path}"
        if u not in out:
            out.append(u)
    first = str(url)
    if first not in out:
        out.insert(0, first)
    return out


def _lookup_latest_driver_uncached(log=None, timeout: int = 6) -> dict:
    """向 NVIDIA 官方驱动查询接口请求最新版（不读缓存；整体限时，离线时快速回退）。"""
    import urllib.parse
    import urllib.request

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://www.nvidia.cn/geforce/drivers/",
    }
    env_url = str(os.environ.get("CMP40HX_DRIVER_LOOKUP_URL") or "").strip()
    endpoints = [env_url] if env_url else list(NVIDIA_DRIVER_LOOKUP_ENDPOINTS)
    combos = [
        (ep, psid, pfid, product, os_id)
        for ep in endpoints
        for psid, pfid, product in NVIDIA_DRIVER_LOOKUP_PRODUCTS
        for os_id in NVIDIA_DRIVER_LOOKUP_OS
    ]
    errors: list[str] = []
    deadline = time.time() + max(6, min(20, int(timeout) * 3))
    for endpoint, psid, pfid, product, os_id in combos:
        if time.time() > deadline:
            errors.append("查询超时，已停止继续尝试")
            break
        q = urllib.parse.urlencode({
            "func": "DriverManualLookup", "psid": psid, "pfid": pfid, "osID": os_id,
            "languageCode": 1033, "beta": 0, "isWHQL": 1, "dch": 1, "upCRD": 0,
            "qnf": 0, "sort1": 0, "numberOfResults": 5,
        })
        sep = "&" if "?" in endpoint else "?"
        try:
            req = urllib.request.Request(endpoint + sep + q, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read(2_000_000)
            data = json.loads(raw.decode("utf-8", "replace"))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{product} osID={os_id}: {type(exc).__name__}: {exc}")
            continue
        ids = data.get("IDS") if isinstance(data, dict) else None
        if not isinstance(ids, list) or not ids:
            errors.append(f"{product} osID={os_id}: 返回无驱动条目")
            continue
        best = None
        for item in ids:
            info = item.get("downloadInfo") if isinstance(item, dict) else None
            if not isinstance(info, dict):
                continue
            url = str(info.get("DownloadURL") or "").strip()
            host = urllib.parse.urlparse(url).netloc.lower()
            fname = url.rsplit("/", 1)[-1].split("?")[0]
            if not (
                url.lower().startswith("https://")
                and (host.endswith("download.nvidia.com") or host.endswith("download.nvidia.cn"))
            ):
                continue
            if not is_supported_driver_filename(fname):
                continue
            vt = driver_version_tuple(str(info.get("Version") or "")) or driver_version_tuple(fname)
            if not vt:
                continue
            if best is None or vt > best[0]:
                best = (vt, str(info.get("Version") or "").strip() or f"{vt[0]}.{vt[1]}", fname, url, info)
        if best is not None:
            _vt, ver, fname, url, info = best
            res = {
                "ok": True,
                "version": ver,
                "filename": fname,
                "url": url,
                "mirrors": _driver_mirror_variants(url),
                "release_date": str(info.get("ReleaseDateTime") or "").strip(),
                "size": str(info.get("DownloadURLFileSize") or "").strip(),
                "name": str(info.get("Name") or "").strip(),
                "product": product,
                "lookup": endpoint,
            }
            _log(
                log,
                f"NVIDIA 官方最新驱动：{ver}"
                f"（{res['release_date'] or '日期未知'}，{res['size'] or '大小未知'}）→ {fname}",
                "ok",
            )
            return res
        errors.append(f"{product} osID={os_id}: 无符合 Win10/11 64bit DCH WHQL 的有效链接")
    return {"ok": False, "error": "; ".join(errors[-3:]) or "查询失败", "mirrors": []}


def nvidia_latest_driver(refresh: bool = False, log=None, timeout: int = 6) -> dict:
    """查询 NVIDIA 官方最新版桌面驱动链接（带 6 小时缓存；离线/失败时 ok=False）。

    设置环境变量 CMP40HX_DRIVER_LOOKUP_DISABLE=1 可完全禁用网络查询（改用内置备用地址）；
    CMP40HX_DRIVER_LOOKUP_URL 可替换查询接口地址（自检用本地模拟服务器）。
    """
    if str(os.environ.get("CMP40HX_DRIVER_LOOKUP_DISABLE") or "").strip().lower() in ("1", "true", "yes", "on"):
        return {"ok": False, "error": "disabled by env", "mirrors": []}
    now = time.time()
    key = str(os.environ.get("CMP40HX_DRIVER_LOOKUP_URL") or "").strip()
    with _DRIVER_LOOKUP_LOCK:
        cached = dict(_DRIVER_LOOKUP_CACHE)
    if not refresh and cached.get("key") == key and isinstance(cached.get("data"), dict):
        ttl = DRIVER_LOOKUP_TTL if cached["data"].get("ok") else DRIVER_LOOKUP_FAIL_TTL
        if now - float(cached.get("ts") or 0) < ttl:
            return dict(cached["data"])
    data = _lookup_latest_driver_uncached(log=log, timeout=timeout)
    with _DRIVER_LOOKUP_LOCK:
        _DRIVER_LOOKUP_CACHE.update({"key": key, "ts": now, "data": dict(data)})
    return dict(data)


def driver_download_mirrors(refresh: bool = False, log=None) -> list[str]:
    """可用的 NVIDIA 官方驱动下载地址（按优先级）：先查官网最新版，再回退内置备用镜像。"""
    info = nvidia_latest_driver(refresh=refresh, log=log)
    urls: list[str] = []
    for u in list(info.get("mirrors") or []) + list(OFFICIAL_DRIVER_MIRRORS):
        if u and u not in urls:
            urls.append(u)
    return urls


def user_downloads_dir() -> Path:
    """系统默认“下载”文件夹（Windows Known Folder: Downloads）。

    依次用 SHGetKnownFolderPath(FOLDERID_Downloads) → 注册表 User Shell Folders →
    %USERPROFILE%\\Downloads 兜底；可用环境变量 CMP40HX_DOWNLOADS_DIR 覆盖（测试用）。
    """
    env = os.environ.get("CMP40HX_DOWNLOADS_DIR")
    if env:
        p = Path(env).expanduser()
        with contextlib.suppress(OSError):
            p.mkdir(parents=True, exist_ok=True)
        return p
    p = None
    try:
        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", ctypes.c_uint32),
                ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        # FOLDERID_Downloads {374DE290-123F-4565-9164-39C4925E467B}
        g = _GUID(0x374DE290, 0x123F, 0x4565, (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B))
        pp = ctypes.c_wchar_p()
        sh = ctypes.windll.shell32
        sh.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(_GUID), ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)
        ]
        sh.SHGetKnownFolderPath.restype = ctypes.c_long
        hr = sh.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(pp))
        if hr == 0 and pp.value:
            p = Path(pp.value)
        with contextlib.suppress(Exception):
            ctypes.windll.ole32.CoTaskMemFree(pp)
    except Exception:
        p = None
    if p is None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as k:
                val, _ = winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")
            p = Path(os.path.expandvars(str(val)))
        except Exception:
            p = None
    if p is None or not str(p):
        p = Path.home() / "Downloads"
    with contextlib.suppress(OSError):
        p.mkdir(parents=True, exist_ok=True)
    return p


def user_desktop_dir() -> Path:
    """用户桌面目录（Known Folder: Desktop；环境变量 CMP40HX_DESKTOP_DIR 可覆盖，测试用）。"""
    env = os.environ.get("CMP40HX_DESKTOP_DIR")
    if env:
        p = Path(env).expanduser()
        with contextlib.suppress(OSError):
            p.mkdir(parents=True, exist_ok=True)
        return p
    p = None
    try:
        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", ctypes.c_uint32),
                ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        # FOLDERID_Desktop {B4BFCC3A-DB2C-424C-B029-7FE99A87C641}
        g = _GUID(0xB4BFCC3A, 0xDB2C, 0x424C,
                  (ctypes.c_ubyte * 8)(0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41))
        pp = ctypes.c_wchar_p()
        sh = ctypes.windll.shell32
        sh.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(_GUID), ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)
        ]
        sh.SHGetKnownFolderPath.restype = ctypes.c_long
        hr = sh.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(pp))
        if hr == 0 and pp.value:
            p = Path(pp.value)
        with contextlib.suppress(Exception):
            ctypes.windll.ole32.CoTaskMemFree(pp)
    except Exception:
        p = None
    if p is None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as k:
                val, _ = winreg.QueryValueEx(k, "Desktop")
            p = Path(os.path.expandvars(str(val)))
        except Exception:
            p = None
    if p is None or not str(p):
        p = Path.home() / "Desktop"
    return p


# 单次一键安装的桌面日志（初始阶段 + 重启后续跑写同一个文件）
_INSTALL_LOG_PATH: Path | None = None
_INSTALL_LOG_LOCK = threading.Lock()


def desktop_install_log_path() -> Path:
    """本次安装日志在桌面的路径（桌面不可写时退回工具日志目录）。"""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = f"40HX安装日志-{stamp}.log"
    try:
        d = user_desktop_dir()
        d.mkdir(parents=True, exist_ok=True)
        p = d / name
        with open(p, "a", encoding="utf-8") as f:
            f.write("")
        return p
    except Exception:
        d = WORK_DIR / "logs"
        d.mkdir(parents=True, exist_ok=True)
        return d / name


def install_log_path() -> Path | None:
    return _INSTALL_LOG_PATH


def begin_install_log(path=None) -> Path:
    """开始记录一次安装的桌面日志（写入文件头），并设为当前日志。"""
    global _INSTALL_LOG_PATH
    p = Path(path) if path else desktop_install_log_path()
    _INSTALL_LOG_PATH = p
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with _INSTALL_LOG_LOCK, open(p, "a", encoding="utf-8") as f:
            f.write(f"================ CMP40HX 安装日志 v{APP_VERSION} ================\n")
            f.write(f"开始时间：{time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"日志文件：{p}\n\n")
    except Exception:
        pass
    return p


def set_install_log(path, resume: bool = False) -> Path | None:
    """把当前安装日志切到 path（供重启后续跑继续写同一个桌面日志）。"""
    global _INSTALL_LOG_PATH
    if not path:
        _INSTALL_LOG_PATH = None
        return None
    p = Path(path)
    _INSTALL_LOG_PATH = p
    if resume:
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            with _INSTALL_LOG_LOCK, open(p, "a", encoding="utf-8") as f:
                f.write(f"\n\n================ 续跑 / 重启后继续 {time.strftime('%Y-%m-%d %H:%M:%S')} ================\n")
        except Exception:
            pass
    return p


def install_log_append(msg: str, level: str = "info") -> None:
    """把一行日志追加到当前桌面安装日志（未处于安装流程时为空操作；线程安全）。"""
    p = _INSTALL_LOG_PATH
    if p is None:
        return
    try:
        lines = str(msg).splitlines() or [""]
        with _INSTALL_LOG_LOCK, open(p, "a", encoding="utf-8") as f:
            for line in lines:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}][{level}] {line}\n")
    except Exception:
        pass


def finish_install_log(ok: bool | None = None, note: str = "") -> None:
    """结束当前安装日志（写入结尾标记并清除当前路径）。"""
    global _INSTALL_LOG_PATH
    p = _INSTALL_LOG_PATH
    _INSTALL_LOG_PATH = None
    if p is None:
        return
    tail = "成功完成" if ok is True else ("失败 / 需处理" if ok is False else "本阶段结束")
    try:
        with _INSTALL_LOG_LOCK, open(p, "a", encoding="utf-8") as f:
            f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] ====== {tail}"
                    f"{('：' + note) if note else ''} ======\n")
    except Exception:
        pass


def driver_download_dir() -> Path:
    """驱动保存目录：系统默认“下载”文件夹（v1.4.7 按用户要求改到 Downloads）。"""
    d = user_downloads_dir()
    with contextlib.suppress(OSError):
        d.mkdir(parents=True, exist_ok=True)
    return d


def format_speed(bps) -> str:
    """把字节/秒格式化为 KB/s 或 MB/s 文本。"""
    try:
        v = float(bps)
    except Exception:
        return "--"
    if v < 0 or v != v:
        v = 0.0
    if v >= 1024 * 1024:
        return f"{v / 1048576:.2f} MB/s"
    if v >= 1024:
        return f"{v / 1024:.0f} KB/s"
    return f"{v:.0f} B/s"


def format_eta(seconds) -> str:
    """把剩余秒数格式化为“x 分 y 秒”。"""
    try:
        if seconds is None:
            return "--"
        s = float(seconds)
        if s < 0 or s != s:
            return "--"
    except Exception:
        return "--"
    sec = int(s)
    if sec >= 3600:
        return f"{sec // 3600} 小时 {(sec % 3600) // 60} 分"
    if sec >= 60:
        return f"{sec // 60} 分 {sec % 60} 秒"
    return f"{sec} 秒"


def download_driver_package(progress=None, cancel_event=None, urls=None, dest_dir=None,
                            min_bytes: int | None = None, timeout: int = 30, log=None) -> Path:
    """流式下载 NVIDIA 官方驱动安装包，返回保存的文件路径。

    未指定 urls 时会**先查询 NVIDIA 官方最新版下载链接**（nvidia_latest_driver），
    按 最新版官方地址（美国站 → 国际站 → 国内站）→ 内置备用镜像 的顺序尝试。

    progress(dict) 回调字段：
      phase: lookup / lookup_done / connecting / downloading / done
      url, file, downloaded(字节), total(字节，未知为 0), speed(字节/秒),
      percent(0-100 或 None), eta(秒 或 None)
    cancel_event: threading.Event，被 set 时中止下载、清理 .part 并抛 DriverDownloadCancelled。
    """
    import threading
    import urllib.request

    if cancel_event is None:
        cancel_event = threading.Event()
    need = DRIVER_MIN_BYTES if min_bytes is None else int(min_bytes)
    dest = Path(dest_dir) if dest_dir else driver_download_dir()
    dest.mkdir(parents=True, exist_ok=True)

    # 未指定 urls：先查询 NVIDIA 官方最新版下载链接；失败则退回内置备用镜像
    latest: dict = {}
    if urls:
        url_list = list(urls)
    else:
        if progress:
            with contextlib.suppress(Exception):
                progress({"phase": "lookup"})
        latest = nvidia_latest_driver(log=log)
        url_list = []
        if latest.get("ok"):
            for u in list(latest.get("mirrors") or []) + list(OFFICIAL_DRIVER_MIRRORS):
                if u not in url_list:
                    url_list.append(u)
            if progress:
                with contextlib.suppress(Exception):
                    progress({
                        "phase": "lookup_done",
                        "version": latest.get("version", ""),
                        "file": latest.get("filename", ""),
                        "date": latest.get("release_date", ""),
                        "size": latest.get("size", ""),
                    })
        else:
            _log(log, f"未能查询 NVIDIA 官方最新版（{latest.get('error') or '未知原因'}），改用内置备用地址", "warn")
            url_list = list(OFFICIAL_DRIVER_MIRRORS)

    # 目标目录已有完整包则直接复用：优先最新版同名包，其次任意受支持的官方包（≥621.40 DCH WHQL），
    # 避免误用“下载”文件夹里 621.40 以下的旧驱动或非官方文件。
    latest_name = str(latest.get("filename") or "").lower() if latest.get("ok") else ""
    try:
        reuse_cands: list[tuple[int, Path]] = []
        for f in sorted(dest.glob("*.exe")):
            low = f.name.lower()
            if not is_supported_driver_filename(low):
                continue
            if not f.is_file() or f.stat().st_size < need:
                continue
            with open(f, "rb") as fh:
                if fh.read(2) != b"MZ":
                    continue
            reuse_cands.append((0 if (latest_name and low == latest_name) else 1, f))
        if reuse_cands:
            reuse_cands.sort(key=lambda x: x[0])
            f = reuse_cands[0][1]
            if progress:
                with contextlib.suppress(Exception):
                    sz = f.stat().st_size
                    progress({"phase": "done", "url": "", "file": f.name, "downloaded": sz,
                              "total": sz, "speed": 0.0, "percent": 100.0, "eta": 0.0})
            return f
    except OSError:
        pass

    errors: list[str] = []
    # v1.4.7 修正：NVIDIA CDN（us.download.nvidia.cn / Zen）对缺少 Referer 的请求直接返回
    # 403 Forbidden，必须带浏览器式的 Referer / Accept-Language 才能下载（curl 默认不带也 403）。
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
        ),
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://www.nvidia.com/",
    }
    for url in url_list:
        if cancel_event.is_set():
            raise DriverDownloadCancelled()
        fname = url.rsplit("/", 1)[-1].split("?")[0] or OFFICIAL_DRIVER_FILENAME
        final = dest / fname
        part = dest / (fname + ".part")
        with contextlib.suppress(OSError):
            if part.exists():
                part.unlink()
        try:
            if progress:
                with contextlib.suppress(Exception):
                    progress({"phase": "connecting", "url": url, "file": fname, "downloaded": 0,
                              "total": 0, "speed": 0.0, "percent": None, "eta": None})
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                try:
                    total = int(resp.headers.get("Content-Length") or 0)
                except Exception:
                    total = 0
                done = 0
                speed = 0.0
                t0 = time.time()
                win_t, win_b = t0, 0
                last_cb = t0
                with open(part, "wb") as fh:
                    while True:
                        if cancel_event.is_set():
                            raise DriverDownloadCancelled()
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        fh.write(chunk)
                        done += len(chunk)
                        now = time.time()
                        if now - last_cb >= 0.2:
                            # 约 1 秒滑动窗口的瞬时速度，再与上次做平滑
                            if now - win_t >= 1.0:
                                inst = (done - win_b) / max(1e-6, now - win_t)
                                speed = inst if speed <= 0 else (speed * 0.6 + inst * 0.4)
                                win_t, win_b = now, done
                            pct = (done * 100.0 / total) if total > 0 else None
                            eta = ((total - done) / speed) if (total > 0 and speed > 1) else None
                            if progress:
                                with contextlib.suppress(Exception):
                                    progress({"phase": "downloading", "url": url, "file": fname,
                                              "downloaded": done, "total": total, "speed": speed,
                                              "percent": pct, "eta": eta})
                            last_cb = now
                # 结束前补发一次进度（小文件不足 0.2 秒可能未触发节流回调）
                if done > 0:
                    elapsed = max(1e-6, time.time() - t0)
                    if speed <= 0:
                        speed = done / elapsed
                    pct = (done * 100.0 / total) if total > 0 else None
                    eta = ((total - done) / speed) if (total > 0 and speed > 1) else None
                    if progress:
                        with contextlib.suppress(Exception):
                            progress({"phase": "downloading", "url": url, "file": fname,
                                      "downloaded": done, "total": total, "speed": speed,
                                      "percent": pct, "eta": eta})
                if cancel_event.is_set():
                    raise DriverDownloadCancelled()
                size = part.stat().st_size
                if size < need:
                    raise RuntimeError(f"下载文件过小（{size} 字节，至少需要 {need} 字节）")
                with open(part, "rb") as fh:
                    magic = fh.read(2)
                if magic != b"MZ":
                    raise RuntimeError("下载内容不是有效的 Windows 可执行文件（缺少 MZ 头）")
                os.replace(part, final)
                if progress:
                    with contextlib.suppress(Exception):
                        progress({"phase": "done", "url": url, "file": fname, "downloaded": size,
                                  "total": size, "speed": speed, "percent": 100.0, "eta": 0.0})
                return final
        except DriverDownloadCancelled:
            with contextlib.suppress(OSError):
                if part.exists():
                    part.unlink()
            raise
        except Exception as exc:
            with contextlib.suppress(OSError):
                if part.exists():
                    part.unlink()
            errors.append(f"{url}\n    -> {type(exc).__name__}: {exc}")
            continue
    detail = "\n".join(errors)
    raise RuntimeError(
        "NVIDIA 官方驱动下载失败（已尝试全部镜像）：\n"
        + detail
        + f"\n\n若全部地址返回 403：多为网络 / 代理拦截，可改用浏览器打开官方地址手动下载，"
        + f"放到 {dest} 后重新打开工具。\n官方地址：{OFFICIAL_DRIVER_URL}"
    )


def find_driver_package(extra=None) -> Path | None:
    """在约定目录查找 NVIDIA 官方驱动安装包（不下载）。"""
    cands: list[Path] = []
    if extra:
        ep = Path(str(extra)).expanduser()
        if ep.is_file():
            if _driver_package_ok(ep):
                return ep
            return None
        cands.append(ep)
    dl_dir = None
    with contextlib.suppress(Exception):
        dl_dir = user_downloads_dir()
    if dl_dir is not None:
        cands.append(dl_dir)
    cands.extend([
        OC_DRIVER_DIR,
        OC_ROOT / "driver",
        OC_ROOT / "drivers",
        OC_INSTALL_DIR / "driver",
        WORK_DIR / "driver",
        Path(sys.executable).parent / "drivers",
        Path(sys.executable).parent / "data" / "drivers",
        resource_path("drivers"),
        resource_path("data/drivers"),
        Path.cwd() / "drivers",
        Path.cwd() / "data" / "drivers",
    ])
    seen = set()
    for d in cands:
        try:
            ds = str(d)
            if ds in seen or not d.is_dir():
                continue
            seen.add(ds)
            strict = False
            if dl_dir is not None:
                try:
                    strict = d.resolve() == dl_dir.resolve()
                except OSError:
                    strict = False
            for f in sorted(d.glob("*.exe")):
                low = f.name.lower()
                if strict:
                    # “下载”文件夹是公共目录：只认受支持的官方驱动（Win10/11 64bit DCH WHQL，621.40 及以上）
                    hit = is_supported_driver_filename(low)
                else:
                    hit = ("win10-win11-64bit" in low and "whql" in low) or is_supported_driver_filename(low)
                if hit and _driver_package_ok(f):
                    return f
        except OSError:
            continue
    return None


def _has_other_nvidia_display() -> bool:
    try:
        ps = (
            "$c = @(Get-PnpDevice -PresentOnly -Class Display -ErrorAction SilentlyContinue | "
            "Where-Object { $_.InstanceId -match '^PCI\\\\VEN_10DE&DEV_' -and $_.InstanceId -notmatch '&DEV_(1F0B|1F06|1F07)&' }).Count; "
            "Write-Output $c"
        )
        rc, out = _run_capture(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=30)
        return rc == 0 and out.strip().isdigit() and int(out.strip()) > 0
    except Exception:
        return False


def wait_for_device(dev: str, timeout: int = 150, log=None) -> dict | None:
    """等待切换后的 1F07/1F06 设备绑定官方驱动（名称含 RTX 2070 / RTX 2060 SUPER）。"""
    dev = dev.lower()
    deadline = time.time() + int(timeout)
    last_note = 0.0
    while True:
        live = live_cmp_device_map()
        for x in live:
            if x.get("dev") != dev or x.get("present") is False:
                continue
            if not x.get("started") or x.get("problem") not in (0, None) or not x.get("index"):
                continue
            desc = ""
            for k in _enum_display_class_keys():
                if k.get("index") == x["index"]:
                    desc = k.get("desc") or ""
                    break
            up = desc.upper()
            name_ok = ("RTX 2070" in up) if dev == "1f07" else (("RTX 2060 SUPER" in up) if dev == "1f06" else True)
            if name_ok:
                return {"dev": dev, "index": x["index"], "desc": desc, "instance": x.get("instance")}
        if time.time() >= deadline:
            return None
        if log is not None and time.time() - last_note > 20:
            last_note = time.time()
            _log(log, f"等待设备 {dev.upper()} 绑定官方驱动（nvlddmkm 运行 + 名称匹配）……")
        time.sleep(5)


def install_driver_silently(exe, target_dev: str = "", log=None) -> dict:
    """静默安装 NVIDIA 官方驱动：第 1 次 -s -noreboot；第 2 次在无其它 N 卡时 -s -clean -noreboot。"""
    p = Path(exe)
    if not _driver_package_ok(p):
        return {"ok": False, "reason": "驱动安装包不存在或校验失败（需要 >50 MB 的 NVIDIA .exe）", "codes": []}
    ids = [target_dev.lower()] if target_dev else ["1f07", "1f06"]
    other_nv = _has_other_nvidia_display()
    codes: list[int] = []
    for attempt in (1, 2):
        if attempt == 1:
            setup_args = ["-s", "-noreboot"]
            _log(log, "第 1 次尝试：-s -noreboot（不使用 -clean，保留其它 NVIDIA 驱动）")
        elif other_nv:
            setup_args = ["-s", "-noreboot"]
            _log(log, "检测到系统里还有其他 NVIDIA 显卡，跳过 -clean，再次尝试普通静默安装。", "warn")
        else:
            setup_args = ["-s", "-clean", "-noreboot"]
            _log(log, "第 2 次尝试：-s -clean -noreboot（清除现有 NVIDIA 驱动包，仅适用于本机无其它 NVIDIA 显卡）", "warn")
        code = -1
        try:
            _log(log, f"正在静默安装 NVIDIA 官方驱动（约 3-10 分钟，期间请不要关机）：{p.name} {' '.join(setup_args)}")
            proc = subprocess.run(
                [str(p), *setup_args],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1200,
                creationflags=CREATE_NO_WINDOW,
            )
            code = proc.returncode
        except subprocess.TimeoutExpired:
            code = -2
            _log(log, "NVIDIA 安装器超过 20 分钟未结束，已终止。", "warn")
        except Exception as exc:
            _log(log, f"NVIDIA 安装器启动失败：{exc}", "warn")
        codes.append(code)
        _log(log, f"NVIDIA 安装器第 {attempt} 次退出码：{code}")
        for did in ids:
            ready = wait_for_device(did, timeout=150, log=log)
            if ready:
                return {"ok": True, "codes": codes, "device": ready}
        if attempt < 2:
            _log(log, f"驱动安装第 {attempt} 次未生效（退出码 {code}），5 秒后重试……", "warn")
            time.sleep(5)
    return {"ok": False, "codes": codes, "reason": "NVIDIA 安装器退出码: " + ", ".join(str(c) for c in codes)}


def _resume_command() -> tuple[str, str]:
    if getattr(sys, "frozen", False):
        return sys.executable, "--resume"
    main_py = Path(__file__).resolve().with_name("main.py")
    return sys.executable, f'"{main_py}" --resume'


def register_resume_task(log=None) -> dict:
    """注册登录后自动续跑任务 “40HX OneClick Resume”（AtLogOn + 25 秒）。"""
    require_admin()
    script = vendor_dir() / "register_resume_task.ps1"
    if not script.is_file():
        raise RuntimeError(f"缺少续跑任务注册脚本：{script}")
    exe, arg = _resume_command()
    rc, text = _run_ps1(
        script,
        ["-Action", "Install", "-Exe", exe, "-Argument", arg,
         "-TaskName", OC_RESUME_TASK_NAME, "-DelaySeconds", "25"],
        timeout=90,
    )
    _emit_lines(text, log)
    if rc != 0 or "OK:" not in text:
        raise RuntimeError(f"续跑任务注册失败（退出码 {rc}）：{text.strip()}")
    info = _get_task_info(OC_RESUME_TASK_NAME)
    _log(log, f"已安排登录后自动续跑 / 校验（任务 “{OC_RESUME_TASK_NAME}”，登录后约 25 秒自动开始）。", "ok")
    return info


def unregister_resume_task(log=None) -> dict:
    script = vendor_dir() / "register_resume_task.ps1"
    if script.is_file():
        try:
            rc, text = _run_ps1(script, ["-Action", "Remove", "-TaskName", OC_RESUME_TASK_NAME], timeout=60)
            _emit_lines(text, log)
        except Exception:
            pass
    info = _get_task_info(OC_RESUME_TASK_NAME)
    if info.get("exists") is True:
        _unregister_task(OC_RESUME_TASK_NAME)
    removed = _get_task_info(OC_RESUME_TASK_NAME).get("exists") is False
    if removed:
        _log(log, f"已移除续跑任务 “{OC_RESUME_TASK_NAME}”。")
    return {"removed": removed}


def _nvidia_display_adapters() -> list[str]:
    """列出在位 NVIDIA 显示适配器（PCI VEN_10DE），用于清理旧驱动前的单卡安全检查。"""
    ps = (
        "$ErrorActionPreference='SilentlyContinue';"
        "Get-CimInstance Win32_VideoController | Where-Object { $_.PNPDeviceID -like 'PCI\\VEN_10DE*' } | "
        "ForEach-Object { $_.PNPDeviceID + '|' + $_.Name }"
    )
    rc, out = _run_capture(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=40
    )
    if rc != 0:
        return []
    return [ln.strip() for ln in (out or "").splitlines() if ln.strip()]


def _nvidia_driver_packages() -> list[dict]:
    """解析 pnputil /enum-drivers，返回 NVIDIA 显示类驱动包（oemNN.inf）。"""
    rc, out = _run_capture(["pnputil.exe", "/enum-drivers"], timeout=45)
    if rc != 0:
        return []
    pkgs: list[dict] = []
    for block in re.split(r"\r?\n\s*\r?\n", out or ""):
        m = re.search(r"oem\d+\.inf", block, re.IGNORECASE)
        if not m:
            continue
        if not re.search(r"nvidia", block, re.IGNORECASE):
            continue
        if not re.search(r"display|显示", block, re.IGNORECASE):
            continue
        pkgs.append({"inf": m.group(0), "raw": block})
    return pkgs


def clean_nvidia_driver_residue(log=None, force: bool = False) -> dict:
    """装官方驱动前清理旧 NVIDIA 显示驱动残留（保守策略：仅单张 NVIDIA 显示适配器时执行）。"""
    res: dict = {"ok": True, "skipped": False, "reason": "", "removed": [], "failed": []}
    try:
        adapters = _nvidia_display_adapters()
        if not adapters and not force:
            res.update(skipped=True, reason="未查询到在位 NVIDIA 显示适配器，跳过清理以免误删驱动")
            _log(log, "驱动清理：" + res["reason"], "warn")
            return res
        if len(adapters) > 1 and not force:
            res.update(
                skipped=True,
                reason=f"检测到 {len(adapters)} 个 NVIDIA 显示适配器（可能存在其它 N 卡），跳过清理以免影响其它显卡",
            )
            _log(log, "驱动清理：" + res["reason"], "warn")
            return res
        pkgs = _nvidia_driver_packages()
        if not pkgs:
            _log(log, "驱动清理：没有发现可清理的旧 NVIDIA 显示驱动包（oem*.inf），继续安装官方驱动。")
            return res
        for pkg in pkgs:
            inf = pkg["inf"]
            rc, out = _run_capture(
                ["pnputil.exe", "/delete-driver", inf, "/uninstall", "/force"], timeout=120
            )
            if rc == 0:
                res["removed"].append(inf)
                _log(log, f"驱动清理：已卸载旧驱动包 {inf}")
            else:
                tail = re.sub(r"\s+", " ", (out or "").strip())[:120]
                res["failed"].append(inf)
                _log(log, f"驱动清理：{inf} 未能卸载（退出码 {rc}，可能仍在使用）：{tail}", "warn")
        _log(
            log,
            f"驱动清理完成：成功 {len(res['removed'])} 个、失败 {len(res['failed'])} 个"
            "（随后由 NVIDIA 官方驱动安装程序覆盖安装，失败项不影响继续安装）",
            "ok" if not res["failed"] else "warn",
        )
    except Exception as exc:
        res.update(ok=False, reason=str(exc))
        _log(log, f"驱动清理异常（已忽略，继续安装驱动）：{exc}", "warn")
    return res


NVIDIA_UNINSTALL_SERVICES = (
    "NVDisplay.ContainerLocalSystem",
    "NvContainerLocalSystem",
    "NvTelemetryContainer",
    "nvlddmkm",
)


def parse_pnputil_drivers(text: str) -> list[dict]:
    """解析 pnputil /enum-drivers 输出（兼容中英文 Windows 标签）。"""
    out: list[dict] = []
    for block in re.split(r"\r?\n\s*\r?\n", text or ""):
        if not block.strip():
            continue

        def grab(*labels: str) -> str:
            for lab in labels:
                m = re.search(rf"(?im)^\s*{lab}\s*[:：]\s*(.+?)\s*$", block)
                if m:
                    return m.group(1).strip()
            return ""

        pub = grab("Published Name", "发布名称")
        if not pub:
            m = re.search(r"(?i)\boem\d+\.inf\b", block)
            pub = m.group(0) if m else ""
        if not pub:
            continue
        out.append({
            "inf": Path(pub).name,
            "original": grab("Original Name", "原始名称"),
            "provider": grab("Provider Name", "提供程序名称"),
            "class": grab("Class Name", "类名称"),
            "version": grab("Driver Version", "驱动程序版本"),
            "raw": block,
        })
    return out


def _all_nvidia_driver_packages(out: str | None = None) -> list[dict]:
    """DriverStore 里全部 NVIDIA 驱动包（显示 / 音频 / 虚拟 / 总线等，不限于显示类）。"""
    if out is None:
        rc, out = _run_capture(["pnputil.exe", "/enum-drivers"], timeout=45)
        if rc != 0:
            return []
    res: list[dict] = []
    for p in parse_pnputil_drivers(out or ""):
        blob = " ".join((p["provider"], p["original"], p["inf"], p["raw"])).lower()
        if "nvidia" in blob or re.search(r"\bnv[a-z0-9_]*\.inf\b", blob):
            res.append(p)
    return res


def _nvidia_display_class_keys() -> list[dict]:
    """枚举显示类键（0001/0002/0003…）中的 NVIDIA 项（含残留驱动记录 / 实验值）。"""
    result: list[dict] = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLASS_ROOT)
    except OSError:
        return result
    with root:
        idx = 0
        while True:
            try:
                name = winreg.EnumKey(root, idx)
                idx += 1
            except OSError:
                break
            if not re.fullmatch(r"\d{4}", name):
                continue
            try:
                with winreg.OpenKey(root, name) as sub:
                    def qv(n: str):
                        try:
                            return winreg.QueryValueEx(sub, n)[0]
                        except OSError:
                            return None

                    fields = {n: str(qv(n) or "") for n in (
                        "DriverDesc", "ProviderName", "MatchingDeviceId", "PNPDeviceID",
                        "InfPath", "InfSection", "DeviceID")}
                    # 只把本工具/40HX 专属的显示值当作兜底标记；AdapterType / EnableMsHybrid 等
                    # 普通 display 类键（含核显）也有，不能据此删键，否则会误删 Intel 核显类键
                    markers = [k for k in (
                        "RMPcieLinkSpeed", "vbios", "EnableGpuFirmware", "RmDisableGspLoad",
                        "CMP40HXDisplayBackupV1", "RMI2cValidatedPortMask") if qv(k) is not None]
            except OSError:
                continue
            blob = " ".join(fields.values()).lower()
            is_nv = (
                "nvidia" in blob
                or "ven_10de" in blob
                or bool(re.search(r"\bnv[a-z0-9_]*\.inf\b", blob))
                or bool(markers)
            )
            if is_nv:
                result.append({
                    "index": name,
                    "desc": fields["DriverDesc"],
                    "provider": fields["ProviderName"],
                    "markers": markers,
                })
    return result


def uninstall_nvidia_driver(log=None) -> dict:
    """彻底卸载 NVIDIA 显卡驱动（移植自第三方整合包的“显卡驱动卸载（加强版）”）。

    步骤：① 停止 NVIDIA 服务；② pnputil 枚举 DriverStore 中全部 NVIDIA 驱动包；
    ③ 逐个 /delete-driver /uninstall /force；④ 复检残留并再删；⑤ 删除 NVIDIA 显示类键残留
    （删除前导出 .reg 备份）；⑥ 清理 nvlddmkm 服务残留、NVIDIA 安装缓存，并重新扫描设备。
    不卸载 EFI / 启动项 / 任务；卸载后设备为无驱动状态，需要重启再运行“一键执行”装回官方驱动。
    """
    res: dict = {
        "ok": True, "error": "", "services": [], "packages": [], "removed": [], "failed": [],
        "left": [], "class_removed": [], "class_failed": [], "caches_removed": [],
        "backup_dir": "", "scan_rc": None,
    }
    try:
        _log(log, "开始彻底清理 NVIDIA 显卡驱动（驱动包 / 服务 / 残留类键 / 安装缓存）…")
        # ① 停止服务
        _log(log, "① 停止 NVIDIA 服务……")
        for svc in NVIDIA_UNINSTALL_SERVICES:
            rc, _out = _run_capture(["sc.exe", "stop", svc], timeout=30)
            res["services"].append({"name": svc, "rc": rc})
            _log(log, f"① 停止服务 {svc} → rc={rc}")
        # ② DriverStore 枚举
        pkgs = _all_nvidia_driver_packages()
        res["packages"] = pkgs
        desc = ", ".join(f"{p['inf']}({p['original'] or '?'})" for p in pkgs) or "(无)"
        _log(log, f"② DriverStore 发现 {len(pkgs)} 个 NVIDIA 驱动包：{desc}")
        # ③ 逐个删除
        first_removed = 0
        for pkg in pkgs:
            inf = pkg["inf"]
            rc, out = _run_capture(
                ["pnputil.exe", "/delete-driver", inf, "/uninstall", "/force"], timeout=180
            )
            tail = re.sub(r"\s+", " ", (out or "").strip())[:160]
            if rc == 0:
                res["removed"].append(inf)
                first_removed += 1
                _log(log, f"③ pnputil /delete-driver {inf} ({pkg['original'] or '?'}) → rc=0")
            else:
                res["failed"].append(inf)
                _log(log, f"③ pnputil /delete-driver {inf} ({pkg['original'] or '?'}) → rc={rc}：{tail}", "warn")
        # ④ 复检残留 → 再删
        left1 = _all_nvidia_driver_packages()
        second_removed = 0
        if left1:
            _log(log, f"④ 复检残留 {len(left1)} 个 → 再删 rc=…", "warn")
            for pkg in left1:
                inf = pkg["inf"]
                rc, out = _run_capture(
                    ["pnputil.exe", "/delete-driver", inf, "/uninstall", "/force"], timeout=180
                )
                if rc == 0:
                    res["removed"].append(inf)
                    second_removed += 1
                    _log(log, f"④ 再删 {inf} → rc=0")
                else:
                    tail = re.sub(r"\s+", " ", (out or "").strip())[:160]
                    if inf not in res["failed"]:
                        res["failed"].append(inf)
                    _log(log, f"④ 再删 {inf} → rc={rc}：{tail}", "warn")
        left2 = _all_nvidia_driver_packages()
        res["left"] = [p["inf"] for p in left2]
        _log(
            log,
            f"④ 复检：首轮删除 {first_removed} 个，二次删除 {second_removed} 个，仍残留 {len(left2)} 个"
            + ("：" + ", ".join(res["left"]) if res["left"] else ""),
            "warn" if res["left"] else "info",
        )
        # ⑤ 删除 NVIDIA 显示类键残留（先导出备份）
        keys = _nvidia_display_class_keys()
        if keys:
            try:
                bdir = BACKUP_DIR / f"driver-uninstall-{time.strftime('%Y%m%d-%H%M%S')}"
                bdir.mkdir(parents=True, exist_ok=True)
                res["backup_dir"] = str(bdir)
            except Exception:
                bdir = None
            for k in keys:
                idx = k["index"]
                if bdir is not None:
                    try:
                        _run_capture(
                            ["reg.exe", "export", f"HKLM\\{CLASS_ROOT}\\{idx}", str(bdir / f"class-{idx}.reg"), "/y"],
                            timeout=30,
                        )
                    except Exception:
                        pass
                rc, out = _run_capture(
                    ["reg.exe", "delete", f"HKLM\\{CLASS_ROOT}\\{idx}", "/f"], timeout=30
                )
                if rc == 0:
                    res["class_removed"].append(idx)
                else:
                    res["class_failed"].append(idx)
                    tail = re.sub(r"\s+", " ", (out or "").strip())[:120]
                    _log(log, f"⑤ 类键 {idx} 删除失败：rc={rc} {tail}", "warn")
            _log(
                log,
                f"⑤ 已删除 NVIDIA 显示类键残留 {len(res['class_removed'])} 个"
                + (f"（{', '.join(res['class_removed'])}）" if res["class_removed"] else "")
                + (f"；失败 {len(res['class_failed'])} 个" if res["class_failed"] else ""),
                "ok" if not res["class_failed"] else "warn",
            )
        else:
            _log(log, "⑤ 未发现 NVIDIA 显示类键残留")
        # ⑥ 清理旧 nvlddmkm 服务、安装缓存、重新扫描设备
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\nvlddmkm"):
                pass
            rc, _out = _run_capture(["sc.exe", "delete", "nvlddmkm"], timeout=30)
            _log(log, f"⑥ 旧 nvlddmkm 服务残留 → sc delete rc={rc}")
        except OSError:
            pass
        caches = [
            Path(os.environ.get("ProgramData") or r"C:\ProgramData") / "NVIDIA Corporation" / "Downloader",
            Path(os.environ.get("ProgramData") or r"C:\ProgramData") / "NVIDIA Corporation" / "Installer2",
            Path("C:/NVIDIA"),
        ]
        for d in caches:
            if d.exists():
                try:
                    shutil.rmtree(d)
                    res["caches_removed"].append(str(d))
                    _log(log, f"⑥ 已删除缓存目录 {d}")
                except Exception as exc:
                    _log(log, f"⑥ 删除 {d} 异常：{exc}", "warn")
        if res["caches_removed"]:
            _log(log, f"⑥ 已删除缓存目录 {len(res['caches_removed'])} 个")
        else:
            _log(log, "⑥ 未发现 NVIDIA 安装缓存目录")
        rc, _out = _run_capture(["pnputil.exe", "/scan-devices"], timeout=60)
        res["scan_rc"] = rc
        _log(log, f"重新扫描设备（pnputil /scan-devices）→ rc={rc}")
        _log(
            log,
            f"✔ 完成：驱动包已删 {len(res['removed'])} 个（复检残留 {len(res['left'])} 个），"
            f"显示类键已清 {len(res['class_removed'])} 个。",
            "ok" if not res["left"] and not res["class_failed"] else "warn",
        )
        _log(log, "设备现在应为「3D 视频控制器」/无驱动状态（分辨率可能临时变化、屏幕可能黑一下，属正常）。")
        _log(log, "请重启电脑后，再运行“一键执行”（它会重装官方驱动并重写 2070 / DP / Gen3 全部解锁键）。")
    except Exception as exc:
        res["ok"] = False
        res["error"] = f"{type(exc).__name__}: {exc}"
        _log(log, f"驱动卸载异常：{exc}", "err")
    res["summary"] = (
        f"驱动包已删 {len(res['removed'])} 个（复检残留 {len(res['left'])} 个），"
        f"显示类键已清 {len(res['class_removed'])} 个"
    )
    return res


def _unregister_task(name: str) -> bool:
    rc, _ = _run_capture(["schtasks.exe", "/delete", "/tn", name, "/f"], timeout=25)
    return rc == 0


ONE_CLICK_DEFAULTS = {
    "route": "B",
    "stripe_fix": True,
    "resume": True,
    "guard": True,
    "enable_rebar": False,
    "driver_exe": "",
    "auto_reboot": False,
    "pcie_mode": "gen3",      # gen3（默认）| gen2（仅 Gen2：-gen2-only，移除 RMPcieLinkSpeed=0x5）
    "display_gsp": False,     # True：V19 启用 GSP（-display-enable-swap-gsp，仅 1F07/1F06）
    "display_dpplus": False,  # True：J1 DP++（被动 DP→HDMI 转接线：-display-enable-dpplus[-gsp]）
    "audio_unlock": False,    # True：解锁音频输出（刷入自编译音频版 FULL EFI + AUDIO.CFG=1；每次开机在解锁 EFI 内写一次易失寄存器，需重启生效）
    "vbios_dump": "",         # 可选：原始 VBIOS 文件（原 ROM / 整卡 dump），自动生成 V19
    "sm_unlock": True,        # True：官方 EFI，+2 SM 解锁开启（36 SM）；False：自编译 EFI + SM.CFG=0，保持 34 SM
    "clean_driver": True,     # 方案 A 装官方驱动前：若仅单张 NVIDIA 显卡，清理旧驱动残留（pnputil）
}


def _norm_opts(opts: dict | None = None) -> dict:
    out = dict(ONE_CLICK_DEFAULTS)
    if isinstance(opts, dict):
        for k, v in opts.items():
            if k in out:
                out[k] = v
    out["route"] = str(out.get("route") or "B").upper()
    if out["route"] not in ("A", "B"):
        out["route"] = "B"
    out["stripe_fix"] = bool(out.get("stripe_fix", True))
    out["resume"] = bool(out.get("resume", True))
    out["guard"] = bool(out.get("guard", True))
    out["enable_rebar"] = bool(out.get("enable_rebar", False))
    pm = str(out.get("pcie_mode") or "gen3").lower()
    out["pcie_mode"] = "gen2" if pm in ("gen2", "gen2-only", "2", "g2") else "gen3"
    out["display_gsp"] = bool(out.get("display_gsp", False))
    out["display_dpplus"] = bool(out.get("display_dpplus", False))
    out["audio_unlock"] = bool(out.get("audio_unlock", False))
    out["vbios_dump"] = str(out.get("vbios_dump") or "").strip()
    out["sm_unlock"] = bool(out.get("sm_unlock", True))
    out["clean_driver"] = bool(out.get("clean_driver", True))
    return out


def _official_path_text(rel: str) -> str:
    return str(OC_INSTALL_DIR / rel)


def oneclick_plan_commands(opts: dict | None = None) -> list[str]:
    """返回一键流程将调用/写入的步骤命令（供 dry-run 展示，不含实际执行）。"""
    o = _norm_opts(opts)
    sm_on = bool(o["sm_unlock"])
    audio_on = bool(o["audio_unlock"])
    efi_kind = efi_kind_for_mode(sm_on)
    efi_path = _official_path_text("data/files/40HXUNLK.EFI")
    exe = _official_path_text("bin/40HXInstaller.exe") + ("" if efi_kind == "v330" else f' -efi "{efi_path}"')
    v19 = _official_path_text("data/v19/cmp40hx_v19.bin")
    route = o["route"]
    gen2 = o["pcie_mode"] == "gen2"
    gsp = bool(o["display_gsp"]) and route == "A"
    dpplus = bool(o["display_dpplus"])
    dump = o["vbios_dump"]
    pcie_cmd = (
        f"{exe} -gen3-disable -silent          # v3.3.0：不再使用 RMPcieLinkSpeed / Gen3 登录任务，清理旧 PCIe 设置"
        + ("；如需一次性仅 Gen2 请求：" + _official_path_text("bin/40HXInstaller.exe") + " -gen2-only" if gen2 else "")
    )
    v19_src = (f"（由原始 VBIOS 自动生成 V19：{dump}）" if dump else "（内置 V19）")
    if gsp and dpplus:
        disp_a = f"{exe} -display-enable-dpplus-gsp \"{v19}\" -silent   # J1 DP++ + GSP 开（仅 1F07/1F06：EnableGpuFirmware=1、移除 RmDisableGspLoad）{v19_src}"
    elif dpplus:
        disp_a = f"{exe} -display-enable-dpplus \"{v19}\" -silent   # J1 DP++ 镜像 + 16 显示键 + 备份 + DISPLAY.CFG（被动 DP→HDMI 转接线，GSP 关）{v19_src}"
    elif gsp:
        disp_a = f"{exe} -display-enable-swap-gsp \"{v19}\" -silent   # V19 + GSP 开（EnableGpuFirmware=1、移除 RmDisableGspLoad）{v19_src}"
    elif route == "A":
        disp_a = f"{exe} -display-enable-swap \"{v19}\" -silent   # V19 + 16 显示键 + 备份 + DISPLAY.CFG（GSP 关）{v19_src}"
    else:
        disp_a = f"{exe} -display-enable \"{v19}\" -silent   # V19 + 16 显示键 + 备份 CMP40HXDisplayBackupV1 + DISPLAY.CFG=V1=1（GSP 关）{v19_src}"
    if audio_on:
        efi_comment = (
            f"部署{'自编译' if not sm_on else '官方'} v3.3.0 FULL EFI（SM.CFG={1 if sm_on else 0}）+ AUDIO.CFG=1（内置 HDA 音频）"
            f"并注册 40HX Unlock"
        )
    elif sm_on:
        efi_comment = "部署官方 v3.3.0 FULL EFI（40HXUNLK.EFI + bootx64.efi）+ SM.CFG=1（开启 +2 SM）+ AUDIO.CFG=0 并注册 40HX Unlock"
    else:
        efi_comment = (
            f"部署自编译 v3.3.0 FULL EFI（SM 解锁可切换：-efi \"{efi_path}\"）+ SM.CFG=0（保持 34 SM）+ AUDIO.CFG=0 并注册 40HX Unlock"
        )
    cmds = [
        f"{exe} -y -silent -lang zh            # {efi_comment}",
        pcie_cmd,
        f"{exe} -display-disable -silent        # 先复位已有官方显示配置/旧版残留（Undo 恒频补丁后）",
        (f"{exe} -devid-swap -silent             # DEVID.CFG=1（36 SM→1F07 RTX 2070 / 34 SM→1F06 RTX 2060 SUPER）"
         if route == "A" else
         f"{exe} -nodevid-swap -silent            # DEVID.CFG=0（保持原生 1F0B）"),
        ("（显示解锁延后：首次重启装好官方驱动后由续跑执行 " + disp_a.split("   #")[0] + "）"
         if route == "A" else disp_a),
    ]
    if route == "A":
        if o["clean_driver"]:
            cmds.append("（可选）装官方驱动前清理旧 NVIDIA 驱动残留：pnputil /enum-drivers → /delete-driver <oemNN.inf> /uninstall /force"
                        "（仅单张 NVIDIA 显示适配器时执行；多 N 卡自动跳过）")
        cmds.append("NVIDIA驱动安装包.exe -s -noreboot（需要时第 2 次 -s -clean -noreboot；若当前 1F07/1F06 无官方驱动则立即执行，否则重启后由续跑执行）")
    if o["stripe_fix"]:
        cmds.append("注册表 vbios（V19 / J1 DP++ 镜像）就地改 12 字节 PS[0]/PS[3] 显存 7001 + 重算 ROM[3] 校验和 → "
                    + ("45b1069f…（J1 DP++）" if dpplus else "3f943584…"))
    else:
        cmds.append("（未勾选显存恒频修复：保留原版 V19，高刷时可能出现局部白条纹）")
    cmds.extend([
        "ESP \\EFI\\40HX\\REBAR.CFG = CMP40HX_REBAR_V1=0（实验性 ReBAR 关闭）" + ("；旧版 GEN3.CFG 删除" ),
        "电源：保存快照 (.pow + /q) → 切回安装前原方案 · ASPM=0 · 睡眠从不 · 快速启动关 · powercfg /h off",
        "注册表：HiberbootEnabled=0 · 清理旧版 RMPcieLinkSpeed=0x5 与 Gen3 登录任务（v3.3.0 不再使用）",
        "任务：40HX OneClick Resume（登录后 25 秒续跑）；v3.3.0 不注册 Gen3 登录任务"
        + ("（仅 Gen2 可手动运行 -gen2-only；自动调速用 RTX 2070 软件 VBIOS 配置）" if gen2 else "（自动调速用 RTX 2070 软件 VBIOS 配置，或手动 -gen3）"),
        ("bcdedit /set {fwbootmgr} displayorder <40HX Unlock GUID> /addfirst"
         + ("（音频由 AUDIO.CFG=1 控制；同时清理旧版 “40HX HDA” 独立启动项）" if audio_on else "")),
        f"{exe} -display-status",
        "校验：verify_all（预检 + 重启后完整校验）；失败自动回滚",
    ])
    return cmds


def oneclick_plan(opts: dict | None = None) -> list[str]:
    """一键流程的人类可读计划（供确认弹窗 / dry-run 使用）。"""
    o = _norm_opts(opts)
    route = o["route"]
    gen2 = o["pcie_mode"] == "gen2"
    sm_on = bool(o["sm_unlock"])
    audio_on = bool(o["audio_unlock"])
    if audio_on:
        efi_plan = (
            "部署" + ("官方" if sm_on else "自编译（SM 可切换）") + " v3.3.0 FULL EFI（内置 HDA 音频与 NOLOG）到 "
            "\\EFI\\40HX\\40HXUNLK.EFI 与 \\EFI\\Boot\\bootx64.efi，写 SM.CFG=" + ("1" if sm_on else "0")
            + "、AUDIO.CFG=1（每次开机在解锁 EFI 内完成音频暴露与资源分配），清理旧版 “40HX HDA” 独立启动项，"
            "注册 “40HX Unlock” 启动项并设为第一启动项"
        )
    elif sm_on:
        efi_plan = (
            "部署上游官方 v3.3.0 FULL EFI（算力/RT/Gen3 + ASUS 显示解锁 + +2 SM + 内置音频/NOLOG）到 "
            "\\EFI\\40HX\\40HXUNLK.EFI 与 \\EFI\\Boot\\bootx64.efi，写 SM.CFG=1、AUDIO.CFG=0，注册 “40HX Unlock” 启动项并设为第一启动项"
        )
    else:
        efi_plan = (
            "部署自编译 v3.3.0 FULL EFI（基于上游源码，仅新增 SM.CFG 运行时开关；非上游官方发布）到 \\EFI\\40HX\\40HXUNLK.EFI 与 "
            "\\EFI\\Boot\\bootx64.efi，写 SM.CFG=0（跳过 TPC 解锁，保持 34 SM / 2176 CUDA；DEVID 自动 → 1F06 RTX 2060 SUPER）、AUDIO.CFG=0，"
            "注册 “40HX Unlock” 启动项并设为第一启动项"
        )
    plan = [
        "备份电源设置快照（.pow + /q + 睡眠/ASPM/快速启动/休眠原值）；失败自动回滚（EFI/注册表/策略/电源，不恢复显卡驱动）",
        f"复制 v3.3.0 运行文件到 {OC_INSTALL_DIR}（之后可删除或移动本工具；EFI："
        + ("官方原版" if sm_on else "自编译 SM 可切换版") + "）",
        efi_plan,
        "写入 REBAR.CFG=0（实验性 ReBAR 关闭）；清理旧版 RMPcieLinkSpeed=0x5 与 Gen3 登录任务（-gen3-disable；v3.3.0 自动 PCIe 调速由 RTX 2070 软件 VBIOS 配置提供，也可手动 -gen3 / -gen2-only）",
    ]
    if o["vbios_dump"]:
        plan.append(f"原始 VBIOS 自动生成 V19：{o['vbios_dump']}（SHA256 校验后由官方安装器写入）")
    disp_dpplus = bool(o["display_dpplus"])
    disp_gsp_eff = bool(o["display_gsp"]) and route == "A"
    if o["display_gsp"] and route == "A":
        if disp_dpplus:
            plan.append("V19 启用 GSP + J1 DP++（仅 1F07/1F06）：官方 -display-enable-dpplus-gsp（J1 DP++ 镜像 + EnableGpuFirmware=1 并移除 RmDisableGspLoad）")
        else:
            plan.append("V19 启用 GSP（仅 1F07/1F06）：官方 -display-enable-swap-gsp（EnableGpuFirmware=1 并移除 RmDisableGspLoad）")
    elif o["display_gsp"]:
        plan.append("已勾选“V19 启用 GSP”但当前是方案 B（原生 1F0B）：GSP 不生效，仅保留所选标准 V19 / J1 DP++ 显示配置")
    if disp_dpplus:
        plan.append(
            "J1 DP++（被动 DP→HDMI 转接线）：官方 -display-enable-dpplus" + ("-gsp" if disp_gsp_eff else "")
            + "（仅 J1 接被动式 DP→HDMI 转接线/转接头；原生 DP 显示器、有源转换器或 J5 不要勾；"
              "上游对 1F06 与 0.04 版 ROM 的物理输出仍待验证）"
        )
    disp_a_name = (
        ("-display-enable-dpplus-gsp" if disp_gsp_eff else "-display-enable-dpplus") if disp_dpplus
        else ("-display-enable-swap-gsp" if disp_gsp_eff else "-display-enable-swap")
    )
    if audio_on:
        plan.append(
            "音频输出（HDA 暴露，实验性）：v3.3.0 FULL EFI 内置音频步骤（AUDIO.CFG=1，无需独立启动项）；每次开机在 "
            "“40HX Unlock” 内：复核门槛 → 写一次易失寄存器 0x8A15C=0x4000000F → 完成解锁 → 给 10DE:10F9 音频设备分配资源 "
            "→ 启动 Windows（不改 VBIOS / 熔丝）"
        )
    if route == "A":
        plan += [
            "启用 DEVID 自动切换（DEVID.CFG=1：36 SM→RTX 2070 / 34 SM→RTX 2060 SUPER）",
            "准备 NVIDIA 官方驱动安装包（621.40 / 621.47）：启动时可选择自动下载到系统“下载”文件夹（"
            + str(driver_download_dir()) + "），也可手动放入该目录或 " + driver_dir_hint(),
            f"调用官方显示解锁：重启后设备变为 1F07/1F06 并装好官方驱动时，由续跑调用 {disp_a_name}"
            f"（{'J1 DP++ 镜像' if disp_dpplus else 'V19'} + 16 显示键 + 备份 + DISPLAY.CFG）",
            (
                "重启后自动静默安装官方驱动（安装前如仅单张 NVIDIA 卡，先清理旧 NVIDIA 驱动残留；-s -noreboot；必要时 -s -clean -noreboot）"
                " → 写注册表 → 官方显示解锁 → 再次重启 → 最终校验"
                if o["clean_driver"] else
                "重启后自动静默安装官方驱动（-s -noreboot；必要时 -s -clean -noreboot）→ 写注册表 → 官方显示解锁 → 再次重启 → 最终校验"
            ),
            "注意：显卡驱动不在自动回滚范围内（回滚只还原 EFI/注册表/任务/电源；驱动需手动重装）",
        ]
    else:
        plan += [
            f"保持原生 1F0B（DEVID.CFG=0），调用官方 {'-display-enable-dpplus' if disp_dpplus else '-display-enable'} "
            f"写入 {'J1 DP++ 镜像' if disp_dpplus else 'V19'} vbios + 16 显示键 + 恢复备份 + DISPLAY.CFG",
        ]
    if o["stripe_fix"]:
        plan.append("高刷闪屏修复：对 V19 vbios 打显存恒频补丁（12 字节 + ROM[3] 校验和，P 状态切换不再触发显存跳频白条纹）")
    plan += [
        "电源保护：切回安装前电源方案、关闭 PCIe ASPM、睡眠设为“从不”、关闭快速启动与休眠",
        "清理旧版残留任务/Run 键/旧 GEN3.CFG 与旧版自建 EFI 启动项（v3.3.0 不注册 Gen3 登录任务）",
        "重启前预检；需要时重启，登录后由 “40HX OneClick Resume” 自动续跑并做完整校验（v3.3.0：PCIe 自动调速需 RTX 2070 软件 VBIOS 配置或手动请求）",
    ]
    return plan


def _current_boot_unlocked(route: str) -> bool:
    log = None
    try:
        with _esp_mounted(None) as letter:
            log = _latest_efi_log(letter)
    except Exception:
        return False
    if not log:
        return False
    bt = _boot_time_epoch()
    if bt and log["mtime"] < bt - 120:
        return False
    if not (log["result_ok"] and log["fuse_full"] and log["version"] in ("3.2.0", "3.2.1", "3.3.0") and log["gates"] == 7
            and log["display_ready"] and log["display_ran"] and log["gpu_tls"] and log["port_tls"]):
        return False
    if route == "A":
        if not log["devid_swap"] or not log["display_swap"]:
            return False
        if log["sm"] == 36 and (log["devid"] != "1f07" or log["display_devid"] != "1f07"):
            return False
        if log["sm"] == 34 and (log["devid"] != "1f06" or log["display_devid"] != "1f06"):
            return False
        if log["sm"] < 34:
            return False
    else:
        if log["devid_swap"] or log["devid"] != "1f0b" or log["display_swap"] or log["display_devid"] != "1f0b":
            return False
        if log["sm"] < 34:
            return False
    # v3.3.0：不再要求 Gen3 登录任务 / gen3_status.txt（自动调速由 RTX 2070 软件 VBIOS 提供，或手动请求）
    return True


def _official_driver_bound(dev_id: str | None = None) -> dict | None:
    """当前是否已有设备绑定官方驱动（1F07→RTX 2070 / 1F06→RTX 2060 SUPER）。"""
    for x in live_cmp_device_map():
        if x.get("dev") not in ("1f07", "1f06"):
            continue
        if dev_id and x["dev"] != dev_id.lower():
            continue
        if x.get("present") is False or not x.get("started") or x.get("problem") not in (0, None) or not x.get("index"):
            continue
        desc = ""
        for k in _enum_display_class_keys():
            if k.get("index") == x["index"]:
                desc = k.get("desc") or ""
                break
        up = desc.upper()
        if (x["dev"] == "1f07" and "RTX 2070" in up) or (x["dev"] == "1f06" and "RTX 2060 SUPER" in up):
            return {"dev": x["dev"], "index": x["index"], "desc": desc, "instance": x.get("instance")}
    return None


def _cleanup_legacy_tasks(log=None) -> None:
    for name in ("40HXGen2", "40HX PCIe Gen2 Bring-up", "40HXGen2Retry", "40HXGspEnsure"):
        if _get_task_info(name).get("exists") is True:
            if _unregister_task(name):
                _log(log, f"已清理旧版残留任务：{name}")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
            with contextlib.suppress(OSError):
                winreg.DeleteValue(k, "40HXGen2")
                _log(log, "已清理旧版 Run 键：40HXGen2")
    except OSError:
        pass


def oneclick_run(opts: dict | None = None, log=None) -> dict:
    """一键安装 / 修复主流程（v3.2.1 官方栈；失败自动回滚）。

    本次安装的完整日志会同步写入桌面（40HX安装日志-YYYYMMDD-HHMMSS.log，初始阶段与
    重启后续跑共用同一个文件）。
    """
    require_admin()
    o = _norm_opts(opts)
    route = o["route"]
    if install_log_path() is None:
        begin_install_log()
    install_log_append(f"一键安装开始：方案 {route}；选项 {json.dumps(o, ensure_ascii=False)}")
    env = detect_env()
    gpus = env.get("live_cmp") or []
    if not gpus:
        raise RuntimeError(
            "未检测到 CMP 40HX（PCI 10DE:1F0B / 1F06 / 1F07）。请确认：显卡插好、BIOS 开启 Above 4G Decoding、没有被禁用；"
            "若刚重装系统请先安装显卡驱动。"
        )
    devs = set(env.get("cmp_devids_present") or []) or {g["dev"] for g in gpus}
    if route == "B":
        if any(d in ("1f07", "1f06") for d in devs):
            raise RuntimeError(
                "当前显卡已经是 DEVID 切换后的 1F07/1F06（NVIDIA 官方驱动状态），不能直接使用方案 B。"
                "请改用方案 A；若确实要回到方案 B，请先执行“恢复原生 1F0B”并完全关机重启，回到 1F0B + 魔改驱动后再选 B。"
            )
        if not env.get("cmp_display_keys"):
            raise RuntimeError(
                "方案 B 需要先装好支持 1F0B 的显示驱动（如 RainCandy 魔改驱动）。当前 1F0B 还没有绑定驱动；"
                "请改用方案 A（官方驱动），或先安装魔改驱动后重试。"
            )
    else:
        bound_now = _official_driver_bound()
        if bound_now is None:
            drv = find_driver_package(o.get("driver_exe") or None)
            if drv is None:
                raise RuntimeError("方案 A 需要 NVIDIA 官方驱动安装包（Win10/11 64bit DCH WHQL，621.40 及以上）。\n" + driver_manual_hint())
            o["driver_exe"] = str(drv)
    with _global_lock(0) as ok:
        if not ok:
            raise RuntimeError("另一个一键操作（安装/修复、续跑、校验或回滚）正在运行，请等待它结束后再试。")
        return _oneclick_inner(o, env, log)


def _oneclick_inner(o: dict, env: dict, log=None) -> dict:
    route = o["route"]
    key = _pick_cmp_key(env)
    state = {
        "version": APP_VERSION, "route": route, "phase": "installing", "stage": "pre-reboot",
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "driver_exe": o.get("driver_exe") or "", "stripe_fix": bool(o["stripe_fix"]),
        "pcie_mode": o["pcie_mode"], "display_gsp": bool(o["display_gsp"]),
        "display_dpplus": bool(o["display_dpplus"]),
        "audio_unlock": bool(o["audio_unlock"]),
        "vbios_dump": o.get("vbios_dump") or "",
        "sm_unlock": bool(o["sm_unlock"]), "clean_driver": bool(o["clean_driver"]),
        "install_log": str(install_log_path() or ""),
        "needs_reboot": False, "last_error": "",
    }
    snap = None
    display_deferred = False
    display_changed = False
    try:
        state_save(state)
        exe = install_runtime_copy(log=log, sm_unlock=o["sm_unlock"], audio_unlock=o["audio_unlock"])
        snap = snapshot_power(log=log)
        device_snapshot = {
            "key_index": key["index"] if key else None,
            "rm_link_present": key is not None and key.get("rm_link") is not None,
            "rm_link": key.get("rm_link") if key else None,
            "all_links": [
                {"index": k["index"], "dev": k.get("dev"), "rm_link": k.get("rm_link"),
                 "rm_link_present": k.get("rm_link") is not None}
                for k in (env.get("cmp_display_keys") or []) if k.get("cmp")
            ],
            "hiberboot": _reg_query(POWER_KEY, "HiberbootEnabled"),
        }
        state["device_snapshot"] = device_snapshot
        state_save(state)

        # 1) 部署 v3.2.1 FULL EFI（官方 v3.2.1 或自编译 SM 可切换版，并写 SM.CFG）+ 40HX Unlock 启动项
        deploy_efi(None, log=log, sm_unlock=o["sm_unlock"], audio_unlock=o["audio_unlock"])

        # 2) PCIe（v3.3.0）：不再写 RMPcieLinkSpeed / 注册 Gen3 登录任务（自动调速由 RTX 2070 软件 VBIOS 提供）；
        #    写策略文件并清理旧版遗留任务 / 0x5 注册表值
        write_esp_policy_files(True, bool(o["enable_rebar"]), None, log=log)
        cleanup_legacy_pcie(log=log)

        # 3) 复位显示策略 → 切换 DEVID
        reset = reset_display_policy(log=None, installer_exe=exe)
        for n in reset["notes"]:
            _log(log, n)
        if not reset["ok"]:
            raise RuntimeError(
                "无法复位现有显示策略（官方备份残留: " + (",".join(reset["managed_left"]) or "无")
                + f"；DISPLAY.CFG 仍启用={reset['cfg_blocking']}）。请先运行“回滚全部改动”。"
            )
        dev_action = "-devid-swap" if route == "A" else "-nodevid-swap"
        _run_official_ok([dev_action, "-silent"], f"官方 {dev_action}", installer_exe=exe, deploy=False, timeout=180, log=log)
        with _esp_mounted(log) as letter:
            p = Path(f"{letter}:{ESP_DEVID_CFG}")
            d_raw = p.read_bytes() if p.is_file() else None
        want_d = DEVID_CFG_ENABLE if route == "A" else DEVID_CFG_DISABLE
        if d_raw != want_d:
            raise RuntimeError("DEVID.CFG 未生效（官方 " + dev_action + " 写入后回读不符）。")
        _log(log, "DEVID.CFG=1（36 SM→1F07 RTX 2070 / 34 SM→1F06 RTX 2060 SUPER）" if route == "A"
             else "DEVID.CFG=0（保持原生 1F0B）", "ok")

        # 4) 方案 A：当前已是 1F07/1F06 但没有官方驱动 → 立即静默安装
        devs_now = devs_present(env)
        official_bound_now = _official_driver_bound()
        primary_dev = next((d for d in ("1f07", "1f06", "1f0b") if d in devs_now), "1f0b")
        needs_driver_now = route == "A" and official_bound_now is None and any(
            d in ("1f07", "1f06") for d in devs_now)
        if needs_driver_now:
            drv = Path(o["driver_exe"])
            _log(log, f"当前设备已是切换后的 {primary_dev.upper()} 但尚未绑定官方驱动，开始静默安装：{drv.name}")
            notice = popup_notice(
                "请不要关闭电脑",
                "屏幕可能闪烁或黑屏数次，属正常现象。\n"
                "请勿关机、勿重启、勿断电，也不要强制结束本程序；安装完成后会自动继续下一步。",
                icon="warn",
                progress=0,
                step="正在自动安装 NVIDIA 官方显卡驱动（约 3–10 分钟）",
            )
            try:
                if o.get("clean_driver", True):
                    clean_nvidia_driver_residue(log=log)
                res = install_driver_silently(drv, target_dev=primary_dev, log=log)
            finally:
                if notice is not None:
                    notice.close()
            if not res.get("ok"):
                raise RuntimeError("NVIDIA 官方驱动静默安装失败：" + str(res.get("reason"))
                + "。可尝试用 DDU 清理旧驱动后重跑，或改用方案 B。")
            _log(log, f"官方驱动已生效：{res['device']['desc']}（{res['device']['dev'].upper()}，Class 键 {res['device']['index']}）", "ok")
            official_bound_now = _official_driver_bound()

        # 5) 官方显示解锁（当前目标可用则立即写入，否则延后到重启后续跑）
        target_dev = None
        if route == "B":
            target_dev = "1f0b" if "1f0b" in devs_now else None
        else:
            if official_bound_now is not None:
                target_dev = official_bound_now["dev"]
        if target_dev:
            # 每次尝试前先复位（上次可能已写入部分配置，官方要求先 -display-disable）
            reset2 = reset_display_policy(log=None, installer_exe=exe)
            if not reset2["ok"]:
                raise RuntimeError("复位显示策略失败，无法重新启用官方显示配置。")
            use_gsp = bool(o["display_gsp"]) and target_dev != "1f0b"
            use_dpplus = bool(o["display_dpplus"])
            en = display_enable(dev_id=target_dev, log=log, installer_exe=exe,
                                gsp=use_gsp, dpplus=use_dpplus, dump_path=(o["vbios_dump"] or None))
            if not o["stripe_fix"]:
                undo_stripe_fix(log=log)
                _log(log, "未勾选显存恒频修复：保留原版 V19 / J1 DP++ 镜像（高刷时可能出现局部白条纹）。", "warn")
            display_changed = True
            action_txt = en["action"]
            _log(log, f"官方 {action_txt} 已启用：{'J1 DP++ ' if use_dpplus else ''}V19 vbios（GSP {'开' if use_gsp else '关'}，"
                      f"J1 DP++ {'开' if use_dpplus else '关'}）+ 16 显示键 + 备份 CMP40HXDisplayBackupV1 + DISPLAY.CFG 已写入 Class 键 {en['key_index']} 并回读一致。", "ok")
        else:
            display_deferred = True
            defer_act = ("-display-enable-dpplus-gsp" if (o["display_gsp"] and o["display_dpplus"])
                         else ("-display-enable-dpplus" if o["display_dpplus"] else "-display-enable-swap"))
            _log(log, f"当前设备尚未切换到目标 ID / 未绑定官方驱动：显示解锁将在重启装好驱动后由官方 {defer_act} 自动写入（重启后自动续跑）。", "warn")

        # 6) 电源保护 / 旧版清理 / 启动项置顶
        apply_protective_power(snap, log=log)
        _cleanup_legacy_tasks(log=log)
        remove_legacy_efi_entries(log=log)
        be = unlock_boot_entry()
        if not be["present"]:
            raise RuntimeError("写入后找不到 “40HX Unlock” 固件启动项。")
        if o["audio_unlock"]:
            _log(log, "音频输出：已并入自编译音频版 FULL EFI（AUDIO.CFG=1；开机在 “40HX Unlock” 内完成音频暴露与资源分配，无需独立启动项）。", "ok")
        else:
            _log(log, "音频输出未启用（AUDIO.CFG=0）。")
        order = boot_display_order()
        u_first = bool(order) and order[0].lower() == be["guid"].lower()
        if not u_first:
            if not set_boot_entry_first(be["guid"]):
                raise RuntimeError(
                    "无法把 “40HX Unlock” 设为第一固件启动项（可能被 BIOS / 安全策略锁定）。"
                    "请进 BIOS 把 40HX Unlock 设为第一启动项，或在启动菜单手动选择它。"
                )
            _log(log, "已把 40HX Unlock 设为第一固件启动项（开机自动解锁，无需手动选单）。", "ok")
        else:
            _log(log, "40HX Unlock 已是第一固件启动项。")

        # 7) 重启前预检
        pre = verify_all(route=route, pre_reboot=True, log=log, do_check=False,
                         audio_unlock=bool(o["audio_unlock"]))
        warn_fails = [x for x in pre["failures"]]
        if warn_fails:
            detail = "；".join(f"{x['title']}：{x['detail']}" for x in warn_fails[:4])
            raise RuntimeError(f"重启前预检未通过（{len(warn_fails)} 项）：{detail}")
        _log(log, f"重启前预检通过（{pre['counts']['ok']} 项通过，{pre['counts']['warn']} 项提醒）", "ok")

        # 8) 是否真的需要重启
        target_after = _verify_target(route, detect_env())
        dev_ready = target_after is not None
        if route == "A":
            dev_ready = dev_ready and (_official_driver_bound(target_after["dev"]) is not None)
        boot_unlocked = _current_boot_unlocked(route)
        needs_reboot = (not (pre["passed"] and dev_ready and not display_deferred and boot_unlocked)) or display_changed
        stage = "final"
        if route == "A":
            devs_now = devs_present(detect_env())
            if "1f0b" in devs_now or official_bound_now is None:
                stage = "driver"
            elif display_deferred:
                stage = "driver"
        state.update({
            "phase": "awaiting-reboot" if needs_reboot else "completed",
            "stage": stage if needs_reboot else "done",
            "needs_reboot": bool(needs_reboot),
            "resume_task_registered": False,
        })
        if needs_reboot:
            state["stage_set_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            if o["resume"]:
                try:
                    register_resume_task(log=log)
                    state["resume_task_registered"] = True
                except Exception as exc:
                    _log(log, f"自动续跑任务注册失败（重启登录后请手动运行校验 / 修复）：{exc}", "warn")
        else:
            state["stage"] = "done"
            if o["resume"]:
                unregister_resume_task(log=log)
        state_save(state)
        return {
            "ok": True, "route": route, "needs_reboot": bool(needs_reboot), "stage": state["stage"],
            "deferred": display_deferred, "installer": str(exe), "state": state,
            "result": pre, "display_enabled": not display_deferred,
        }
    except Exception as exc:
        _log(log, f"一键流程失败：{exc}", "err")
        rb = _auto_rollback(state, log=log)
        state["last_error"] = str(exc)
        state_save(state)
        msg = str(exc)
        if rb.get("ok"):
            msg += "\n已自动回滚：ESP EFI/CFG、注册表受管值、计划任务、启动顺序、电源设置已恢复（显卡驱动不在回滚范围）。"
        else:
            msg += "\n自动回滚部分失败：" + "；".join(rb.get("errors") or []) + f"\n备份快照保留在：{POWER_SNAP_DIR}"
        raise RuntimeError(msg)


def devs_present(env: dict) -> list[str]:
    out: list[str] = []
    for item in (env.get("live_cmp") or []):
        if item.get("present") is not False and item.get("dev") not in out:
            out.append(item.get("dev"))
    return out


def _auto_rollback(state: dict, log=None) -> dict:
    """失败时自动回滚：显示配置 → DEVID → 电源 → RMPcieLinkSpeed → 任务 → 启动项状态。"""
    errors: list[str] = []
    notes: list[str] = []
    try:
        unregister_resume_task(log=None)
    except Exception:
        pass
    try:
        res = reset_display_policy(log=None, installer_exe=None)
        notes.extend(res.get("notes") or [])
        if not res.get("ok"):
            notes.append("显示策略复位未完全成功（可重启后运行“回滚全部改动”）")
    except Exception as exc:
        errors.append(f"还原官方显示配置失败：{exc}")
    try:
        exe = bundled_installer_path()
        if exe is not None:
            _run_official(["-nodevid-swap", "-silent"], installer_exe=exe, deploy=False, timeout=120, log=None)
    except Exception as exc:
        errors.append(f"写回 DEVID.CFG=0 失败：{exc}")
    try:
        # 自动回滚后恢复默认行为：SM 解锁开启（SM.CFG=1），避免停留在 34 SM 模式
        with _esp_mounted(None) as letter:
            p_sm = Path(f"{letter}:{ESP_SM_CFG}")
            if p_sm.is_file() and p_sm.read_bytes() != SM_CFG_ENABLE:
                p_sm.write_bytes(SM_CFG_ENABLE)
    except Exception as exc:
        errors.append(f"写回 SM.CFG=1 失败：{exc}")
    try:
        if POWER_SNAP_FILE.is_file():
            rp = restore_power(log=None)
            errors.extend(rp.get("errors") or [])
    except Exception as exc:
        errors.append(f"还原电源失败：{exc}")
    snap = state.get("device_snapshot") or {}
    try:
        for item in snap.get("all_links") or []:
            idx = item.get("index")
            if not idx:
                continue
            kp = f"{CLASS_ROOT}\\{idx}"
            if item.get("rm_link_present") and item.get("rm_link") is not None:
                _set_reg_dword(kp, "RMPcieLinkSpeed", int(item["rm_link"]))
            else:
                _delete_reg_value(kp, "RMPcieLinkSpeed")
    except Exception as exc:
        errors.append(f"还原 RMPcieLinkSpeed 失败：{exc}")
    hb = snap.get("hiberboot")
    try:
        if hb is not None:
            _set_reg_dword(POWER_KEY, "HiberbootEnabled", int(hb))
    except Exception as exc:
        errors.append(f"还原 HiberbootEnabled 失败：{exc}")
    try:
        if audio_boot_state().get("slots"):
            remove_audio_boot_entries(log=None)
            notes.append("已移除旧版独立音频启动项")
        with _esp_mounted(None) as letter:
            p_a = Path(f"{letter}:{ESP_AUDIO_CFG}")
            if p_a.is_file() and p_a.read_bytes() != AUDIO_CFG_DISABLE:
                p_a.write_bytes(AUDIO_CFG_DISABLE)
                notes.append("已写回 AUDIO.CFG=0（关闭音频输出）")
        be_rb = unlock_boot_entry()
        if be_rb["present"]:
            rb_order = boot_display_order()
            if not rb_order or rb_order[0].lower() != be_rb["guid"].lower():
                set_boot_entry_first(be_rb["guid"])
    except Exception as exc:
        errors.append(f"还原音频策略 / 启动项失败：{exc}")
    for n in notes:
        _log(log, n, "warn")
    for e in errors:
        _log(log, e, "err")
    if not errors:
        _log(log, "已自动回滚：显示配置 / DEVID.CFG / 电源 / RMPcieLinkSpeed / 续跑任务。", "ok")
    return {"ok": not errors, "errors": errors, "notes": notes}


def _resume_reboot_pending(state: dict) -> bool:
    """阶段写入 stage_set_at 之后是否还没真正重启（本次开机早于写入时间）。"""
    ts = state.get("stage_set_at")
    if not ts:
        return False
    try:
        t = time.mktime(time.strptime(str(ts), "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return False
    bt = _boot_time_epoch()
    return bool(bt and bt < t - 120)


def _write_result_report(title: str, lines: list[str]) -> None:
    try:
        OC_ONE_DIR.mkdir(parents=True, exist_ok=True)
        OC_RESULT_FILE.write_text("\n".join([title] + lines), encoding="utf-8")
    except OSError:
        pass


def oneclick_resume(log=None, opts: dict | None = None) -> dict:
    """登录后续跑：等待 Gen3 → 完整校验；方案 A 首次切换后装官方驱动 + 官方显示解锁 + 再次重启。"""
    require_admin()
    o = _norm_opts(opts)
    state = state_load()
    if not state or state.get("phase") != "awaiting-reboot":
        if state and state.get("phase") == "completed":
            _log(log, "40HX 一键安装已完成，无需再次续跑。", "ok")
        else:
            _log(log, "没有待续跑任务（state.phase != awaiting-reboot），退出。")
        return {"ok": True, "skipped": True}
    route = str(state.get("route") or "B").upper()
    stage = str(state.get("stage") or "final")
    lp = str(state.get("install_log") or "")
    if lp:
        set_install_log(lp, resume=True)
    else:
        p_new = begin_install_log()
        state["install_log"] = str(p_new)
        state_save(state)
    install_log_append(f"续跑开始：方案 {route} · 阶段 {stage}（重启后自动续跑）")
    _log(log, f"续跑开始：方案 {route} · 阶段 {stage} · 状态文件 {OC_STATE_FILE}")

    with _global_lock(90000) as ok:
        if not ok:
            _log(log, "另一个一键操作正在进行，本次暂不续跑；续跑任务保留，下次登录会自动重试。", "warn")
            return {"ok": True, "skipped": True, "reason": "busy"}
        if _resume_reboot_pending(state):
            _log(log, f"阶段 {stage} 的写入时间晚于本次开机时间：还没有真正重启（注销 / 重新登录不算）。", "warn")
            _log(log, "已保留续跑任务：请完全重启电脑并让电脑走 40HX Unlock（已设为第一启动项），登录后会自动继续。")
            try:
                register_resume_task(log=log)
            except Exception:
                pass
            shutdown_restart(15, notice=(
                "当前还没有真正重启（注销 / 重新登录不算）。\n"
                "15 秒后电脑将自动重启；重启登录后会自动继续安装 / 校验。\n\n"
                "请不要关闭电脑，也不要断电。\n（如需取消重启：管理员命令行执行 shutdown /a）"
            ))
            _log(log, "15 秒后自动重启（如需取消：管理员命令行 shutdown /a）。", "warn")
            return {"ok": True, "reboot": True, "stage": stage}

        if route == "B" or stage in ("final", "reboot2"):
            return _resume_final(state, route, log)
        if route == "A" and stage == "driver":
            return _resume_driver(state, log)
        return _fail_resume(state, f"未知的续跑阶段：{stage}", "重新运行“一键安装 / 修复”。", log)


def _wait_gen3_reached(max_seconds: int = 240, log=None, target: int = 3) -> bool:
    target = 2 if int(target or 3) == 2 else 3
    goal = "Gen2" if target == 2 else "Gen3"
    deadline = time.time() + max_seconds
    last = 0.0
    while True:
        gs = _gen3_status_fresh()
        if _gen3_target_met(gs, target):
            return True
        if log is not None and time.time() - last > 20:
            last = time.time()
            txt = re.sub(r"\s+", " ", (gs.get("text") or "").strip()) or ("等待状态文件……" if not gs.get("exists") else "尚未成功")
            _log(log, f"等待 PCIe {goal} 自动重试…… " + txt)
        if time.time() >= deadline:
            return False
        time.sleep(5)


def _resume_final(state: dict, route: str, log=None) -> dict:
    _log(log, "续跑：开始完整校验（v3.3.0 不再等待 Gen3 登录任务；PCIe 自动调速由 RTX 2070 软件 VBIOS 提供）……")
    res = verify_all(route=route, pre_reboot=False, log=log,
                     audio_unlock=state.get("audio_unlock") if "audio_unlock" in state else None)
    state["phase"] = "completed" if res["passed"] else "failed"
    state["stage"] = "done"
    state["needs_reboot"] = False
    state["last_error"] = "" if res["passed"] else f"校验未通过 {res['counts']['fail']} 项"
    state_save(state)
    unregister_resume_task(log=log)
    _write_result_report(f"40HX 一键安装结果  {time.strftime('%Y-%m-%d %H:%M:%S')}  v{APP_VERSION}", res["lines"])
    if res["passed"]:
        _log(log, "40HX 一键安装 / 修复完成，校验通过！" + (f"（{res['counts']['warn']} 条提醒）" if res["counts"]["warn"] else ""), "ok")
        if any(x["id"] == "display" and x["level"] != "ok" for x in res["items"]):
            _log(log, "主屏还没亮？把主屏 DP 线插到 40HX 的 J1 口（不是 DVI/HDMI 口）后重启即可。", "warn")
    else:
        _log(log, f"校验未通过（{res['counts']['fail']} 项失败）。请按建议处理；多数情况重新运行“一键安装 / 修复”即可。", "err")
    lp = install_log_path()
    if lp:
        _log(log, f"本次安装日志已保存到桌面：{lp}")
    # 第二次重启进入桌面后：弹窗逐项显示各部分是否修改成功（不阻塞校验逻辑；失败也不影响结果）
    try:
        popup_result_report(res, log=log)
    except Exception as exc:
        _log(log, f"安装结果弹窗显示失败（不影响校验结果）：{exc}", "warn")
    return {"ok": res["passed"], "stage": "final", "result": res, "state": state}


def _fail_resume(state: dict, message: str, advice: str, log=None,
                 popup: bool = False, popup_title: str = "显卡驱动自动安装失败",
                 popup_heading: str | None = None) -> dict:
    _log(log, "续跑失败：" + message, "err")
    if advice:
        _log(log, "处理建议：" + advice)
    state["phase"] = "failed"
    state["last_error"] = message
    state_save(state)
    unregister_resume_task(log=log)
    _write_result_report(f"40HX 一键安装续跑失败  {time.strftime('%Y-%m-%d %H:%M:%S')}", [
        "失败原因：" + message,
        ("处理建议：" + advice) if advice else "",
        f"电源/环境快照：{POWER_SNAP_DIR}",
        "修复后可重新运行“一键安装 / 修复”（幂等）；如需退回安装前状态，运行“回滚全部改动”。",
    ])
    if popup:
        try:
            kwargs = {}
            if popup_heading:
                kwargs["heading"] = popup_heading
            popup_resume_failure(message, advice, log=log, title=popup_title, **kwargs)
        except Exception as exc:
            _log(log, f"失败提醒弹窗显示失败（不影响日志记录）：{exc}", "warn")
    return {"ok": False, "error": message, "advice": advice, "state": state}


def _resume_driver(state: dict, log=None) -> dict:
    # 第二阶段置顶提示：流动动画进度条 + 当前步骤（不显示百分比数字，避免长耗时被误认为卡住）。
    # daemon=False：让 --resume 进程在弹窗自动关闭（或系统重启）前保持存活，否则后台进程退出后弹窗会消失。
    notice = popup_notice(
        "请不要关闭电脑",
        "安装驱动约需 3–10 分钟，期间屏幕可能闪烁或黑屏数次，属正常现象。\n"
        "请勿关机、勿重启、勿断电，也不要强制结束本程序。",
        icon="warn",
        progress=0,
        step="步骤 1 / 4 · 正在检查切换后的新设备（1F07 / 1F06）",
        daemon=False,
    )
    keep_notice = False

    def _upd(percent, step: str, text: str | None = None) -> None:
        if notice is not None:
            try:
                notice.set_progress(percent, step=step, text=text)
            except Exception:
                pass

    def _fail(message: str, advice: str):
        """第二次重启安装驱动阶段失败：先关掉进度弹窗，再弹“失败提醒”弹窗。"""
        if notice is not None:
            try:
                notice.close()
                # 等待旧弹窗线程退出后再开新弹窗，避免两个 tkinter root 同时跨线程存在。
                th = getattr(notice, "_thread", None)
                if th is not None and th.is_alive():
                    th.join(timeout=1.5)
            except Exception:
                pass
        return _fail_resume(state, message, advice, log, popup=True,
                            popup_title="显卡驱动自动安装失败")

    try:
        _log(log, "识别 DEVID 切换后的新设备（1F07 / 1F06）……")
        dev = None
        deadline = time.time() + 90
        wait_i = 0
        while True:
            for x in live_cmp_device_map():
                if x.get("dev") in ("1f07", "1f06") and x.get("present") is not False:
                    dev = x
                    break
            if dev is not None or time.time() >= deadline:
                break
            wait_i += 1
            _upd(None,
                 "步骤 1 / 4 · 正在检查切换后的新设备（等待就绪，最多约 90 秒）",
                 "请不要关闭电脑，也不要断电。")
            time.sleep(5)
        if dev is None:
            cur = sorted({x.get("dev") for x in live_cmp_device_map() if x.get("present") is not False})
            attempt = int(state.get("resume_attempts") or 0) + 1
            state["resume_attempts"] = attempt
            if attempt < 3:
                state_save(state)
                try:
                    register_resume_task(log=log)
                except Exception:
                    pass
                _log(log, f"DEVID 切换尚未生效（当前设备：{','.join(cur) or '未检测到'}；第 {attempt}/3 次等待）。", "warn")
                _log(log, "常见原因：本次开机没有走 40HX Unlock，或还没有真正重启 / 完全关机。已保留登录后续跑任务："
                          "请完全关机（不是重启）后再开机走 40HX Unlock；下次登录会自动继续（最多尝试 3 次）。", "warn")
                return {"ok": True, "wait_again": True, "attempt": attempt, "state": state}
            return _fail(f"DEVID 切换未生效（已等待 {attempt} 次）：当前设备仍为 {','.join(cur) or '未检测到'}，而不是 1F07/1F06。",
                         "请完全关机（不是重启）再开机，启动时让电脑走 40HX Unlock（已设为第一启动项）。若仍无效，重新运行“一键安装 / 修复”。")
        dev_id = dev["dev"]
        _log(log, f"检测到切换后的设备：{dev_id.upper()}（状态 {dev.get('status') or '?'}）", "ok")
        _upd(None,
             f"步骤 2 / 4 · 正在准备 NVIDIA 官方显卡驱动（已识别 {dev_id.upper()}）",
             "请不要关闭电脑，也不要断电。")
        official = _official_driver_bound(dev_id)
        if official is None:
            _log(log, "安装 NVIDIA 官方驱动（方案 A 依赖）……", "warn")
            _log(log, "注意：驱动更换 / 安装不在自动回滚范围内；如安装失败需要手动重装驱动。", "warn")
            drv = find_driver_package(state.get("driver_exe") or None)
            if drv is None:
                return _fail("缺少 NVIDIA 官方驱动安装包，无法继续安装驱动。", driver_manual_hint())
            _log(log, f"使用驱动安装包：{drv}")
            _upd(None,
                 "步骤 2 / 4 · 正在自动安装 NVIDIA 官方显卡驱动",
                 "安装约需 3–10 分钟，屏幕可能闪烁或黑屏数次，属正常现象。\n"
                 "请勿关机、勿重启、勿断电，也不要强制结束本程序。")
            try:
                if state.get("clean_driver", True):
                    clean_nvidia_driver_residue(log=log)
                res = install_driver_silently(drv, target_dev=dev_id, log=log)
            except Exception as exc:
                _log(log, f"NVIDIA 官方驱动静默安装异常：{type(exc).__name__}: {exc}", "err")
                return _fail(f"NVIDIA 官方驱动静默安装异常：{type(exc).__name__}: {exc}",
                             "可能是旧魔改驱动残留、安装包异常或系统待重启：请重启电脑后再运行“一键执行”；"
                             "仍失败请用 DDU 清理 NVIDIA 驱动后重跑，或改用方案 B。")
            if not res.get("ok"):
                return _fail("NVIDIA 官方驱动静默安装失败（" + str(res.get("reason")) + "）。",
                             "可能是旧魔改驱动残留或待重启：请重启一次后再运行“一键安装 / 修复”；"
                             "仍失败请用 DDU 清理 NVIDIA 驱动后重跑，或改用方案 B。")
            official = res["device"]
            _log(log, f"官方驱动安装成功：{official['desc']}（Class 键 {official['index']}）", "ok")
        else:
            _log(log, f"官方驱动已就绪：{official['desc']}（Class 键 {official['index']}）", "ok")

        _upd(None,
             "步骤 3 / 4 · 正在写入显示解锁配置（V19 + 显示键 + DISPLAY.CFG）",
             "请不要关闭电脑，也不要断电。")
        env = detect_env()
        exe = install_runtime_copy(log=log, sm_unlock=bool(state.get("sm_unlock", True)),
                                   audio_unlock=bool(state.get("audio_unlock", False)))
        sm_on = bool(state.get("sm_unlock", True))
        _log(log, "本次续跑 EFI 模式：" + (
            "官方 v3.3.0 FULL（+2 SM 解锁开启）" if sm_on else "自编译 v3.3.0 FULL（SM.CFG=0：保持 34 SM）"))
        cleanup_legacy_pcie(log=log)

        _upd(None,
             "步骤 3 / 4 · 正在写入显示解锁配置（V19 + 显示键 + DISPLAY.CFG）",
             "请不要关闭电脑，也不要断电。")
        reset = reset_display_policy(log=None, installer_exe=exe)
        for n in reset["notes"]:
            _log(log, n)
        if not reset["ok"]:
            return _fail("无法复位现有显示策略（官方备份残留或 DISPLAY.CFG 仍启用）。",
                         "重新运行“一键安装 / 修复”自动修复，或手动执行 40HXInstaller.exe -display-disable。")
        target = _verify_target("A", detect_env())
        if target is None:
            return _fail("驱动装好后仍找不到已绑定驱动的 1F07/1F06 目标设备。", "重新运行“一键安装 / 修复”。")
        use_gsp = bool(state.get("display_gsp"))
        use_dpplus = bool(state.get("display_dpplus"))
        en = display_enable(dev_id=target["dev"], log=log, installer_exe=exe,
                            gsp=use_gsp, dpplus=use_dpplus, dump_path=(state.get("vbios_dump") or None))
        if not state.get("stripe_fix", True):
            undo_stripe_fix(log=log)
            _log(log, "本次安装未勾选显存恒频修复：保留原版 V19 / J1 DP++ 镜像。", "warn")
        act = en["action"]
        _log(log, f"官方 {act} 已启用：{'J1 DP++ ' if use_dpplus else ''}V19（GSP {'开' if use_gsp else '关'}，"
                  f"J1 DP++ {'开' if use_dpplus else '关'}）+ 16 显示键 + 备份 CMP40HXDisplayBackupV1 + "
                  f"DISPLAY.CFG=CMP40HX_DISPLAY_V2={target['dev'].upper()} 并回读一致（Class 键 {en['key_index']}）。", "ok")
        with _esp_mounted(log) as letter:
            g3 = Path(f"{letter}:{ESP_GEN3_CFG}")
            if g3.is_file():
                g3.unlink()
        be = unlock_boot_entry()
        if be["present"]:
            with contextlib.suppress(Exception):
                remove_audio_boot_entries(log=log)
            order = boot_display_order()
            if not order or order[0].lower() != be["guid"].lower():
                set_boot_entry_first(be["guid"])
        apply_protective_power(log=log)
        _upd(None,
             "步骤 3 / 4 · 正在做重启前预检",
             "请不要关闭电脑，也不要断电。")
        pre = verify_all(route="A", pre_reboot=True, log=log, do_check=False,
                         audio_unlock=bool(state.get("audio_unlock")) if "audio_unlock" in state else None)
        if pre["failures"]:
            why = "；".join(f"{x['title']}：{x['detail']}" for x in pre["failures"][:3])
            return _fail("驱动装好后的预检未通过：" + why, "重新运行“一键安装 / 修复”自动修复。")
        state.update({
            "stage": "reboot2", "phase": "awaiting-reboot",
            "stage_set_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "needs_reboot": True, "resume_attempts": 0,
        })
        state_save(state)
        try:
            register_resume_task(log=log)
        except Exception as exc:
            _log(log, f"续跑任务注册失败（重启登录后请手动运行校验）：{exc}", "warn")
        _log(log, "官方驱动与官方显示解锁已全部写入，预检通过；需要再重启一次，让 EFI 解锁与显示输出完全生效。", "warn")
        _log(log, "重启时同样走 40HX Unlock（已设为第一启动项）；登录后会自动做最终校验（约 15-60 秒）。"
                  "重启后请把主屏 DP 线插到 40HX 的 J1 口（不是 DVI/HDMI 口）。")
        restart_step = "步骤 4 / 4 · 即将进行第 2 次重启（15 秒后自动重启）"
        restart_txt = (
            "重启登录后约 15–60 秒会自动做最终校验，并在桌面弹窗逐项显示各部分是否修改成功。\n"
            "请不要关闭电脑，也不要断电。\n（如需取消重启：管理员命令行执行 shutdown /a）"
        )
        if notice is not None:
            keep_notice = True
            notice.set_progress(100, text=restart_txt, step=restart_step)
            notice.set_close_after(18)
            shutdown_restart(15, notice=None)
        else:
            shutdown_restart(15, notice=restart_step + "\n" + restart_txt)
        _log(log, "15 秒后自动重启（如需取消：管理员命令行 shutdown /a）。", "warn")
        return {"ok": True, "reboot": True, "stage": "reboot2", "result": pre, "state": state}
    except Exception as exc:
        _log(log, f"续跑驱动阶段异常：{type(exc).__name__}: {exc}", "err")
        return _fail(f"续跑驱动阶段异常：{type(exc).__name__}: {exc}",
                     "请重新运行“一键安装 / 修复”；若仍失败请查看桌面安装日志，"
                     "或用 DDU 清理 NVIDIA 驱动后重装。")
    finally:
        if notice is not None and not keep_notice:
            try:
                notice.close()
            except Exception:
                pass


# --------------------------------------------------------------------------- #
# 只读预演（dry-run）：不写注册表 / ESP / 电源 / 任务 / 状态文件
# --------------------------------------------------------------------------- #
def dry_run(log=None, opts: dict | None = None) -> dict:
    """严格只读的一键预演：返回将执行的命令、计划与检查项；不修改系统。"""
    o = _norm_opts(opts)
    route = o["route"]
    items: list[dict] = []

    def add(item_id, title, level, detail):
        items.append({"id": item_id, "title": title, "level": level, "detail": detail})
        lv = {"ok": "ok", "warn": "warn", "fail": "err", "skip": "info"}.get(level, "info")
        _log(log, f"[预演] {title}：{detail}", lv)

    admin = is_admin()
    add("admin", "管理员权限", "ok" if admin else "warn",
        "已以管理员身份运行（将可执行安装）" if admin else "当前非管理员：预演仅做只读检测（实际安装需要管理员）")
    if o["sm_unlock"]:
        add("sm_unlock", "SM 解锁（+2 SM）", "ok",
            "开启：部署官方 v3.3.0 FULL EFI + SM.CFG=1（健康卡 36 SM / 2304 CUDA；DEVID 自动 → 1F07 RTX 2070）")
    else:
        sm_ok = bundled_efi_path("v330_sm") is not None
        add("sm_unlock", "SM 解锁（+2 SM）", "ok" if sm_ok else "fail",
            ("关闭：部署自编译 v3.3.0 FULL EFI（非上游官方发布）+ SM.CFG=0，跳过 TPC 解锁保持 34 SM / 2176 CUDA"
             "（DEVID 自动 → 1F06 RTX 2060 SUPER）") if sm_ok else
            "关闭需要内置自编译 v3.3.0 FULL EFI，但该文件缺失或哈希不符；请重新获取完整程序或改用开启")
    if o["clean_driver"]:
        add("clean_driver", "装驱动前清理旧驱动残留", "ok" if o["route"] == "A" else "skip",
            "方案 A 安装官方驱动前：仅单张 NVIDIA 显示适配器时用 pnputil 卸载旧 NVIDIA 显示驱动包并清残留；多 N 卡自动跳过"
            if o["route"] == "A" else "仅方案 A 涉及安装官方驱动，当前方案 B 跳过")
    env = detect_env()
    gpus = env.get("live_cmp") or []
    if not gpus:
        add("device", "CMP 40HX 设备", "fail", "未检测到 CMP 40HX（10DE:1F0B / 1F06 / 1F07）")
    else:
        devs = ",".join(sorted({g["dev"] for g in gpus}))
        add("device", "CMP 40HX 设备", "ok", f"在位设备 ID：{devs}；候选显示类键 {len(env.get('cmp_display_keys') or [])} 个")
    sm_want = bool(o["sm_unlock"])
    audio_want = bool(o["audio_unlock"])
    sm_meta = efi_meta_for_mode(sm_want)
    miss = [m["file"] for m in (BUNDLED_INSTALLERS["v330"], BUNDLED_CHECK, BUNDLED_UNINSTALLER,
                                sm_meta, BUNDLED_V19) if _verify_bundled(m) is None]
    if miss:
        add("assets", "内置 v3.3.0 文件", "fail", "缺失或哈希不符：" + "、".join(miss))
    else:
        efi_name = "官方 FULL EFI" if sm_want else "自编译 SM 可切换 FULL EFI"
        add("assets", "内置 v3.3.0 文件", "ok",
            "安装器 / 检查器 / 卸载器 / " + efi_name + " / V19 哈希全部匹配")
    if audio_want:
        a_ok = bool(sm_want) and (bundled_efi_path("v330") is not None) or ((not sm_want) and bundled_efi_path("v330_sm") is not None)
        add("audio", "音频输出（HDA 暴露）", "ok" if a_ok else "fail",
            ("将写 AUDIO.CFG=1（v3.3.0 FULL EFI 内置音频，无需独立 EFI；并入 “40HX Unlock” 主启动项；每次开机：音频暴露 → "
             "解锁 → 给 10DE:10F9 分配资源 → Windows；清理旧版 “40HX HDA” 独立启动项）")
            if a_ok else "内置 v3.3.0 FULL EFI 缺失或哈希不符")
    inst = bundled_installer_path()
    if inst is None:
        add("installer", "v3.3.0 官方安装器", "fail", "内置安装器不可用")
    else:
        info = detect_installer_kind(inst)
        add("installer", "v3.3.0 官方安装器", "ok" if info.get("kind") == "v3.3.0" else "fail",
            f"{info.get('kind')}：{info.get('note')}；SHA256={info.get('sha256', '')[:16]}…")
    v19 = bundled_v19_path()
    add("v19", "V19 原版镜像", "ok" if v19 is not None else "fail",
        "SHA256 校验通过（写入时由官方 -display-enable 使用）" if v19 is not None else "缺失或哈希不符")
    # 显示状态
    key = _pick_cmp_key(env)
    if key:
        raw = _reg_query_binary(f"{CLASS_ROOT}\\{key['index']}", "vbios")
        vb = vbios_state(raw)
        bk = display_backup_info(key["index"])
        if vb["patched"]:
            st = "已启用，vbios 为显存恒频修复版（若本次仍启用会先 -display-disable 再重新写入）"
        elif vb["original"]:
            st = "已启用，vbios 为原版 V19（未打恒频补丁）"
        elif vb["present"]:
            st = f"已有非 V19 vbios（{vb['length']} B），将被官方配置替换"
        else:
            st = "尚未启用官方显示配置"
        add("display", "显示配置状态", "ok", f"显示类键 {key['index']}（dev_{key.get('dev')}）：{st}；官方恢复备份={'有' if bk['present'] else '无'}")
    # 驱动要求
    if route == "A":
        bound = _official_driver_bound()
        if bound is not None:
            add("driver", "NVIDIA 官方驱动", "ok", f"已生效：{bound['desc']}（{bound['dev'].upper()}）")
        else:
            drv = find_driver_package(o.get("driver_exe") or None)
            if drv is not None:
                add("driver", "NVIDIA 官方驱动安装包", "ok", f"已就绪：{drv}")
            else:
                add("driver", "NVIDIA 官方驱动安装包", "fail",
                    "本地未找到（不会自动下载）。" + driver_manual_hint().replace("\n", " "))
    else:
        if env.get("cmp_display_keys"):
            add("driver", "方案 B 现有驱动", "ok", "使用当前已安装的 1F0B 驱动（如 RainCandy 魔改驱动），无需下载")
        else:
            add("driver", "方案 B 现有驱动", "fail", "当前 1F0B 未绑定显示驱动：请先安装魔改驱动，或改用方案 A")
        if any(d in ("1f07", "1f06") for d in (env.get("cmp_devids_present") or env.get("cmp_devids") or [])):
            add("route", "方案 B 可行性", "fail", "设备已是 1F07/1F06（官方驱动状态），不能直接选方案 B")
    # 电源
    pw = get_power_settings()
    add("power", "电源当前状态", "ok" if (pw.get("hiberboot") == 0 and (pw.get("standby_ac") in (0, None))) else "warn",
        f"方案={pw.get('active_name') or pw.get('active_guid') or '?'}；睡眠 AC/DC={pw.get('standby_ac')}/{pw.get('standby_dc')}；"
        f"ASPM={pw.get('aspm_ac')}/{pw.get('aspm_dc')}；快速启动={pw.get('hiberboot')}；休眠={pw.get('hibernate')}")
    # ESP 只读（管理员尝试挂载；非管理员跳过）
    if admin:
        try:
            with _esp_mounted(log) as letter:
                e_a = Path(f"{letter}:{ESP_EFI_PATH}")
                cur_sha = hashlib.sha256(e_a.read_bytes()).hexdigest() if e_a.is_file() else ""
                exp_kind = efi_kind_for_mode(sm_want)
                exp_path = bundled_efi_path(exp_kind)
                exp_sha = validate_efi_file(exp_path)["sha256"] if exp_path else ""
                exp_label = {"v330": "官方 v3.3.0 FULL", "v330_sm": "自编译 SM 可切换 v3.3.0 FULL"}.get(exp_kind, exp_kind)
                if not cur_sha:
                    efi_txt = "未部署"
                elif cur_sha == exp_sha and exp_sha:
                    efi_txt = "已是本次将部署的 " + exp_label + f"（{cur_sha[:12]}…）"
                else:
                    efi_txt = f"当前为其他 EFI（{cur_sha[:12]}…），安装时会替换为 " + exp_label
                add("efi", "ESP 当前 EFI", "ok" if cur_sha == exp_sha and exp_sha else "warn", f"{ESP_EFI_PATH} {efi_txt}")
                smp = Path(f"{letter}:{ESP_SM_CFG}")
                sm_st = parse_sm_cfg(smp.read_bytes() if smp.is_file() else None)
                add("sm_cfg", "ESP SM.CFG", "ok",
                    f"当前：{sm_st}（安装时将写入 {('1（开启 +2 SM）' if sm_want else '0（保持 34 SM）')}）")
                acp = Path(f"{letter}:{ESP_AUDIO_CFG}")
                a_st = parse_audio_cfg(acp.read_bytes() if acp.is_file() else None)
                add("audio_cfg", "ESP AUDIO.CFG", "ok",
                    f"当前：{a_st}（安装时将写入 {'1（启用音频输出）' if audio_want else '0（关闭音频）'}）")
                dp = Path(f"{letter}:{ESP_DISPLAY_CFG}")
                st = display_cfg_state(dp.read_bytes() if dp.is_file() else None)
                add("display_cfg", "ESP DISPLAY.CFG", "ok", f"当前：{st['state']}（{st['text'] or '缺失'}）")
                gp = Path(f"{letter}:{ESP_GEN3_CFG}")
                if gp.is_file():
                    add("legacy_gen3", "旧版 GEN3.CFG", "warn", "ESP 上残留旧版 GEN3.CFG（v3.3.0 不使用，安装时会删除）")
                np_ = Path(f"{letter}:{ESP_NOLOG_CFG}")
                add("nolog_cfg", "ESP NOLOG.CFG", "ok",
                    f"当前：{parse_nolog_cfg(np_.read_bytes() if np_.is_file() else None)}（=1 禁用 EFI 磁盘日志，可在“常用调优”写）")
        except Exception as exc:
            add("efi", "ESP 状态", "warn", f"无法挂载 ESP 读取（{exc}）")
    else:
        add("efi", "ESP 状态", "skip", "非管理员：跳过 ESP 只读检查")
    # 启动项（bcdedit 通常需要管理员）
    be = unlock_boot_entry()
    raw_fw = _bcd_firmware_raw()
    if o["audio_unlock"]:
        add("boot_entry", "固件启动项（音频输出）", "ok",
            "音频输出由 AUDIO.CFG=1 控制，v3.3.0 FULL EFI 内置音频步骤：仍使用 “40HX Unlock” 主启动项（会清理旧版 “40HX HDA” 独立启动项）；"
            "每次开机：音频暴露 → 解锁 → 给 10DE:10F9 分配资源 → 启动 Windows")
    elif not raw_fw:
        add("boot_entry", "固件启动项", "skip", "无法读取 bcdedit（通常需要管理员）")
    elif be["present"]:
        order = boot_display_order()
        first = bool(order) and order[0].lower() == be["guid"].lower()
        add("boot_entry", "固件启动项 40HX Unlock", "ok" if first else "warn",
            f"已注册 {be['guid']}" + ("（已是第一启动项）" if first else "（将被置顶）"))
    else:
        add("boot_entry", "固件启动项 40HX Unlock", "warn", "尚未注册（安装时由官方 -y 注册并置顶）")

    # PCIe：v3.3.0 不再使用 Gen3 登录任务 / RMPcieLinkSpeed
    ti = get_gen3_task_info()
    legacy_pcie = ti.get("exists") is True
    add("pcie_target", "PCIe 设置（v3.3.0）", "warn" if legacy_pcie else "ok",
        ("检测到旧版 Gen3 登录任务，安装时会清理（-gen3-disable）；" if legacy_pcie else "无旧版 Gen3 登录任务；")
        + "v3.3.0 自动 PCIe Gen1/Gen2/Gen3 调速由 ASUS RTX 2070 软件 VBIOS 配置提供（需 222744.rom），也可手动 -gen3 / -gen2-only")
    pauses = pcie_pauses()
    if pauses:
        add("pcie_pause", "PCIe 暂停保护", "warn", "；".join(p["text"] for p in pauses))
    if o["vbios_dump"]:
        dp = Path(o["vbios_dump"])
        if not dp.is_file():
            add("vbios_dump", "原始 VBIOS 文件", "fail", f"找不到文件：{dp}")
        else:
            try:
                vb = validate_vbios_file(dp)
                if vb.get("sha256") in (EXPECTED_V19_SHA256S + EXPECTED_V19_DPPLUS_SHA256S):
                    add("vbios_dump", "原始 VBIOS 文件", "ok",
                        f"已是 {'J1 DP++ 镜像' if vb.get('dpplus') else 'V19'}（{vb.get('sha256', '')[:12]}…）")
                elif vb.get("exact_stock"):
                    add("vbios_dump", "原始 VBIOS 文件", "ok",
                        f"原厂 ROM {vb.get('stock_variant') or ''}（{vb.get('sha256', '')[:12]}…）→ 将自动生成对应 V19")
                else:
                    add("vbios_dump", "原始 VBIOS 文件", "warn", "无法识别为受支持的原厂 ROM / V19，安装时会报错")
            except Exception as exc:
                add("vbios_dump", "原始 VBIOS 文件", "fail", f"校验失败：{exc}")
    plan = oneclick_plan(o)
    commands = oneclick_plan_commands(o)
    for c in commands:
        _log(log, "  $ " + c)
    for s in plan:
        _log(log, "  · " + s)
    wrote = False
    fail_count = sum(1 for x in items if x["level"] == "fail")
    _log(log, f"预演完成：共 {len(items)} 项检查（未通过 {fail_count} 项）；未写入任何文件、未修改注册表 / ESP / 电源 / 任务。",
         "ok" if fail_count == 0 else "warn")
    return {"ok": fail_count == 0, "dry_run": True, "route": route, "items": items,
            "plan": plan, "commands": commands, "wrote": wrote,
            "status": "fail" if fail_count else ("warn" if any(x["level"] == "warn" for x in items) else "pass")}


# --------------------------------------------------------------------------- #
# 回滚全部改动
# --------------------------------------------------------------------------- #
def rollback_all(log=None, installer_exe=None) -> dict:
    """回滚全部改动：官方显示配置 → DEVID 0 → 旧版残留 → 电源 → Gen3 → 任务 → 续跑状态。"""
    require_admin()
    notes: list[str] = []
    errors: list[str] = []
    unregister_resume_task(log=log)
    try:
        reset = reset_display_policy(log=log, installer_exe=installer_exe)
        notes.extend(reset.get("notes") or [])
        if not reset.get("ok"):
            errors.append("显示配置复位未完全成功（官方备份残留=" + (",".join(reset.get("managed_left") or []) or "无")
                          + f"，DISPLAY.CFG 启用={reset.get('cfg_blocking')}）")
    except Exception as exc:
        errors.append(f"还原官方显示配置失败：{exc}")
    try:
        exe = _official_installer(installer_exe, deploy=False, log=log) if installer_exe else bundled_installer_path()
        if exe is not None:
            rc, _ = _run_official(["-nodevid-swap", "-silent"], installer_exe=exe, deploy=False, timeout=120, log=log)
            if rc != 0:
                notes.append(f"官方 -nodevid-swap 返回 {rc}")
        else:
            notes.append("未找到 v3.2.1 安装器，跳过 -nodevid-swap")
    except Exception as exc:
        errors.append(f"写回 DEVID.CFG=0 失败：{exc}")
    with contextlib.suppress(Exception):
        with _esp_mounted(log) as letter:
            dp = Path(f"{letter}:{ESP_DEVID_CFG}")
            if dp.is_file() and dp.read_bytes() != DEVID_CFG_DISABLE:
                dp.write_bytes(DEVID_CFG_DISABLE)
                notes.append("已直接写 DEVID.CFG=0 兜底")
            rp = Path(f"{letter}:{ESP_REBAR_CFG}")
            if rp.is_file() and rp.read_bytes() != REBAR_CFG_DISABLE:
                rp.write_bytes(REBAR_CFG_DISABLE)
            g3 = Path(f"{letter}:{ESP_GEN3_CFG}")
            if g3.is_file():
                g3.unlink()
                notes.append("已移除旧版 GEN3.CFG")
            sp = Path(f"{letter}:{ESP_SM_CFG}")
            if sp.is_file() and sp.read_bytes() != SM_CFG_ENABLE:
                sp.write_bytes(SM_CFG_ENABLE)
                notes.append("已把 SM.CFG 恢复为 1（SM 解锁开启，36 SM 默认行为）")
    # 旧版显示残留
    for k in _enum_display_class_keys():
        if k.get("cmp") and not display_backup_info(k["index"])["present"]:
            n = remove_legacy_display_values(k["index"])
            if n:
                notes.append(f"已清理显示类键 {k['index']} 旧版残留 {n} 项")
    # 电源 / Gen3 链接
    if POWER_SNAP_FILE.is_file():
        try:
            rp = restore_power(log=log)
            errors.extend(rp.get("errors") or [])
            notes.append("已按快照还原电源设置")
        except Exception as exc:
            errors.append(f"还原电源快照失败：{exc}")
    bak = _gen3_backup_path()
    if bak is not None:
        try:
            data = json.loads(bak.read_text(encoding="utf-8"))
            for item in data.get("all_links") or []:
                idx = item.get("index")
                if not idx:
                    continue
                kp = f"{CLASS_ROOT}\\{idx}"
                if item.get("rm_link_present") and item.get("rm_link") is not None:
                    _set_reg_dword(kp, "RMPcieLinkSpeed", int(item["rm_link"]))
                else:
                    _delete_reg_value(kp, "RMPcieLinkSpeed")
            notes.append(f"已还原 {len(data.get('all_links') or [])} 个键的 RMPcieLinkSpeed")
            with contextlib.suppress(OSError):
                bak.rename(bak.with_suffix(".json.restored"))
        except Exception as exc:
            errors.append(f"还原 RMPcieLinkSpeed 失败：{exc}")
    # 任务
    try:
        if get_linkspeed_guard_info().get("exists") is True:
            remove_linkspeed_guard(log=log)
    except Exception:
        pass
    if _get_task_info(GEN3_TASK_NAME).get("exists") is True and _unregister_task(GEN3_TASK_NAME):
        notes.append(f"已移除登录任务 {GEN3_TASK_NAME}")
    _cleanup_legacy_tasks(log=log)
    remove_legacy_efi_entries(log=log)
    try:
        if audio_boot_state().get("slots"):
            remove_audio_boot_entries(log=log)
            notes.append("已移除旧版 “40HX HDA” 启动项，恢复 “40HX Unlock” 第一启动项")
        with _esp_mounted(None) as letter:
            p_a = Path(f"{letter}:{ESP_AUDIO_CFG}")
            if p_a.is_file() and p_a.read_bytes() != AUDIO_CFG_DISABLE:
                p_a.write_bytes(AUDIO_CFG_DISABLE)
                notes.append("已写回 AUDIO.CFG=0（关闭音频输出）")
    except Exception as exc:
        errors.append(f"关闭音频输出失败：{exc}")
    st = state_load()
    if st:
        st.update({"phase": "rolled-back", "stage": "done", "needs_reboot": False})
        state_save(st)
    for n in notes:
        _log(log, n, "ok")
    for e in errors:
        _log(log, e, "err")
    if not errors:
        _log(log, "已回滚全部改动（显示配置 / DEVID / 电源 / RMPcieLinkSpeed / 任务 / 续跑状态）。"
                  "注意：显卡驱动与 ESP 上的 40HX Unlock 启动项不在回滚范围内（如需彻底卸载请使用官方 40HXUninstaller.exe -y -silent）。", "ok")
    return {"ok": not errors, "notes": notes, "errors": errors}


def uninstall_official(log=None) -> dict:
    """调用官方 40HXUninstaller.exe -y -silent 卸载 EFI / 启动项 / 登录任务。"""
    require_admin()
    exe = bundled_uninstaller_path()
    if exe is None:
        raise RuntimeError("内置 40HXUninstaller.exe 缺失或 SHA256 校验失败。")
    p = subprocess.run([str(exe), "-y", "-silent"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=300, creationflags=CREATE_NO_WINDOW)
    out = decode_bytes(p.stdout)
    if out.strip():
        _emit_lines(out, log)
    if p.returncode != 0:
        raise RuntimeError(f"官方卸载器返回 {p.returncode}：{_official_log_tail(5)}")
    _log(log, "官方 40HXUninstaller 已完成卸载。", "ok")
    return {"ok": True, "exit_code": p.returncode}
