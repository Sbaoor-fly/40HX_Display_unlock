#!/usr/bin/env python3
"""40HX“隐藏 HDA 暴露 + 资源修复”实验 EFI 的部署与结果读取工具（研究用途，易失写）。

配合 assets/vendor/v321/efi/40HXHDA.EFI（源码补丁：probe 补丁 + hda 补丁）：

  * 实验 EFI 做的事（v2：写寄存器 → 解锁 EFI 返回 → 给暴露出来的功能 1 分配资源 → 启动 Windows）：
      1. 复核 7 个前置条件（与 TuringUnlock 30HX 的 hda30x.h 一致；任一不满足就拒绝写）：
         PCFG1 是独立 NVIDIA HDA（0x8A000/0x8A008）、功能 1 当前隐藏、
         头类型 0、0x8800C==cfg0x0C、0x88488==0x02000000、0x8A15C==0；
         全部满足且功能 1 仍隐藏时，向 BAR0+0x8A15C 写一次 0x4000000F；
      2. 带参数 --return-to-bootloader 链式启动 \\EFI\\40HX\\40HXUNLK.EFI：解锁 EFI 照常做完
         熔丝/显示/DEVID 解锁后“返回”给实验 EFI（而不是直接进 Windows）；
      3. 解锁后再看功能 1（10DE:10F9 HDA）是否可见；上次实测：解锁后 Windows 能看到它，
         但报 Code 12（资源冲突）——原因是根端口非预取内存窗口刚好只有 GPU BAR0 的 16 MiB，
         固件开机时不知道有 HDA，没给它留位置；
      4. 若功能 1 可见：把父级根端口的非预取内存窗口向下扩 1 MiB（桥寄存器最小粒度），
         在新槽位里给功能 1 的 BAR0（16 KiB）分配地址，并打开它的内存解码+总线主控；
      5. 自己加载并启动 Windows Boot Manager（\\EFI\\Microsoft\\Boot\\bootmgfw.efi）。
    全部是易失改动（0x8A15C、根端口窗口、fn1 BAR/命令寄存器重启/断电自动恢复）；
    不写 VBIOS、不写熔丝、不做 FLR。日志追加写入 ESP 的 \\EFI\\40HX\\HDAEXP.TXT。

  * 本脚本负责：
      --install    复制实验 EFI 到 ESP，并把“40HX HDA Expose”启动项临时插到 BootOrder
                   第一位（其余顺序不变；不写 BootNext）。下次开机先跑实验 EFI，再由它
                   接回 \\EFI\\40HX\\40HXUNLK.EFI 解锁。
      --read       读取 \\EFI\\40HX\\HDAEXP.TXT（最近一次结果），中文解读 + 原始日志；
                   读完后自动把实验项移出 BootOrder（恢复正常开机）。
      --status     查看当前 BootOrder / BootNext / 实验启动项（只读）
      --uninstall  删除 ESP 上的实验 EFI 与实验启动项（HDAEXP.TXT 默认保留）

用法（需要用“以管理员身份运行”的终端）:
  py -3.12 hda_expose.py --install
  （用“开始菜单 → 重启”；不要用“关机再开”，快速启动可能跳过这次实验）
  （进桌面后）
  py -3.12 hda_expose.py --read
  py -3.12 hda_expose.py --uninstall
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import hashlib
import os
import re
import shutil
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "src"))

import core  # noqa: E402

EXPOSE_DESC = "40HX HDA Expose"
EXPOSE_EFI_ESP = r"\EFI\40HX\40HXHDA.EFI"
EXPOSE_LOG_ESP = r"\EFI\40HX\HDAEXP.TXT"
EXPOSE_SRC = HERE / "assets" / "vendor" / "v321" / "efi" / "40HXHDA.EFI"
UNLOCK_EFI_ESP = r"\EFI\40HX\40HXUNLK.EFI"
# 当前随仓库发布的暴露实验 EFI 哈希（重新自编译后可用 --force 跳过校验）
EXPECTED_EXPOSE_SHA256 = "74841d615347acbb97e82d6c5b2b6a48dd60693bffe7d2c8df254d3789b62505"
SEP = "================================================================================"


def log(msg, level: str = "info") -> None:
    print(msg, flush=True)


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def require_admin() -> None:
    if not is_admin():
        raise SystemExit(
            "需要管理员权限：请在“以管理员身份运行”的终端（PowerShell / 命令提示符）里执行本脚本。"
        )


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- #
# --install：部署 EFI
# --------------------------------------------------------------------------- #
def deploy_expose_efi(force: bool = False) -> str:
    """把实验 EFI 复制到 ESP 的 \\EFI\\40HX\\40HXHDA.EFI（暂存 + 回读校验）。"""
    if not EXPOSE_SRC.is_file():
        raise RuntimeError(f"找不到暴露实验 EFI：{EXPOSE_SRC}")
    data = EXPOSE_SRC.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    log(f"暴露实验 EFI：{EXPOSE_SRC}（{len(data)} 字节，SHA256 {sha}）")
    if EXPECTED_EXPOSE_SHA256 and sha != EXPECTED_EXPOSE_SHA256 and not force:
        raise RuntimeError(
            f"暴露实验 EFI 哈希与脚本记录不一致（预期 {EXPECTED_EXPOSE_SHA256[:16]}…，实际 {sha[:16]}…）。"
            "如果这是你重新编译的版本，请加 --force 继续。"
        )
    with core._esp_mounted(log=log) as letter:
        target = Path(f"{letter}:{EXPOSE_EFI_ESP}")
        target.parent.mkdir(parents=True, exist_ok=True)
        stage = target.parent / f".40HXHDA.stage-{os.getpid()}-{int(time.time())}"
        try:
            with open(stage, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            if _sha256_file(stage) != sha:
                raise RuntimeError("暂存文件回读 SHA256 不一致，未替换（请检查 ESP 空间/磁盘）。")
            if target.exists() and _sha256_file(target) == sha:
                log(f"ESP 上已有相同版本的暴露实验 EFI：{EXPOSE_EFI_ESP}")
                stage.unlink(missing_ok=True)
            else:
                if target.exists():
                    bak = target.with_name("40HXHDA.EFI.bak-" + time.strftime("%Y%m%d-%H%M%S"))
                    shutil.copyfile(target, bak)
                    log(f"已备份旧实验 EFI 到：{bak}")
                os.replace(stage, target)
                if _sha256_file(target) != sha:
                    raise RuntimeError("写入 ESP 后 SHA256 校验不一致（请检查 ESP 空间或磁盘）。")
                log(f"已写入 ESP：{EXPOSE_EFI_ESP}（回读哈希一致）")
        finally:
            if stage.exists():
                try:
                    stage.unlink()
                except OSError:
                    pass
        unlock = Path(f"{letter}:{UNLOCK_EFI_ESP}")
        if unlock.is_file():
            log(f"解锁 EFI 已就位：{UNLOCK_EFI_ESP}（实验后会自动链式启动它，继续正常解锁）")
        else:
            log(f"警告：ESP 上找不到 {UNLOCK_EFI_ESP}；实验后将退回直接启动 Windows Boot Manager（该次不会解锁）。")
        existing_log = Path(f"{letter}:{EXPOSE_LOG_ESP}")
        if existing_log.is_file():
            log(f"已有历史实验日志 {EXPOSE_LOG_ESP}（{existing_log.stat().st_size} 字节），新结果会追加在后面。")
    return EXPOSE_EFI_ESP


# --------------------------------------------------------------------------- #
# 固件启动项：把实验项临时放到 BootOrder 第一位（不用 BootNext）
#
# 机制与 probe_hda.py 相同：不写 BootNext（避开部分主板在 BootNext 链式启动后把
# Windows Boot Manager 重置回 BootOrder 第一的毛病）；实验 EFI 自己会接回解锁 EFI，
# 所以即使顺序没恢复，也只是每次开机多跑一次实验（易失写，重启即消）；--read /
# --uninstall 再把它移出。
# --------------------------------------------------------------------------- #
def _boot_helper():
    h = core._vendor_module("uefi_boot_helper")
    h.enable_sysenv_priv()
    return h


def _boot_order(h) -> list[int]:
    bo = h.read_var("BootOrder")
    if not bo:
        return []
    return list(struct.unpack(f"<{len(bo) // 2}H", bo))


def _expose_slots(h) -> list[int]:
    """所有描述为 40HX HDA Expose 或路径含 40HXHDA.EFI 的 Boot#### 槽位。"""
    slots: list[int] = []
    for slot in range(0x100):
        try:
            v = h.read_var(f"Boot{slot:04X}")
        except OSError:
            continue
        if v is None:
            continue
        try:
            _attrs, desc, fpl = h.parse_load_option(v)
        except Exception:
            continue
        path_txt = (fpl or b"").decode("utf-16le", errors="ignore").lower()
        if desc == EXPOSE_DESC or "40hxhda.efi" in path_txt:
            slots.append(slot)
    return slots


