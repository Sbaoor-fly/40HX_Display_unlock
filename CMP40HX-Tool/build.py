#!/usr/bin/env python3
"""重新打包 CMP40HX 显示解锁一键工具（PyInstaller exe + 外置 assets）。

v1.4.5 起 assets 不再打进 exe，而是与 exe 同目录发布：避免上游 40HXInstaller.exe
每次启动都被解压到 %TEMP%\\_MEI* 触发 Defender 误报（Wacatac.B!ml）隔离，也便于
用户把固定目录一次性加入排除项。发布物同时打包成 zip（解压后运行）。
    python build.py

产物：
    release/CMP40HX_DisplayUnlock_Tool.exe
    release/assets/                       （必须与 exe 同级）
    release/使用说明.txt
    release/CMP40HX_DisplayUnlock_Tool.zip
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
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

    # v1.4.5：assets 外置到 exe 同级目录，不打进 exe —— 避免 40HXInstaller.exe
    # 每次启动都被解压到 %TEMP%\_MEI*，触发 Defender 误报（Wacatac.B!ml）隔离。
    rel_assets = RELEASE / "assets"
    if rel_assets.exists():
        shutil.rmtree(rel_assets, ignore_errors=True)
    shutil.copytree(ASSETS, rel_assets)
    shutil.copyfile(ASSETS / "使用说明.txt", RELEASE / "使用说明.txt")

    # 发布 zip：解压后得到独立目录；exe 与 assets 必须一起保留
    zip_path = RELEASE / f"{EXE_NAME}.zip"
    if zip_path.exists():
        zip_path.unlink()
    top = EXE_NAME
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.write(rel_exe, f"{top}/{rel_exe.name}")
        zf.write(RELEASE / "使用说明.txt", f"{top}/使用说明.txt")
        for f in sorted(rel_assets.rglob("*")):
            if f.is_file():
                zf.write(f, f"{top}/{f.relative_to(RELEASE).as_posix()}")

    print("已输出：")
    print("  ", rel_exe, f"({rel_exe.stat().st_size / 1024 / 1024:.2f} MB)")
    print("  ", rel_assets, "（外部资产目录，必须与 exe 同级）")
    print("  ", RELEASE / "使用说明.txt")
    print("  ", zip_path, f"({zip_path.stat().st_size / 1024 / 1024:.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
