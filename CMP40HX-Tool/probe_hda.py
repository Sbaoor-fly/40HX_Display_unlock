#!/usr/bin/env python3
"""只读 HDA/音频探测 EFI 的部署与结果读取工具（研究用途，不改任何解锁配置）。

配合 assets/vendor/v321/efi/40HXPROBE.EFI（源码补丁：assets/vendor/cmpunlocker-v3.2.1-probe.patch）：

  * 探测 EFI 只做“读”：读取 PCI 配置空间与 BAR0 寄存器
    （0x8A000 PCFG1_ID、0x8A008 PCFG1 类/版本、0x88488、0x8800C、0x8A15C SOR 音频掩码等），
    把结果追加写入 ESP 的 \\EFI\\40HX\\PROBE.TXT，然后链式启动已部署的
    \\EFI\\40HX\\40HXUNLK.EFI（正常解锁 EFI）。所以这一次启动仍会照常解锁并进入桌面。
    写操作只有：写 PROBE.TXT；若固件没打开 BAR0 内存解码，则只把 PCI Command 的
    Memory Space 位打开（不碰 GPU 寄存器、不碰启动项）。EFI 本体不写 NV 寄存器。

  * 本脚本负责：
      --install    复制探测 EFI 到 ESP，并把“40HX HDA Probe”启动项临时插到 BootOrder
                   第一位（其余启动顺序不变；不写 BootNext）。下次开机固件先跑探测 EFI，
                   探测完由它自己接回 \\EFI\\40HX\\40HXUNLK.EFI 解锁，再进桌面。
      --read       读取 \\EFI\\40HX\\PROBE.TXT（最近一次结果），中文解读 + 原始日志；
                   读完后自动把探测项移出 BootOrder（恢复正常开机；探测项定义保留，
                   不再影响以后启动；探测 EFI 本体保留，下次 --install 可复用）。
      --status     查看当前 BootOrder / BootNext / 探测启动项（只读）
      --uninstall  删除 ESP 上的探测 EFI 与探测启动项（PROBE.TXT 默认保留）

用法（需要用“以管理员身份运行”的终端）:
  py -3.12 probe_hda.py --install
  （用“开始菜单 → 重启”；不要用“关机再开”，快速启动可能跳过这次探测）
  （进桌面后）
  py -3.12 probe_hda.py --read
  py -3.12 probe_hda.py --uninstall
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

PROBE_DESC = "40HX HDA Probe"
PROBE_EFI_ESP = r"\EFI\40HX\40HXPROBE.EFI"
PROBE_LOG_ESP = r"\EFI\40HX\PROBE.TXT"
PROBE_SRC = HERE / "assets" / "vendor" / "v321" / "efi" / "40HXPROBE.EFI"
UNLOCK_EFI_ESP = r"\EFI\40HX\40HXUNLK.EFI"
# 当前随仓库发布的探测 EFI 哈希（重新自编译后可用 --force 跳过校验）
EXPECTED_PROBE_SHA256 = "71fa1a89f390de847e265f732efa60512060f9799baba198e4bf65050649b8fc"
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
# --install
# --------------------------------------------------------------------------- #
def deploy_probe_efi(force: bool = False) -> str:
    """把探测 EFI 复制到 ESP 的 \\EFI\\40HX\\40HXPROBE.EFI（暂存 + 回读校验）。"""
    if not PROBE_SRC.is_file():
        raise RuntimeError(f"找不到探测 EFI：{PROBE_SRC}")
    data = PROBE_SRC.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    log(f"探测 EFI：{PROBE_SRC}（{len(data)} 字节，SHA256 {sha}）")
    if EXPECTED_PROBE_SHA256 and sha != EXPECTED_PROBE_SHA256 and not force:
        raise RuntimeError(
            f"探测 EFI 哈希与脚本记录不一致（预期 {EXPECTED_PROBE_SHA256[:16]}…，实际 {sha[:16]}…）。"
            "如果这是你重新编译的版本，请加 --force 继续。"
        )
    with core._esp_mounted(log=log) as letter:
        target = Path(f"{letter}:{PROBE_EFI_ESP}")
        target.parent.mkdir(parents=True, exist_ok=True)
        stage = target.parent / f".40HXPROBE.stage-{os.getpid()}-{int(time.time())}"
        try:
            with open(stage, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            if _sha256_file(stage) != sha:
                raise RuntimeError("暂存文件回读 SHA256 不一致，未替换（请检查 ESP 空间/磁盘）。")
            if target.exists() and _sha256_file(target) == sha:
                log(f"ESP 上已有相同版本的探测 EFI：{PROBE_EFI_ESP}")
                stage.unlink(missing_ok=True)
            else:
                if target.exists():
                    bak = target.with_name("40HXPROBE.EFI.bak-" + time.strftime("%Y%m%d-%H%M%S"))
                    shutil.copyfile(target, bak)
                    log(f"已备份旧探测 EFI 到：{bak}")
                os.replace(stage, target)
                if _sha256_file(target) != sha:
                    raise RuntimeError("写入 ESP 后 SHA256 校验不一致（请检查 ESP 空间或磁盘）。")
                log(f"已写入 ESP：{PROBE_EFI_ESP}（回读哈希一致）")
        finally:
            if stage.exists():
                try:
                    stage.unlink()
                except OSError:
                    pass
        unlock = Path(f"{letter}:{UNLOCK_EFI_ESP}")
        if unlock.is_file():
            log(f"解锁 EFI 已就位：{UNLOCK_EFI_ESP}（探测后会自动链式启动它，继续正常解锁）")
        else:
            log(f"警告：ESP 上找不到 {UNLOCK_EFI_ESP}；探测后将退回直接启动 Windows Boot Manager（该次不会解锁）。")
        existing_log = Path(f"{letter}:{PROBE_LOG_ESP}")
        if existing_log.is_file():
            log(f"已有历史探测日志 {PROBE_LOG_ESP}（{existing_log.stat().st_size} 字节），新结果会追加在后面。")
    return PROBE_EFI_ESP


# --------------------------------------------------------------------------- #
# 固件启动项：把探测项临时放到 BootOrder 第一位（不用 BootNext）
#
# 不写 BootNext 的原因：
#   ① v3.2.1 的 core.arm_oneshot() 已改为“只确保 40HX Unlock 置顶”，不再创建一次性
#      启动项（旧版 probe_hda.py 调它，结果什么都没装，重启后不会跑探测）；
#   ② 部分主板固件在 BootNext 链式启动后会把 Windows Boot Manager 重置回 BootOrder
#      第一（上游记录过“二次重启黑屏”）。所以这里直接改 BootOrder：探测项排第一，
#      其余顺序原样保留。探测 EFI 自己会接回解锁 EFI，所以即使顺序没恢复，也只是每次
#      开机多跑一次只读探测，不会丢解锁；--read / --uninstall 再把它移出。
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


def _probe_slots(h) -> list[int]:
    """所有描述为 40HX HDA Probe 或路径含 40HXPROBE.EFI 的 Boot#### 槽位。"""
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
        if desc == PROBE_DESC or "40hxprobe.efi" in path_txt:
            slots.append(slot)
    return slots