def arm_expose_boot() -> int:
    """把实验启动项插到 BootOrder 第一位（其余顺序不变），不写 BootNext。返回槽位号。"""
    h = _boot_helper()
    order = _boot_order(h)
    hd_node = h.find_esp_hd_node()  # 复用 Windows Boot Manager 的 GPT ESP 设备节点
    slots = _expose_slots(h)
    slot = slots[0] if slots else None
    opt = h.build_load_option(hd_node, EXPOSE_DESC, EXPOSE_EFI_ESP)
    if slot is None:
        for cand in range(0x100):
            if cand in order:
                continue
            try:
                if h.read_var(f"Boot{cand:04X}") is None:
                    slot = cand
                    break
            except OSError:
                continue
        if slot is None:
            raise RuntimeError("找不到空闲的 BootXXXX 槽位（BootOrder 之外全被占用）。")
    h.write_var(f"Boot{slot:04X}", opt)
    if h.read_var(f"Boot{slot:04X}") != opt:
        raise RuntimeError(f"写入 Boot{slot:04X} 后回读不一致，已中止（BootOrder 未改）。")
    new_order = [slot] + [x for x in order if x != slot]
    packed = struct.pack(f"<{len(new_order)}H", *new_order)
    h.write_var("BootOrder", packed)
    if h.read_var("BootOrder") != packed:
        with contextlib.suppress(Exception):
            h.write_var("BootOrder", struct.pack(f"<{len(order)}H", *order) if order else b"")
        raise RuntimeError("写入 BootOrder 后回读不一致，已尝试还原原顺序。")
    bn = h.read_var("BootNext")
    if bn and len(bn) == 2 and struct.unpack("<H", bn)[0] == slot:
        h.write_var("BootNext", b"")
    return slot


