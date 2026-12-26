#!/usr/bin/env python3
"""重新打包 CMP40HX 显示解锁一键工具（PyInstaller 单文件 exe）。

用法（在已安装 PyInstaller、带 tkinter 的 Windows Python 下）：
    python build.py

产物：
    release/CMP40HX_DisplayUnlock_Tool.exe
    release/使用说明.txt
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
DIST = ROOT / "dist"
BUILD = ROOT / "build"
RELEASE = ROOT / "release"
EXE_NAME = "CMP40HX_DisplayUnlock_Tool"


def restore_medium_integrity(path: Path) -> bool:
    """把 PyInstaller 单文件产物显式设为 Medium 完整性级别。

    若工作区被 DSH 等沙箱继承为 Low Mandatory Level，重新打包的 exe 会继承
    Low。低完整性进程的启动引导器无法在 Medium 的 %TEMP% 里创建 _MEI 临时
    目录，会在进入 Python 的自动提权代码前就报“无法创建临时文件夹”
    （PyInstaller: Could not create temporary directory!）；而提权逻辑位于
    Python 内，根本没有机会执行。仅对最终交付的 exe 设 Medium，不改工作区
    权限。普通机器上本来即 Medium，此步幂等。
    """
    icacls = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "icacls.exe"
    if not icacls.is_file():
        return True
    cp = subprocess.run(
        [str(icacls), str(path), "/setintegritylevel", "Medium"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=30,
    )
    if cp.returncode != 0:
        print(f"警告：无法为 {path} 设置 Medium 完整性级别（退出码 {cp.returncode}）")
        try:
            print(cp.stdout.decode("gbk", errors="replace"))
        except Exception:
            pass
        return False
    print(f"已校正可执行文件完整性级别为 Medium：{path}")
    return True


def main() -> int:
    if sys.version_info < (3, 10):
        print("需要 Python 3.10+")
        return 1
    try:
        import tkinter  # noqa: F401
    except Exception as exc:
        print(f"当前 Python 缺少 tkinter：{exc}")
        return 1

    for d in (DIST, BUILD / "work"):
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
    BUILD.mkdir(exist_ok=True)

    icon = ASSETS / "icon.ico"
    if not icon.is_file():
        print(f"缺少图标文件：{icon}")
        return 1

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        EXE_NAME,
        "--icon",
        str(icon),
        "--hidden-import",
        "ctypes.wintypes",
        "--add-data",
        f"{ASSETS};assets",
        "--distpath",
        str(DIST),
        "--workpath",
        str(BUILD / "work"),
        "--specpath",
        str(BUILD),
        str(ROOT / "src" / "main.py"),
    ]
    print("运行:", " ".join(cmd))
    rc = subprocess.call(cmd, cwd=str(ROOT))
    if rc != 0:
        print(f"PyInstaller 失败，退出码 {rc}")
        return rc

    exe = DIST / f"{EXE_NAME}.exe"
    if not exe.is_file():
        print("未找到生成的 exe")
        return 1
    restore_medium_integrity(exe)

    RELEASE.mkdir(exist_ok=True)
    shutil.copyfile(exe, RELEASE / exe.name)
    shutil.copyfile(ASSETS / "使用说明.txt", RELEASE / "使用说明.txt")
    restore_medium_integrity(RELEASE / exe.name)
    print("已输出：")
    print("  ", RELEASE / exe.name, f"({(RELEASE / exe.name).stat().st_size / 1024 / 1024:.2f} MB)")
    print("  ", RELEASE / "使用说明.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
