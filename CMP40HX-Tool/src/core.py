"""CMP40HX 显示解锁一键工具 —— 核心逻辑（与界面无关）。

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
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import winreg
from pathlib import Path

APP_NAME = "CMP40HX 显示解锁一键工具"
APP_VERSION = "1.3.16"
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
EXPECTED_V17_SHA256 = "6cf7c283cc58fcd564076a9f3056d0814d0e6f75c3431ab71ff6cd76ff32643a"
EXPECTED_V19_SHA256 = "dfe7ed94af32ba160c79ca43cbbfd66d9cb77dbb5741d1772b27299b0f838e84"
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


# --------------------------------------------------------------------------- #
# 路径与日志工具
# --------------------------------------------------------------------------- #
def resource_path(rel: str) -> Path:
    """返回打包后（_MEIPASS）或源码运行时的资源绝对路径。"""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / rel
    here = Path(__file__).resolve().parent
    for base in (here, here.parent):
        cand = base / rel
        if cand.exists():
            return cand
    return here.parent / rel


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
    res["exact_stock"] = res["sha256"] == EXPECTED_STOCK_SHA256
    res["sum8_ok"] = _sum8_valid(blob)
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
    ref_sha = pinfo["ref_sha256"]
    verified = bool(ref_sha and out_sha == ref_sha)
    variant = pinfo["label"]
    _log(log, f"输出：{out}（{len(patched)} 字节，改动 {diff} 字节，{variant}）")
    _log(log, f"输出 SHA256：{out_sha}")
    if verified:
        _log(log, f"校验通过：与作者硬件实测验证过的 {profile.upper()} 参考摘要完全一致。", "ok")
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
        "请改用 v3.1.5 官方安装器（带 -devid-swap / DEVID.CFG；本工具已内置 v3.1.5，"
        "清空“2 · 写入并试跑”页 ⑥ 常用调优区的安装器栏并重新“应用 Gen3 优化”即可自动部署内置版）。"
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
    empty = {"exists": False, "path": str(p), "state": "missing", "last_line": "", "text": "", "mtime": 0.0}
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
    return {
        "exists": True,
        "path": str(p),
        "state": state,
        "last_line": last,
        "text": text,
        "mtime": st.st_mtime,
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
    if "-gen3" in args and info.get("execute"):
        return "official"
    return "broken"


def install_gen3_retry(log=None) -> dict:
    """给 “40HX PCIe Gen3 Bring-up” 登录任务安装“成功即停”的自动重试包装。

    动作改为 powershell.exe -File C:\\ProgramData\\CMP40HX-Unlock\\Agent\\gen3_retry_run.ps1，
    脚本每次运行 `40HXInstaller.exe -gen3 -silent`，没到位每 ~5 秒再试，最多 20 分钟；
    读到 gen3_status.txt 的 SUCCESS: 或日志 cur=Gen3 立即停。触发器/账户保持原样。
    """
    require_admin()
    info = get_gen3_task_info()
    if info.get("exists") is not True:
        raise RuntimeError(
            f"计划任务 “{GEN3_TASK_NAME}” 尚未注册。请先应用 Gen3 优化（指定官方 40HXInstaller.exe）再安装重试。"
        )
    exe = INSTALLER_AGENT_DIR / "40HXInstaller.exe"
    if not exe.is_file():
        # 固定目录还没有运行组件：若工具内置 v3.1.5，先部署它
        if bundled_installer_path() is not None:
            try:
                exe = _deploy_agent_installer(None, log=log)
            except Exception as exc:
                raise RuntimeError(f"部署内置 40HXInstaller.exe 失败：{exc}")
    if not exe.is_file():
        raise RuntimeError(
            f"固定运行组件不存在：{exe}。请先在 ⑥ 重新“应用 Gen3 优化”（默认自动部署内置 v3.1.5 安装器）。"
        )
    INSTALLER_AGENT_DIR.mkdir(parents=True, exist_ok=True)
    wrapper = INSTALLER_AGENT_DIR / RETRY_WRAPPER_NAME
    shutil.copyfile(vendor_dir() / RETRY_WRAPPER_NAME, wrapper)
    rc, text = _run_ps1(
        vendor_dir() / "gen3_retry_install.ps1",
        ["-Action", "Install", "-Exe", str(exe), "-Wrapper", str(wrapper), "-TaskName", GEN3_TASK_NAME],
        timeout=90,
    )
    _emit_lines(text, log)
    if rc != 0:
        raise RuntimeError(f"安装 Gen3 自动重试失败（退出码 {rc}）：{text.strip()}")
    chk = get_gen3_task_info()
    if gen3_task_mode(chk) != "retry":
        raise RuntimeError(f"重试包装写入后回读校验失败：execute={chk.get('execute')!r} args={chk.get('arguments')!r}")
    _log(
        log,
        "已安装 Gen3 自动重试：登录后每 ~5 秒重试，最多 20 分钟，检测到 Gen3 立即停止"
        "（日志 C:\\ProgramData\\CMP40HX-Unlock\\logs\\gen3_retry.log）。",
        "ok",
    )
    return chk


def restore_gen3_retry(log=None) -> dict:
    """移除 Gen3 自动重试包装，把任务动作还原为 “40HXInstaller.exe -gen3 -silent”。"""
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
    rc, text = _run_ps1(
        vendor_dir() / "gen3_retry_install.ps1",
        ["-Action", "Restore", "-Exe", str(exe), "-TaskName", GEN3_TASK_NAME],
        timeout=90,
    )
    _emit_lines(text, log)
    if rc != 0:
        raise RuntimeError(f"还原官方 Gen3 任务动作失败（退出码 {rc}）：{text.strip()}")
    chk = get_gen3_task_info()
    if gen3_task_mode(chk) != "official":
        raise RuntimeError(f"还原后回读校验失败：execute={chk.get('execute')!r} args={chk.get('arguments')!r}")
    _log(log, "已还原 Gen3 登录任务动作为官方形式（40HXInstaller.exe -gen3 -silent）。", "ok")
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
            "需要时可在 ⑥ 勾选“同时切换电源计划为高性能”后单独应用）"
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


def shutdown_restart(delay_seconds: int = 5) -> None:
    subprocess.Popen(
        ["shutdown.exe", "/r", "/t", str(delay_seconds), "/c", "CMP40HX 解锁：即将重启"],
        creationflags=CREATE_NO_WINDOW,
    )