def disarm_expose_boot() -> list[int]:
    """把实验槽位从 BootOrder 移出（不删 Boot#### 定义）。返回被移出顺序的槽位。"""
    h = _boot_helper()
    slots = set(_expose_slots(h))
    if not slots:
        return []
    order = _boot_order(h)
    removed = [x for x in order if x in slots]
    if removed:
        kept = [x for x in order if x not in slots]
        packed = struct.pack(f"<{len(kept)}H", *kept)
        h.write_var("BootOrder", packed)
        if h.read_var("BootOrder") != packed:
            raise RuntimeError("把实验项移出 BootOrder 后回读不一致。")
    bn = h.read_var("BootNext")
    if bn and len(bn) == 2 and struct.unpack("<H", bn)[0] in slots:
        h.write_var("BootNext", b"")
    return removed


def _expose_state_text() -> list[str]:
    h = _boot_helper()
    order = _boot_order(h)
    bn = h.read_var("BootNext")
    next_slot = struct.unpack("<H", bn)[0] if bn and len(bn) == 2 else None
    slots = _expose_slots(h)
    lines = ["== 暴露实验启动项（40HX HDA Expose）=="]
    lines.append("BootOrder（槽位号）：" + (" → ".join(f"Boot{x:04X}" for x in order) if order else "(读不到)"))
    lines.append("BootNext：" + (f"Boot{next_slot:04X}" if next_slot is not None else "无（本工具不使用 BootNext）"))
    if not slots:
        lines.append("实验项：未注册（还没执行过 --install，或已 --uninstall）")
    for slot in slots:
        if slot in order:
            pos = order.index(slot) + 1
            tail = "（下次开机会先跑暴露实验）" if pos == 1 else ""
            lines.append(f"实验项：Boot{slot:04X} 已注册，在启动顺序第 {pos} 位{tail}")
        else:
            lines.append(f"实验项：Boot{slot:04X} 已注册，不在启动顺序里（不影响正常开机）")
    return lines