def arm_probe_boot() -> int:
    """把探测启动项插到 BootOrder 第一位（其余顺序不变），不写 BootNext。返回槽位号。"""
    h = _boot_helper()
    order = _boot_order(h)
    hd_node = h.find_esp_hd_node()  # 复用 Windows Boot Manager 的 GPT ESP 设备节点
    slots = _probe_slots(h)
    slot = slots[0] if slots else None
    opt = h.build_load_option(hd_node, PROBE_DESC, PROBE_EFI_ESP)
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
        # 尽量回滚，避免留下半截修改
        with contextlib.suppress(Exception):
            h.write_var("BootOrder", struct.pack(f"<{len(order)}H", *order) if order else b"")
        raise RuntimeError("写入 BootOrder 后回读不一致，已尝试还原原顺序。")
    # 清掉旧版本可能残留的、指向探测槽的 BootNext（其他 BootNext 不动）
    bn = h.read_var("BootNext")
    if bn and len(bn) == 2 and struct.unpack("<H", bn)[0] == slot:
        h.write_var("BootNext", b"")
    return slot


def disarm_probe_boot() -> list[int]:
    """把探测槽位从 BootOrder 移出（不删 Boot#### 定义）。返回被移出顺序的槽位。"""
    h = _boot_helper()
    slots = set(_probe_slots(h))
    if not slots:
        return []
    order = _boot_order(h)
    removed = [x for x in order if x in slots]
    if removed:
        kept = [x for x in order if x not in slots]
        packed = struct.pack(f"<{len(kept)}H", *kept)
        h.write_var("BootOrder", packed)
        if h.read_var("BootOrder") != packed:
            raise RuntimeError("把探测项移出 BootOrder 后回读不一致。")
    bn = h.read_var("BootNext")
    if bn and len(bn) == 2 and struct.unpack("<H", bn)[0] in slots:
        h.write_var("BootNext", b"")
    return removed


