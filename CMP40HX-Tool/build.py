#!/usr/bin/env python3
"""重新打包 CMP40HX 显示解锁一键工具（PyInstaller 单文件 exe，内嵌 assets）。

v1.4.6 起恢复单文件分发：assets 通过 --add-data 全部打进 exe，启动时由
PyInstaller 引导器解压到 %TEMP%\\_MEI* 临时目录，运行完自动清理；用户只需
一个 exe 即可运行（v1.4.5 的“外置 assets + zip”方案已撤销）。
    python build.py

产物：
    release/CMP40HX_DisplayUnlock_Tool.exe   单文件（内嵌 assets，约 19 MB）
    release/使用说明.txt
    release/CHANGELOG.md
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
        "--add-data",
        f"{ASSETS};assets",
        "--hidden-import",
        "ctypes.wintypes",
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
    rel_exe = RELEASE / exe.name
    shutil.copyfile(exe, rel_exe)
    restore_medium_integrity(rel_exe)

    # v1.4.6：恢复单文件 —— assets 已通过 --add-data 内嵌进 exe，启动时解压到
    # %TEMP%\_MEI*；不再需要外置 assets 目录，也不再生成发布 zip。
    rel_assets = RELEASE / "assets"
    if rel_assets.exists():
        shutil.rmtree(rel_assets, ignore_errors=True)
    old_zip = RELEASE / f"{EXE_NAME}.zip"
    if old_zip.exists():
        try:
            old_zip.unlink()
        except OSError:
            pass
    shutil.copyfile(ASSETS / "使用说明.txt", RELEASE / "使用说明.txt")
    # 仓库根 CHANGELOG.md 一并放入发布目录（使用说明快速版指向它）
    changelog = ROOT.parent / "CHANGELOG.md"
    if changelog.is_file():
        shutil.copyfile(changelog, RELEASE / "CHANGELOG.md")

    print("已输出：")
    print("  ", rel_exe, f"({rel_exe.stat().st_size / 1024 / 1024:.2f} MB，单文件内嵌 assets)")
    print("  ", RELEASE / "使用说明.txt")
    if (RELEASE / "CHANGELOG.md").is_file():
        print("  ", RELEASE / "CHANGELOG.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
