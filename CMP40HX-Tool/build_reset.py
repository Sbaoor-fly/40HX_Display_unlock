#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把「一键还原所有设定」打包成独立 exe（PyInstaller 单文件 console）。

用法（在装好 PyInstaller 的 Windows Python 下）：
    python CMP40HX-Tool/build_reset.py
产物：
    <工作区>/CMP40HX_Reset_All.exe     最终交付（推荐双击，自动 UAC）
    CMP40HX-Tool/dist/CMP40HX_Reset_All.exe   构建中间产物
说明：把 core 与 assets 打进单文件；运行时 ROOT=exe 所在目录，reset-backups 在 exe 旁。
      构建后对 dist 与最终根目录 exe 都恢复 Medium 完整性标签（本机 DSH 工作区会继承 Low，
      否则非管理员双击时 PyInstaller 在进入 UAC 逻辑前就无法在 %TEMP% 解包）。
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
SRC = HERE / "src"
ASSETS = HERE / "assets"
ENTRY = WORKSPACE / "CMP40HX-Reset-All.py"
DIST = HERE / "dist"
WORK = HERE / "build" / "reset-work"
EXE_NAME = "CMP40HX_Reset_All"

try:
    from build import restore_medium_integrity
except Exception as exc:  # pragma: no cover - build helper must be importable from the tool folder
    raise SystemExit(f"无法导入 build.py 的 restore_medium_integrity(): {exc}")


def main() -> int:
    if not ENTRY.is_file():
        print("找不到重置入口：", ENTRY)
        return 1
    if not SRC.is_dir() or not ASSETS.is_dir():
        print("找不到 CMP40HX-Tool/src 或 assets")
        return 1
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True, exist_ok=True)
    DIST.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable,
        "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--console",
        "--name", EXE_NAME,
        "--icon", str(ASSETS / "icon.ico"),
        "--hidden-import", "ctypes.wintypes",
        "--hidden-import", "core",
        "--hidden-import", "reset_all",
        "--paths", str(SRC),
        "--add-data", f"{ASSETS};assets",
        "--distpath", str(DIST),
        "--workpath", str(WORK),
        "--specpath", str(HERE / "build"),
        str(ENTRY),
    ]
    print("运行:", " ".join(cmd))
    rc = subprocess.call(cmd, cwd=str(HERE))
    if rc != 0:
        print("PyInstaller 失败，退出码", rc)
        return rc
    built = DIST / f"{EXE_NAME}.exe"
    if not built.is_file():
        print("未找到生成的 exe：", built)
        return 1
    restore_medium_integrity(built)

    final = WORKSPACE / f"{EXE_NAME}.exe"
    shutil.copyfile(built, final)
    restore_medium_integrity(final)
    digest = hashlib.sha256(final.read_bytes()).hexdigest()
    print("已生成独立重置 exe：")
    print(" ", final, f"({final.stat().st_size:,} 字节)")
    print("  SHA256:", digest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