def _probe_state_text() -> list[str]:
    h = _boot_helper()
    order = _boot_order(h)
    bn = h.read_var("BootNext")
    next_slot = struct.unpack("<H", bn)[0] if bn and len(bn) == 2 else None
    slots = _probe_slots(h)
    lines = ["== 探测启动项（40HX HDA Probe）=="]
    lines.append("BootOrder（槽位号）：" + (" → ".join(f"Boot{x:04X}" for x in order) if order else "(读不到)"))
    lines.append("BootNext：" + (f"Boot{next_slot:04X}" if next_slot is not None else "无（本工具不使用 BootNext）"))
    if not slots:
        lines.append("探测项：未注册（还没执行过 --install，或已 --uninstall）")
    for slot in slots:
        if slot in order:
            pos = order.index(slot) + 1
            tail = "（下次开机会先跑探测）" if pos == 1 else ""
            lines.append(f"探测项：Boot{slot:04X} 已注册，在启动顺序第 {pos} 位{tail}")
        else:
            lines.append(f"探测项：Boot{slot:04X} 已注册，不在启动顺序里（不影响正常开机）")
    return lines


def cmd_install(args) -> int:
    require_admin()
    deploy_probe_efi(force=args.force)
    log("")
    log("正在把探测启动项临时插到固件启动顺序第一位（改 BootOrder，不写 BootNext）……")
    slot = arm_probe_boot()
    log(f"已写入并校验：Boot{slot:04X} “{PROBE_DESC}” → {PROBE_EFI_ESP}，排在 BootOrder 第一位，其余顺序不变。", "ok")
    log("")
    log("已就绪。现在请用“开始菜单 → 重启”重启电脑：")
    log("  · 建议直接点“重启”；不要用“关机再开”（Windows 快速启动属于休眠唤醒，可能跳过这次探测）。")
    log("  · 重启后会自动：只读探测 → 写 \\EFI\\40HX\\PROBE.TXT → 接回解锁 EFI → 进入已解锁的桌面。")
    log("  · 若探测 EFI 出错，固件会自动尝试下一个启动项（解锁 EFI），不会卡住开机。")
    log("进入桌面后执行：py -3.12 probe_hda.py --read（读完后会自动把探测项移出启动顺序，恢复正常开机）")
    return 0


# --------------------------------------------------------------------------- #
# --status
# --------------------------------------------------------------------------- #
def cmd_status(args) -> int:
    require_admin()
    core.boot_status(log=log)
    log("")
    for line in _probe_state_text():
        log(line)
    return 0


# --------------------------------------------------------------------------- #
# --uninstall
# --------------------------------------------------------------------------- #
def remove_probe_boot_entries() -> list[str]:
    """删除所有描述为 40HX HDA Probe 或路径含 40HXPROBE.EFI 的启动项（含非 BootOrder 槽位）。"""
    h = _boot_helper()
    order = _boot_order(h)
    slots = _probe_slots(h)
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
            raise RuntimeError("移除探测启动项后 BootOrder 回读不一致")
    bn = h.read_var("BootNext")
    if bn and len(bn) == 2 and struct.unpack("<H", bn)[0] in slots:
        h.write_var("BootNext", b"")
        log("已清除指向探测启动项的 BootNext。")
    return [f"Boot{slot:04X}" for slot in slots]


def cmd_uninstall(args) -> int:
    require_admin()
    removed = remove_probe_boot_entries()
    if removed:
        log("已移除探测启动项：" + ", ".join(removed))
    else:
        log("未发现探测启动项。")
    with core._esp_mounted(log=log) as letter:
        targets = [Path(f"{letter}:{PROBE_EFI_ESP}")]
        if args.purge_log:
            targets.append(Path(f"{letter}:{PROBE_LOG_ESP}"))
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
def _last_probe_block(text: str) -> str | None:
    """返回最近一次探测的完整块（从该次的标题分隔线到日志末尾）。"""
    idx = text.rfind("CMPUNLOCKER-PROBE version=")
    if idx < 0:
        return None
    start = text.rfind(SEP, 0, idx)
    if start < 0:
        return text[idx:]
    return text[start + len(SEP):]


