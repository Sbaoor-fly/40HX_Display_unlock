#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CMP 40HX 解锁工具：一键还原所有设定到初始测试状态（独立入口）。

具体逻辑位于 CMP40HX-Tool/src/reset_all.py，与主工具界面的「清除所有改动」按钮共用同一实现。
推荐直接双击独立的 CMP40HX_Reset_All.exe（会自动请求管理员权限并停留显示结果）；
源码模式可用同目录的「一键还原所有设定.cmd」。默认执行“完整重置”：
  1. 先备份 tool 数据、当前 CMP 显示类注册表、BCD/任务快照到 reset-backups；
  2. 按工具写前备份还原显示类注册表（vbios / RMI2cValidatedPortMask / RM keys）；
  3. 按 Gen3 备份还原 RMPcieLinkSpeed / 电源计划 / PCIe ASPM / 快速启动 / ESP 策略；
  4. 清除 BootNext、移除 40HX Display Unlock Test 启动项（含官方 40HX Unlock 残留）；
  5. 删除 ESP 上 40HX 解锁 EFI 与策略（整目录备份后清空，bootx64.efi 还原）、
     其它 40HX/CMP40HX 目录与散落文件；删除计划任务、固定运行组件和本地状态；
  6. 即使没有本工具备份，也通过官方 -display-disable / -nodevid-swap 复位显示与 DEVID，
     并清理旧版驱动服务/驱动文件、官方日志目录与 Run 项；校验并留下 reset-all.log 与备份。

注意：完整重置会让下次开机回到未解锁、未改 Gen3 的状态；如 CMP 40HX 是无输出矿卡，
重启前请准备核显 / 远程桌面或恢复 U 盘。只想保留当前显示解锁、仅清工具设置时，可用
--keep-unlock（需在管理员 Python 终端直接运行本脚本）。
"""
from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

_IS_FROZEN = bool(getattr(sys, "frozen", False))
ROOT = Path(sys.executable).resolve().parent if _IS_FROZEN else Path(__file__).resolve().parent
SRC_DIR = ROOT / "CMP40HX-Tool" / "src"
if not _IS_FROZEN and str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import core  # noqa: E402,F401  (复用已经过实机验证的还原逻辑)
import reset_all  # noqa: E402  (与主工具「清除所有改动」共用实现)

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CMP40HX 一键还原所有设定（完整重置到测试前）")
    ap.add_argument("--dry-run", action="store_true", help="只读预览，不修改")
    ap.add_argument("--keep-unlock", action="store_true", help="保留显示解锁 EFI/BootOrder/ESP（仅清其它设置；谨慎使用）")
    ap.add_argument("--no-pause", action="store_true", help="独立 exe 完成后不等待回车（自动化调用）")
    args = ap.parse_args(argv)
    backup_base = ROOT / "reset-backups"
    if args.dry_run:
        return reset_all.dry_run(args.keep_unlock, backup_base=backup_base)
    if not reset_all.is_admin():
        print("需要管理员权限。请直接用同目录的「一键还原所有设定.cmd」双击运行，")
        print("或在管理员终端中运行: python CMP40HX-Reset-All.py")
        return 5
    return reset_all.run_reset(keep_unlock=args.keep_unlock, backup_base=backup_base)


if __name__ == "__main__":
    # 独立 exe：普通双击自动 UAC 提权；管理员实例运行完停在“按回车退出”。
    reset_all._frozen_prepare_console()
    if reset_all._frozen_relaunch_as_admin():
        sys.exit(0)
    rc = 1
    try:
        rc = int(main())
    except SystemExit as exc:
        rc = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except BaseException:
        try:
            reset_all.log(traceback.format_exc(), "err")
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