def cmd_install(args) -> int:
    require_admin()
    deploy_expose_efi(force=args.force)
    log("")
    log("正在把暴露实验启动项临时插到固件启动顺序第一位（改 BootOrder，不写 BootNext）……")
    slot = arm_expose_boot()
    log(f"已写入并校验：Boot{slot:04X} “{EXPOSE_DESC}” → {EXPOSE_EFI_ESP}，排在 BootOrder 第一位，其余顺序不变。", "ok")
    log("")
    log("这次是 v2 流程：7 个前提全满足时向 BAR0+0x8A15C 写一次 0x4000000F；带 --return-to-bootloader")
    log("让解锁 EFI 做完解锁后返回；若功能 1（10DE:10F9 音频设备）此时可见，就把父级根端口的非预取")
    log("内存窗口向下扩 1 MiB，给功能 1 的 BAR0（16 KiB）分配地址并打开内存解码+总线主控，最后启动 Windows。")
    log("全部改动都是易失的（重启/断电自动恢复）。万一当次开机黑屏/花屏/卡住：强制断电重启即恢复；")
    log("也可以在开机时进 BIOS 启动菜单，直接选“40HX Unlock”或 Windows Boot Manager 跳过实验项。")
    log("")
    log("已就绪。现在请用“开始菜单 → 重启”重启电脑：")
    log("  · 建议直接点“重启”；不要用“关机再开”（Windows 快速启动属于休眠唤醒，可能跳过这次实验）。")
    log("  · 重启后会自动：复核门槛 → 写一次 0x8A15C → 解锁 EFI（返回模式）→ 检查功能 1 → 分配 BAR0/扩窗口 → 写 \\EFI\\40HX\\HDAEXP.TXT → 启动 Windows。")
    log("  · 若实验 EFI 出错返回，固件会自动尝试下一个启动项（解锁 EFI），不会卡住开机。")
    log("进入桌面后执行：py -3.12 hda_expose.py --read（读完后会自动把实验项移出启动顺序，恢复正常开机）")
    return 0


# --------------------------------------------------------------------------- #
# --status
# --------------------------------------------------------------------------- #
def cmd_status(args) -> int:
    require_admin()
    core.boot_status(log=log)
    log("")
    for line in _expose_state_text():
        log(line)
    return 0


# --------------------------------------------------------------------------- #
# --uninstall
# --------------------------------------------------------------------------- #
def remove_expose_boot_entries() -> list[str]:
    """删除所有描述为 40HX HDA Expose 或路径含 40HXHDA.EFI 的启动项（含非 BootOrder 槽位）。"""
    h = _boot_helper()
    order = _boot_order(h)
    slots = _expose_slots(h)
    if not slots:
        return []
    for slot in slots:
        h.write_var(f"Boot{slot:04X}", b"")
        if h.read_var(f"Boot{slot:04X}") is not None:
            raise RuntimeError(f"Boot{slot:04X} 删除后仍存在")
    kept = [x for x in order if x not in set(slots)]
    if kept != order:
        packed = struct.pack(f"<{len(kept)}H", *kept)
        h.write_var("BootOrder", packed)
        if h.read_var("BootOrder") != packed:
            raise RuntimeError("移除实验启动项后 BootOrder 回读不一致")
    bn = h.read_var("BootNext")
    if bn and len(bn) == 2 and struct.unpack("<H", bn)[0] in slots:
        h.write_var("BootNext", b"")
        log("已清除指向实验启动项的 BootNext。")
    return [f"Boot{slot:04X}" for slot in slots]