def _summarize_block(block: str) -> list[str]:
    out: list[str] = []
    m = re.search(r"CMPUNLOCKER-PROBE version=(\S+)\s+time=([^\n]+?)\s+GPU_REGISTER_WRITES=0", block)
    if m:
        out.append(f"探测 EFI 版本：{m.group(1)}    探测时间：{m.group(2).strip()}")
    m = re.search(r"NVIDIA_DISPLAY_TARGETS=(\d+)", block)
    if m:
        out.append(f"找到的 NVIDIA 显示设备（class 03xxxx）：{m.group(1)} 个")
    # 按 GPU 分段
    gpu_blocks = re.split(r"\n--- GPU\[", "\n" + block)
    for gb in gpu_blocks[1:]:
        head = gb.splitlines()[0].replace(" ---", "")
        gb = "--- GPU[" + gb
        out.append("")
        out.append(f"GPU[{head}")
        for pat, label in (
            (r"PCFG1_ID\s+0x8A000 = (0x[0-9A-Fa-f]+)\s+vendor=(0x[0-9A-Fa-f]+) device=(0x[0-9A-Fa-f]+) distinct_from_gpu=(\w+)",
             "PCFG1 0x8A000（HDA 影子 ID）"),
            (r"PCFG1_CLASS\s+0x8A008 = (0x[0-9A-Fa-f]+)\s+class=(0x[0-9A-Fa-f]+) is_hda_040300=(\w+)",
             "PCFG1 0x8A008（类别/版本）"),
            (r"CTRL_488\s+0x88488 = (0x[0-9A-Fa-f]+)\s+equals_0x02000000=(\w+)",
             "0x88488"),
            (r"SOR_EXPOSED\s+0x8A15C = (0x[0-9A-Fa-f]+)\s+is_zero=(\w+)",
             "0x8A15C（SOR 音频能力掩码）"),
            (r"XVE_HDR\s+0x8800C = (0x[0-9A-Fa-f]+)\s+equals_cfg_0x0C=(\w+)",
             "0x8800C（头镜像）"),
        ):
            mm = re.search(pat, gb)
            if mm:
                out.append("  " + label + "：" + "  ".join(mm.groups()))
        for line in gb.splitlines():
            if line.strip().startswith("HDA_SHADOW:"):
                out.append("  " + line.strip())
            elif line.strip().startswith("GATE_30HX_STYLE:"):
                out.append("  " + line.strip())
        mm = re.search(r"PCIE_FN1\s+id=([0-9a-fA-F]+)\s+class=([0-9a-fA-F]+)\s+bar0=([0-9a-fA-F]+)\s+visible=(\w+)", gb)
        if mm:
            out.append(f"  PCI 功能 1：id=0x{mm.group(1)} class=0x{mm.group(2)} visible={mm.group(4)}")
        mm = re.search(r"BAR0\s+base=(0x[0-9a-fA-F]+)", gb)
        if mm:
            out.append(f"  BAR0 基址：{mm.group(1)}")
        mm = re.search(r"BAR0_PCI_CMD (.*)", gb)
        if mm:
            out.append("  BAR0 解码状态：" + mm.group(1).strip())
    # 音频类 PCI 功能
    audio_funcs = [ln.strip() for ln in block.splitlines() if "<-- AUDIO CLASS" in ln]
    out.append("")
    mm = re.search(r"NVIDIA_PCI_FUNCTIONS count=(\d+)", block)
    if mm:
        out.append(f"全总线 NVIDIA PCI 功能数：{mm.group(1)}；其中音频类（0x0403xx）：{len(audio_funcs)} 个")
    for a in audio_funcs:
        out.append("  " + a)
    shadows = re.findall(r"HDA_SHADOW: (\w+)", block)
    gates = re.findall(r"gate_would_pass=(\w+)", block)
    out.append("")
    out.append("解读提示：")
    if not shadows:
        out.append("  没有解析到 HDA_SHADOW 行：探测可能没找到 NVIDIA 显示设备，或日志不完整。请看下方原始日志。")
    else:
        states = set(shadows)
        if states == {"ABSENT"}:
            out.append("  所有显卡的 PCFG1（0x8A000/0x8A008）都读不到隐藏的 HDA 设备，")
            out.append("  说明这块 40HX 的固件没有保留 HDA 功能影子：30HX 那种“写 0x8A15C 让音频功能出现”")
            out.append("  的办法基本没有可操作对象，建议停止音频解锁方向（更别再尝试写寄存器）。")
        elif "PRESENT" in states:
            out.append("  PCFG1 里读到了隐藏的 NVIDIA HDA 设备（class 0x040300），和 30HX 实验的前提一致。")
            out.append("  但这只是第一层（影子存在），设备枚举 / 驱动 / 实际出声都还没验证；")
            out.append("  按 GATE_30HX_STYLE 的各条件看是否全部满足，再评估要不要做下一步小范围试验。")
        else:
            out.append("  PCFG1 读到了值但不是独立的 NVIDIA HDA 设备（NO_HDA_ID），说明那里不是音频影子；")
            out.append("  请把原始日志发给作者一起看。")
        if gates:
            out.append(f"  30HX 式前置条件（gate_would_pass）：{gates}")
            out.append("  注意：即使 gate_would_pass=True，也只代表“和 30HX 代码的写入前检查一致”，并不代表能出声。")
    out.append("  说明：0x8A15C 在 40HX 上被 Windows 显示驱动 dispGetFreeSorMask 当作“支持音频的 SOR 掩码”读取，")
    out.append("  并不是 30HX 代码假设的“0 才可写”；即使非 0 也不能说明现在有音频。")
    return out


def cmd_read(args) -> int:
    require_admin()
    with core._esp_mounted(log=log) as letter:
        log_path = Path(f"{letter}:{PROBE_LOG_ESP}")
        efi_path = Path(f"{letter}:{PROBE_EFI_ESP}")
        log(f"ESP 探测 EFI：{PROBE_EFI_ESP} -> {'存在' if efi_path.is_file() else '不存在'}")
        if not log_path.is_file():
            log(f"ESP 上还没有探测日志：{PROBE_LOG_ESP}")
            log("")
            try:
                for line in _probe_state_text():
                    log(line)
            except Exception as exc:
                log(f"（读取固件启动项状态失败：{type(exc).__name__}: {exc}）")
            log("")
            try:
                h = _boot_helper()
                order = _boot_order(h)
                armed = any(s in order for s in _probe_slots(h))
            except Exception:
                armed = None
            if armed:
                log("探测项已经在启动顺序里，但还没有日志：说明 --install 之后还没重启过。")
                log("请用“开始菜单 → 重启”重启一次（不要用“关机再开”），再回来执行 --read。")
            elif armed is False:
                log("探测项还没写进固件启动顺序（旧版 --install 用错了接口，实际没装上启动项）。")
                log("请重新执行：py -3.12 probe_hda.py --install，然后“开始菜单 → 重启”，再回来 --read。")
            else:
                log("请先执行：py -3.12 probe_hda.py --install，然后用“开始菜单 → 重启”重启一次，再回来 --read。")
            return 2
        raw = log_path.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        log(f"探测日志：{PROBE_LOG_ESP}（{len(raw)} 字节，{len(text)} 字符）")
    disarmed: list[int] = []
    disarm_err = ""
    try:
        disarmed = disarm_probe_boot()
    except Exception as exc:
        disarm_err = f"{type(exc).__name__}: {exc}"
    block = _last_probe_block(text)
    log("")
    if block is None:
        log("日志里没有找到 CMPUNLOCKER-PROBE 记录；下面显示原始内容供排查：")
        log(text[-4000:])
        return 3
    log("=== 最近一次探测结果（中文解读）===")
    for line in _summarize_block(block):
        log(line)
    log("")
    log("=== 最近一次原始日志（完整）===")
    log(SEP + block)
    if not args.brief:
        n_runs = text.count("CMPUNLOCKER-PROBE version=")
        if n_runs > 1:
            log("")
            log(f"（日志共保留 {n_runs} 次探测记录，以上只显示最近一次；完整历史请直接查看 ESP 的 {PROBE_LOG_ESP}）")
    log("")
    if disarm_err:
        log(f"注意：自动把探测项移出启动顺序失败（{disarm_err}）。")
        log("请手动执行一次：py -3.12 probe_hda.py --uninstall，避免以后每次开机都先跑探测。")
    elif disarmed:
        log("已把探测项移出启动顺序（" + ", ".join(f"Boot{x:04X}" for x in disarmed) + "）：")
        log("以后开机直接走正常的“40HX Unlock”解锁，不再自动探测；探测项定义与探测 EFI 仍保留，")
        log("如需彻底清理可执行：py -3.12 probe_hda.py --uninstall")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="40HX 只读 HDA/音频探测 EFI 的部署与结果读取（只读探测，不改解锁配置）",
    )
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--install", action="store_true", help="复制探测 EFI 到 ESP，并把探测项临时插到 BootOrder 第一位（重启后先跑一次探测）")
    g.add_argument("--read", action="store_true", help="读取 ESP 上的 PROBE.TXT 并给出中文解读（读完自动把探测项移出启动顺序）")
    g.add_argument("--status", action="store_true", help="查看 BootOrder / BootNext / 探测启动项状态（只读）")
    g.add_argument("--uninstall", action="store_true", help="删除 ESP 上的探测 EFI 和探测启动项")
    parser.add_argument("--force", action="store_true", help="--install 时允许探测 EFI 哈希与脚本记录不一致")
    parser.add_argument("--purge-log", action="store_true", help="--uninstall 时同时删除 PROBE.TXT（默认保留）")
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