def cmd_uninstall(args) -> int:
    require_admin()
    removed = remove_expose_boot_entries()
    if removed:
        log("已移除实验启动项：" + ", ".join(removed))
    else:
        log("未发现实验启动项。")
    with core._esp_mounted(log=log) as letter:
        targets = [Path(f"{letter}:{EXPOSE_EFI_ESP}")]
        if args.purge_log:
            targets.append(Path(f"{letter}:{EXPOSE_LOG_ESP}"))
        for p in targets:
            if p.exists():
                p.unlink()
                log(f"已删除：{p}")
            else:
                log(f"不存在，跳过：{p}")
    log("卸载完成（BootOrder 与解锁 EFI 未被改动）。")
    return 0


# --------------------------------------------------------------------------- #
# --read
# --------------------------------------------------------------------------- #
WIN_CHECK_HINT = (
    "Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'PCI\\VEN_10DE*' -or "
    "$_.FriendlyName -match 'High Definition Audio' } | Format-Table Status, Class, FriendlyName, InstanceId -AutoSize"
)


EXPOSE_MARKERS = ("CMPUNLOCKER-HDA-CHAIN version=", "CMPUNLOCKER-HDA-EXPOSE version=")


def _last_expose_block(text: str) -> str | None:
    """返回最近一次暴露实验的完整块（从该次的标题分隔线到日志末尾）。"""
    idx = max(text.rfind(m) for m in EXPOSE_MARKERS)
    if idx < 0:
        return None
    start = text.rfind(SEP, 0, idx)
    if start < 0:
        return text[idx:]
    return text[start + len(SEP):]


def _summarize_block(block: str) -> list[str]:
    out: list[str] = []
    m = re.search(r"CMPUNLOCKER-HDA-(?:CHAIN|EXPOSE) version=(\S+)\s+time=([^\n]+?)\s+GPU_REGISTER_WRITES=at_most_1", block)
    if m:
        out.append(f"实验 EFI 版本：{m.group(1)}    实验时间：{m.group(2).strip()}")
    m = re.search(r"NVIDIA_DISPLAY_TARGETS=(\d+)", block)
    if m:
        out.append(f"找到的 NVIDIA 显示设备（class 03xxxx）：{m.group(1)} 个")
    m = re.search(r"GATE (.*?) => gate_pass=(\w+)", block)
    if m:
        out.append(f"7 项前置条件：gate_pass={m.group(2)}（{m.group(1)}）")
    m = re.search(r"ACTION: ([^\n]+)", block)
    if m:
        out.append(f"动作：{m.group(1).strip()}")
    for pat, label in (
        (r"HDA_WRITE\s+(.*)", "写入 0x8A15C"),
        (r"FN1_BEFORE\s+(.*)", "写入前功能 1"),
        (r"FN1_AFTER\s+(.*)", "写入后功能 1"),
        (r"HDR_AFTER\s+(.*)", "写入后头 0x0C"),
        (r"POLL\s+(.*)", "轮询等待"),
        (r"PHASE1_RESULT:\s*(.*)", "阶段 1（写入）"),
        (r"UNLOCK_CHAIN:\s*(.*)", "链式解锁"),
        (r"UNLOCK_RETURNED\s+(.*)", "解锁返回"),
        (r"PHASE2_AFTER_UNLOCK\s+(.*)", "阶段 2（解锁后）"),
        (r"PHASE2_FN1\s+(.*)", "解锁后功能 1"),
        (r"PHASE2_MMIO\s+(.*)", "解锁后寄存器"),
        (r"BAR_SIZE\s+(.*)", "功能 1 BAR0 大小"),
        (r"BRIDGE\s+(.*)", "父级桥窗口"),
        (r"WINDOW_EXTEND\s+(.*)", "窗口扩展"),
        (r"FN1_BAR0\s+(.*)", "功能 1 BAR0 分配"),
        (r"FN1_CMD\s+(.*)", "功能 1 命令寄存器"),
    ):
        mm = re.search(pat, block)
        if mm:
            out.append(f"{label}：{mm.group(1).strip()}")
    m = re.search(r"(?m)^RESULT: ([A-Z_]+)(.*)", block)
    result = m.group(1) if m else ""
    if not result:
        m2 = re.search(r"EXPOSE_SUMMARY targets=\d+ (?:unlock_state=\S+ )?result=([A-Z_]+)", block)
        result = m2.group(1) if m2 else ""
    out.append("")
    out.append("结论：")
    if result == "EXPOSED_AND_ASSIGNED":
        out.append("  ✅ 功能 1（10DE:10F9 HDA 音频设备）在解锁后可见，而且已经拿到资源：")
        out.append("     父级根端口的非预取内存窗口向下扩了 1 MiB、功能 1 的 BAR0 指到新槽位、内存解码+总线主控已开。")
        out.append("     这次开机 Windows 应该能正常识别并启动这个设备。请用下面命令看它的状态/问题代码：")
        out.append("    " + WIN_CHECK_HINT)
        out.append("     若状态 OK（没有错误代码），再看设备管理器里有没有 NVIDIA High Definition Audio、音频端点里有没有它。")
        out.append("     注意：全部是易失改动——下次重启就恢复原状，功能 1 会再次隐藏。")
    elif result in ("VISIBLE_NO_ROOM", "VISIBLE_RESOURCE_SKIPPED", "VISIBLE_ASSIGN_PARTIAL", "VISIBLE_UNEXPECTED"):
        out.append(f"  ⚠️ 功能 1 已可见，但资源分配没完成（{result}）：看上面的 BRIDGE / WINDOW_EXTEND / FN1_BAR0 行，")
        out.append("     以及原始日志里的 RESOURCE 行；请把原始日志发给作者一起看。写入是易失的，重启已恢复。")
    elif result == "NOT_VISIBLE_AFTER_UNLOCK":
        out.append("  ⚠️ 解锁 EFI 返回后，用配置端口读功能 1 仍是 0xffffffff（不可见），和上次 Windows 能看到它不一致；")
        out.append("     请把原始日志发给作者分析。")
    elif result == "SKIPPED_GATE":
        out.append("  ⏭ 前置条件没有全部满足，实验按设计拒绝写入（这次没写 0x8A15C）。")
        out.append("     请看上面 GATE 行里哪一项是 false，并对照原始日志的 MMIO_BEFORE / GATE 行。")
    elif result == "ALREADY_VISIBLE":
        out.append("  功能 1 在写入前就已经可见（本次没有写 0x8A15C）。")
        out.append("  可在 Windows 里运行下面命令确认设备：")
        out.append("    " + WIN_CHECK_HINT)
    elif result in ("SKIPPED_NO_BAR", "NO_TARGET", "SKIPPED_TARGETS"):
        out.append(f"  未执行写入（{result}）：见原始日志里 BAR0 / NVIDIA_DISPLAY_TARGETS 行。")
    elif result == "NOT_VISIBLE":
        out.append("  这是旧版（v1）实验 EFI 的日志：当时只写了 0x8A15C、写入后立刻看功能 1 不可见。")
        out.append("  新版 EFI 会等解锁 EFI 返回后再检查并处理资源；请用新版重跑（--install → 重启 → --read）。")
    else:
        out.append("  没有解析到明确的 RESULT（日志可能不完整，或解锁未返回就自己进了 Windows），请看下面原始日志。")
    return out


def cmd_read(args) -> int:
    require_admin()
    with core._esp_mounted(log=log) as letter:
        log_path = Path(f"{letter}:{EXPOSE_LOG_ESP}")
        efi_path = Path(f"{letter}:{EXPOSE_EFI_ESP}")
        log(f"ESP 暴露实验 EFI：{EXPOSE_EFI_ESP} -> {'存在' if efi_path.is_file() else '不存在'}")
        if not log_path.is_file():
            log(f"ESP 上还没有实验日志：{EXPOSE_LOG_ESP}")
            log("")
            try:
                for line in _expose_state_text():
                    log(line)
            except Exception as exc:
                log(f"（读取固件启动项状态失败：{type(exc).__name__}: {exc}）")
            log("")
            try:
                h = _boot_helper()
                order = _boot_order(h)
                armed = any(s in order for s in _expose_slots(h))
            except Exception:
                armed = None
            if armed:
                log("实验启动项已经在启动顺序里，但还没有日志：说明 --install 之后还没重启过。")
                log("请用“开始菜单 → 重启”重启一次（不要用“关机再开”），再回来执行 --read。")
            elif armed is False:
                log("实验启动项还没写进固件启动顺序：请先执行 py -3.12 hda_expose.py --install，")
                log("然后用“开始菜单 → 重启”重启一次，再回来 --read。")
            else:
                log("请先执行：py -3.12 hda_expose.py --install，然后用“开始菜单 → 重启”重启一次，再回来 --read。")
            return 2
        raw = log_path.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        log(f"实验日志：{EXPOSE_LOG_ESP}（{len(raw)} 字节，{len(text)} 字符）")
    disarmed: list[int] = []
    disarm_err = ""
    try:
        disarmed = disarm_expose_boot()
    except Exception as exc:
        disarm_err = f"{type(exc).__name__}: {exc}"
    block = _last_expose_block(text)
    log("")
    if block is None:
        log("日志里没有找到 CMPUNLOCKER-HDA-EXPOSE 记录；下面显示原始内容供排查：")
        log(text[-4000:])
        return 3
    log("=== 最近一次暴露实验结果（中文解读）===")
    for line in _summarize_block(block):
        log(line)
    log("")
    log("=== 最近一次原始日志（完整）===")
    log(SEP + block)
    if not args.brief:
        n_runs = text.count("CMPUNLOCKER-HDA-EXPOSE version=")
        if n_runs > 1:
            log("")
            log(f"（日志共保留 {n_runs} 次实验记录，以上只显示最近一次；完整历史请直接查看 ESP 的 {EXPOSE_LOG_ESP}）")
    log("")
    if disarm_err:
        log(f"注意：自动把实验项移出启动顺序失败（{disarm_err}）。")
        log("请手动执行一次：py -3.12 hda_expose.py --uninstall，避免以后每次开机都先跑实验。")
    elif disarmed:
        log("已把实验项移出启动顺序（" + ", ".join(f"Boot{x:04X}" for x in disarmed) + "）：")
        log("以后开机直接走正常的“40HX Unlock”解锁，不再自动跑实验；实验项定义与实验 EFI 仍保留，")
        log("如需彻底清理可执行：py -3.12 hda_expose.py --uninstall")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="40HX 隐藏 HDA 暴露实验 EFI 的部署与结果读取（单次易失写 0x8A15C=0x4000000F，30HX 参照）",
    )
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--install", action="store_true", help="复制实验 EFI 到 ESP，并把实验项临时插到 BootOrder 第一位（重启后先跑一次实验）")
    g.add_argument("--read", action="store_true", help="读取 ESP 上的 HDAEXP.TXT 并给出中文解读（读完自动把实验项移出启动顺序）")
    g.add_argument("--status", action="store_true", help="查看 BootOrder / BootNext / 实验启动项状态（只读）")
    g.add_argument("--uninstall", action="store_true", help="删除 ESP 上的实验 EFI 和实验启动项")
    parser.add_argument("--force", action="store_true", help="--install 时允许实验 EFI 哈希与脚本记录不一致")
    parser.add_argument("--purge-log", action="store_true", help="--uninstall 时同时删除 HDAEXP.TXT（默认保留）")
    parser.add_argument("--brief", action="store_true", help="--read 时省略“历史记录条数”提示")
    args = parser.parse_args(argv)
    try:
        if args.install:
            return cmd_install(args)
        if args.read:
            return cmd_read(args)
        if args.status:
            return cmd_status(args)
        if args.uninstall:
            return cmd_uninstall(args)
    except SystemExit:
        raise
    except Exception as exc:
        log(f"错误：{type(exc).__name__}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
