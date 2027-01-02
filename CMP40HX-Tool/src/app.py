"""小小怪40HX一键解锁工具 —— Tkinter 图形界面。"""

from __future__ import annotations

import json
import queue
import re
import threading
import time
import webbrowser
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

import core
import reset_all

# 配色：浅色扁平风（蓝灰底 + 纯白卡片 + 蓝色主按钮，恢复经典配色）
BG = "#eef2f7"
CARD = "#ffffff"
BORDER = "#d7dee8"
TEXT = "#0f172a"
MUTED = "#64748b"
ACCENT = "#1d4ed8"
ACCENT_DARK = "#1e40af"
NAVY = "#0f172a"
OK = "#15803d"
AMBER = "#b45309"
BAD = "#b91c1c"
GRAY = "#94a3b8"
SUBTLE = "#f8fafc"
SOFT_BLUE = "#eff6ff"
SOFT_BLUE_BORDER = "#bfdbfe"
SOFT_AMBER = "#fffbeb"
SOFT_AMBER_BORDER = "#fde68a"
SOFT_NOTE = "#f0f9ff"
SOFT_NOTE_FG = "#075985"
CARD_HOVER_BORDER = "#b9c9dc"
ENV_CELL_BG = "#f8fafc"
ENV_CELL_BORDER = "#e2e8f0"

# 统一按钮颜色令牌：normal / hover / active / disabled / border。
BTN_STYLES = {
    "primary": {
        "bg": ACCENT, "fg": "#ffffff", "hover": ACCENT_DARK, "active": "#1e3a8a",
        "disabled_bg": "#bfdbfe", "disabled_fg": "#ffffff", "border": ACCENT,
    },
    "secondary": {
        "bg": "#e2e8f0", "fg": TEXT, "hover": "#cbd5e1", "active": "#cbd5e1",
        "disabled_bg": "#f1f5f9", "disabled_fg": GRAY, "border": "#cbd5e1",
    },
    "danger": {
        "bg": "#fee2e2", "fg": BAD, "hover": "#fecaca", "active": "#fecaca",
        "disabled_bg": "#f8fafc", "disabled_fg": GRAY, "border": "#fecaca",
    },
    "success": {
        "bg": OK, "fg": "#ffffff", "hover": "#166534", "active": "#166534",
        "disabled_bg": "#bbf7d0", "disabled_fg": "#ffffff", "border": OK,
    },
    "ghost": {
        "bg": CARD, "fg": ACCENT, "hover": SOFT_BLUE, "active": SOFT_BLUE,
        "disabled_bg": CARD, "disabled_fg": GRAY, "border": SOFT_BLUE_BORDER,
    },
}

# 首次启动 / 没有历史 config.json 时的默认选择；已保存的显式选择仍优先（force_j5=true 会保留）。
# v1.3.13：默认不勾选强制连接 J5，避免干扰 J1 原生 DP 输出；仅无信号降级时才手动勾选。
# v1.4.0：EFI 全部改用上游官方 v3.2.1 FULL（不再自带/使用自编译旧 EFI）。
DEFAULT_FORCE_J5 = False
# v1.3.15：Gen3 与“电源计划”拆开：Gen3 优化默认勾选；切换高性能电源计划单独一项且默认不勾选。
DEFAULT_GEN3_IN_ONECLICK = True
DEFAULT_POWER_PLAN = False
# v1.4.0 一键流程默认项：高刷恒频修复默认开；重启后自动续跑默认开。
DEFAULT_STRIPE_FIX = True
DEFAULT_RESUME = True
# v1.4.4 一键流程默认项：默认勾选“2070 / 2060S 模式”（方案 A + DEVID.CFG=1，官方驱动）；
# 驱动包缺失时启动 / 切换 / 执行一键都会弹窗提醒。
DEFAULT_DRIVER_ROUTE = "A"
DEFAULT_DEVID_SWAP = True
# 配置迁移版本：<2 的旧 config.json 按新默认处理 Gen3 / 电源计划；<3 的旧配置里 efi_builtin=allinone 迁移为 v321；
# <4 的旧配置默认切到 2070 / 2060S 模式（方案 A + DEVID 开）。
CFG_VERSION = 4

DEV_SHORT_LABELS = {
    "1f0b": "1F0B（原生）",
    "1f07": "1F07（2070）",
    "1f06": "1F06（2060S）",
}
DEVID_STATE_LABELS = {
    "enabled": "1（2070 / 2060S 模式）",
    "disabled": "0（原生 1F0B）",
    "missing": "未写入（未启用）",
    "invalid": "内容无效",
    "unknown": "未知",
}

# 启动风险提示弹窗（扁平化浅色主题 Toplevel 使用）
STARTUP_RISK_TITLE = "风险提示 · 操作前必读"
STARTUP_RISK_SECTIONS = (
    (
        "【操作有风险】",
        "本工具会修改 Windows 注册表（显示类设备键）、ESP 分区（EFI 与 GEN3 / REBAR / DEVID 策略文件）、"
        "UEFI 启动项（BootOrder / BootNext）以及电源 / PCIe 设置。\n"
        "操作前请务必：① 备份 ESP；② 确保有核显 / 远程桌面 / Windows 恢复 U 盘可以进入系统；③ 关闭 Secure Boot。",
    ),
    (
        "【接口点不亮，原因有很多 —— 不一定是软件问题】",
        "• 接口氧化 / 锈死：矿卡 J5、J1（DP 的 AUX Pin 15 / 17）长期暴露易氧化生锈，需先清理至导通。\n"
        "• 接口不干净：积灰、异物、氧化膜造成接触不良，请断电后用无水酒精 / 精密清洁剂清理并彻底晾干。\n"
        "• 接触不良 / 线材问题：重新插紧、换线；J1 原生 DP 请用 DP 线直连显示器，不要用 DP→HDMI 转接。\n"
        "• 显示器 / 信号源：确认输入源正确、EDID 可读、线材带宽足够，建议交叉换线 / 换屏验证。\n"
        "• 解锁状态：解锁是易失性的，不要使用睡眠 S3；断电或重新 POST 后需重新走解锁启动项。",
    ),
)
STARTUP_RISK_TEXT = "\n\n".join(f"{h}\n{b}" for h, b in STARTUP_RISK_SECTIONS)

# 作者与项目链接（“3 · 关于作者”页）
AUTHOR_NAME = "sbaoor"
AUTHOR_GITHUB = "https://github.com/Sbaoor-fly"
PROJECT_REPO_URL = "https://github.com/Sbaoor-fly/40HX_Display_unlock"
PROJECT_RELEASES_URL = PROJECT_REPO_URL + "/releases"
PROJECT_ISSUES_URL = PROJECT_REPO_URL + "/issues"
PROJECT_ACTIONS_URL = PROJECT_REPO_URL + "/actions"
UPSTREAM_CAT3399_URL = "https://github.com/cat3399/cmp40hx-display-unlock"
UPSTREAM_CYRIDD_URL = "https://github.com/Cyridd/cmpunlocker"


# v1.6.7：第一页按部署状态显示「安装界面」（未安装）或「修改界面」（已安装）——卡片显示顺序
PAGE_LAYOUT_INSTALL = (
    "oneshot", "tools", "manual_sep", "manual_note", "display", "deploy", "audio", "tune", "note",
)
PAGE_LAYOUT_MODIFY = (
    "state", "restore", "reapply", "audio", "deploy", "display", "tune", "oneshot", "tools", "note",
)
PAGE_CFG_TEXT = {"enabled": "启用", "disabled": "关闭", "missing": "未写入", "invalid": "无效"}


class App(tk.Tk):
    def __init__(self, startup_popup: bool = True) -> None:
        super().__init__()
        self._startup_popup = bool(startup_popup)
        self._risk_win = None
        self._mode_win = None
        self._dl_win = None
        self._dl_q = None
        self._dl_cancel = None
        self._dl_thread = None
        self._driver_reminder_shown = False
        self._installer_info: dict | None = None
        self._devid_state: str | None = None
        self.font = self._pick_font()
        self.title(f"{core.APP_NAME} v{core.APP_VERSION}")
        self.geometry("1060x820")
        self.minsize(960, 640)
        self.configure(bg=BG)
        self._set_window_icon()

        self.work_dir = core.WORK_DIR
        self.work_dir.mkdir(parents=True, exist_ok=True)
        (self.work_dir / "logs").mkdir(exist_ok=True)
        self.log_file = open(
            self.work_dir / "logs" / f"run-{time.strftime('%Y%m%d-%H%M%S')}.log",
            "a",
            encoding="utf-8",
        )
        # 「清除所有改动」会删除 %LOCALAPPDATA%\CMP40HX-Unlock；成功后禁止关闭时再写回 config.json
        self._suppress_cfg_save = False

        self.cfg = self._load_cfg()
        self._q: queue.Queue = queue.Queue()
        self.busy = False
        self._action_buttons: list[tk.Button] = []
        self.env_cache: dict = {}
        self._chip_states: dict[str, tuple[str, str]] = {}
        self._env_expanded = False
        self._log_expanded = True
        self._log_sash: int | None = None
        self._tab_yview: dict[int, float] = {}
        self._tab_inited: set[int] = set()
        self._current_tab = 0
        self.author_link_labels: dict[str, tk.Label] = {}
        self._tooltips: dict[tk.Misc, str] = {}
        self._tip_win = None
        self._tip_after = None
        self._inputs_setting = False

        # 变量
        self.force_j5 = tk.BooleanVar(value=DEFAULT_FORCE_J5)
        self.persist_unlock = tk.BooleanVar(value=True)
        self.gen3_in_oneclick = tk.BooleanVar(value=DEFAULT_GEN3_IN_ONECLICK)
        self.apply_power_plan = tk.BooleanVar(value=DEFAULT_POWER_PLAN)
        self.enable_rebar = tk.BooleanVar(value=False)
        self.devid_swap = tk.BooleanVar(value=DEFAULT_DEVID_SWAP)
        self.stripe_fix = tk.BooleanVar(value=DEFAULT_STRIPE_FIX)
        self.resume_after_reboot = tk.BooleanVar(value=DEFAULT_RESUME)
        self.driver_route = tk.StringVar(value=DEFAULT_DRIVER_ROUTE)
        self.driver_exe = tk.StringVar()
        self.installer_exe = tk.StringVar()
        # v1.4.8（上游 v3.2.1）：仅 Gen2 / V19 启用 GSP / 原始 VBIOS dump
        self.pcie_gen2 = tk.BooleanVar(value=False)
        self.display_gsp = tk.BooleanVar(value=False)
        # v1.5.0（上游 7d56b33）：J1 DP++（被动 DP→HDMI 转接线；默认不勾）
        self.display_dpplus = tk.BooleanVar(value=False)
        # v1.6.1：音频输出合并进解锁 EFI（AUDIO.CFG；默认不勾，实验性）
        self.audio_unlock = tk.BooleanVar(value=False)
        self.vbios_dump = tk.StringVar()
        # v1.7.0（上游 v3.3.0）：RTX 2070 软件 VBIOS 配置（自备 222744.rom，自动 P8 Gen1 ↔ P5 Gen2 ↔ P3 Gen3）
        self.rtx2070_mode = tk.BooleanVar(value=False)
        self.rtx2070_rom = tk.StringVar()
        # v1.4.8：SM 解锁切换（True=官方 EFI + SM.CFG=1 → 36 SM；False=自编译 EFI + SM.CFG=0 → 34 SM）
        self.sm_unlock = tk.BooleanVar(value=True)
        # v1.4.8：方案 A 装官方驱动前清理旧 NVIDIA 驱动残留（仅单张 N 卡时执行）
        self.clean_driver = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="就绪")
        self._verify_result: dict | None = None
        self._driver_info: dict | None = None
        self._env_gen = 0

        self._build_ui()
        self._apply_cfg()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind_all("<MouseWheel>", self._on_mousewheel)
        self.nb.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self.after(120, self._refresh_env)
        self.after(60, self._drain)
        if self._startup_popup:
            self.after(350, self._show_startup_risk)

    # ------------------------------------------------------------------ #
    # 基础工具
    # ------------------------------------------------------------------ #
    @staticmethod
    def _pick_font() -> str:
        try:
            fams = set(tkfont.families())
        except Exception:
            return "TkDefaultFont"
        for name in ("Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "SimHei"):
            if name in fams:
                return name
        return "TkDefaultFont"

    def _set_window_icon(self) -> None:
        """设置窗口/任务栏图标（assets/icon.ico，多尺寸；失败不影响运行）。"""
        self._icon_loaded = False
        try:
            ico = core.resource_path("assets/icon.ico")
            if ico.is_file():
                self.iconbitmap(str(ico))
                self._icon_loaded = True
                return
        except Exception:
            pass
        try:
            png = core.resource_path("assets/icon.png")
            if png.is_file():
                self._icon_photo = tk.PhotoImage(file=str(png))
                self.iconphoto(True, self._icon_photo)
                self._icon_loaded = True
        except Exception:
            pass

    def _load_cfg(self) -> dict:
        try:
            return json.loads((self.work_dir / "config.json").read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _apply_cfg(self) -> None:
        c = self.cfg or {}
        if "force_j5" in c:
            self.force_j5.set(bool(c.get("force_j5")))
        if c.get("persist_unlock") is False:
            self.persist_unlock.set(False)
        cfg_ver = int(c.get("cfg_version") or 0)
        if "gen3_in_oneclick" in c and cfg_ver >= CFG_VERSION:
            self.gen3_in_oneclick.set(bool(c.get("gen3_in_oneclick")))
        if cfg_ver >= CFG_VERSION and "apply_power_plan" in c:
            self.apply_power_plan.set(bool(c.get("apply_power_plan")))
        # cfg_ver < 2：旧版一键执行把 Gen3 与电源计划绑在一起（默认不勾），v1.3.15 拆分后按新默认
        # （Gen3 勾选、电源计划不勾选），避免旧 config 的 gen3_in_oneclick=false 误关 Gen3。
        if "enable_rebar" in c:
            self.enable_rebar.set(bool(c.get("enable_rebar")))
        # v1.4.0 新选项：旧配置没有这些键时保持默认（高刷修复开 / 续跑开）
        if "stripe_fix" in c:
            self.stripe_fix.set(bool(c.get("stripe_fix")))
        if "resume_after_reboot" in c:
            self.resume_after_reboot.set(bool(c.get("resume_after_reboot")))
        # v1.4.4：默认勾选“2070 / 2060S 模式”（方案 A + DEVID.CFG=1）；<4 的旧配置统一迁移到新默认，
        # 之后用户手动改过并保存（cfg_version=4）则按保存值。
        if cfg_ver >= CFG_VERSION:
            if "devid_swap" in c:
                self.devid_swap.set(bool(c.get("devid_swap")))
            if str(c.get("driver_route") or "").upper() in ("A", "B"):
                self.driver_route.set(str(c.get("driver_route")).upper())
        else:
            self.devid_swap.set(DEFAULT_DEVID_SWAP)
            self.driver_route.set(DEFAULT_DRIVER_ROUTE)
        if c.get("driver_exe"):
            self.driver_exe.set(c["driver_exe"])
        if c.get("installer_exe") and Path(c["installer_exe"]).is_file():
            self.installer_exe.set(c["installer_exe"])
        if "pcie_gen2" in c:
            self.pcie_gen2.set(bool(c.get("pcie_gen2")))
        if "display_gsp" in c:
            self.display_gsp.set(bool(c.get("display_gsp")))
        if "display_dpplus" in c:
            self.display_dpplus.set(bool(c.get("display_dpplus")))
        if "audio_unlock" in c:
            self.audio_unlock.set(bool(c.get("audio_unlock")))
        else:
            # 旧配置没有该键：按当前固件启动项自动判断（上一版用 hda_expose.py 启用过音频链时保持勾选）
            try:
                st_a = core.audio_output_status()
                self.audio_unlock.set(st_a.startswith("已启用") and "第一启动项" in st_a)
            except Exception:
                pass
        if "sm_unlock" in c:
            self.sm_unlock.set(bool(c.get("sm_unlock")))
        if "clean_driver" in c:
            self.clean_driver.set(bool(c.get("clean_driver")))
        if c.get("vbios_dump") and Path(c["vbios_dump"]).is_file():
            self.vbios_dump.set(c["vbios_dump"])
        if "rtx2070_mode" in c:
            self.rtx2070_mode.set(bool(c.get("rtx2070_mode")))
        if c.get("rtx2070_rom") and Path(c["rtx2070_rom"]).is_file():
            self.rtx2070_rom.set(c["rtx2070_rom"])
        self._validate_installer_ui(quiet=True)
        self._refresh_devid_hint()
        self._refresh_driver_hint()
        self._refresh_vbios_dump_hint()
        self._refresh_rtx2070_hint()

    def _save_cfg(self) -> None:
        if self._suppress_cfg_save:
            return
        data = {
            "force_j5": bool(self.force_j5.get()),
            "persist_unlock": bool(self.persist_unlock.get()),
            "gen3_in_oneclick": bool(self.gen3_in_oneclick.get()),
            "apply_power_plan": bool(self.apply_power_plan.get()),
            "cfg_version": CFG_VERSION,
            "enable_rebar": bool(self.enable_rebar.get()),
            "devid_swap": bool(self.devid_swap.get()),
            "stripe_fix": bool(self.stripe_fix.get()),
            "resume_after_reboot": bool(self.resume_after_reboot.get()),
            "driver_route": self.driver_route.get(),
            "driver_exe": self.driver_exe.get().strip(),
            "installer_exe": self.installer_exe.get().strip(),
            "pcie_gen2": bool(self.pcie_gen2.get()),
            "display_gsp": bool(self.display_gsp.get()),
            "display_dpplus": bool(self.display_dpplus.get()),
            "audio_unlock": bool(self.audio_unlock.get()),
            "sm_unlock": bool(self.sm_unlock.get()),
            "clean_driver": bool(self.clean_driver.get()),
            "vbios_dump": self.vbios_dump.get().strip(),
            "rtx2070_mode": bool(self.rtx2070_mode.get()),
            "rtx2070_rom": self.rtx2070_rom.get().strip(),
        }
        try:
            (self.work_dir / "config.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    def _on_close(self) -> None:
        if self.busy and not messagebox.askyesno(
            "任务进行中", "仍有操作正在执行，确定要强制退出吗？", parent=self
        ):
            return
        self._save_cfg()
        try:
            self.log_file.close()
        except Exception:
            pass
        self.destroy()

    def _require_admin(self) -> bool:
        if core.is_admin():
            return True
        messagebox.showwarning(
            "需要管理员权限",
            "该操作会修改注册表 / ESP 分区 / UEFI 启动项。\n"
            "请关闭本工具，右键选择“以管理员身份运行”后重试。",
            parent=self,
        )
        return False

    def _confirm_impacts(
        self,
        title: str,
        summary: str,
        impacts: list[str],
        warnings: list[str] | None = None,
        default_yes: bool = True,
    ) -> bool:
        """危险操作确认弹窗：摘要 + 影响项列表，避免整段堆砌。"""
        lines = [summary, "", "影响项："]
        lines.extend(f"  • {item}" for item in impacts)
        if warnings:
            lines.append("")
            lines.append("注意：")
            lines.extend(f"  ⚠ {w}" for w in warnings)
        lines.extend(["", "继续吗？"])
        return messagebox.askyesno(
            title,
            "\n".join(lines),
            icon="warning",
            parent=self,
            default=messagebox.YES if default_yes else messagebox.NO,
        )

    # ------------------------------------------------------------------ #
    # 日志
    # ------------------------------------------------------------------ #
    def log(self, msg: str, level: str = "info") -> None:
        ts = time.strftime("%H:%M:%S")
        self._q.put(("log", level, f"[{ts}] {msg}"))
        lf = self.log_file
        if lf is None:
            return
        try:
            lf.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}][{level}] {msg}\n")
            lf.flush()
        except Exception:
            pass
        try:
            core.install_log_append(msg, level)
        except Exception:
            pass

    def ui_call(self, fn) -> None:
        self._q.put(("call", fn))

    def _drain(self) -> None:
        try:
            while True:
                kind, *payload = self._q.get_nowait()
                if kind == "log":
                    level, line = payload
                    self._append_log(line, level)
                elif kind == "call":
                    try:
                        payload[0]()
                    except Exception as exc:  # 界面回调异常不应杀死轮询
                        self._append_log(f"[界面异常] {type(exc).__name__}: {exc}", "err")
        except queue.Empty:
            pass
        self.after(60, self._drain)

    def _append_log(self, line: str, level: str = "info") -> None:
        txt = self.txt_log
        txt.configure(state="normal")
        txt.insert("end", line + "\n", level if level in ("info", "out", "ok", "warn", "err", "head") else "info")
        lines = int(txt.index("end-1c").split(".")[0])
        if lines > 1500:
            txt.delete("1.0", "400.0")
        txt.see("end")
        txt.configure(state="disabled")

    # ------------------------------------------------------------------ #
    # 控件工厂
    # ------------------------------------------------------------------ #
    def _card(self, parent, bg: str = CARD, border: str = BORDER):
        outer = tk.Frame(parent, bg=bg, highlightthickness=1, highlightbackground=border)
        outer.pack(fill="x", pady=(0, 8))
        body = tk.Frame(outer, bg=bg)
        body.pack(fill="x", padx=14, pady=10)

        def _enter(event):
            if getattr(event, "detail", "") == "NotifyInferior":
                return
            try:
                outer.configure(highlightbackground=CARD_HOVER_BORDER)
            except Exception:
                pass

        def _leave(event):
            if getattr(event, "detail", "") == "NotifyInferior":
                return
            try:
                outer.configure(highlightbackground=border)
            except Exception:
                pass

        outer.bind("<Enter>", _enter, add="+")
        outer.bind("<Leave>", _leave, add="+")
        return body

    def _wrap_label(self, label: tk.Label, min_wrap: int = 220, pad: int = 26) -> tk.Label:
        """按容器实际宽度动态计算换行宽度，避免写死 wraplength。"""
        def _on_cfg(event, w=label):
            try:
                cur = int(float(w.cget("wraplength") or 0))
            except Exception:
                cur = 0
            new = max(min_wrap, int(event.width) - pad)
            if abs(cur - new) > 2:
                try:
                    w.configure(wraplength=new)
                except Exception:
                    pass

        try:
            label.configure(wraplength=0)
        except Exception:
            pass
        label.bind("<Configure>", _on_cfg, add="+")
        return label

    def _status_label(self, parent, text: str = "", fg: str = MUTED, bg: str = CARD, pady=(6, 0)) -> tk.Label:
        lbl = tk.Label(
            parent, text=text, font=(self.font, 9), bg=bg, fg=fg,
            anchor="w", justify="left", wraplength=0,
        )
        lbl.pack(fill="x", pady=pady)
        self._wrap_label(lbl, min_wrap=240)
        return lbl

    def _hint(self, parent, text: str, bg: str = CARD, fg: str = MUTED, padx: int = 22, pady=(0, 4)) -> tk.Label:
        lbl = tk.Label(
            parent, text=text, font=(self.font, 8), bg=bg, fg=fg,
            anchor="w", justify="left", wraplength=0,
        )
        lbl.pack(fill="x", padx=(padx, 0), pady=pady)
        self._wrap_label(lbl, min_wrap=240)
        return lbl

    def _check(self, parent, text: str, variable: tk.BooleanVar, hint: str | None = None,
               bg: str = CARD, fg: str = TEXT, activefg: str | None = None,
               command=None, pady=(6, 0)) -> tk.Checkbutton:
        """短标签 Checkbutton；长解释放到下方浅色副提示。"""
        cb = tk.Checkbutton(
            parent,
            text=text,
            variable=variable,
            command=command,
            font=(self.font, 9),
            bg=bg,
            fg=fg,
            activebackground=bg,
            activeforeground=activefg or fg,
            selectcolor="#ffffff",
            anchor="w",
            justify="left",
            cursor="hand2",
            takefocus=0,
        )
        cb.pack(fill="x", pady=pady)
        if hint:
            self._hint(parent, hint, bg=bg, fg=MUTED if bg == CARD else "#3b82f6", pady=(0, 2))
        return cb

    def _collapsible(self, parent, title: str = "详情", bg: str = CARD, expanded: bool = False,
                     text: str | None = None, pady=(2, 0)) -> dict:
        """轻量折叠区：返回 dict(toggle, body, is_open, set_open)，body 可继续填充自定义控件。"""
        wrap = tk.Frame(parent, bg=bg)
        wrap.pack(fill="x", pady=pady)
        state = {"open": bool(expanded)}
        btn = tk.Label(
            wrap, text="", font=(self.font, 8), bg=bg, fg=ACCENT,
            anchor="w", cursor="hand2",
        )
        btn.pack(anchor="w")
        body = tk.Frame(wrap, bg=bg)

        def render():
            if state["open"]:
                btn.configure(text="▾ " + title)
                body.pack(fill="x", pady=(2, 0))
            else:
                btn.configure(text="▸ " + title)
                body.pack_forget()

        def set_open(flag: bool):
            state["open"] = bool(flag)
            render()

        def toggle(_e=None):
            set_open(not state["open"])

        btn.bind("<Button-1>", toggle)
        btn.bind("<Enter>", lambda _e: btn.configure(fg=ACCENT_DARK), add="+")
        btn.bind("<Leave>", lambda _e: btn.configure(fg=ACCENT), add="+")
        if text is not None:
            lbl = tk.Label(
                body, text=text, font=(self.font, 8), bg=bg, fg=MUTED,
                anchor="w", justify="left", wraplength=0,
            )
            lbl.pack(fill="x", pady=(2, 2))
            self._wrap_label(lbl, min_wrap=240)
        render()
        return {"wrap": wrap, "toggle": btn, "body": body, "is_open": lambda: state["open"], "set_open": set_open}

    def _card_title(self, parent, title: str, subtitle: str | None = None, details: str | None = None) -> None:
        tk.Label(
            parent, text=title, font=(self.font, 10, "bold"), bg=CARD, fg=TEXT, anchor="w"
        ).pack(fill="x")
        if subtitle:
            sub = tk.Label(
                parent, text=subtitle, font=(self.font, 9), bg=CARD, fg=MUTED,
                anchor="w", justify="left", wraplength=0,
            )
            sub.pack(fill="x", pady=(2, 1))
            self._wrap_label(sub, min_wrap=240)
        if details:
            self._collapsible(parent, "详情", bg=CARD, expanded=False, text=details, pady=(0, 5))

    def _attach_tooltip(self, widget: tk.Misc, text: str, delay: int = 450) -> None:
        if not text:
            return
        self._tooltips[widget] = text
        widget.bind("<Enter>", lambda _e, w=widget: self._schedule_tooltip(w, delay), add="+")
        widget.bind("<Leave>", lambda _e: self._hide_tooltip(), add="+")
        widget.bind("<ButtonPress>", lambda _e: self._hide_tooltip(), add="+")

    def _set_tooltip(self, widget: tk.Misc, text: str) -> None:
        self._tooltips[widget] = text or ""

    def _schedule_tooltip(self, widget: tk.Misc, delay: int = 450) -> None:
        self._cancel_tooltip_timer()
        self._tip_after = self.after(delay, lambda w=widget: self._show_tooltip(w))

    def _cancel_tooltip_timer(self) -> None:
        if self._tip_after is not None:
            try:
                self.after_cancel(self._tip_after)
            except Exception:
                pass
            self._tip_after = None

    def _show_tooltip(self, widget: tk.Misc) -> None:
        text = self._tooltips.get(widget, "")
        if not text or not widget.winfo_exists():
            return
        self._hide_tooltip()
        win = tk.Toplevel(self)
        self._tip_win = win
        win.overrideredirect(True)
        win.configure(bg="#334155")
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass
        tk.Label(
            win, text=text, font=(self.font, 8), bg="#1e293b", fg="#f8fafc",
            justify="left", anchor="w", wraplength=360, padx=9, pady=6,
        ).pack()
        try:
            x = widget.winfo_pointerx() + 14
            y = widget.winfo_pointery() + 18
        except Exception:
            x, y = 100, 100
        win.geometry(f"+{x}+{y}")

    def _hide_tooltip(self) -> None:
        self._cancel_tooltip_timer()
        win = getattr(self, "_tip_win", None)
        self._tip_win = None
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass

    def _entry(self, parent, var: tk.StringVar):
        return tk.Entry(
            parent,
            textvariable=var,
            font=(self.font, 10),
            bg=SUBTLE,
            fg=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
            insertbackground=TEXT,
        )

    def _btn(self, parent, text: str, cmd, kind: str = "secondary", small: bool = False, action: bool = True):
        st = BTN_STYLES.get(kind, BTN_STYLES["secondary"])
        px, py = (10, 4) if small else (14, 7)
        weight = "bold" if kind in ("primary", "success") or small else "normal"
        b = tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=st["bg"],
            fg=st["fg"],
            activebackground=st["active"],
            activeforeground=st["fg"],
            disabledforeground=st["disabled_fg"],
            relief="flat",
            bd=0,
            font=(self.font, 9 if small else 10, weight),
            cursor="hand2",
            padx=px,
            pady=py,
            highlightthickness=1,
            highlightbackground=st["border"],
            highlightcolor=st["border"],
        )
        b._cmp_kind = kind  # type: ignore[attr-defined]
        self._bind_btn_hover(b)
        if action:
            self._action_buttons.append(b)
        return b

    def _bind_btn_hover(self, b: tk.Button) -> None:
        if getattr(b, "_cmp_hover_bound", False):
            return
        b._cmp_hover_bound = True  # type: ignore[attr-defined]
        b.bind("<Enter>", lambda _e, w=b: self._btn_hover(w, True), add="+")
        b.bind("<Leave>", lambda _e, w=b: self._btn_hover(w, False), add="+")

    def _btn_hover(self, b: tk.Button, on: bool) -> None:
        try:
            if str(b.cget("state")) == "disabled":
                return
            st = BTN_STYLES.get(getattr(b, "_cmp_kind", "secondary"), BTN_STYLES["secondary"])
            b.configure(bg=st["hover"] if on else st["bg"], fg=st["fg"])
        except Exception:
            pass

    def _set_btn_kind(self, b: tk.Button, kind: str) -> None:
        """切换按钮语义样式（用于 EFI 内置按钮选中态高亮）。"""
        if kind not in BTN_STYLES:
            kind = "secondary"
        b._cmp_kind = kind  # type: ignore[attr-defined]
        st = BTN_STYLES[kind]
        try:
            disabled = str(b.cget("state")) == "disabled"
            b.configure(
                bg=st["disabled_bg"] if disabled else st["bg"],
                fg=st["disabled_fg"] if disabled else st["fg"],
                activebackground=st["active"],
                activeforeground=st["fg"],
                disabledforeground=st["disabled_fg"],
                highlightbackground=st["border"],
                highlightcolor=st["border"],
            )
        except Exception:
            pass

    def _set_btn_state(self, b: tk.Button, state: str, kind: str | None = None) -> None:
        try:
            if kind is not None:
                b._cmp_kind = kind  # type: ignore[attr-defined]
            st = BTN_STYLES.get(getattr(b, "_cmp_kind", "secondary"), BTN_STYLES["secondary"])
            if state == "disabled":
                b.configure(state="disabled", bg=st["disabled_bg"], fg=st["disabled_fg"])
            else:
                b.configure(state="normal", bg=st["bg"], fg=st["fg"])
        except Exception:
            pass

    def _set_action_buttons(self, state: str) -> None:
        for b in self._action_buttons:
            self._set_btn_state(b, state)

    # ------------------------------------------------------------------ #
    # 界面搭建
    # ------------------------------------------------------------------ #
    def _build_ui(self) -> None:
        self._build_header()
        self._build_statusbar()

        self.paned = ttk.Panedwindow(self, orient="vertical")
        self.paned.pack(fill="both", expand=True)
        self.main_area = tk.Frame(self.paned, bg=BG)
        self.paned.add(self.main_area, weight=1)
        body = tk.Frame(self.main_area, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=(8, 4))
        self._build_env_card(body)
        self.nb = ttk.Notebook(body)
        self.nb.pack(fill="both", expand=True)
        self._style_notebook()
        self.tab_install = tk.Frame(self.nb, bg=BG)
        self.tab_verify = tk.Frame(self.nb, bg=BG)
        self.tab_author = tk.Frame(self.nb, bg=BG)
        self.nb.add(self.tab_install, text="  1 · 一键运行  ")
        self.nb.add(self.tab_verify, text="  2 · 验证与文档  ")
        self.nb.add(self.tab_author, text="  3 · 关于作者  ")
        self._build_tab_install()
        self._build_tab_verify()
        self._build_tab_author()
        self._build_log(self.paned)
        self.after(150, self._apply_log_sash)
        try:
            self.paned.bind("<ButtonRelease-1>", self._on_paned_release, add="+")
        except Exception:
            pass

    def _scrollable(self, parent):
        """把标签页内容放进带垂直滚动条的 Canvas，避免窗口较矮时内容被裁掉。"""
        canvas = tk.Canvas(parent, bg=BG, highlightthickness=0, bd=0)
        vsb = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG)
        win_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=vsb.set)
        canvas._cmp_scrollable = True  # type: ignore[attr-defined]
        canvas._cmp_inner = inner  # type: ignore[attr-defined]

        def _on_inner(_e=None):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _on_canvas(e):
            canvas.itemconfigure(win_id, width=e.width)
            _on_inner()

        inner.bind("<Configure>", _on_inner)
        canvas.bind("<Configure>", _on_canvas)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        if not hasattr(self, "_tab_canvases"):
            self._tab_canvases = []
        self._tab_canvases.append(canvas)
        return inner

    def _on_mousewheel(self, event):
        try:
            w = self.winfo_containing(event.x_root, event.y_root)
        except Exception:
            return None
        while w is not None:
            if isinstance(w, tk.Canvas) and getattr(w, "_cmp_scrollable", False):
                delta = getattr(event, "delta", 0)
                if delta:
                    w.yview_scroll(int(-delta / 120) * 2, "units")
                return "break"
            w = getattr(w, "master", None)
        return None

    def _on_tab_changed(self, _event=None) -> None:
        """按 Tab 记忆滚动位置：仅首次进入或显式“回到顶部”时归零。"""
        try:
            idx = self.nb.index("current")
            prev = self._current_tab
            if 0 <= prev < len(self._tab_canvases) and prev != idx:
                try:
                    self._tab_yview[prev] = float(self._tab_canvases[prev].yview()[0])
                except Exception:
                    pass
            if 0 <= idx < len(self._tab_canvases):
                canvas = self._tab_canvases[idx]
                if idx in self._tab_inited:
                    canvas.yview_moveto(self._tab_yview.get(idx, 0.0))
                else:
                    canvas.yview_moveto(0.0)
                    self._tab_inited.add(idx)
                    self._tab_yview[idx] = 0.0
            self._current_tab = idx
        except Exception:
            pass

    def _scroll_current_to_top(self) -> None:
        try:
            idx = self.nb.index("current")
            if 0 <= idx < len(self._tab_canvases):
                self._tab_canvases[idx].yview_moveto(0.0)
                self._tab_yview[idx] = 0.0
        except Exception:
            pass

    def _style_notebook(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background="#dbe3ef",
            foreground="#334155",
            padding=[16, 9],
            font=(self.font, 10, "bold"),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#ffffff")],
            foreground=[("selected", ACCENT)],
        )

    def _build_header(self) -> None:
        header = tk.Frame(self, bg=NAVY, height=58)
        header.pack(fill="x")
        header.pack_propagate(False)
        left = tk.Frame(header, bg=NAVY)
        left.pack(side="left", padx=24, pady=10)
        tk.Label(
            left, text="小小怪40HX一键解锁工具", font=(self.font, 17, "bold"), fg="#f8fafc", bg=NAVY
        ).pack(side="left")
        # v1.4.6：标题副标题行与顶部警告条已移除，“↑ 回到顶部”/“关于作者”快捷按钮于 v1.4.7 删除；
        # 顶栏右侧仅保留“风险说明”按钮（原在警告条右侧）与设备徽标。
        badge = tk.Label(
            header,
            text="ASUS CMP 40HX · 10DE:1F0B / 1F07 / 1F06",
            font=(self.font, 9, "bold"),
            fg="#bae6fd",
            bg="#1e293b",
            padx=12,
            pady=6,
        )
        badge.pack(side="right", padx=(0, 20))
        self.btn_risk = self._btn(header, "风险说明", self._show_startup_risk, "ghost", small=True, action=False)
        self.btn_risk.pack(side="right", padx=(0, 8))
        self._attach_tooltip(self.btn_risk, "查看完整启动风险提示（每次启动也会自动弹出）")

    def _build_statusbar(self) -> None:
        bar = tk.Frame(self, bg="#dbe3ef", height=26)
        bar.pack(side="bottom", fill="x")
        bar.pack_propagate(False)
        tk.Label(
            bar, textvariable=self.status_var, font=(self.font, 9), bg="#dbe3ef", fg="#1e293b", anchor="w"
        ).pack(side="left", padx=14)
        tk.Label(
            bar,
            text=f"v{core.APP_VERSION} · 上游 cat3399/cmp40hx-display-unlock + Cyridd/cmpunlocker (MIT) · 官方 v3.3.0 FULL EFI",
            font=(self.font, 8),
            bg="#dbe3ef",
            fg="#475569",
        ).pack(side="right", padx=14)

    def _build_log(self, parent) -> None:
        card = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        self._log_card = card
        try:
            parent.add(card, weight=0)
        except Exception:
            card.pack(side="bottom", fill="x", padx=16, pady=(0, 8))
        head = tk.Frame(card, bg=CARD)
        head.pack(fill="x", padx=12, pady=(6, 4))
        tk.Label(head, text="运行日志", font=(self.font, 10, "bold"), bg=CARD, fg=TEXT).pack(side="left")
        self.btn_log_toggle = self._btn(head, "收起", self._toggle_log, "ghost", small=True, action=False)
        self.btn_log_toggle.pack(side="right", padx=(6, 0))
        self._attach_tooltip(self.btn_log_toggle, "收起 / 展开日志区；拖动上边框分隔条可调整日志高度。")
        self._btn(head, "使用说明", self._open_usage, "ghost", small=True, action=False).pack(side="right")
        self._btn(head, "日志目录", self._open_log_dir, "ghost", small=True, action=False).pack(
            side="right", padx=(0, 4)
        )
        self._btn(head, "清空", self._clear_log, "ghost", small=True, action=False).pack(side="right", padx=(0, 4))

        wrap = tk.Frame(card, bg=CARD)
        wrap.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self._log_body = wrap
        self.txt_log = tk.Text(
            wrap,
            height=5,
            bg="#0b1220",
            fg="#e2e8f0",
            insertbackground="#e2e8f0",
            selectbackground="#334155",
            relief="flat",
            font=("Consolas", 9),
            wrap="word",
            padx=10,
            pady=8,
            state="disabled",
        )
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sb.set)
        self.txt_log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for tag, color in (
            ("info", "#e2e8f0"),
            ("out", "#cbd5e1"),
            ("ok", "#86efac"),
            ("warn", "#fcd34d"),
            ("err", "#fca5a5"),
            ("head", "#7dd3fc"),
        ):
            self.txt_log.tag_configure(tag, foreground=color)
        self.txt_log.tag_configure("ok", font=("Consolas", 9, "bold"))
        self.txt_log.tag_configure("err", font=("Consolas", 9, "bold", "underline"))
        self.txt_log.tag_configure("head", font=("Consolas", 9, "bold"))

    def _on_paned_release(self, _event=None) -> None:
        try:
            if self._log_expanded:
                self._log_sash = int(self.paned.sashpos(0))
        except Exception:
            pass

    def _toggle_log(self) -> None:
        self._log_expanded = not self._log_expanded
        if self._log_expanded:
            self._log_body.pack(fill="both", expand=True, padx=12, pady=(0, 8))
            self.btn_log_toggle.configure(text="收起")
        else:
            try:
                self._log_sash = int(self.paned.sashpos(0))
            except Exception:
                pass
            self._log_body.pack_forget()
            self.btn_log_toggle.configure(text="展开")
        self.after_idle(self._apply_log_sash)

    def _apply_log_sash(self) -> None:
        try:
            h = int(self.paned.winfo_height())
            if h <= 1:
                return
            if self._log_expanded:
                pos = self._log_sash if self._log_sash else h - 168
                pos = max(140, min(pos, h - 110))
            else:
                pos = max(100, h - 42)
            self.paned.sashpos(0, pos)
        except Exception:
            pass

    def _build_env_card(self, parent) -> None:
        outer = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        outer.pack(fill="x", pady=(0, 8))
        body = tk.Frame(outer, bg=CARD)
        body.pack(fill="x", padx=14, pady=(7, 7))
        head = tk.Frame(body, bg=CARD)
        head.pack(fill="x")
        tk.Label(head, text="环境检测", font=(self.font, 10, "bold"), bg=CARD, fg=TEXT).pack(side="left")
        self.lbl_env_summary = tk.Label(
            head, text="检测中…", font=(self.font, 9), bg=CARD, fg=MUTED, anchor="w"
        )
        self.lbl_env_summary.pack(side="left", padx=10)
        self.btn_env_recheck = self._btn(head, "重新检测", self._refresh_env, "ghost", small=True, action=False)
        self.btn_env_recheck.pack(side="right")
        self.btn_env_toggle = self._btn(head, "展开 ▾", self._toggle_env, "ghost", small=True, action=False)
        self.btn_env_toggle.pack(side="right", padx=(0, 6))
        self._attach_tooltip(self.lbl_env_summary, "环境检测摘要：点击“展开”查看 12 项明细")
        self._attach_tooltip(self.btn_env_toggle, "展开 / 收起环境检测明细")

        grid = tk.Frame(body, bg=CARD)
        self.env_grid = grid
        specs = [
            ("admin", "管理员权限"),
            ("os", "系统"),
            ("firmware", "启动固件"),
            ("secure_boot", "Secure Boot"),
            ("fast_startup", "快速启动"),
            ("gpu", "CMP 40HX 硬件"),
            ("driver", "驱动注册表"),
            ("other", "其他显示适配器"),
            ("pcie_link", "PCIe 链路设置"),
            ("power_plan", "电源计划"),
            ("aspm", "PCIe ASPM"),
            ("gen3_task", "旧 PCIe 登录任务"),
        ]
        self.env_items: dict[str, tuple[tk.Label, tk.Label, tk.Frame]] = {}
        for i, (key, label) in enumerate(specs):
            col = i % 4
            row = i // 4
            cell = tk.Frame(grid, bg=ENV_CELL_BG, highlightthickness=1, highlightbackground=ENV_CELL_BORDER)
            cell.grid(row=row, column=col, sticky="nsew", padx=(0 if col == 0 else 8, 0), pady=(0 if row == 0 else 6, 0))
            grid.grid_columnconfigure(col, weight=1, uniform="env")
            tk.Label(cell, text=label, font=(self.font, 8), bg=ENV_CELL_BG, fg=MUTED, anchor="w").pack(
                fill="x", padx=9, pady=(4, 0)
            )
            line = tk.Frame(cell, bg=ENV_CELL_BG)
            line.pack(fill="x", padx=9, pady=(1, 5))
            dot = tk.Label(line, text="●", font=(self.font, 9), bg=ENV_CELL_BG, fg=GRAY)
            dot.pack(side="left")
            val = tk.Label(line, text="—", font=(self.font, 9, "bold"), bg=ENV_CELL_BG, fg=TEXT, anchor="w")
            val.pack(side="left", padx=(4, 0))
            self.env_items[key] = (dot, val, cell)
        # 默认折叠：只显示摘要条；展开后显示 12 项网格（点“展开 / 收起”）。
        self._env_expanded = False

    def _toggle_env(self) -> None:
        self._env_expanded = not self._env_expanded
        if self._env_expanded:
            self.env_grid.pack(fill="x", pady=(8, 0))
            self.btn_env_toggle.configure(text="收起 ▴", fg=ACCENT)
        else:
            self.env_grid.pack_forget()
            self.btn_env_toggle.configure(text="展开 ▾")
        self._update_env_summary()

    def _set_chip(self, key: str, text: str, color: str) -> None:
        dot, val, cell = self.env_items[key]
        dot.configure(fg=color)
        val.configure(text=text)
        try:
            if color in (AMBER, BAD):
                cell.configure(highlightbackground=color, highlightthickness=2)
            else:
                cell.configure(highlightbackground=ENV_CELL_BORDER, highlightthickness=1)
        except Exception:
            pass
        self._chip_states[key] = (text, color)

    def _update_env_summary(self) -> None:
        info = self.env_cache or {}
        admin = info.get("admin")
        fw = info.get("firmware") or "未知"
        fw_short = "UEFI" if str(fw).startswith("UEFI") else ("BIOS" if str(fw).startswith("BIOS") else str(fw))
        devs = info.get("cmp_devids_present") or info.get("cmp_devids") or []
        dev_txt = "/".join(str(d).upper() for d in devs) or "未检测到"
        anomalies = [
            k for k, (_, c) in self._chip_states.items() if c in (AMBER, BAD)
        ]
        n = len(anomalies)
        state_txt = f"异常 {n} 项" if n else "无异常"
        color = BAD if any(self._chip_states[k][1] == BAD for k in anomalies) else (AMBER if n else OK)
        summary = (
            f"管理员 {'✓' if admin else '✗'} · 固件 {fw_short} · 设备 {dev_txt} · "
            f"{state_txt}（共 {len(self.env_items)} 项）"
        )
        tip = summary + "；点击“展开”查看各项明细"
        bad_dev = (info.get("devid_no_driver") or "").upper()
        if bad_dev:
            summary = (
                f"管理员 {'✓' if admin else '✗'} · 固件 {fw_short} · 缺 {bad_dev} 驱动 · "
                f"{state_txt}（共 {len(self.env_items)} 项）"
            )
            tip = (
                f"⚠ {bad_dev} 设备没有可用驱动（{info.get('devid_no_driver_problem') or '设备未接管'}）："
                "请到“1 · 一键运行”页的“常用调优”区点“恢复原生 1F0B”后重启，或装官方驱动 621.40 / 621.47"
            )
        self._set_tooltip(self.lbl_env_summary, tip)
        try:
            self.lbl_env_summary.configure(text=summary, fg=color)
        except Exception:
            pass
        if anomalies and not self._env_expanded:
            try:
                self.btn_env_toggle.configure(
                    fg=color if n else ACCENT,
                    text=f"展开异常 {n} 项 ▾" if n else "展开 ▾",
                )
            except Exception:
                pass
        elif not self._env_expanded:
            try:
                self.btn_env_toggle.configure(text="展开 ▾", fg=ACCENT)
            except Exception:
                pass

    def _set_gen3_task_chip(self, gen: int, info: dict) -> None:
        if gen != self._env_gen:
            return
        exists = info.get("exists")
        if exists is None:
            self._set_chip("gen3_task", "未检测（PowerShell 不可用）", GRAY)
            self._update_env_summary()
            return
        if exists is False:
            self._set_chip("gen3_task", "未使用（v3.3.0 无需 Gen3 登录任务）", OK)
            self._update_env_summary()
            return
        mode = core.gen3_task_mode(info)
        if mode == "official":
            self._set_chip("gen3_task", "发现旧版 PCIe 登录任务（v3.3.0 不用，可清理）", AMBER)
        else:
            self._set_chip("gen3_task", "发现旧式 PCIe 登录任务（v3.3.0 不用，可清理）", AMBER)
        self._update_env_summary()

    def _refresh_env(self) -> None:
        try:
            info = core.detect_env()
        except Exception as exc:
            self.log(f"环境检测失败：{exc}", "err")
            return
        self.env_cache = info
        self._env_gen += 1

        self._set_chip("admin", "是" if info["admin"] else "否（请以管理员身份运行）", OK if info["admin"] else BAD)
        self._set_chip("os", info["os"], OK)

        fw = info["firmware"]
        if fw.startswith("UEFI"):
            self._set_chip("firmware", fw, OK)
        elif fw.startswith("BIOS"):
            self._set_chip("firmware", fw + "（需 UEFI 启动）", BAD)
        else:
            self._set_chip("firmware", fw, GRAY)

        sb = info["secure_boot"]
        if sb is True:
            self._set_chip("secure_boot", "开启（需自签名 EFI）", AMBER)
        elif sb is False:
            self._set_chip("secure_boot", "关闭（推荐）", OK)
        else:
            self._set_chip("secure_boot", "未知", GRAY)

        fs = info["fast_startup"]
        if fs is True:
            self._set_chip("fast_startup", "开启（建议关闭）", AMBER)
        elif fs is False:
            self._set_chip("fast_startup", "已关闭", OK)
        else:
            self._set_chip("fast_startup", "未知", GRAY)

        pci = info["cmp_pci"]
        dkeys = info["cmp_display_keys"]
        devs = info.get("cmp_devids") or []
        present_devs = info.get("cmp_devids_present") or []
        problems = info.get("gpu_problems") or []
        if problems:
            p0 = problems[0]
            pdev = DEV_SHORT_LABELS.get(p0.get("dev") or "", f"10DE:{(p0.get('dev') or '?').upper()}")
            self._set_chip("gpu", f"{pdev} {p0.get('problem_label') or '设备异常'}", BAD)
        elif present_devs:
            txt = "在位 " + " / ".join(DEV_SHORT_LABELS.get(d, f"10DE:{d.upper()}") for d in present_devs)
            if len(txt) > 26:
                txt = txt[:25] + "…"
            self._set_chip("gpu", txt, OK)
        elif devs:
            self._set_chip("gpu", "仅枚举记录（设备不在位？）", AMBER)
        elif dkeys:
            self._set_chip("gpu", "仅注册表键（设备未在位？）", AMBER)
        else:
            self._set_chip("gpu", "未检测到 10DE:1F0B / 1F07 / 1F06", BAD)

        if info.get("devid_no_driver"):
            self._set_chip(
                "driver",
                f"缺 {(info.get('devid_no_driver') or '').upper()} 驱动：{info.get('devid_no_driver_problem') or '设备未接管'}",
                BAD,
            )
        elif dkeys:
            k = dkeys[0]
            suffix = "已写入覆盖" if k["has_vbios"] else "未写入覆盖"
            extra_keys = f" 等{len(dkeys)}键" if len(dkeys) > 1 else ""
            self._set_chip("driver", f"键 {k['index']} · {(k.get('dev') or '?').upper()} · {suffix}{extra_keys}", OK)
        elif info["display_keys"]:
            self._set_chip("driver", "无匹配键（缺驱动？）", AMBER)
        else:
            self._set_chip("driver", "无显示类键", AMBER)

        others = info["other_adapters"]
        if others:
            txt = "、".join(others)
            if len(txt) > 20:
                txt = txt[:19] + "…"
            self._set_chip("other", txt, OK)
        else:
            self._set_chip("other", "未发现（请留好恢复手段）", AMBER)

        link = info.get("pcie_link")
        if not dkeys:
            self._set_chip("pcie_link", "无匹配键", GRAY)
        elif link is None:
            self._set_chip("pcie_link", "未写入（v3.3.0 默认）", OK)
        elif int(link) == core.GEN3_LINK_SPEED_DWORD:
            self._set_chip("pcie_link", "发现旧版 RMPcieLinkSpeed=0x5（可清理）", AMBER)
        else:
            self._set_chip("pcie_link", f"RMPcieLinkSpeed=0x{int(link):X}（自定义，v3.3.0 不修改）", OK)

        scheme = info.get("power_plan")
        if scheme is None:
            self._set_chip("power_plan", "无法读取", GRAY)
        elif scheme == core.HIGH_PERF_GUID:
            self._set_chip("power_plan", "高性能（推荐）", OK)
        else:
            self._set_chip(
                "power_plan", f"{core.POWER_SCHEME_NAMES.get(scheme, '非高性能')}（建议高性能）", AMBER
            )

        aspm = info.get("aspm")
        if aspm is None:
            self._set_chip("aspm", "无法读取", GRAY)
        elif aspm.get("ac") == 0 and aspm.get("dc") == 0:
            self._set_chip("aspm", "已关闭（交流/直流=0）", OK)
        else:
            self._set_chip("aspm", f"交流={aspm.get('ac')} 直流={aspm.get('dc')}（应为 0）", AMBER)

        self._refresh_audio_hint()
        self._refresh_nolog_hint()
        self._refresh_opencl_hint()
        self._refresh_power_hint()
        try:
            self._refresh_rtx2070_hint()
        except Exception:
            pass
        # v1.6.7：按 ESP 上是否已有 40HX 解锁部署，自动切到「安装界面」或「修改界面」
        self._refresh_deploy_state()
        # Gen3 登录任务查询需要 ~1 秒 PowerShell，放到后台线程，避免卡住界面。
        self._set_chip("gen3_task", "检测中…", GRAY)
        gen = self._env_gen

        def _probe_task() -> None:
            tinfo = core.get_gen3_task_info()
            self.ui_call(lambda g=gen, i=tinfo: self._set_gen3_task_chip(g, i))

        threading.Thread(target=_probe_task, daemon=True).start()

        self._update_env_summary()
        self.log(
            "环境检测：管理员={admin} | 固件={fw} | SecureBoot={sb} | 快速启动={fs} | "
            "CMP40HX={pci} | 设备ID={devs} | 显示类键={keys} | 其他适配器={other_n} 个 | RMPcieLinkSpeed={link} | "
            "电源={plan} | ASPM={aspm}".format(
                admin="是" if info["admin"] else "否",
                fw=info["firmware"],
                sb={True: "开启", False: "关闭", None: "未知"}[info["secure_boot"]],
                fs={True: "开启", False: "关闭", None: "未知"}[info["fast_startup"]],
                pci="已检测到" if (devs or pci or dkeys) else "未检测到",
                devs=", ".join(devs) or "无",
                keys=", ".join(
                    f"{k['index']}({(k.get('dev') or '?').upper()}{'，已写覆盖' if k['has_vbios'] else '，未写覆盖'})"
                    for k in dkeys
                )
                or "无",
                other_n=len(others),
                link="缺失" if (dkeys and link is None) else (f"0x{int(link):X}" if link is not None else "无键"),
                plan=core.POWER_SCHEME_NAMES.get(scheme, scheme or "未知"),
                aspm=("无法读取" if aspm is None else f"ac={aspm['ac']},dc={aspm['dc']}"),
            )
        )
        if info.get("devid_no_driver"):
            self.log(
                f"⚠ 检测到进阶设备 ID {(info.get('devid_no_driver') or '').upper()} 已启用但当前没有可用驱动"
                f"（{info.get('devid_no_driver_problem') or '设备未接管'}）：nvlddmkm 未运行，nvidia-smi / Gen3 任务都会失败。"
                "处理方法：“1 · 一键运行”页的“常用调优”区点“恢复原生 1F0B”后重启；"
                "或安装官方未修改驱动 621.40 / 621.47 再使用 2070 / 2060 SUPER 模式。",
                "warn",
            )

    def _refresh_devid_hint(self) -> None:
        if not hasattr(self, "lbl_devid"):
            return
        want = bool(self.devid_swap.get())
        state_txt = DEVID_STATE_LABELS.get(self._devid_state or "", "未检测（点只读检测 / 应用后更新）")
        txt = (
            f"DEVID 模式：{'开启（2070 / 2060S）' if want else '关闭（原生 1F0B）'} · "
            f"ESP DEVID.CFG 状态：{state_txt} · EFI：v3.3.0 FULL（支持 DEVID）"
        )
        self.lbl_devid.configure(text=txt, fg=MUTED)

    def _on_devid_toggle(self) -> None:
        self._refresh_devid_hint()
        self._save_cfg()
        if self.devid_swap.get():
            self.after(60, self._remind_driver_if_missing)

    def _pick_installer(self) -> None:
        p = filedialog.askopenfilename(
            title="选择自定义 40HXInstaller.exe（留空则使用内置 v3.3.0）",
            filetypes=[("可执行文件", "*.exe"), ("所有文件", "*.*")],
            parent=self,
        )
        if p:
            self.installer_exe.set(p)
            self._validate_installer_ui(quiet=False)
            self._save_cfg()

    def _pick_vbios_dump(self) -> None:
        p = filedialog.askopenfilename(
            title="选择原始 ASUS CMP 40HX VBIOS dump（.rom/.bin，或已生成的 V19）",
            filetypes=[("VBIOS 文件", "*.rom *.bin"), ("所有文件", "*.*")],
            parent=self,
        )
        if p:
            self.vbios_dump.set(p)
            self._refresh_vbios_dump_hint(log=True)
            self._save_cfg()

    def _clear_vbios_dump(self) -> None:
        self.vbios_dump.set("")
        self._refresh_vbios_dump_hint()
        self._save_cfg()

    def _refresh_vbios_dump_hint(self, log: bool = False) -> None:
        if not hasattr(self, "lbl_vbios_dump"):
            return
        raw = self.vbios_dump.get().strip()
        default_txt = (
            "看不懂就留空：默认用程序自带的 V19 显示固件。想用自己显卡导出的原厂 BIOS 时才选"
            "（GPU-Z 保存的 .rom 文件，或整卡备份文件），程序会自动转成对应的 V19"
        )
        if not raw:
            self.lbl_vbios_dump.configure(text=default_txt, fg=MUTED)
            return
        p = Path(raw)
        if not p.is_file():
            self.lbl_vbios_dump.configure(text=f"✘ 找不到文件：{raw}", fg=BAD)
            return
        try:
            info = core.validate_vbios_file(p)
        except Exception as exc:
            self.lbl_vbios_dump.configure(text=f"✘ 不是可识别的 CMP 40HX VBIOS：{exc}", fg=BAD)
            if log:
                self.log(f"原始 VBIOS 校验失败：{exc}", "err")
            return
        sha = str(info.get("sha256") or "")
        if sha in core.EXPECTED_V19_SHA256S or sha in core.EXPECTED_V19_DPPLUS_SHA256S:
            is_dp = sha in core.EXPECTED_V19_DPPLUS_SHA256S
            variant = "90.06.67.00.04" if sha in (core.V19_04_SHA256, core.V19_04_DPPLUS_SHA256) else "90.06.67.00.06"
            txt = (f"✔ 已是 J1 DP++ 镜像（{variant} 变体，{sha[:12]}…），勾选“J1 DP++”时直接使用" if is_dp
                   else f"✔ 已是 V19（{variant} 变体，{sha[:12]}…），将直接使用")
            fg = OK
        elif info.get("exact_stock"):
            variant = info.get("stock_variant") or ""
            note = "；0.04 变体的 V19 不支持显存恒频补丁（会自动跳过）" if variant.endswith("0.04") else ""
            txt = f"✔ 原厂 ROM（{variant}，{sha[:12]}…，{info.get('size')} B）→ 写入前自动生成对应 V19{note}"
            fg = OK
        else:
            txt = f"▲ 无法识别为受支持的原厂 ROM / V19（{info.get('size')} B，{sha[:12]}…），写入时会报错拒绝"
            fg = AMBER
        self.lbl_vbios_dump.configure(text=txt, fg=fg)
        if log:
            self.log(f"原始 VBIOS 校验：{txt}", "ok" if fg == OK else "warn")

    def _pick_rtx2070_rom(self) -> None:
        p = filedialog.askopenfilename(
            title="选择原版 ASUS RTX 2070 VBIOS（222744.rom，328,192 字节 Option ROM 或 1,047,040 字节整卡备份）",
            filetypes=[("VBIOS / ROM 文件", "*.rom;*.bin"), ("所有文件", "*.*")],
            parent=self,
        )
        if p:
            self.rtx2070_rom.set(p)
            self.rtx2070_mode.set(True)
            self._save_cfg()
            self._refresh_rtx2070_hint(log=True)

    def _on_rtx2070_toggle(self) -> None:
        if self.rtx2070_mode.get() and self.display_dpplus.get():
            self.display_dpplus.set(False)
            self.log("RTX 2070 软件 VBIOS 配置与 J1 DP++ 互斥：已自动取消勾选“J1 DP++”。", "warn")
        self._save_cfg()
        self._refresh_rtx2070_hint()

    def _refresh_rtx2070_hint(self, log: bool = False) -> None:
        lbl = getattr(self, "lbl_rtx2070", None)
        if lbl is None:
            return
        path = self.rtx2070_rom.get().strip()
        if not path:
            lbl.configure(
                text="未选择 RTX 2070 VBIOS 文件（自备 222744.rom：328,192 字节 Option ROM 或 1,047,040 字节整卡备份）",
                fg=MUTED,
            )
            return
        p = Path(path)
        if not p.is_file():
            lbl.configure(text=f"✘ 找不到 RTX 2070 VBIOS 文件：{path}", fg=BAD)
            if log:
                self.log(f"RTX 2070 VBIOS 文件不存在：{path}", "err")
            return
        size = p.stat().st_size
        gsp_on = bool(self.display_gsp.get())
        if size not in (core.RTX2070_ROM_SIZE, core.RTX2070_DUMP_SIZE):
            lbl.configure(
                text=f"▲ 文件大小 {size:,} 字节（应为 {core.RTX2070_ROM_SIZE:,} 字节 Option ROM 或 "
                     f"{core.RTX2070_DUMP_SIZE:,} 字节整卡备份）：{p.name}",
                fg=AMBER,
            )
            return
        kind_txt = "Option ROM" if size == core.RTX2070_ROM_SIZE else "整卡备份"
        lbl.configure(
            text=f"✔ 已选择 RTX 2070 VBIOS（{kind_txt}，{size:,} 字节）：{p.name} · 写入参数 "
                 f"{'-display-enable-gsp' if gsp_on else '-display-enable-nogsp'}（"
                 + ("保留 GSP，已勾选“V19 启用 GSP”" if gsp_on else "关闭 GSP，未勾选“V19 启用 GSP”") + "）",
            fg=OK,
        )
        if log:
            self.log(f"RTX 2070 VBIOS 校验：{lbl.cget('text')}", "ok")

    def _do_cleanup_pcie(self) -> None:
        if not self._require_admin():
            return
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        if not self._confirm_impacts(
            "确认清理旧 PCIe 设置",
            "调用官方 40HXInstaller.exe -gen3-disable -silent，并兜底清理本工具旧版安装的 Gen3 任务 / 守护：",
            [
                "移除旧 PCIe 登录任务（“40HX PCIe Gen3 Bring-up” 及本工具旧版自动重试 / 守护任务）",
                "移除安装器写入的 RMPcieLinkSpeed=0x5（保留你自己设过的其他值）",
                "不改电源保护、显示配置、EFI 与 ESP 策略文件",
            ],
            warnings=["v3.3.0 不再使用 Gen3 登录任务；自动 PCIe 调速请用 RTX 2070 软件 VBIOS 配置或手动 Gen3 请求"],
        ):
            return

        def done(res: dict) -> None:
            res = res if isinstance(res, dict) else {}
            notes = res.get("notes") or []
            errors = res.get("errors") or []
            if res.get("ok"):
                self.lbl_gen3.configure(
                    text="✔ 已清理旧 PCIe 设置：" + ("；".join(notes) if notes else "未发现遗留"),
                    fg=OK,
                )
            else:
                self.lbl_gen3.configure(
                    text="▲ 清理旧 PCIe 设置未完全成功：" + "；".join(errors or notes or ["请查看日志"]),
                    fg=AMBER,
                )
            self._refresh_env()

        self.run_task("清理旧 PCIe 设置", lambda: core.cleanup_legacy_pcie(log=self.log), on_done=done)

    def _refresh_nolog_hint(self) -> None:
        lbl = getattr(self, "lbl_nolog", None)
        if lbl is None:
            return
        try:
            st = core.nolog_cfg_state()
        except Exception as exc:
            st = f"读取失败（{type(exc).__name__}）"
        txt_map = {
            "disabled": ("已禁用 EFI 磁盘日志（NOLOG.CFG：CMP40HX_NOLOG_V1=1）", OK),
            "enabled": ("已开启 EFI 磁盘日志（NOLOG.CFG：CMP40HX_NOLOG_V1=0，默认）", MUTED),
            "missing": ("未写入 NOLOG.CFG（默认开启 EFI 磁盘日志）", MUTED),
            "invalid": ("NOLOG.CFG 内容无效（应为 CMP40HX_NOLOG_V1=1 或 =0）", AMBER),
            "unknown": ("无法读取 NOLOG.CFG（需要管理员权限）", MUTED),
        }
        txt, fg = txt_map.get(st, (f"未知状态：{st}", MUTED))
        lbl.configure(text="EFI 日志（NOLOG.CFG）：" + txt, fg=fg)

    def _do_set_nolog(self, disable_logs: bool) -> None:
        if not self._require_admin():
            return
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        action = "禁用 EFI 磁盘日志" if disable_logs else "恢复 EFI 磁盘日志"
        if not self._confirm_impacts(
            f"确认{action}",
            f"写入 \\EFI\\40HX\\NOLOG.CFG（CMP40HX_NOLOG_V1={'1' if disable_logs else '0'}）：",
            [
                ("禁用后：解锁 EFI 不再向 ESP 写 LOGS\\ 与 HDAEXP.TXT（适合休眠 / 快速启动机器，避免 FAT32 损坏）"
                 if disable_logs else
                 "恢复后：解锁 EFI 每次冷启动仍在 ESP 写 LOGS\\ 与 HDAEXP.TXT（默认，供排查与“运行验证”读取）"),
                "只写这一个策略文件；不改 EFI、SM.CFG、AUDIO.CFG、REBAR.CFG、DEVID.CFG 与显示配置",
                "下次开机（建议完整重启）生效",
            ],
            warnings=["禁用日志后“运行验证”将读不到新的 EFI 日志（FUSE_GATE / 显示日志）"],
        ):
            return

        def task():
            res = core.set_nolog_cfg(disable_logs, log=self.log)
            return res

        def done(res: dict) -> None:
            st = (res or {}).get("state") or "unknown"
            self.lbl_nolog.configure(
                text="EFI 日志（NOLOG.CFG）：" + (
                    "已禁用 EFI 磁盘日志（CMP40HX_NOLOG_V1=1）" if st == "disabled" else "已恢复 EFI 磁盘日志（CMP40HX_NOLOG_V1=0）"
                ) + "；下次开机生效",
                fg=OK,
            )
            self._refresh_env()

        self.run_task(action, task, on_done=done)

    def _do_check_benchmark(self) -> None:
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        self.lbl_benchmark.configure(text="PCIe 基准测试运行中（约 10～30 秒）…", fg=MUTED)

        def task():
            return core.run_check_benchmark(log=self.log)

        def done(res) -> None:
            if isinstance(res, dict) and res.get("ok"):
                self.lbl_benchmark.configure(text="✔ " + str(res.get("summary") or "完成"), fg=OK)
            else:
                self.lbl_benchmark.configure(
                    text="▲ 未取得有效结果：" + str((res or {}).get("summary") or "请查看日志"), fg=AMBER
                )

        self.run_task("PCIe 基准测试", task, on_done=done)

    def _validate_installer_ui(self, quiet: bool = False) -> dict | None:
        raw = self.installer_exe.get().strip()
        if not raw:
            b = core.bundled_installer_info()
            self._installer_info = b if b.get("exists") else None
            if hasattr(self, "lbl_installer_kind"):
                if b.get("exists"):
                    self.lbl_installer_kind.configure(
                        text=(
                            f"✔ 默认使用内置官方安装器 v3.3.0（{b['size']:,} 字节 · SHA256 {b['sha256'][:16]}… · "
                            f"{b.get('note') or ''}）；上方留空即用内置，也可选择自定义文件覆盖"
                        ),
                        fg=OK,
                    )
                else:
                    self.lbl_installer_kind.configure(
                        text=f"✘ 内置官方 v3.3.0 安装器不可用：{b.get('note') or '缺失'}（请确认杀软未隔离文件，或自备 v3.3.0 40HXInstaller.exe）",
                        fg=BAD,
                    )
            return b if b.get("exists") else None
        try:
            res = core.detect_installer_kind(raw)
        except Exception as exc:
            self._installer_info = None
            if hasattr(self, "lbl_installer_kind"):
                self.lbl_installer_kind.configure(text=f"✘ 安装器检测失败：{exc}", fg=BAD)
            if not quiet:
                self.log(f"官方安装器检测失败：{exc}", "err")
            return None
        self._installer_info = res
        if not res.get("exists"):
            if hasattr(self, "lbl_installer_kind"):
                self.lbl_installer_kind.configure(text=f"✘ 找不到文件：{raw}", fg=BAD)
            if not quiet:
                self.log(f"找不到官方安装器：{raw}", "warn")
            return res
        kind = res.get("kind") or "unknown"
        note = res.get("note") or ""
        txt = f"{res['size']:,} 字节 · SHA256 {res['sha256'][:16]}… · {note}"
        live_dev = ""
        try:
            live_dev = (core._pick_cmp_key() or {}).get("dev") or ""
        except Exception:
            live_dev = ""
        devid_problem = core.installer_devid_problem(res, live_dev) if res.get("exists") else None
        if hasattr(self, "lbl_installer_kind"):
            if kind == "v3.3.0":
                self.lbl_installer_kind.configure(text=f"✔ 识别为 v3.3.0 官方安装器 · {txt}", fg=OK)
            elif kind in ("v3.2.1", "v3.2.0"):
                self.lbl_installer_kind.configure(
                    text=f"▲ 识别为 {kind}（旧版：无 RTX 2070 软件 VBIOS / HDA 音频 / NOLOG.CFG / -gen3-disable，"
                         f"建议清空改用内置 v3.3.0）· {txt}", fg=AMBER
                )
            elif devid_problem:
                self.lbl_installer_kind.configure(
                    text=f"✘ 与当前 dev_{live_dev} 不兼容（需 v3.3.0）· {txt}", fg=BAD
                )
            elif kind == "v3.1.5":
                self.lbl_installer_kind.configure(
                    text=f"▲ 识别为 v3.1.5（无官方显示栈 -display-enable，v1.7.0 需 v3.3.0）· {txt}", fg=AMBER
                )
            else:
                self.lbl_installer_kind.configure(text=f"▲ 识别为 {kind}（旧版，建议清空改用内置 v3.3.0）· {txt}", fg=AMBER)
        if not quiet:
            if devid_problem:
                self.log(f"官方安装器不兼容当前设备：{devid_problem}", "err")
            else:
                self.log(f"官方安装器识别：{kind} · {txt}", "ok" if kind == "v3.3.0" else "warn")
            if kind not in ("v3.3.0",):
                self.log(
                    "提示：v1.7.0 的显示解锁 / RTX 2070 软件 VBIOS / 音频 / NOLOG / 三级校验 / 一键续跑依赖 v3.3.0 官方安装器"
                    "（-display-enable / -devid-swap / -audio / -gen3 / -gen2-only / -gen3-disable）；请清空安装器栏改用内置 v3.3.0。",
                    "warn",
                )
        return res

    def _installer_desc(self) -> str:
        raw = self.installer_exe.get().strip()
        if raw:
            info = self._installer_info or {}
            return f"自定义 {Path(raw).name}，识别为 {info.get('kind', 'unknown')}"
        b = self._installer_info or core.bundled_installer_info()
        if b.get("exists"):
            return "内置 v3.3.0（SHA256 校验通过）"
        return "未找到可用安装器"

    # ------------------------------------------------------------------ #
    # 一键流程 · 驱动路线（方案 B 现有魔改驱动 / 方案 A 官方驱动）
    # ------------------------------------------------------------------ #
    def _pick_driver(self) -> None:
        p = filedialog.askopenfilename(
            title="选择 NVIDIA 官方驱动安装包（621.40 / 621.47，Win10/11 64bit DCH WHQL）",
            filetypes=[("NVIDIA 驱动安装包", "*.exe"), ("所有文件", "*.*")],
            parent=self,
        )
        if p:
            self.driver_exe.set(p)
            self._refresh_driver_hint(log=True)
            self._save_cfg()

    def _on_driver_route_change(self) -> None:
        route = (self.driver_route.get() or DEFAULT_DRIVER_ROUTE).upper()
        # 驱动路线与“2070 / 2060S 模式”保持一致：方案 A ⇔ DEVID 开，方案 B ⇔ 原生 1F0B。
        self.devid_swap.set(route == "A")
        self._refresh_driver_hint()
        self._refresh_devid_hint()
        self._save_cfg()
        if route == "A":
            self.after(60, self._remind_driver_if_missing)

    def _refresh_driver_hint(self, log: bool = False) -> None:
        if not hasattr(self, "lbl_driver"):
            return
        route = (self.driver_route.get() or DEFAULT_DRIVER_ROUTE).upper()
        if route == "A":
            raw = self.driver_exe.get().strip()
            drv = None
            try:
                drv = core.find_driver_package(raw or None)
            except Exception:
                drv = None
            self._driver_info = {"route": route, "path": str(drv) if drv else ""}
            if drv is not None:
                try:
                    size = drv.stat().st_size
                except OSError:
                    size = 0
                self.lbl_driver.configure(
                    text=f"✔ 已找到 NVIDIA 官方驱动包：{drv}（{size / 1048576:.1f} MB）。"
                         "重启后会自动安装它，不需要你手动操作",
                    fg="#166534",
                )
                if log:
                    self.log(f"官方驱动包已就绪：{drv}", "ok")
            else:
                hint = core.driver_manual_hint()
                self.lbl_driver.configure(
                    text="⚠ 还没找到 NVIDIA 官方驱动包（方案 A 需要 621.40 或 621.47 版）："
                         "程序启动时会问你要不要自动下载，也可以手动放到下面任一位置，或点“选择…”指定文件。\n"
                    + hint,
                    fg="#b45309",
                )
                if log or raw:
                    self.log("未找到 NVIDIA 官方驱动安装包：" + hint.replace("\n", " "), "warn")
        else:
            self._driver_info = {"route": route, "path": ""}
            self.lbl_driver.configure(
                text="方案 B：继续用你现在装好的 1F0B 魔改驱动（如 RainCandy），不需要官方驱动包，也不会重装驱动。",
                fg="#1e40af",
            )

    def _driver_package(self):
        """当前可用的官方驱动安装包（显式路径或约定目录）；没有返回 None。"""
        try:
            return core.find_driver_package(self.driver_exe.get().strip() or None)
        except Exception:
            return None

    def _official_driver_already_bound(self) -> bool:
        """1F07 / 1F06 是否已由 NVIDIA 官方驱动接管（此时不再强制要求本地驱动包）。"""
        try:
            bound = core._official_driver_bound()
            devs = [g.get("dev") for g in core.live_cmp_device_map()]
            return bound is not None and any(d in ("1f07", "1f06") for d in devs)
        except Exception:
            return False

    def _2070_driver_missing(self) -> bool:
        """没有可用的官方驱动安装包（显式路径与约定目录都找不到）。

        v1.4.7 修正：不再因“当前系统已由官方驱动接管 1F07/1F06”而跳过启动询问——
        只要本地没有官方驱动安装包，启动时仍应弹出模式选择并询问是否自动下载，
        避免用户以为下载提示失效（已有官方驱动接管的情况会在弹窗里单独说明）。
        """
        return self._driver_package() is None

    def _driver_missing_message(self) -> tuple[str, str]:
        raw = self.driver_exe.get().strip()
        title = "缺少 NVIDIA 官方驱动安装包"
        lines = [
            "当前已勾选“2070 / 2060S 模式”，需要 NVIDIA 官方未修改驱动（621.40 或 621.47）。",
            "",
        ]
        if raw:
            lines.append(f"当前“驱动包”路径没有找到可用的驱动安装包：{raw}")
        else:
            lines.append("尚未放入 NVIDIA 官方驱动安装包。")
        lines.extend(
            [
                "",
                core.driver_manual_hint(),
                "",
                "放好后可重新打开工具，或在“驱动包”栏点“选择…”指定文件；",
                "启动时若选 2070 / 2060S 模式且未找到驱动，会询问是否自动下载（显示实时速度）。",
            ]
        )
        return title, "\n".join(lines)

    def _remind_driver_if_missing(self) -> bool:
        """2070 / 2060S 模式下没有驱动包时弹窗提醒；返回是否弹了窗。"""
        route = (self.driver_route.get() or DEFAULT_DRIVER_ROUTE).upper()
        if not (self.devid_swap.get() or route == "A"):
            return False
        if not self._2070_driver_missing():
            return False
        self._refresh_driver_hint()
        title, msg = self._driver_missing_message()
        self._driver_reminder_shown = True
        messagebox.showwarning(title, msg, parent=self)
        return True

    # ------------------------------------------------------------------ #
    # v1.4.7 启动模式选择 + NVIDIA 官方驱动自动下载（实时速度）
    # ------------------------------------------------------------------ #
    def _startup_driver_reminder(self) -> None:
        """启动后（风险弹窗关闭）若没有可用的官方驱动包：先询问模式，再询问是否自动下载。"""
        if self._driver_reminder_shown:
            return
        self._driver_reminder_shown = True
        route = (self.driver_route.get() or DEFAULT_DRIVER_ROUTE).upper()
        if not (self.devid_swap.get() or route == "A"):
            return
        if not self._2070_driver_missing():
            return
        self._startup_mode_dialog()

    def _startup_mode_dialog(self) -> None:
        """未找到 NVIDIA 官方驱动时，启动后弹窗选择运行模式。"""
        if getattr(self, "_mode_win", None) is not None:
            try:
                if self._mode_win.winfo_exists():
                    self._mode_win.lift()
                    self._mode_win.focus_force()
                    return
            except Exception:
                pass
        win = tk.Toplevel(self)
        self._mode_win = win
        win.title("选择运行模式 · 未找到 NVIDIA 官方驱动")
        win.configure(bg=CARD)
        win.transient(self)
        win.resizable(False, False)
        try:
            ico = core.resource_path("assets/icon.ico")
            if ico.is_file():
                win.iconbitmap(str(ico))
        except Exception:
            pass

        head = tk.Frame(win, bg=NAVY)
        head.pack(fill="x")
        tk.Label(
            head, text="选择本次运行模式", font=(self.font, 12, "bold"), bg=NAVY, fg="#ffffff"
        ).pack(anchor="w", padx=18, pady=(11, 0))
        tk.Label(
            head,
            text="未找到 NVIDIA 官方驱动安装包（621.40 / 621.47）",
            font=(self.font, 9),
            bg=NAVY,
            fg="#cbd5e1",
        ).pack(anchor="w", padx=18, pady=(2, 10))

        body = tk.Frame(win, bg=CARD)
        body.pack(fill="both", expand=True, padx=18, pady=(12, 4))
        raw = self.driver_exe.get().strip()
        where = (
            f"当前填写路径不可用：{raw}"
            if raw
            else f"已检查目录：系统“下载”文件夹（{core.driver_download_dir()}）、{core.driver_dir_hint()}（以及程序目录 drivers\\）"
        )
        if self._official_driver_already_bound():
            where += (
                "\n提示：当前系统已由 NVIDIA 官方驱动接管 1F07 / 1F06（现有驱动可继续使用）；"
                "若想在本地保留官方安装包（便于重装 / 重刷），仍可在此选择“2070 / 2060S 模式”自动下载。"
            )
        tk.Label(
            body,
            text=where,
            font=(self.font, 9),
            bg=CARD,
            fg="#475569",
            anchor="w",
            justify="left",
            wraplength=600,
        ).pack(fill="x", pady=(0, 8))
        for title, desc in (
            (
                "● 2070 / 2060S 模式（方案 A，推荐）",
                "把显卡型号切换成 RTX 2070 / 2060 SUPER（1F07 / 1F06），配合 NVIDIA 官方驱动使用，画面输出更稳定。\n"
                "选择后程序会问你要不要自动下载 NVIDIA 官方驱动（约 1.0 GB，实时显示速度与剩余时间，可随时取消）。",
            ),
            (
                "● 原生 1F0B（方案 B）",
                "保持原厂 1F0B，继续使用你已经装好的魔改驱动（如 RainCandy）；不需要官方驱动包，也不会重装驱动。",
            ),
        ):
            tk.Label(
                body, text=title, font=(self.font, 10, "bold"), bg=CARD, fg=ACCENT_DARK, anchor="w"
            ).pack(fill="x", pady=(2, 2))
            tk.Label(
                body,
                text=desc,
                font=(self.font, 9),
                bg=CARD,
                fg="#334155",
                anchor="w",
                justify="left",
                wraplength=600,
            ).pack(fill="x", pady=(0, 8))

        tk.Frame(win, bg=BORDER, height=1).pack(fill="x")
        foot = tk.Frame(win, bg=CARD)
        foot.pack(fill="x", padx=18, pady=12)
        tk.Label(
            foot,
            text="可点“稍后再说”关闭本窗口，保持当前界面设置。",
            font=(self.font, 8),
            bg=CARD,
            fg=MUTED,
        ).pack(side="left")
        self._btn(foot, "稍后再说", self._close_mode_dialog, "ghost", small=True, action=False).pack(side="right")
        self._btn(
            foot, "保持原生 1F0B（方案 B）", lambda: self._apply_startup_mode("B"), "ghost", action=False
        ).pack(side="right", padx=(0, 6))
        self._btn(
            foot, "2070 / 2060S 模式（方案 A）", lambda: self._apply_startup_mode("A"), "primary", action=False
        ).pack(side="right", padx=(0, 6))

        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        try:
            x = self.winfo_rootx() + max(0, (self.winfo_width() - w) // 2)
            y = self.winfo_rooty() + max(0, (self.winfo_height() - h) // 2)
        except Exception:
            x, y = 160, 120
        win.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        win.protocol("WM_DELETE_WINDOW", self._close_mode_dialog)
        try:
            win.grab_set()
            win.focus_force()
        except Exception:
            pass

    def _close_mode_dialog(self) -> None:
        win = getattr(self, "_mode_win", None)
        self._mode_win = None
        if win is not None:
            try:
                win.grab_release()
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass

    def _apply_startup_mode(self, mode: str) -> None:
        """应用启动模式选择：A = 2070/2060S 模式（随后询问是否自动下载驱动），B = 原生 1F0B。"""
        mode = str(mode).upper()
        self._close_mode_dialog()
        if mode == "B":
            self.driver_route.set("B")
            self.devid_swap.set(False)
            self._refresh_driver_hint()
            self._refresh_devid_hint()
            self._save_cfg()
            self.log("启动选择：保持原生 1F0B（方案 B，使用现有魔改驱动，无需官方驱动包）", "info")
            return
        self.driver_route.set("A")
        self.devid_swap.set(True)
        self._refresh_driver_hint()
        self._refresh_devid_hint()
        self._save_cfg()
        self.log("启动选择：2070 / 2060S 模式（方案 A，需要 NVIDIA 官方驱动）", "info")
        if self._driver_package() is not None:
            return
        ok = messagebox.askyesno(
            "自动下载 NVIDIA 官方驱动",
            "是否自动下载 NVIDIA 官方最新驱动（Win10/11 64bit DCH WHQL，约 1.0 GB）？\n\n"
            "开始下载前会先查询 NVIDIA 官网的当前最新版下载链接；查不到时自动改用内置备用地址。\n"
            f"保存位置：{core.driver_download_dir()}\n"
            "下载过程会显示实时下载速度、进度与剩余时间，可随时取消。\n\n"
            "选择“否”可稍后手动放入，或在“驱动包”栏点“选择…”指定已有安装包。",
            parent=self,
        )
        if ok:
            self._start_driver_download()

    def _start_driver_download(self) -> None:
        """弹窗显示实时下载进度与速度，后台线程流式下载 NVIDIA 官方驱动。"""
        if self._driver_package() is not None:
            self._refresh_driver_hint(log=True)
            return
        if getattr(self, "_dl_win", None) is not None:
            try:
                if self._dl_win.winfo_exists():
                    self._dl_win.lift()
                    self._dl_win.focus_force()
                    return
            except Exception:
                pass
        win = tk.Toplevel(self)
        self._dl_win = win
        win.title("下载 NVIDIA 官方驱动")
        win.configure(bg=CARD)
        win.transient(self)
        win.resizable(False, False)
        try:
            ico = core.resource_path("assets/icon.ico")
            if ico.is_file():
                win.iconbitmap(str(ico))
        except Exception:
            pass

        head = tk.Frame(win, bg=NAVY)
        head.pack(fill="x")
        tk.Label(
            head, text="正在下载 NVIDIA 官方驱动", font=(self.font, 12, "bold"), bg=NAVY, fg="#ffffff"
        ).pack(anchor="w", padx=18, pady=(11, 0))
        tk.Label(
            head,
            text="NVIDIA 官方最新版 · Win10/11 64bit DCH WHQL · 自动切换国内镜像",
            font=(self.font, 8),
            bg=NAVY,
            fg="#94a3b8",
        ).pack(anchor="w", padx=18, pady=(2, 10))

        body = tk.Frame(win, bg=CARD)
        body.pack(fill="both", expand=True, padx=18, pady=(12, 4))
        self._dl_name = tk.Label(
            body, text="准备查询 NVIDIA 官方最新驱动链接…", font=(self.font, 10, "bold"), bg=CARD, fg=TEXT, anchor="w"
        )
        self._dl_name.pack(fill="x")
        self._dl_bar = ttk.Progressbar(body, mode="determinate", maximum=1000, length=540)
        self._dl_bar.pack(fill="x", pady=(8, 8))
        self._dl_stat = tk.Label(
            body,
            text="已下载 0.0 MB · 速度 -- · 剩余 --",
            font=(self.font, 9),
            bg=CARD,
            fg="#334155",
            anchor="w",
        )
        self._dl_stat.pack(fill="x")
        self._dl_sub = tk.Label(
            body,
            text=f"保存到：{core.driver_download_dir()}",
            font=(self.font, 8),
            bg=CARD,
            fg=MUTED,
            anchor="w",
            justify="left",
            wraplength=540,
        )
        self._dl_sub.pack(fill="x", pady=(4, 0))

        tk.Frame(win, bg=BORDER, height=1).pack(fill="x")
        foot = tk.Frame(win, bg=CARD)
        foot.pack(fill="x", padx=18, pady=12)
        tk.Label(
            foot,
            text="下载完成后工具会自动识别该驱动包，重启后由续跑任务静默安装。",
            font=(self.font, 8),
            bg=CARD,
            fg=MUTED,
        ).pack(side="left")
        self._dl_btn = self._btn(foot, "取消下载", self._cancel_driver_download, "ghost", action=False)
        self._dl_btn.pack(side="right")

        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        try:
            x = self.winfo_rootx() + max(0, (self.winfo_width() - w) // 2)
            y = self.winfo_rooty() + max(0, (self.winfo_height() - h) // 2)
        except Exception:
            x, y = 180, 140
        win.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        win.protocol("WM_DELETE_WINDOW", self._cancel_driver_download)

        self._dl_cancel = threading.Event()
        self._dl_q: queue.Queue = queue.Queue()
        self.log("开始下载 NVIDIA 官方驱动（先查询官网最新版链接，再自动切换镜像）…", "info")

        def worker() -> None:
            try:
                path = core.download_driver_package(progress=self._dl_q.put, cancel_event=self._dl_cancel, log=self.log)
                self._dl_q.put({"phase": "_ok", "path": str(path)})
            except core.DriverDownloadCancelled:
                self._dl_q.put({"phase": "_cancel"})
            except Exception as exc:  # noqa: BLE001
                self._dl_q.put({"phase": "_error", "error": str(exc)})

        self._dl_thread = threading.Thread(target=worker, daemon=True)
        self._dl_thread.start()
        self.after(120, self._poll_driver_download)

    def _cancel_driver_download(self) -> None:
        ev = getattr(self, "_dl_cancel", None)
        if ev is not None:
            ev.set()
        btn = getattr(self, "_dl_btn", None)
        try:
            if btn is not None and btn.winfo_exists():
                btn.configure(text="正在取消…", state="disabled")
        except Exception:
            pass

    def _close_download_dialog(self) -> None:
        win = getattr(self, "_dl_win", None)
        self._dl_win = None
        if win is not None:
            try:
                win.grab_release()
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass

    def _update_download_view(self, msg: dict) -> None:
        phase = msg.get("phase")
        fname = msg.get("file") or "NVIDIA 官方驱动"
        if phase == "lookup":
            if getattr(self, "_dl_name", None) is not None:
                self._dl_name.configure(text="正在查询 NVIDIA 官方最新驱动链接…")
                self._dl_stat.configure(text="正在向 NVIDIA 官网查询最新版本（约 1～3 秒）")
            return
        if phase == "lookup_done":
            ver = str(msg.get("version") or "")
            date = str(msg.get("date") or "")
            if getattr(self, "_dl_name", None) is not None:
                self._dl_name.configure(text=f"已找到官方最新版：{ver or 'NVIDIA 官方驱动'}")
                bits = [x for x in (ver, date, "Win10/11 64bit DCH WHQL") if x]
                self._dl_stat.configure(text=" · ".join(bits) + " · 即将开始下载")
            return
        if phase == "connecting":
            if getattr(self, "_dl_name", None) is not None:
                self._dl_name.configure(text=f"正在连接：{fname}")
                self._dl_stat.configure(text="已下载 0.0 MB · 速度 -- · 剩余 --")
            return
        dl = float(msg.get("downloaded") or 0)
        total = float(msg.get("total") or 0)
        speed = float(msg.get("speed") or 0.0)
        if getattr(self, "_dl_name", None) is not None:
            self._dl_name.configure(text=f"正在下载：{fname}")
        if total > 0:
            pct = min(100.0, dl * 100.0 / total)
            self._dl_bar.configure(value=int(pct * 10))
            stat = (
                f"已下载 {dl / 1048576:.1f} / {total / 1048576:.1f} MB（{pct:.1f}%） · "
                f"速度 {core.format_speed(speed)} · 剩余 {core.format_eta(msg.get('eta'))}"
            )
        else:
            self._dl_bar.configure(value=0)
            stat = f"已下载 {dl / 1048576:.1f} MB · 速度 {core.format_speed(speed)}"
        self._dl_stat.configure(text=stat)

    def _poll_driver_download(self) -> None:
        q = getattr(self, "_dl_q", None)
        if q is None:
            return
        finished = None
        last = None
        try:
            while True:
                msg = q.get_nowait()
                phase = msg.get("phase")
                if phase in ("_ok", "_cancel", "_error"):
                    finished = msg
                    break
                last = msg
        except queue.Empty:
            pass
        if last is not None:
            try:
                self._update_download_view(last)
            except Exception:
                pass
        if finished is None:
            if getattr(self, "_dl_win", None) is not None:
                self.after(120, self._poll_driver_download)
            return
        phase = finished.get("phase")
        if phase == "_ok":
            path = str(finished.get("path") or "")
            try:
                self._dl_bar.configure(value=1000)
                self._dl_stat.configure(text="下载完成（100%）")
            except Exception:
                pass
            self._close_download_dialog()
            self._dl_q = None
            self._dl_cancel = None
            # 下载完成：把路径写入“驱动包”栏（保存到 config.json），并让查找/校验立即识别
            try:
                if path:
                    self.driver_exe.set(path)
            except Exception:
                pass
            self.log(f"NVIDIA 官方驱动下载完成：{path}", "ok")
            self._refresh_driver_hint()
            self._save_cfg()
            messagebox.showinfo(
                "驱动下载完成",
                f"已下载 NVIDIA 官方驱动：\n{path}\n\n工具已自动识别并记入“驱动包”路径；"
                "后续一键执行 / 重启续跑时会静默安装该驱动。",
                parent=self,
            )
        elif phase == "_cancel":
            self._close_download_dialog()
            self._dl_q = None
            self._dl_cancel = None
            self.log("已取消 NVIDIA 官方驱动下载（临时文件已清理）", "warn")
            messagebox.showinfo("已取消下载", "已取消下载并清理临时文件。\n可稍后重新执行，或手动放入驱动包。", parent=self)
        else:
            err = str(finished.get("error") or "未知错误")
            self._close_download_dialog()
            self._dl_q = None
            self._dl_cancel = None
            self.log("NVIDIA 官方驱动下载失败：" + err.replace("\n", " "), "err")
            messagebox.showerror(
                "下载失败",
                "自动下载失败：\n" + err + "\n\n" + core.driver_manual_hint(),
                parent=self,
            )

    # ------------------------------------------------------------------ #
    # Tab 1 · 一键运行
    # ------------------------------------------------------------------ #
    def _register_page_widget(self, key: str, widget: tk.Widget, **pack_kwargs) -> None:
        """登记第一页卡片并 pack；_apply_page_mode 按当前模式（安装 / 修改）重新排序与显示隐藏。"""
        opts: dict = {"fill": "x"}
        opts.update(pack_kwargs)
        widget.pack(**opts)
        self._page_widgets[key] = (widget, opts)

    def _build_page_banner(self, parent) -> None:
        """第一页顶部横幅：显示当前是安装界面还是修改界面，并可重新检测 / 手动切换。"""
        outer = tk.Frame(parent, bg=SOFT_BLUE, highlightthickness=1, highlightbackground=SOFT_BLUE_BORDER)
        outer.pack(fill="x", pady=(0, 8))
        body = tk.Frame(outer, bg=SOFT_BLUE)
        body.pack(fill="x", padx=14, pady=10)
        right = tk.Frame(body, bg=SOFT_BLUE)
        right.pack(side="right", padx=(12, 0))
        left = tk.Frame(body, bg=SOFT_BLUE)
        left.pack(side="left", fill="both", expand=True)
        self.lbl_page_mode = tk.Label(
            left, text="安装界面（正在检测部署状态…）", font=(self.font, 11, "bold"),
            bg=SOFT_BLUE, fg="#1e3a8a", anchor="w",
        )
        self.lbl_page_mode.pack(fill="x")
        self.lbl_page_mode_hint = tk.Label(
            left,
            text="正在读取 ESP 上的解锁 EFI、策略文件与固件启动项，判断当前是“安装界面”还是“修改界面”…",
            font=(self.font, 9), bg=SOFT_BLUE, fg="#1e40af", anchor="w", justify="left", wraplength=0,
        )
        self.lbl_page_mode_hint.pack(fill="x", pady=(2, 0))
        self._wrap_label(self.lbl_page_mode_hint, min_wrap=260, pad=10)
        self.btn_page_redetect = self._btn(right, "重新检测", self._do_redetect_deploy, "secondary", small=True, action=False)
        self.btn_page_redetect.pack(fill="x")
        self._attach_tooltip(
            self.btn_page_redetect,
            "重新读取 ESP 上的解锁 EFI、策略文件（AUDIO / SM / REBAR / DEVID.CFG）与固件启动项 “40HX Unlock”，"
            "据此判断显示安装界面还是修改界面",
        )
        self.btn_page_switch = self._btn(right, "切换为修改界面", self._do_switch_page_mode, "ghost", small=True, action=False)
        self.btn_page_switch.pack(fill="x", pady=(6, 0))
        self._attach_tooltip(
            self.btn_page_switch,
            "手动切换显示：“安装界面”是第一页的首次安装步骤，“修改界面”是已安装后的功能开关与维护；"
            "检测到已安装 / 未安装时默认自动选择，点“恢复自动界面”回到自动",
        )

    def _apply_page_mode(self) -> None:
        """按当前模式（install / modify）重新排列第一页卡片，并刷新顶部横幅与部署状态卡。"""
        order = PAGE_LAYOUT_MODIFY if self._page_mode == "modify" else PAGE_LAYOUT_INSTALL
        cards = getattr(self, "_page_widgets", None) or {}
        for w, _opts in cards.values():
            w.pack_forget()
        for key in order:
            item = cards.get(key)
            if item is not None:
                w, opts = item
                w.pack(**opts)
        self._update_page_banner()
        self._update_deploy_state_card()
        try:
            self._tab_yview[0] = 0.0
            cvs = getattr(self, "_tab_canvases", None) or []
            if cvs:
                cvs[0].yview_moveto(0.0)
        except Exception:
            pass

    def _update_page_banner(self) -> None:
        lbl = getattr(self, "lbl_page_mode", None)
        if lbl is None:
            return
        st = self._deploy_state
        detected = core.deployment_mode(st) if st else "unknown"
        mode = getattr(self, "_page_mode", "install")
        override = getattr(self, "_page_mode_override", None)
        if mode == "modify":
            if override and detected != "modify":
                title = "手动切换 · 修改界面（未检测到已安装部署）"
                hint = "当前显示修改 / 维护界面；点右边“恢复自动界面”回到按检测结果选择的安装界面"
            else:
                title = "已检测到 40HX 解锁部署 · 修改模式"
                hint = (
                    f"当前 EFI：{st.get('efi_label') or '未知'}（SHA256 {str(st.get('efi_sha256') or '')[:12]}…）· "
                    f"音频={PAGE_CFG_TEXT.get(str(st.get('audio_cfg') or 'missing'), '?')} · "
                    f"SM={PAGE_CFG_TEXT.get(str(st.get('sm_cfg') or 'missing'), '?')} · "
                    "下面的开关会修改当前部署（改完重启生效，可随时回滚 / 清除）"
                )
        elif override and detected == "modify":
            title = "手动切换 · 安装界面（检测到已有解锁部署）"
            hint = "当前显示首次安装步骤；点右边“恢复自动界面”回到修改界面"
        elif not st:
            title = "安装界面（正在检测部署状态…）"
            hint = "正在读取 ESP 上的解锁 EFI、策略文件与固件启动项，判断当前是“安装界面”还是“修改界面”…"
        elif detected == "unknown":
            title = "无法检测部署状态 · 默认安装界面"
            hint = "无法读取 ESP / 固件启动项（通常需要管理员权限）；以管理员身份运行后点“重新检测”可自动判断已安装 / 未安装"
        else:
            title = "未检测到 40HX 解锁部署 · 安装模式"
            hint = (
                "ESP 上没有 40HXUNLK.EFI，也没有 “40HX Unlock” 启动项；下面的步骤会完成首次安装"
                "（已装过但没识别到？点右边“重新检测”，或手动“切换为修改界面”）"
            )
        lbl.configure(text=title)
        hint_lbl = getattr(self, "lbl_page_mode_hint", None)
        if hint_lbl is not None:
            hint_lbl.configure(text=hint)
        sw = getattr(self, "btn_page_switch", None)
        if sw is not None:
            if override:
                sw.configure(text="恢复自动界面")
            elif mode == "modify":
                sw.configure(text="切换为安装界面")
            else:
                sw.configure(text="切换为修改界面")

    def _update_deploy_state_card(self) -> None:
        lbl = getattr(self, "lbl_deploy_state", None)
        if lbl is None:
            return
        st = self._deploy_state
        if not st:
            lbl.configure(text="正在检测部署状态…", fg=MUTED)
            return
        try:
            text = core.deployment_state_summary(st)
        except Exception as exc:
            text = f"无法生成部署状态摘要：{type(exc).__name__}: {exc}"
        if st.get("installed") is True:
            fg = AMBER if st.get("partial") else OK
        elif st.get("installed") is False:
            fg = MUTED
        else:
            fg = AMBER
        lbl.configure(text=text, fg=fg)
        box = getattr(self, "box_state_upgrade", None)
        if box is not None:
            kind = str(st.get("efi_kind") or "missing")
            old_efi = bool(
                st.get("available") and st.get("installed") and st.get("efi_exists")
                and kind in ("legacy", "unknown")
            )
            # 黄色字只陈述异常状态：不写解决办法、点哪个按钮
            hint = ""
            if old_efi:
                hint = (
                    "当前解锁 EFI（" + str(st.get("efi_label") or "旧版或未知 EFI")
                    + "）不是 v3.3.0 版本（缺少 HDA 音频 / NOLOG 支持）。"
                )
            if st.get("available") and st.get("installed") and st.get("efi_exists") and kind in ("official", "custom_sm") \
                    and not st.get("nolog_capable", True):
                hint = "当前解锁 EFI 不支持 NOLOG.CFG。"
            if hint:
                self.lbl_state_upgrade_hint.configure(text=hint)
                if box.winfo_manager() == "":
                    box.pack(fill="x", pady=(6, 0))
            elif box.winfo_manager() != "":
                box.pack_forget()

    def _refresh_deploy_state(self) -> None:
        """后台读取部署状态（ESP 上的解锁 EFI / 策略文件 / 启动项），完成后自动切到安装或修改界面。"""
        if getattr(self, "_deploy_probe_running", False):
            self._deploy_probe_again = True
            return
        self._deploy_probe_running = True

        def _work() -> None:
            try:
                try:
                    st = core.deployment_state()
                except Exception as exc:
                    st = {"installed": None, "available": False, "notes": [f"检测失败：{type(exc).__name__}: {exc}"]}
                self.ui_call(lambda s=st: self._apply_deploy_state(s))
            finally:
                self._deploy_probe_running = False
                if getattr(self, "_deploy_probe_again", False):
                    self._deploy_probe_again = False
                    self.ui_call(self._refresh_deploy_state)

        threading.Thread(target=_work, daemon=True).start()

    def _apply_deploy_state(self, st: dict) -> None:
        self._deploy_state = st
        detected = core.deployment_mode(st)
        auto_mode = "modify" if detected == "modify" else "install"
        # 手动切换目标 == 当前自动检测结果时视为“自动”，不再标记为手动
        if self._page_mode_override == auto_mode:
            self._page_mode_override = None
        mode = self._page_mode_override or auto_mode
        changed = mode != getattr(self, "_page_mode", "install")
        self._page_mode = mode
        self._prefill_reapply_targets()
        if changed:
            if mode == "modify":
                self.log(f"检测到已安装 40HX 解锁部署（{st.get('efi_label') or '未知 EFI'}）→ 切换到修改界面", "info")
            elif detected == "unknown":
                self.log("无法读取 ESP / 固件启动项（需要管理员权限）→ 暂按安装界面显示", "warn")
            else:
                self.log("未检测到 40HX 解锁部署（ESP 上没有 40HXUNLK.EFI / 启动项）→ 显示安装界面", "info")
            self._apply_page_mode()
        else:
            self._update_page_banner()
            self._update_deploy_state_card()

    def _do_redetect_deploy(self) -> None:
        self._refresh_deploy_state()

    def _do_switch_page_mode(self) -> None:
        st = self._deploy_state or {}
        detected = core.deployment_mode(st) if st else "unknown"
        auto_mode = "modify" if detected == "modify" else "install"
        if getattr(self, "_page_mode_override", None):
            self._page_mode_override = None
            target = auto_mode
        else:
            target = "install" if self._page_mode == "modify" else "modify"
            self._page_mode_override = None if target == auto_mode else target
        if target != self._page_mode:
            self._page_mode = target
            self._apply_page_mode()
        else:
            self._update_page_banner()

    def _build_tab_install(self) -> None:
        inner = self._scrollable(self.tab_install)
        tab = tk.Frame(inner, bg=BG)
        tab.pack(fill="both", expand=True, padx=4, pady=10)
        self._page_widgets: dict[str, tuple[tk.Widget, dict]] = {}
        self._page_mode = "install"
        self._page_mode_override = None
        self._deploy_state = None
        self._deploy_probe_running = False
        self._deploy_probe_again = False
        # v1.6.8：功能注册表（core.REAPPLY_FEATURES）驱动的“功能重设”目标复选框
        # （独立变量，不改动一键卡片里的勾选；以后注册表里加条目会自动生成复选框）
        self.ro_vars: dict[str, tk.BooleanVar] = {}
        for feat in core.reapply_modifiable_features():
            var = tk.BooleanVar(value=bool(feat.default))
            self.ro_vars[feat.key] = var
            if feat.attr:
                setattr(self, feat.attr, var)

        # v1.6.7：按 ESP 上是否已有 40HX 解锁部署，第一页在「安装界面」与「修改界面」之间自动切换
        self._build_page_banner(tab)
        self._card_oneshot(tab)
        self._card_state(tab)
        self._card_reapply(tab)
        self._card_restore(tab)
        self._card_manual_sep(tab)
        self._card_display(tab)
        self._card_deploy(tab)
        self._card_audio(tab)
        self._card_tune(tab)
        self._card_tools(tab)
        self._card_note(tab)
        self._apply_page_mode()

    def _card_oneshot(self, parent) -> None:
        # 一键卡片（浅蓝高亮）
        outer = tk.Frame(parent, bg=SOFT_BLUE, highlightthickness=1, highlightbackground=SOFT_BLUE_BORDER)
        self._register_page_widget("oneshot", outer, pady=(0, 8))
        body = tk.Frame(outer, bg=SOFT_BLUE)
        body.pack(fill="x", padx=14, pady=10)
        # 先 pack 右侧按钮列，再 pack 左侧说明，避免左侧 expand 把按钮挤出可见区域
        right = tk.Frame(body, bg=SOFT_BLUE)
        right.pack(side="right", padx=(14, 0))
        left = tk.Frame(body, bg=SOFT_BLUE)
        left.pack(side="left", fill="both", expand=True)
        tk.Label(
            left, text="▶ 一键安装 / 修复（社区整合 v3.3.0 流程 · 推荐）", font=(self.font, 11, "bold"), bg=SOFT_BLUE, fg="#1e3a8a"
        ).pack(anchor="w")
        sub = tk.Label(
            left,
            text="按下面的选项全自动完成解锁：装好官方启动项和显示配置 → 重启后自动接着做 → 最后自动检查是否出图；"
                 "任何一步出错都会自动恢复原样，不用怕操作失误。",
            font=(self.font, 9), bg=SOFT_BLUE, fg="#1e40af", anchor="w", justify="left", wraplength=0,
        )
        sub.pack(anchor="w", fill="x", pady=(3, 0))
        self._wrap_label(sub, min_wrap=280, pad=10)

        self._check(
            left,
            "高刷闪屏修复（显存恒频）",
            self.stripe_fix,
            hint="解决高刷新率（如 144Hz）或画面较简单时出现的局部白条、闪烁。推荐保持开启；卸载或回滚时会自动改回原样",
            bg=SOFT_BLUE,
            fg="#1e40af",
            activefg="#1e3a8a",
            command=self._save_cfg,
            pady=(6, 0),
        )
        self._check(
            left,
            "重启后自动续跑",
            self.resume_after_reboot,
            hint="电脑重启并进入桌面约 25 秒后，程序会自动接着做完剩下的步骤并检查结果；中途失败会自动恢复。推荐保持开启",
            bg=SOFT_BLUE,
            fg="#1e40af",
            activefg="#1e3a8a",
            command=self._save_cfg,
            pady=(4, 0),
        )
        self._check(
            left,
            "仅 Gen2（Gen2-only）",
            self.pcie_gen2,
            hint="一般不用勾，保持默认的 Gen3（速度更快）即可。如果每次开机都卡在 Gen3、黑屏，或反复提示“PCIe 请求已暂停”，"
                 "再勾上它：只把显卡数据通道固定在 Gen2，更稳，但速度上限约为 Gen3 的一半",
            bg=SOFT_BLUE,
            fg="#1e40af",
            activefg="#1e3a8a",
            command=self._save_cfg,
            pady=(4, 0),
        )
        self._check(
            left,
            "V19 启用 GSP（仅 2070 / 2060S 模式）",
            self.display_gsp,
            hint="一般不用勾，属于试验选项（默认关闭）：开启后让显卡自带的 GSP 小处理器多接管一部分初始化工作。"
                 "只在“2070 / 2060S 模式”下有效，稳定性还没有充分验证",
            bg=SOFT_BLUE,
            fg="#1e40af",
            activefg="#1e3a8a",
            command=self._save_cfg,
            pady=(4, 0),
        )
        self._check(
            left,
            "J1 DP++（被动 DP→HDMI 转接线）",
            self.display_dpplus,
            hint="只有显示器插在 DP 口（J1），并且用的是没有芯片的“被动式”DP→HDMI 转接线/转接头时才勾；"
                 "原生 DP 显示器、带芯片的有源转换器、或接 J5（DVI/HDMI）口都不要勾。"
                 "这是试验选项（默认不勾）：上游对 2060S 模式（1F06）和 0.04 版 ROM 的转接线输出还在验证中。"
                 "可以和上面的 GSP 一起勾（一起勾时需要 2070 / 2060S 模式）",
            bg=SOFT_BLUE,
            fg="#1e40af",
            activefg="#1e3a8a",
            command=self._save_cfg,
            pady=(4, 0),
        )
        self._check(
            left,
            "解锁音频输出（HDA 暴露 · 实验性）",
            self.audio_unlock,
            hint="让 40HX 的 DP / HDMI 声音能从显示器或电视输出：把显卡里隐藏的 NVIDIA 音频设备（10DE:10F9）露出来，"
                 "由 Windows 自带的 High Definition Audio 驱动接管。勾上后一键执行会写 AUDIO.CFG=1（v3.3.0 FULL EFI "
                 "已内置 HDA 音频步骤，不再需要单独的音频版 EFI 或启动项）：每次开机照常解锁 → 给音频设备分配地址 → "
                 "进入 Windows（全部是临时改动，重启 / 断电自动复原，不改 VBIOS、不写熔丝）。"
                 "默认不勾；也可直接点“启用音频输出”。重启后生效，取消勾选再一键执行 / 点“关闭音频输出”会写回 AUDIO.CFG=0",
            bg=SOFT_BLUE,
            fg="#1e40af",
            activefg="#1e3a8a",
            command=self._save_cfg,
            pady=(4, 0),
        )
        self._check(
            left,
            "开启 SM 解锁（+2 SM：34 → 36 SM）",
            self.sm_unlock,
            hint="默认勾选：健康显卡解锁到 36 SM（2304 个 CUDA 核心），算力更高，对应 RTX 2070。"
                 "取消勾选 = 保持 34 SM（2176 个 CUDA 核心，相当于 RTX 2060 SUPER 的规格），适合只想用 34 SM，"
                 "或解锁后算力 / 温度 / 稳定性异常时排查。取消勾选会自动改用程序内置的自编译 v3.3.0 固件"
                 "（功能与官方一致，只多了这个开关；主板开启 Secure Boot 时未签名固件可能不加载）",
            bg=SOFT_BLUE,
            fg="#1e40af",
            activefg="#1e3a8a",
            command=self._save_cfg,
            pady=(4, 0),
        )
        self._check(
            left,
            "装驱动前清理旧 NVIDIA 驱动残留",
            self.clean_driver,
            hint="默认勾选（只对方案 A 有用）：装官方驱动前，如果电脑里只有一张 NVIDIA 显卡，会先卸载旧驱动包并清掉残留，"
                 "避免旧驱动干扰新驱动；有多张 NVIDIA 显卡时自动跳过，不会误删",
            bg=SOFT_BLUE,
            fg="#1e40af",
            activefg="#1e3a8a",
            command=self._save_cfg,
            pady=(4, 0),
        )
        # 驱动路线（方案 A 切官方驱动 2070/2060S · 方案 B 保留现有魔改驱动；A 在前更符合直觉）
        route_row = tk.Frame(left, bg=SOFT_BLUE)
        route_row.pack(fill="x", pady=(6, 0))
        tk.Label(route_row, text="驱动路线", font=(self.font, 9, "bold"), bg=SOFT_BLUE, fg="#1e40af").pack(side="left")
        for val, txt in (
            ("A", "方案 A · 切官方驱动（2070 / 2060S）"),
            ("B", "方案 B · 保留现有魔改驱动（1F0B）"),
        ):
            tk.Radiobutton(
                route_row,
                text=txt,
                value=val,
                variable=self.driver_route,
                command=self._on_driver_route_change,
                bg=SOFT_BLUE,
                activebackground=SOFT_BLUE,
                selectcolor="#ffffff",
                font=(self.font, 9),
                fg="#1e3a8a",
                anchor="w",
                cursor="hand2",
                takefocus=0,
            ).pack(side="left", padx=(10, 0))
        driver_row = tk.Frame(left, bg=SOFT_BLUE)
        driver_row.pack(fill="x", pady=(4, 0))
        tk.Label(driver_row, text="驱动包", font=(self.font, 9), bg=SOFT_BLUE, fg="#1e40af").pack(side="left", padx=(0, 6))
        self.e_driver = self._entry(driver_row, self.driver_exe)
        self.e_driver.pack(side="left", fill="x", expand=True, ipady=3)
        self.e_driver.bind("<FocusOut>", lambda _e: self._refresh_driver_hint(log=True))
        self._btn(driver_row, "选择…", self._pick_driver, "ghost", small=True, action=False).pack(
            side="left", padx=(6, 0)
        )
        self.lbl_driver = tk.Label(
            left, text="", font=(self.font, 8), bg=SOFT_BLUE, fg="#1e40af",
            anchor="w", justify="left", wraplength=0,
        )
        self.lbl_driver.pack(fill="x", pady=(3, 0))
        self._wrap_label(self.lbl_driver, min_wrap=260, pad=10)
        self.lbl_one_click = self._status_label(
            left, text="", fg="#1e40af", bg=SOFT_BLUE, pady=(6, 0)
        )

        self.btn_one_click = self._btn(right, "▶ 一键执行（含永久解锁）", self._one_click, "primary")
        self.btn_one_click.pack(fill="x")


    def _card_state(self, parent) -> None:
        """修改界面专用：当前部署状态卡（EFI 种类 / SHA256、策略文件、启动项与置顶情况）。"""
        b = self._card(parent)
        self._register_page_widget("state", b.master, pady=(0, 8))
        self._card_title(
            b,
            "当前部署状态",
            "实时读取 ESP 上的解锁 EFI / 策略文件 / 固件启动项（点上方“重新检测”刷新）",
            details="读取内容：\n"
            "• \\EFI\\40HX\\40HXUNLK.EFI 是否存在、属于 v3.3.0 官方 / v3.3.0 自编译 SM 版 / 旧版（v3.2.1 及更早）或未知（按 SHA256 判断）；\n"
            "• 策略文件 \\EFI\\40HX\\AUDIO.CFG（HDA 音频）、NOLOG.CFG（EFI 磁盘日志）、SM.CFG（36 / 34 SM）、REBAR.CFG、DEVID.CFG（2070 / 2060S 模式）；\n"
            "• 固件启动项 “40HX Unlock” 是否已注册、是否排在 BootOrder 第 1 位。\n"
            "注意：在“安装界面 / 修改界面”之间切换只改变界面显示，不会修改任何设置。",
        )
        self.lbl_deploy_state = tk.Label(
            b, text="正在检测部署状态…", font=(self.font, 9), bg=CARD, fg=MUTED,
            anchor="w", justify="left", wraplength=0,
        )
        self.lbl_deploy_state.pack(fill="x")
        self._wrap_label(self.lbl_deploy_state, min_wrap=260)
        # 黄色提示：只显示异常状态（旧版 EFI 不含音频步骤 / 音频版但 AUDIO.CFG 未启用），不放按钮、不写解决办法
        self.box_state_upgrade = tk.Frame(b, bg=CARD)
        self.lbl_state_upgrade_hint = tk.Label(
            self.box_state_upgrade, text="", font=(self.font, 9), bg=CARD, fg=AMBER,
            anchor="w", justify="left", wraplength=0,
        )
        self.lbl_state_upgrade_hint.pack(fill="x")
        self._wrap_label(self.lbl_state_upgrade_hint, min_wrap=260)
        self.box_state_upgrade.pack(fill="x", pady=(6, 0))
        self.box_state_upgrade.pack_forget()

    def _prefill_reapply_targets(self) -> None:
        """按当前部署状态预填“功能重设”复选框（遍历 core.REAPPLY_FEATURES，读不到当前值的跳过）。"""
        st = self._deploy_state or {}
        if not st or not st.get("available") or not st.get("efi_exists"):
            return
        ro_vars = getattr(self, "ro_vars", None)
        if not ro_vars:
            return
        for feat in core.reapply_modifiable_features():
            var = ro_vars.get(feat.key)
            if var is None:
                continue
            cur = core.reapply_feature_current(feat, st)
            if cur is not None:
                var.set(bool(cur))

    def _card_reapply(self, parent) -> None:
        """修改界面专用：功能重设（不重装驱动）——勾选目标功能，只重写有差异的 EFI / 策略 / 显示配置。"""
        b = self._card(parent)
        self._register_page_widget("reapply", b.master, pady=(0, 8))
        self._card_title(
            b,
            "功能重设（不重装驱动）",
            "勾选想要的功能：只重写 ESP 上的解锁 EFI / 策略文件与显示配置（V19 · DP++ · GSP）；不重装驱动、不改 DEVID、不动电源与任务",
            details="适用场景：旧版本部署想开 J1 DP++（被动 DP→HDMI 转接线）、想开音频输出、想切换 SM 解锁（34 ↔ 36 SM）"
            "或开关 ReBAR，但不想重装驱动、不想重跑整套一键流程。\n"
            "执行时按上面勾选的目标与当前部署比较，只改有差异的部分：\n"
            "• 解锁 EFI：SM 开 → 官方 v3.3.0 FULL EFI；SM 关 → 自编译 v3.3.0 FULL EFI（仅多 SM.CFG 开关）；"
            "音频由 AUDIO.CFG=1/0 控制（不再改变 EFI 选择）；\n"
            "• 显示配置（仅当 J1 DP++ / GSP 目标与当前不同时）：内置官方 40HXInstaller.exe -display-enable* 先 -display-disable 复位，"
            "再写 V19 / DP++ 镜像 + 16 显示键 + 备份 + DISPLAY.CFG（含显存恒频补丁）；\n"
            "• REBAR.CFG：按“ReBAR（实验性）”写 1 / 0。\n"
            "不会做：安装 / 重装 / 卸载驱动、改 DEVID（2070 / 2060S 模式）、RTX 2070 软件 VBIOS / 电源计划 / 计划任务 / 启动项顺序、改其它注册表键。\n"
            "重启后生效；请先确认已装好对应驱动（1F0B 魔改驱动或 1F07 / 1F06 官方驱动）。",
        )
        # 复选框由功能注册表 core.REAPPLY_FEATURES 自动生成：以后加可重设功能只需在注册表加一条
        for feat in core.reapply_modifiable_features():
            self._check(b, feat.label, self.ro_vars[feat.key], hint=feat.hint, pady=(6, 0))
        manual = core.reapply_manual_features()
        if manual:
            self.lbl_reapply_manual = self._hint(
                b,
                "不在重设范围（需用对应卡片）：" + "；".join(
                    f"{f.label} → {f.where}" for f in manual
                ),
                pady=(8, 0),
            )
        row_r = tk.Frame(b, bg=CARD)
        row_r.pack(fill="x", pady=(10, 0))
        self.btn_reapply = self._btn(row_r, "▶ 应用重设（不重装驱动）", self._do_reapply, "primary")
        self.btn_reapply.pack(side="left")
        self._attach_tooltip(
            self.btn_reapply,
            "按勾选的功能与当前部署的差异，只重写 ESP 上的解锁 EFI / SM.CFG / AUDIO.CFG / REBAR.CFG 与（需要时）显示配置"
            "（V19 / DP++ / GSP）；不重装驱动、不改 DEVID、不动电源与任务；重启后生效",
        )
        self.lbl_reapply = self._status_label(
            b,
            text="勾选目标功能后点“应用重设”：只改有差异的 EFI / 策略文件 / 显示配置，不重装驱动，重启后生效",
            fg=MUTED,
        )

    def _do_reapply(self) -> None:
        if not self._require_admin():
            return
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        feats = core.reapply_modifiable_features()
        targets = {f.key: bool(self.ro_vars[f.key].get()) for f in feats}
        st = self._deploy_state or {}
        plan = None
        try:
            if st:
                plan = core.plan_reapply(targets, st)
        except Exception:
            plan = None
        if plan is not None and plan.get("noop"):
            self.lbl_reapply.configure(text="✔ 当前部署已与所选功能一致，无需重设", fg=OK)
            messagebox.showinfo("无需重设", "当前部署已经与所选功能一致，无需重设。", parent=self)
            return
        # 确认框的影响说明同样由注册表生成：每个功能一行 + 本次实际会改动的通道
        impacts = [
            f"{f.impact_label}：" + (f.impact_on if targets[f.key] else f.impact_off)
            for f in feats
        ]
        touched = []
        efi_cfgs = [f.cfg_name for f in feats if f.channel == "efi" and f.cfg_name]
        if efi_cfgs:
            touched.append("解锁 EFI / " + " / ".join(efi_cfgs))
        touched.extend(f.cfg_name for f in feats if f.channel == "policy" and f.cfg_name)
        disp_short = [f.short for f in feats if f.channel == "display"]
        disp_tail = (
            "，以及（仅当 " + " / ".join(disp_short) + " 与当前不同时）显示配置" if disp_short else ""
        )
        impacts.append("只改有差异的项：" + " / ".join(touched) + disp_tail)
        impacts.append("不重装驱动、不改 DEVID、不动电源计划 / 计划任务 / 启动项顺序；重启后生效")
        warnings = [
            "需要重新写入 ESP 上的解锁 EFI / 显示配置（数秒）；请确认 ESP 已备份，并有核显 / 远程桌面 / 恢复 U 盘",
            "J1 DP++ 只适合显示器插 J1 DP 口并用无源（被动）DP→HDMI 转接线 / 转接头；原生 DP 显示器或 J5 不要开",
            "ReBAR 部分主板开启后可能黑屏；未签名自编译 EFI 在 Secure Boot 开启时可能不加载",
        ]
        if plan is not None and plan.get("warnings"):
            warnings = list(plan["warnings"]) + warnings
        if not self._confirm_impacts("确认应用功能重设（不重装驱动）", "按所选功能重写有差异的 EFI / 策略文件 / 显示配置，不重装驱动。", impacts, warnings=warnings):
            return

        def task():
            return core.reapply_features(targets, log=self.log)

        self.run_task("功能重设（不重装驱动）", task, on_done=self._after_reapply)

    def _after_reapply(self, res: dict) -> None:
        parts = []
        if res.get("efi_changed"):
            parts.append("解锁 EFI / SM.CFG / AUDIO.CFG")
        if res.get("rebar_changed"):
            parts.append("REBAR.CFG")
        if res.get("display_changed"):
            parts.append("显示配置（V19 / DP++ / GSP）")
        if not parts:
            self.lbl_reapply.configure(text="✔ 当前部署已与所选功能一致，无需重设", fg=OK)
            messagebox.showinfo("无需重设", "当前部署已经与所选功能一致，无需重设。", parent=self)
            return
        self.lbl_reapply.configure(text="✔ 功能重设完成：" + "、".join(parts) + "；重启后生效", fg=OK)
        self.log("功能重设完成：" + "、".join(parts) + "；未重装驱动、未改 DEVID / 电源 / 任务。", "ok")
        self._refresh_env()
        messagebox.showinfo(
            "功能重设完成（重启后生效）",
            "已按所选功能重写：" + "、".join(parts) + "。\n\n"
            "没有重装驱动、没有改 DEVID、没有动电源计划 / 计划任务 / 启动项顺序。\n\n"
            "请用“开始菜单 → 重启”重启电脑（不要用“关机再开”，快速启动可能跳过）；重启后再看“当前部署状态”确认。",
            parent=self,
        )

    def _card_restore(self, parent) -> None:
        """修改界面专用：还原与清理（回滚 / 清除所有改动 / 卸载显卡驱动）。"""
        b = self._card(parent)
        self._register_page_widget("restore", b.master, pady=(0, 8))
        self._card_title(
            b,
            "还原与清理",
            "回滚全部改动 · 清除所有改动（回到安装前）· 卸载显卡驱动",
            details="“清除所有改动”= 一键还原（等同 40HX Reset All）：清除显示配置、解锁 EFI 与启动项、Gen3 / 电源 / 快速启动设置、"
            "计划任务、旧驱动残留和工具数据，回到使用本工具之前的状态；清除前会自动完整备份。\n"
            "“回滚全部改动”= 按备份逐项恢复本工具写过的改动。\n"
            "“卸载显卡驱动”= 彻底卸载当前 NVIDIA 驱动（停止 NVIDIA 服务、删除 DriverStore 里的驱动包、清理显示类键残留，先备份）。\n"
            "清除 / 卸载后重启可能没有显示输出，请先准备核显 / 远程桌面 / 恢复 U 盘。",
        )
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x")
        self.btn_clear_all = self._btn(row, "清除所有改动", self._do_clear_all, "danger")
        self.btn_clear_all.pack(side="left")
        self._attach_tooltip(
            self.btn_clear_all,
            "一键还原（等同 40HX Reset All）：清除显示配置、解锁 EFI 与启动项、Gen3 / 电源 / 快速启动设置、"
            "计划任务、旧驱动残留和工具数据，回到使用本工具之前的状态；清除前会自动完整备份。"
            "清除后重启可能没有显示输出，请先准备核显 / 远程桌面 / 恢复 U 盘",
        )
        self._btn(row, "回滚全部改动", self._rollback_all, "danger").pack(side="left", padx=(8, 0))
        self.btn_uninstall_driver = self._btn(row, "卸载显卡驱动", self._do_uninstall_driver, "danger")
        self.btn_uninstall_driver.pack(side="left", padx=(8, 0))
        self._attach_tooltip(
            self.btn_uninstall_driver,
            "彻底卸载当前 NVIDIA 显卡驱动（等同第三方“显卡驱动卸载”加强版）：停止 NVIDIA 服务、"
            "删除 DriverStore 里全部 NVIDIA 驱动包并复检、清理 NVIDIA 显示类键残留（先备份）和安装缓存。"
            "卸载后屏幕可能闪黑、分辨率变化，需要重启；重启后再点“一键执行”重装官方驱动并重写解锁键",
        )


    def _card_manual_sep(self, parent) -> None:
        """安装界面专用：自动安装与分步手动安装之间的分隔条与提示。"""
        # 手动安装分隔条（v1.4.6）：把自动安装（一键卡片）与下面的分步手动操作隔开
        sep = tk.Frame(parent, bg=BG)
        self._register_page_widget("manual_sep", sep, pady=(10, 6))
        tk.Frame(sep, bg=BORDER, height=1).pack(side="left", fill="x", expand=True, pady=10)
        tk.Label(
            sep, text="手 动 安 装", font=(self.font, 10, "bold"), bg=BG, fg="#92400e", padx=10
        ).pack(side="left")
        tk.Frame(sep, bg=BORDER, height=1).pack(side="left", fill="x", expand=True, pady=10)
        self.lbl_manual_sep = tk.Label(
            parent,
            text="⚠ 无特殊情况不需要手动安装：一键执行已包含下面全部步骤；仅在排查 / 修复时再分步手动操作。",
            font=(self.font, 9),
            bg=SOFT_AMBER,
            fg="#92400e",
            anchor="w",
            justify="left",
            wraplength=0,
            padx=14,
            pady=6,
        )
        self._register_page_widget("manual_note", self.lbl_manual_sep, pady=(0, 8))
        self._wrap_label(self.lbl_manual_sep, min_wrap=260, pad=28)



    def _card_display(self, parent) -> None:
        # 注册表覆盖
        b = self._card(parent)
        self._register_page_widget("display", b.master, pady=(0, 8))
        self._card_title(
            b,
            "注册表覆盖（官方显示配置 -display-enable）",
            "调用 v3.3.0 官方安装器写入 V19 / J1 DP++ / RTX 2070 软件 VBIOS + 16 显示键 + 备份 + DISPLAY.CFG（并应用高刷恒频补丁）",
            details="改由官方 40HXInstaller.exe 写入显示配置：\n"
            "• 16 个 RM 显示键（AdapterType=1、EnableMsHybrid=0、EnableGpuFirmware=0、RmDisableGspLoad=1、"
            "RmDpuHdcpOffload=0、RmDisableHdcp22=1、RMHdcpOffload=0、RMDisableDispNotifyCfgCmd=1、RMEnableIMP=0、"
            "RmDisableDisplayMux=17、RMDisableOptimalPowerForPadlinkPll=1、RMDisableDispClkDisablement=1、"
            "RmDispLowPowerFeatures=0、RmDispInitLatencyDispclkOptimization=0、RMI2cValidatedPortMask=0x3FF、"
            "RMI2cRevalidateDdcPortWAR=1）与 vbios（内置原版 V19，哈希校验）；\n"
            "• 原始值由官方备份到类键 CMP40HXDisplayBackupV1（REG_BINARY JSON）；写前要求显示未受管"
            "（若有残留会先 -display-disable / Undo 恒频补丁 再重写）；\n"
            "• 自动清理冲突键 RmDisableGsp / RmDisableDisplay / EdidLock / DevicesConnected / DisableDynamicPstate；\n"
            "• 高刷闪屏修复：官方写入后对 vbios 的 PS[0]/PS[3] 改 12 字节显存恒频并重算 ROM[3] 校验和（结果哈希 3f943584…）；\n"
            "• RTX 2070 软件 VBIOS（v3.3.0 新方案）：使用你自备的原版 ASUS RTX 2070 VBIOS（222744.rom，328,192 字节 "
            "Option ROM 或 1,047,040 字节整卡备份），由官方 -display-enable-gsp / -display-enable-nogsp 写入："
            "提供自动 PCIe 调速（P8 Gen1 ↔ P5 Gen2 ↔ P3 Gen3）与 J1 DP++ / J5 HDMI-A 输出；"
            "该配置不适用显存恒频补丁，且与 J1 DP++ 互斥。\n"
            "说明：官方流程不再支持“强制连接 J5”（DevicesConnected 会被清理），J1 原生 DP 请用 DP 线直连。",
        )
        self._check(
            b,
            "RTX 2070 软件 VBIOS（自动 PCIe 调速 · 需自备 222744.rom）",
            self.rtx2070_mode,
            hint="勾选后，“写入覆盖”改用 RTX 2070 软件 VBIOS 配置（替代旧版 Gen3 登录任务，自动在 Gen1 / Gen2 / Gen3 之间调速）；"
                 "请先选择你自备的原版 ASUS RTX 2070 VBIOS 文件（222744.rom，328,192 字节 Option ROM 或 1,047,040 字节整卡备份）。"
                 "GSP 由上方“V19 启用 GSP”决定（勾选=保留 GSP，-display-enable-gsp；不勾=-display-enable-nogsp）；"
                 "与 J1 DP++ 互斥（勾选后 DP++ 会被忽略）。",
            command=self._on_rtx2070_toggle,
            pady=(8, 0),
        )
        row_r = tk.Frame(b, bg=CARD)
        row_r.pack(fill="x", pady=(4, 0))
        tk.Label(row_r, text="RTX 2070 VBIOS", font=(self.font, 9), bg=CARD, fg=MUTED).pack(side="left", padx=(0, 8))
        self.e_rtx2070 = self._entry(row_r, self.rtx2070_rom)
        self.e_rtx2070.pack(side="left", fill="x", expand=True, ipady=4)
        self.e_rtx2070.bind("<FocusOut>", lambda _e: self._refresh_rtx2070_hint())
        self.e_rtx2070.bind("<Return>", lambda _e: self._refresh_rtx2070_hint(log=True))
        self._btn(row_r, "选择…", self._pick_rtx2070_rom, "ghost", small=True, action=False).pack(
            side="left", padx=(6, 0)
        )
        self.lbl_rtx2070 = self._status_label(
            b,
            text="留空 / 未勾选 = 使用常规 V19（或 J1 DP++）显示配置；RTX 2070 配置需要自备 222744.rom",
            fg=MUTED,
            pady=(4, 0),
        )
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x", pady=(8, 0))
        self._btn(row, "写入覆盖", self._do_apply, "primary").pack(side="left")
        self._btn(row, "回滚注册表", self._do_rollback, "secondary").pack(side="left", padx=(8, 0))
        self.lbl_apply = self._status_label(b, text="未执行", fg=MUTED)


    def _card_deploy(self, parent) -> None:
        # 部署与启动项
        b = self._card(parent)
        self._register_page_widget("deploy", b.master, pady=(0, 8))
        self._card_title(
            b,
            "部署与启动项（官方 v3.3.0 FULL EFI）",
            "部署 EFI 到 ESP 并注册 “40HX Unlock” 固件启动项",
            details=            "调用官方 40HXInstaller.exe -y -silent -lang zh 部署内置 v3.3.0 FULL EFI：\n"
            "• EFI 写入 \\EFI\\40HX\\40HXUNLK.EFI 并同步到 \\EFI\\Boot\\bootx64.efi（原 bootx64 自动备份为 bootx64.efi.40hx.bak）；\n"
            "• 按界面“开启 SM 解锁”写入 \\EFI\\40HX\\SM.CFG：勾选=官方 v3.3.0 FULL EFI + SM.CFG=1（36 SM）；"
            "不勾选=内置自编译 v3.3.0 FULL EFI + SM.CFG=0（保持 34 SM）；\n"
            "• v3.3.0 FULL EFI 内置 HDA 音频（AUDIO.CFG）与 EFI 日志开关（NOLOG.CFG），已有设置会被保留；\n"
            "• 注册固件启动项 “40HX Unlock”（不覆盖 Windows Boot Manager 的启动文件，卸载时自动还原）；\n"
            "• 写 REBAR.CFG=0，清理旧版 RMPcieLinkSpeed=0x5 / Gen3 登录任务 / 旧 40HX-DIAG 启动项。\n"
            "“一次性试跑”= 只对本次重启设置 BootNext；“设为日常解锁”= 把 “40HX Unlock” 置为 BootOrder 第一位。",
        )
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x")
        self._btn(row, "部署并试跑", self._do_oneshot, "primary").pack(side="left")
        self._btn(row, "仅部署 EFI", self._do_deploy_only, "secondary").pack(side="left", padx=(8, 0))
        self._btn(row, "取消 BootNext", self._do_cancel_next, "secondary").pack(side="left", padx=(8, 0))
        row2 = tk.Frame(b, bg=CARD)
        row2.pack(fill="x", pady=(8, 0))
        self._btn(row2, "设为日常解锁", self._do_install_daily, "ghost").pack(side="left")
        self._btn(row2, "查看启动项", self._do_boot_status, "ghost").pack(side="left", padx=(8, 0))
        self.lbl_boot = self._status_label(b, text="", fg=MUTED)


    def _card_audio(self, parent) -> None:
        """音频输出（HDA 暴露）卡：启用 / 关闭 / 只升级 EFI + 状态。"""
        b = self._card(parent)
        self._register_page_widget("audio", b.master, pady=(0, 8))
        self._card_title(
            b,
            "音频输出（HDA 暴露）",
            "启用 → 10DE:10F9 音频设备 · 关闭 → 普通解锁 · 只升级 EFI → 旧版升级到 v3.3.0（内置音频）",
            details="音频步骤由 v3.3.0 FULL EFI 内置（由 \\EFI\\40HX\\AUDIO.CFG 控制，默认关闭）：\n"
            "• “启用音频输出”：写 AUDIO.CFG=1（按当前 SM 选择保留官方 / 自编译 SM 版 v3.3.0 FULL EFI）；\n"
            "• “关闭音频输出”：写 AUDIO.CFG=0（下次开机起不再执行音频暴露）；\n"
            "• “只升级 EFI”：把旧版（v3.2.1 及更早）EFI 替换为 v3.3.0 FULL EFI + AUDIO.CFG=1，不动启动项 / BootOrder / REBAR.CFG / SM.CFG / NOLOG.CFG / 显示配置与注册表；\n"
            "• 每次开机在 “40HX Unlock” 内：复核前提 → 照常解锁 → 给 10DE:10F9 分配资源（扩根端口窗口 1 MiB）→ 进入 Windows；"
            "全部是临时改动，重启 / 断电自动复原。\n"
            "• HDMI / DP 出声还需要显示输出已解锁（V19 / DP++ / RTX 2070 显示配置）。",
        )
        row_a = tk.Frame(b, bg=CARD)
        row_a.pack(fill="x")
        self.btn_enable_audio = self._btn(row_a, "启用音频输出", self._do_enable_audio, "secondary")
        self.btn_enable_audio.pack(side="left")
        self._attach_tooltip(
            self.btn_enable_audio,
            "让 40HX 的 DP / HDMI 音频从显示器或电视播出（实验性）：写 AUDIO.CFG=1 并在需要时刷入 v3.3.0 FULL EFI"
            "（内置 HDA 音频与 NOLOG），并入 “40HX Unlock” 主启动项。以后每次开机在解锁 EFI 内照常解锁、"
            "给 10DE:10F9 音频设备分配资源后进入 Windows。重启后生效；不改 VBIOS / 熔丝，可随时点右边“关闭音频输出”恢复",
        )
        self.btn_disable_audio = self._btn(row_a, "关闭音频输出", self._do_disable_audio, "ghost")
        self.btn_disable_audio.pack(side="left", padx=(8, 0))
        self._attach_tooltip(
            self.btn_disable_audio,
            "写 AUDIO.CFG=0（保持当前 v3.3.0 FULL EFI 与 SM.CFG 不变），清理旧版 “40HX HDA” 启动项；下次开机不再有 40HX 音频",
        )
        self.btn_upgrade_efi = self._btn(row_a, "只升级 EFI", self._do_upgrade_efi, "secondary")
        self.btn_upgrade_efi.pack(side="left", padx=(8, 0))
        self._attach_tooltip(
            self.btn_upgrade_efi,
            "旧版 → v3.3.0：只把 ESP 上的解锁 EFI 换成 v3.3.0 FULL EFI（按现有 SM.CFG 选官方 / 自编译 SM 版）并写 AUDIO.CFG=1；"
            "不运行官方安装器，不动启动项 / BootOrder、REBAR.CFG、SM.CFG、NOLOG.CFG、显示配置与注册表。"
            "适合旧版本（v3.2.1 官方 / 自编译 SM 版等）用户只换 EFI 升级；重启后生效",
        )
        self.lbl_audio = self._status_label(b, text="音频输出（HDA 暴露）：检测中…", fg=MUTED, pady=(4, 0))


    def _card_tune(self, parent) -> None:
        # 常用调优
        b = self._card(parent)
        self._register_page_widget("tune", b.master, pady=(0, 8))
        self._card_title(
            b,
            "常用调优",
            "旧 PCIe 设置清理 · 电源保护 · EFI 日志 · ReBAR · DEVID（可选）",
            details="电源保护 / 清理旧 PCIe（v3.3.0 官方栈）：\n"
            "• 上游 v3.3.0 起不再使用 RMPcieLinkSpeed=0x5 与 “40HX PCIe Gen3 Bring-up” 登录任务："
            "“清理旧 PCIe 设置”调用官方 40HXInstaller.exe -gen3-disable -silent，移除旧登录任务、安装器写入的 0x5 并兜底清理本工具旧版守护 / 重试任务；"
            "保留你自己设过的其他 RMPcieLinkSpeed 值；\n"
            "• 自动 PCIe 调速（P8 Gen1 ↔ P5 Gen2 ↔ P3 Gen3）由“注册表覆盖”里的 RTX 2070 软件 VBIOS 配置提供（需自备 222744.rom）；"
            "未使用该配置时，可在下方维护区用“手动 Gen3 / 仅 Gen2 请求”做一次性调速；\n"
            "• ESP 策略文件：\\EFI\\40HX\\REBAR.CFG、DEVID.CFG、AUDIO.CFG、NOLOG.CFG（旧版 GEN3.CFG 若残留会删除）；\n"
            "• EFI 日志（NOLOG.CFG）：默认开启（=0，冷启动后在 ESP 写 LOGS\\ 诊断日志）；写入 =1 后禁用 EFI 磁盘日志，"
            "适合使用休眠 / 快速启动的机器，避免 EFI 写 ESP 导致 FAT32 损坏；\n"
            "• 电源保护：保存快照（.pow + /q）后切回安装前原方案、关闭 PCIe ASPM（交流/直流=0）、睡眠设为“从不”、"
            "关闭快速启动 HiberbootEnabled=0 与休眠（powercfg /h off）。\n"
            "“切换高性能电源计划”是单独可选项（默认不勾选）：不勾选则保持当前电源计划。\n"
            "安装器留空即用内置官方 40HXInstaller.exe v3.3.0（含 -display-enable / -devid-swap / -audio / -gen3 / -gen2-only / -gen3-disable）；"
            "工具会复制到固定运行目录并校验。首次应用前自动保存原始状态到 backups\\gen3-env-*.json / "
            "power\\snapshot.json，可一键还原。",
        )
        row_i = tk.Frame(b, bg=CARD)
        row_i.pack(fill="x")
        tk.Label(row_i, text="安装器", font=(self.font, 9), bg=CARD, fg=MUTED).pack(side="left", padx=(0, 8))
        self.e_installer = self._entry(row_i, self.installer_exe)
        self.e_installer.pack(side="left", fill="x", expand=True, ipady=4)
        self.e_installer.bind("<FocusOut>", lambda _e: self._validate_installer_ui(quiet=True))
        self.e_installer.bind("<Return>", lambda _e: self._validate_installer_ui(quiet=False))
        self._btn(row_i, "选择…", self._pick_installer, "ghost", small=True, action=False).pack(
            side="left", padx=(6, 0)
        )
        self.lbl_installer_kind = self._status_label(
            b,
            text="默认使用内置官方安装器 v3.3.0（留空即用内置，也可选择自定义文件覆盖）",
            fg=MUTED,
            pady=(4, 0),
        )
        row_v = tk.Frame(b, bg=CARD)
        row_v.pack(fill="x", pady=(8, 0))
        tk.Label(row_v, text="原始 VBIOS（可选）", font=(self.font, 9), bg=CARD, fg=MUTED).pack(side="left", padx=(0, 8))
        self.e_vbios_dump = self._entry(row_v, self.vbios_dump)
        self.e_vbios_dump.pack(side="left", fill="x", expand=True, ipady=4)
        self.e_vbios_dump.bind("<FocusOut>", lambda _e: self._refresh_vbios_dump_hint())
        self._btn(row_v, "选择…", self._pick_vbios_dump, "ghost", small=True, action=False).pack(
            side="left", padx=(6, 0)
        )
        self._btn(row_v, "清空", self._clear_vbios_dump, "ghost", small=True, action=False).pack(
            side="left", padx=(6, 0)
        )
        self.lbl_vbios_dump = self._status_label(
            b,
            text="看不懂就留空：默认用程序自带的 V19 显示固件。想用自己显卡导出的原厂 BIOS 时才选"
                 "（GPU-Z 保存的 .rom 文件，或整卡备份文件），程序会自动转成对应的 V19",
            fg=MUTED,
            pady=(4, 0),
        )

        self._check(
            b,
            "ReBAR（实验性）",
            self.enable_rebar,
            hint="实验功能，默认关闭。作用是把 CPU 可访问的显存范围调大（Resizable BAR），但部分主板打开后会黑屏，普通用户不建议开",
            command=self._save_cfg,
            pady=(8, 0),
        )
        self._check(
            b,
            "切换高性能电源计划",
            self.apply_power_plan,
            hint="勾上后把 Windows 电源计划切到“高性能”，避免省电策略拖慢显卡。默认不勾，保持你现在的电源设置；"
                 "只想改电源可点下面“仅切电源”",
            command=self._save_cfg,
        )
        row_g = tk.Frame(b, bg=CARD)
        row_g.pack(fill="x", pady=(8, 0))
        self.btn_gen3_apply = self._btn(row_g, "应用调优设置", self._do_gen3_apply, "primary")
        self.btn_gen3_apply.pack(side="left")
        self._attach_tooltip(
            self.btn_gen3_apply,
            "写入电源保护（快速启动 / 睡眠 / 休眠 / PCIe 省电关闭；电源计划只在你勾选上方选项时才切换）、"
            "REBAR.CFG / DEVID.CFG，并清理旧版 PCIe 设置（Gen3 登录任务 / RMPcieLinkSpeed=0x5）。"
            "v3.3.0 起不再提升 Gen3：自动调速请用“注册表覆盖”里的 RTX 2070 软件 VBIOS 配置，或维护区的“手动 Gen3”",
        )
        self.btn_cleanup_pcie = self._btn(row_g, "清理旧 PCIe 设置", self._do_cleanup_pcie, "secondary")
        self.btn_cleanup_pcie.pack(side="left", padx=(8, 0))
        self._attach_tooltip(
            self.btn_cleanup_pcie,
            "只清理旧版 PCIe 遗留：调用官方 40HXInstaller.exe -gen3-disable -silent，移除旧 PCIe 登录任务与 "
            "RMPcieLinkSpeed=0x5（保留你自己设过的其他值），不改电源、显示与 EFI 策略",
        )
        self._btn(row_g, "仅切电源", self._do_power_plan_only, "secondary").pack(side="left", padx=(8, 0))

        row_n = tk.Frame(b, bg=CARD)
        row_n.pack(fill="x", pady=(8, 0))
        self.btn_nolog_disable = self._btn(row_n, "关闭 EFI 日志", lambda: self._do_set_nolog(True), "secondary", small=True)
        self.btn_nolog_disable.pack(side="left")
        self._attach_tooltip(
            self.btn_nolog_disable,
            "写 \\EFI\\40HX\\NOLOG.CFG（CMP40HX_NOLOG_V1=1）：禁用解锁 EFI 向 ESP 写磁盘日志。"
            "适合使用休眠 / 快速启动的机器（避免 EFI 写 ESP 导致 FAT32 损坏）；冷启动时仍可在屏幕看到检查点",
        )
        self.btn_nolog_enable = self._btn(row_n, "恢复 EFI 日志", lambda: self._do_set_nolog(False), "ghost", small=True)
        self.btn_nolog_enable.pack(side="left", padx=(6, 0))
        self._attach_tooltip(
            self.btn_nolog_enable,
            "写 \\EFI\\40HX\\NOLOG.CFG（CMP40HX_NOLOG_V1=0）：恢复 EFI 磁盘日志（默认）；"
            "冷启动后会在 ESP 生成 LOGS\\ 与 HDAEXP.TXT 供“运行验证”读取",
        )
        self.lbl_nolog = self._status_label(
            b, text="EFI 日志（NOLOG.CFG）：检测中…", fg=MUTED, pady=(4, 0)
        )

        tk.Frame(b, bg=BORDER, height=1).pack(fill="x", pady=(8, 6))
        self._check(
            b,
            "2070 / 2060S 模式",
            self.devid_swap,
            hint="推荐开启：把显卡型号切换成 RTX 2070 / 2060 SUPER，配合 NVIDIA 官方驱动使用，画面输出更稳定。"
                 "不勾选 = 保持原厂 1F0B，继续用你现在的魔改驱动",
            command=self._on_devid_toggle,
            pady=(0, 0),
        )
        row_d2 = tk.Frame(b, bg=CARD)
        row_d2.pack(fill="x", pady=(4, 0))
        self._btn(
            row_d2, "DEVID 开启", lambda: self._do_devid_toggle(True), "secondary", small=True
        ).pack(side="left")
        self._btn(
            row_d2, "DEVID 关闭", lambda: self._do_devid_toggle(False), "ghost", small=True
        ).pack(side="left", padx=(6, 0))
        self._btn(
            row_d2, "恢复原生 1F0B", self._do_recover_native, "secondary", small=True
        ).pack(side="left", padx=(6, 0))
        self.lbl_devid = self._status_label(
            b,
            text="DEVID 模式：关闭（原生 1F0B） · ESP DEVID.CFG 状态：未检测 · 未选择 EFI",
            fg=MUTED,
            pady=(4, 0),
        )
        self.lbl_gen3 = self._status_label(
            b,
            text="尚未检测/应用（可在“一键执行”中应用，或展开下方维护区单独执行）",
            fg=MUTED,
            pady=(6, 0),
        )

        maint = self._collapsible(
            b, "维护（手动 PCIe 请求 · 只读检测 · 按备份还原）", bg=CARD, expanded=False, pady=(4, 0)
        )
        mb = maint["body"]
        row_m1 = tk.Frame(mb, bg=CARD)
        row_m1.pack(fill="x", pady=(2, 0))
        self._btn(row_m1, "只读检测", self._do_gen3_report, "secondary", small=True).pack(side="left")
        self._btn(row_m1, "按备份还原", self._do_gen3_restore, "ghost", small=True).pack(
            side="left", padx=(6, 0)
        )
        row_m2 = tk.Frame(mb, bg=CARD)
        row_m2.pack(fill="x", pady=(4, 0))
        self.btn_pcie_gen2 = self._btn(
            row_m2, "仅 Gen2 请求", lambda: self._do_pcie_request(2), "secondary", small=True
        )
        self.btn_pcie_gen2.pack(side="left")
        self._attach_tooltip(
            self.btn_pcie_gen2,
            "立刻尝试一次把显卡数据通道切到 Gen2（更稳，速度约为 Gen3 的一半）；"
            "只影响这一次，不改电源与 ESP 策略。",
        )
        self.btn_pcie_gen3 = self._btn(
            row_m2, "手动 Gen3", lambda: self._do_pcie_request(3), "secondary", small=True
        )
        self.btn_pcie_gen3.pack(side="left", padx=(6, 0))
        self._attach_tooltip(
            self.btn_pcie_gen3,
            "立刻尝试一次把显卡数据通道切到 Gen3（更快）；只影响这一次，不改电源与 ESP 策略。"
            "v3.3.0 的自动调速请用“注册表覆盖”里的 RTX 2070 软件 VBIOS 配置",
        )
        self.btn_pcie_resume = self._btn(
            row_m2, "清除 PCIe 暂停", self._do_pcie_resume, "ghost", small=True
        )
        self.btn_pcie_resume.pack(side="left", padx=(6, 0))
        self._attach_tooltip(
            self.btn_pcie_resume,
            "当程序因连续失败而“暂停”了显卡 PCIe 设置时用：先关机并彻底断开显卡电源，再点这里清除暂停记录，"
            "之后才能重新尝试。",
        )


    def _card_tools(self, parent) -> None:
        # 实用工具（OpenCL 注册表修复 · 功耗上限）
        b = self._card(parent)
        self._register_page_widget("tools", b.master, pady=(0, 8))
        self._card_title(
            b,
            "实用工具",
            "OpenCL 注册表修复 · 显卡功耗上限 220W · PCIe 基准测试",
            details="OpenCL 注册表修复（移植自社区 fix_opencl.bat）：\n"
            "• 在 C:\\Windows\\System32\\DriverStore\\FileRepository 里找最新的 nvopencl64.dll（以及同目录 nvopencl32.dll）；\n"
            "• 写注册表 HKLM\\SOFTWARE\\Khronos\\OpenCL\\Vendors：\"<dll 完整路径>\"=0（32 位写到 WOW6432Node）；\n"
            "• 只写这两条注册表值，不改任何文件；重启后 OpenCL 程序（GPU 计算 / 渲染软件）即可识别 NVIDIA 显卡。\n"
            "功耗上限 220W（移植自社区 220W 开关）：\n"
            "• 用 nvidia-smi -i <GPU> -pl <瓦数> 立刻设置（默认 184W，最大 220W；可调范围由显卡 VBIOS 决定）；\n"
            "• “功耗上限设为 220W”会同时注册开机任务 “40HX Power Limit 220W”（开机 +20 秒由 SYSTEM 重新设置一次，因为功耗上限重启后会恢复默认）；\n"
            "• “恢复默认功耗”把每张卡设回驱动默认值（nvidia-smi 的 power.default_limit）并移除该开机任务；\n"
            "• 只是驱动层设置，不改 VBIOS / 熔丝；“清除所有改动”也会删掉该开机任务。\n"
            "PCIe 基准测试（v3.3.0 内置 40HXCheck.exe -json -benchmark，只读）：\n"
            "• 运行内存 ↔ 显存带宽测试（上行 / 下行 GB/s）与完整性校验，同时报告负载前后的 PCIe 代数 / 宽度、"
            "SM / RT 核心数、INT8（DP4A）与 FP16 WMMA 算力、ReBAR BAR1 大小；\n"
            "• 用来确认 Gen3 x16 是否生效、RTX 2070 软件 VBIOS 的自动调速是否工作，以及解锁后的算力。",
        )
        row_u1 = tk.Frame(b, bg=CARD)
        row_u1.pack(fill="x")
        self.btn_repair_opencl = self._btn(row_u1, "修复 OpenCL 注册表", self._do_repair_opencl, "secondary")
        self.btn_repair_opencl.pack(side="left")
        self._attach_tooltip(
            self.btn_repair_opencl,
            "魔改 / 精简版驱动下 OpenCL 程序找不到 NVIDIA 显卡时用：把 DriverStore 里最新的 nvopencl64.dll（及同目录 nvopencl32.dll）"
            "登记到 Khronos\\OpenCL\\Vendors 注册表。只写两条注册表值，不改文件；重启后生效",
        )
        self.lbl_opencl = self._status_label(b, text="OpenCL：检测中…", fg=MUTED, pady=(4, 0))
        row_u2 = tk.Frame(b, bg=CARD)
        row_u2.pack(fill="x", pady=(8, 0))
        self.btn_power_220 = self._btn(row_u2, "功耗上限设为 220W", self._do_power_220, "secondary")
        self.btn_power_220.pack(side="left")
        self._attach_tooltip(
            self.btn_power_220,
            "用 nvidia-smi 把显卡功耗上限从默认 184W 提到 220W（显卡允许的最大值），并注册开机任务 “40HX Power Limit 220W”"
            "（开机 +20 秒自动重新设置；功耗上限重启后会恢复默认）。提高功耗会增加发热与供电压力，按需使用",
        )
        self.btn_power_restore = self._btn(row_u2, "恢复默认功耗", self._do_power_restore, "ghost")
        self.btn_power_restore.pack(side="left", padx=(8, 0))
        self._attach_tooltip(
            self.btn_power_restore,
            "把每张显卡的功耗上限改回驱动默认值（nvidia-smi 的 power.default_limit，通常 184W），并移除开机任务 “40HX Power Limit 220W”",
        )
        self._btn(row_u2, "刷新功耗状态", self._do_power_status, "ghost", small=True).pack(side="left", padx=(8, 0))
        self.lbl_power = self._status_label(b, text="功耗上限：检测中…", fg=MUTED, pady=(4, 0))
        row_u3 = tk.Frame(b, bg=CARD)
        row_u3.pack(fill="x", pady=(8, 0))
        self.btn_benchmark = self._btn(row_u3, "PCIe 基准测试", self._do_check_benchmark, "secondary")
        self.btn_benchmark.pack(side="left")
        self._attach_tooltip(
            self.btn_benchmark,
            "运行内置 40HXCheck.exe -json -benchmark（只读）：测量显存 ↔ 内存带宽（上行 / 下行 GB/s）与完整性校验，"
            "并读取负载前后的 PCIe 代数 / 宽度、SM / RT 核心数、INT8 / FP16 算力与 ReBAR 大小；约 10～30 秒",
        )
        self.lbl_benchmark = self._status_label(
            b, text="PCIe 基准：尚未运行（需已走 40HX Unlock 启动并装好驱动）", fg=MUTED, pady=(4, 0)
        )


    def _card_note(self, parent) -> None:
        # 注意事项（短提示条）
        outer = tk.Frame(parent, bg=SOFT_AMBER, highlightthickness=1, highlightbackground=SOFT_AMBER_BORDER)
        self._register_page_widget("note", outer)
        note = tk.Label(
            outer,
            text="⚠ 动手前请先看：不要手动设 RmDisableGsp=1（会蓝屏 0x3B）· 不要往显卡寄存器写数据（会卡死）· "
                 "先备份 ESP 并备好核显或系统恢复 U 盘 · 断电后解锁会失效，请勿使用“睡眠”",
            font=(self.font, 9),
            bg=SOFT_AMBER,
            fg="#92400e",
            anchor="w",
            justify="left",
            wraplength=0,
            padx=14,
            pady=8,
        )
        note.pack(fill="x")
        self._wrap_label(note, min_wrap=260, pad=28)


    # ------------------------------------------------------------------ #
    # Tab 2 · 验证与文档
    # ------------------------------------------------------------------ #
    def _build_tab_verify(self) -> None:
        inner = self._scrollable(self.tab_verify)
        tab = tk.Frame(inner, bg=BG)
        tab.pack(fill="both", expand=True, padx=4, pady=8)

        b = self._card(tab)
        self._card_title(
            b,
            "显示状态验证 · 三级校验",
            "只读：verify_all（通过 / 提醒 / 未通过）+ NVAPI / QDC / 扫描行（官方 verify_display_state.py）",
            details="三级校验（40hx-oneclick-verify/v1）：内置文件与固定运行目录、ESP 上的 v3.3.0 FULL EFI 与 "
            "REBAR / DEVID / AUDIO / NOLOG / DISPLAY.CFG、40HX Unlock 启动项、旧版 PCIe 登录任务（应为已清理）、"
            "EFI 日志（FUSE_GATE / FUSE_DISPLAY_V2）、"
            "注册表显示键与恒频补丁、算力（40HXCheck.exe -json）、PCIe 链路（负载下 Gen / 宽度）、电源保护设置；"
            "下方 4 格与完整输出为显示状态验证（NVAPI / Windows QDC / EDID / 分辨率枚举 / D3DKMTGetScanLine 扫描行）。",
        )
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x")
        self._btn(row, "运行验证", self._do_verify, "primary").pack(side="left")
        self.btn_export_verify = self._btn(row, "导出 JSON", self._do_export_verify, "secondary")
        self.btn_export_verify.pack(side="left", padx=(8, 0))
        self.lbl_verify = self._status_label(b, text="尚未运行验证", fg=MUTED, pady=(6, 0))

        chips = tk.Frame(b, bg=CARD)
        chips.pack(fill="x", pady=(4, 0))
        self.verify_fields: dict[str, tk.Label] = {}
        for i, (key, label) in enumerate(
            (
                ("device", "设备"),
                ("resolution", "分辨率"),
                ("refresh", "刷新率"),
                ("scanline", "扫描行"),
            )
        ):
            cell = tk.Frame(chips, bg=ENV_CELL_BG, highlightthickness=1, highlightbackground=ENV_CELL_BORDER)
            cell.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            chips.grid_columnconfigure(i, weight=1, uniform="verify")
            tk.Label(cell, text=label, font=(self.font, 8), bg=ENV_CELL_BG, fg=MUTED, anchor="w").pack(
                fill="x", padx=9, pady=(4, 0)
            )
            val = tk.Label(
                cell, text="—", font=(self.font, 9, "bold"), bg=ENV_CELL_BG, fg=TEXT,
                anchor="w", justify="left", wraplength=0,
            )
            val.pack(fill="x", padx=9, pady=(1, 5))
            self._wrap_label(val, min_wrap=120, pad=20)
            self.verify_fields[key] = val

        tk.Label(b, text="完整输出", font=(self.font, 8), bg=CARD, fg=MUTED, anchor="w").pack(
            fill="x", pady=(6, 2)
        )
        out_wrap = tk.Frame(b, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        out_wrap.pack(fill="x")
        self.txt_verify = tk.Text(
            out_wrap, height=8, bg=SUBTLE, fg=TEXT, relief="flat", font=("Consolas", 9),
            wrap="word", padx=8, pady=6, state="disabled", highlightthickness=0,
        )
        vsb = ttk.Scrollbar(out_wrap, orient="vertical", command=self.txt_verify.yview)
        self.txt_verify.configure(yscrollcommand=vsb.set)
        self.txt_verify.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self._set_verify_text("（尚未运行）")

        b = self._card(tab)
        self._card_title(b, "UEFI 启动项状态", "只读：BootOrder / BootNext / Boot0000..Boot000F")
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x")
        self._btn(row, "查看启动项", self._do_boot_status, "secondary").pack(side="left")
        self.txt_boot = tk.Text(
            b, height=7, bg=SUBTLE, fg=TEXT, relief="flat", font=("Consolas", 9), wrap="word",
            padx=8, pady=6, highlightthickness=1, highlightbackground=BORDER,
        )
        self.txt_boot.pack(fill="x", pady=(8, 0))
        self._set_boot_text("（尚未读取）")

        b = self._card(tab)
        self._card_title(b, "随附文档与来源", "底层脚本来自 cat3399/cmp40hx-display-unlock（MIT）")
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x")
        self._btn(row, "使用说明", self._open_usage, "ghost").pack(side="left")
        self._btn(row, "实验编年史", lambda: self._open_doc("07-experiment-chronicle.md"), "ghost").pack(
            side="left", padx=(8, 0)
        )
        self._btn(row, "解锁原理", lambda: self._open_doc("02-uefi-silicon-unlock.md"), "ghost").pack(
            side="left", padx=(8, 0)
        )
        self._btn(row, "DP / J1 取证", lambda: self._open_doc("06-displayport-j1-forensics.md"), "ghost").pack(
            side="left", padx=(8, 0)
        )
        row_doc2 = tk.Frame(b, bg=CARD)
        row_doc2.pack(fill="x", pady=(6, 0))
        self._btn(
            row_doc2, "v3.3.0 上游说明", lambda: self._open_doc("09-上游v3.3.0-说明.md"), "ghost", small=True
        ).pack(side="left")
        self._btn(
            row_doc2, "v3.3.0 修复指南", lambda: self._open_doc("08-上游v3.3.0-修复指南.md"), "ghost", small=True
        ).pack(side="left", padx=(8, 0))
        tk.Label(
            b,
            text="仓库：https://github.com/cat3399/cmp40hx-display-unlock　·　上游：https://github.com/Cyridd/cmpunlocker",
            font=(self.font, 8),
            bg=CARD,
            fg=MUTED,
            anchor="w",
        ).pack(fill="x", pady=(8, 0))

    # ------------------------------------------------------------------ #
    # “3 · 关于作者”页
    # ------------------------------------------------------------------ #
    def _open_url(self, url: str) -> None:
        if not url:
            return
        if url.startswith("http"):
            try:
                self.log(f"打开链接：{url}")
            except Exception:
                pass
        try:
            opened = bool(webbrowser.open(url, new=2))
        except Exception:
            opened = False
        if opened:
            return
        try:
            core.open_path(Path(url))
            return
        except Exception as exc:
            messagebox.showwarning(
                "无法打开链接",
                f"请手动在浏览器中打开：\n{url}\n\n{exc}",
                parent=self,
            )

    def _link_label(
        self, parent, text: str, url: str, bg: str = CARD, key: str | None = None
    ) -> tk.Label:
        """可点击的蓝色链接文本（悬停加下划线，点击在默认浏览器打开）。"""
        lbl = tk.Label(
            parent, text=text, font=(self.font, 9), bg=bg, fg=ACCENT,
            anchor="w", justify="left", cursor="hand2", wraplength=0,
        )
        normal_font = (self.font, 9)
        hover_font = (self.font, 9, "underline")
        lbl.bind("<Button-1>", lambda _e, u=url: self._open_url(u))
        lbl.bind("<Enter>", lambda _e, w=lbl, f=hover_font: w.configure(fg=ACCENT_DARK, font=f))
        lbl.bind("<Leave>", lambda _e, w=lbl, f=normal_font: w.configure(fg=ACCENT, font=f))
        self._wrap_label(lbl, min_wrap=220)
        self._attach_tooltip(lbl, f"点击在浏览器打开：{url}")
        if key:
            self.author_link_labels[key] = lbl
        return lbl

    def _author_link_row(
        self, parent, title: str, url: str, desc: str = "", key: str | None = None
    ) -> None:
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=(8, 0))
        left = tk.Frame(row, bg=CARD)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=title, font=(self.font, 9, "bold"), bg=CARD, fg=TEXT, anchor="w").pack(fill="x")
        if desc:
            d = tk.Label(
                left, text=desc, font=(self.font, 8), bg=CARD, fg=MUTED,
                anchor="w", justify="left", wraplength=0,
            )
            d.pack(fill="x", pady=(1, 0))
            self._wrap_label(d, min_wrap=240)
        link = self._link_label(left, url, url, key=key)
        link.pack(fill="x", pady=(1, 0))
        btn = self._btn(row, "打开 ↗", lambda u=url: self._open_url(u), "ghost", small=True, action=False)
        btn.pack(side="right", anchor="n", padx=(10, 0))
        self._attach_tooltip(btn, f"在默认浏览器打开：{url}")
        tk.Frame(parent, bg="#eef2f7", height=1).pack(fill="x", pady=(8, 0))

    def _author_bullet(self, parent, text: str) -> None:
        lbl = tk.Label(
            parent, text="•  " + text, font=(self.font, 9), bg=CARD, fg=TEXT,
            anchor="w", justify="left", wraplength=0,
        )
        lbl.pack(fill="x", pady=(4, 0))
        self._wrap_label(lbl, min_wrap=240)

    def _open_upstream_license(self) -> None:
        p = core.resource_path("assets/vendor/LICENSE-upstream-cat3399.txt")
        if p.is_file():
            core.open_path(p)
        else:
            messagebox.showwarning("找不到文档", f"未找到上游许可文本：{p}", parent=self)

    def _build_tab_author(self) -> None:
        inner = self._scrollable(self.tab_author)
        tab = tk.Frame(inner, bg=BG)
        tab.pack(fill="both", expand=True, padx=4, pady=8)

        # 作者卡片
        b = self._card(tab)
        hero = tk.Frame(b, bg=CARD)
        hero.pack(fill="x")
        av = tk.Canvas(hero, width=66, height=66, bg=CARD, highlightthickness=0)
        av.pack(side="left", padx=(0, 14))
        av.create_oval(4, 4, 62, 62, fill=NAVY, outline=ACCENT, width=2)
        av.create_text(33, 33, text="S", fill="#ffffff", font=(self.font, 22, "bold"))
        info = tk.Frame(hero, bg=CARD)
        info.pack(side="left", fill="x", expand=True)
        tk.Label(info, text=AUTHOR_NAME, font=(self.font, 16, "bold"), bg=CARD, fg=TEXT, anchor="w").pack(fill="x")
        tk.Label(
            info, text="项目作者 / 维护者 · 小小怪40HX一键解锁工具",
            font=(self.font, 9), bg=CARD, fg=MUTED, anchor="w",
        ).pack(fill="x", pady=(1, 0))
        self.lbl_author_github = self._link_label(info, AUTHOR_GITHUB, AUTHOR_GITHUB, key="author")
        self.lbl_author_github.pack(fill="x", pady=(2, 0))

        bio = tk.Label(
            b,
            text="工具作者与维护者。把上游 MIT 开源解锁脚本封装成 Windows 一键工具，"
                 "并整理了实验编年史、DP / J1 取证记录与一键还原方案。个人非官方项目，与 NVIDIA / ASUS 无关。",
            font=(self.font, 9), bg=CARD, fg=TEXT, anchor="w", justify="left", wraplength=0,
        )
        bio.pack(fill="x", pady=(9, 0))
        self._wrap_label(bio, min_wrap=240)

        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x", pady=(10, 2))
        b1 = self._btn(row, "GitHub 主页", lambda: self._open_url(AUTHOR_GITHUB), "primary", action=False)
        b1.pack(side="left")
        self._attach_tooltip(b1, AUTHOR_GITHUB)
        b2 = self._btn(row, "项目仓库", lambda: self._open_url(PROJECT_REPO_URL), "secondary", action=False)
        b2.pack(side="left", padx=(8, 0))
        b3 = self._btn(row, "Releases 下载", lambda: self._open_url(PROJECT_RELEASES_URL), "ghost", action=False)
        b3.pack(side="left", padx=(8, 0))
        b4 = self._btn(row, "问题反馈", lambda: self._open_url(PROJECT_ISSUES_URL), "ghost", action=False)
        b4.pack(side="left", padx=(8, 0))

        # 项目链接卡片
        b = self._card(tab)
        self._card_title(b, "项目链接", "GitHub 仓库、版本发布、问题反馈与本地文档")
        self._author_link_row(
            b, "GitHub 仓库", PROJECT_REPO_URL,
            "完整源码、构建脚本、实验文档与 Issue；欢迎 Star / Fork。", key="project",
        )
        self._author_link_row(
            b, "发布版本 Releases", PROJECT_RELEASES_URL,
            "GitHub Actions 自动构建的 CMP40HX_DisplayUnlock_Tool.exe、CMP40HX_Reset_All.exe、"
            "使用说明与 SHA256SUMS.txt。", key="releases",
        )
        self._author_link_row(
            b, "问题反馈 Issues", PROJECT_ISSUES_URL,
            "遇到问题时请附上系统版本、显卡状态与日志目录里的运行日志。", key="issues",
        )
        self._author_link_row(
            b, "构建流水线 Actions", PROJECT_ACTIONS_URL,
            "推送 tag 自动构建两个 exe 并发布 Release 的运行记录。",
        )
        docrow = tk.Frame(b, bg=CARD)
        docrow.pack(fill="x", pady=(8, 0))
        tk.Label(docrow, text="本地文档", font=(self.font, 9, "bold"), bg=CARD, fg=TEXT, anchor="w").pack(
            side="left"
        )
        self._btn(docrow, "使用说明", self._open_usage, "ghost", small=True, action=False).pack(
            side="left", padx=(10, 0)
        )
        self._btn(
            docrow, "实验编年史", lambda: self._open_doc("07-experiment-chronicle.md"),
            "ghost", small=True, action=False,
        ).pack(side="left", padx=(6, 0))
        self._btn(
            docrow, "解锁原理", lambda: self._open_doc("02-uefi-silicon-unlock.md"),
            "ghost", small=True, action=False,
        ).pack(side="left", padx=(6, 0))
        self._btn(
            docrow, "v3.3.0 上游说明", lambda: self._open_doc("09-上游v3.3.0-说明.md"),
            "ghost", small=True, action=False,
        ).pack(side="left", padx=(6, 0))

        # 引用项目与致谢卡片
        b = self._card(tab)
        self._card_title(
            b,
            "引用项目与开源致谢",
            "底层解锁脚本、官方安装器 / EFI 与显示补丁来自以下 MIT 开源项目，版权归原作者所有",
            details="本工具没有重写底层解锁原理：VBIOS 补丁、UEFI 启动项助手、"
                    "显示状态验证与解锁 EFI 补丁均来自上游项目；v1.7.0 起整合上游 v3.3.0 官方 FULL EFI / "
                    "40HXInstaller / 40HXCheck / 40HXUninstaller、官方显示配置（DISPLAY.CFG / RTX 2070 软件 VBIOS）、"
                    "高刷显存恒频补丁、HDA 音频、NOLOG.CFG、PCIe 基准测试、电源保护、三级校验与一键续跑；本仓库负责图形界面封装、"
                    "一键流程编排、故障排查与文档整理。",
        )
        self._author_link_row(
            b, "cat3399/cmp40hx-display-unlock", UPSTREAM_CAT3399_URL,
            "MIT · 上游解锁方案：VBIOS 补丁、UEFI 启动助手与显示验证脚本（同步至提交 4312b98）。",
            key="cat3399",
        )
        self._author_link_row(
            b, "Cyridd/cmpunlocker", UPSTREAM_CYRIDD_URL,
            "MIT · 解锁 EFI 补丁基础与上游 v3.3.0 官方 FULL EFI / 安装器 / 检查器 / 卸载器。",
            key="cyridd",
        )
        lic = tk.Frame(b, bg=CARD)
        lic.pack(fill="x", pady=(8, 0))
        tk.Label(lic, text="上游许可文本", font=(self.font, 9, "bold"), bg=CARD, fg=TEXT, anchor="w").pack(
            side="left"
        )
        self._btn(
            lic, "打开 MIT 许可", self._open_upstream_license, "ghost", small=True, action=False
        ).pack(side="left", padx=(10, 0))

        for note in (
            "官方 40HXInstaller.exe / 40HXCheck.exe / 40HXUninstaller.exe 与解锁 EFI 镜像（v3.3.0 官方 FULL）"
            "仅用于本工具的一键部署与校验流程，版权归原作者所有；仓库不分发 VBIOS 原始转储、个人配置与注册表备份。",
            "社区整合参考：40HX-oneclick-v3.2.1-v3 整合包（r1 显存恒频补丁 / 电源保护 / 三级校验 / 续跑流程，仅致谢思路与脚本约定）。",
        ):
            self._hint(b, note, padx=0, pady=(8, 0))

        # 声明与免责卡片
        b = self._card(tab)
        self._card_title(b, "声明与免责", "个人非官方项目 · 使用前请阅读")
        for line in (
            "本项目为个人非官方项目，与 NVIDIA、ASUS 及其关联公司无关。",
            "解锁状态具有易失性（断电 / 重新 POST 后失效）；修改注册表、ESP、UEFI 启动项、电源与 PCIe 设置存在风险，"
            "请先备份 ESP 并自行承担使用后果。",
            "引用项目的代码与许可归原作者所有；内置官方安装器与 EFI 镜像仅用于简化部署，版权归原作者所有。",
            "本工具仅供学习研究与个人折腾使用，请遵守当地法律法规。",
        ):
            self._author_bullet(b, line)
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x", pady=(10, 2))
        self._btn(
            row, "★ 去 GitHub 点 Star", lambda: self._open_url(PROJECT_REPO_URL), "primary", action=False
        ).pack(side="left")
        tk.Label(
            row, text="感谢使用！", font=(self.font, 9), bg=CARD, fg=MUTED, anchor="w"
        ).pack(side="left", padx=(10, 0))

    # ------------------------------------------------------------------ #
    # 任务框架
    # ------------------------------------------------------------------ #
    def run_task(self, title: str, fn, on_done=None) -> None:
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        self.busy = True
        self._set_action_buttons("disabled")
        self.status_var.set(f"正在执行：{title} …")
        self.log(f"▶ {title}", "head")

        def worker():
            try:
                result = fn()
            except Exception as exc:
                self.ui_call(lambda e=exc: self._task_failed(title, e))
                return
            self.ui_call(lambda r=result: self._task_ok(title, r, on_done))

        threading.Thread(target=worker, daemon=True).start()

    def _task_ok(self, title: str, result, on_done) -> None:
        self.busy = False
        self._set_action_buttons("normal")
        self.status_var.set(f"完成：{title}")
        self.log(f"✔ {title} 完成", "ok")
        if on_done is not None:
            try:
                on_done(result)
            except Exception as exc:
                self.log(f"后续处理异常：{type(exc).__name__}: {exc}", "err")
                messagebox.showerror("错误", f"{type(exc).__name__}: {exc}", parent=self)

    def _task_failed(self, title: str, exc: Exception) -> None:
        self.busy = False
        self._set_action_buttons("normal")
        self.status_var.set(f"失败：{title}")
        msg = str(exc) or type(exc).__name__
        self.log(f"✘ {title} 失败：{msg}", "err")
        if title.startswith("一键安装"):
            try:
                core.finish_install_log(False, note="安装异常终止")
            except Exception:
                pass
        messagebox.showerror("操作失败", msg, parent=self)

    # ------------------------------------------------------------------ #
    # 具体动作
    # ------------------------------------------------------------------ #
    def _do_apply(self) -> None:
        if not self._require_admin():
            return
        use_gsp = bool(self.display_gsp.get())
        use_dpplus = bool(self.display_dpplus.get())
        use_rtx = bool(self.rtx2070_mode.get())
        dump = self.vbios_dump.get().strip()
        rtx_rom = self.rtx2070_rom.get().strip()
        if use_rtx:
            if not rtx_rom:
                messagebox.showwarning(
                    "未选择 RTX 2070 VBIOS",
                    "已勾选“RTX 2070 软件 VBIOS”：请先选择你自备的原版 ASUS RTX 2070 VBIOS 文件"
                    "（222744.rom，328,192 字节 Option ROM 或 1,047,040 字节整卡备份）。",
                    parent=self,
                )
                return
            rp = Path(rtx_rom)
            if not rp.is_file():
                messagebox.showwarning("找不到 RTX 2070 VBIOS", f"指定的文件不存在：\n{rtx_rom}", parent=self)
                return
            if rp.stat().st_size not in (core.RTX2070_ROM_SIZE, core.RTX2070_DUMP_SIZE):
                messagebox.showwarning(
                    "RTX 2070 VBIOS 大小不符",
                    f"文件大小 {rp.stat().st_size:,} 字节，应为 {core.RTX2070_ROM_SIZE:,} 字节 Option ROM 或 "
                    f"{core.RTX2070_DUMP_SIZE:,} 字节整卡备份。\n请使用原版 222744.rom（不要用 V19 镜像）。",
                    parent=self,
                )
                return
            if use_dpplus:
                messagebox.showwarning(
                    "选项冲突",
                    "“RTX 2070 软件 VBIOS”与“J1 DP++”互斥：请取消勾选“J1 DP++（被动 DP→HDMI 转接线）”。",
                    parent=self,
                )
                return
        act_txt = (
            ("-display-enable-gsp（RTX 2070 软件 VBIOS，保留 GSP）" if use_gsp else "-display-enable-nogsp（RTX 2070 软件 VBIOS，关闭 GSP）")
            if use_rtx else
            ("-display-enable（1F0B）/ -display-enable-swap（1F07 / 1F06）" + (
                " / -display-enable-swap-gsp（V19 启用 GSP，仅 1F07 / 1F06）" if use_gsp else ""
            ) + (
                " / -display-enable-dpplus-gsp（J1 DP++ + GSP，仅 1F07 / 1F06）" if (use_gsp and use_dpplus) else
                (" / -display-enable-dpplus（J1 DP++，被动 DP→HDMI 转接线）" if use_dpplus else "")
            ))
        )
        if use_rtx:
            gsp_line = ("EnableGpuFirmware=1、无 RmDisableGspLoad（保留 GSP）" if use_gsp
                        else "EnableGpuFirmware=0、RmDisableGspLoad=1（关闭 GSP）")
            impacts = [
                f"写入 ASUS RTX 2070 软件 VBIOS 配置（{Path(rtx_rom).name}，{Path(rtx_rom).stat().st_size:,} 字节）+ 16 个 RM 显示键（"
                + gsp_line + "、RMI2cValidatedPortMask=0x3FF 等）",
                "自动 PCIe 调速（P8 Gen1 ↔ P5 Gen2 ↔ P3 Gen3）与 J1 DP++ / J5 HDMI-A 输出（不再需要 Gen3 登录任务与 RMPcieLinkSpeed）",
                "原始值备份到类键 CMP40HXDisplayBackupV1；写入 \\EFI\\40HX\\DISPLAY.CFG",
                "清理冲突键 RmDisableGsp / RmDisableDisplay / EdidLock / DevicesConnected / DisableDynamicPstate",
                "RTX 2070 软件 VBIOS 不适用显存恒频补丁（高刷闪屏修复会被跳过）",
            ]
            warns = [
                "需要已安装并运行驱动（RTX 2070 软件 VBIOS 配置用于 1F07 / 1F06 官方驱动；原生 1F0B 可能被拒绝）",
                "若之前启用了旧版/官方显示配置会先自动复位（Undo 恒频补丁 → -display-disable）再重写",
                "RTX 2070 VBIOS 必须是你自备的原版 222744.rom（不要用 V19 镜像）；写错会拒绝",
            ]
        else:
            impacts = [
                ("写入 " + ("J1 DP++ 镜像" if use_dpplus else "V19 vbios") + "（" + (f"由原始 VBIOS 自动生成 V19：{dump}" if dump else "内置原版 V19，SHA256 校验")
                  + "）+ 16 个 RM 显示键（AdapterType=1、EnableMsHybrid=0、"
                  + ("EnableGpuFirmware=1、无 RmDisableGspLoad" if use_gsp else "EnableGpuFirmware=0、RmDisableGspLoad=1")
                  + "、RMI2cValidatedPortMask=0x3FF 等）"),
                "原始值备份到类键 CMP40HXDisplayBackupV1；写入 \\EFI\\40HX\\DISPLAY.CFG",
                "清理冲突键 RmDisableGsp / RmDisableDisplay / EdidLock / DevicesConnected / DisableDynamicPstate",
                "按当前勾选应用“高刷闪屏修复”（vbios PS[0]/PS[3] 改 12 字节显存恒频 + 重算 ROM[3] 校验和）"
                if self.stripe_fix.get() else "未勾选高刷闪屏修复：保留原版 V19（高刷可能出现局部白条纹）",
            ]
            warns = [
                "需要已安装并运行对应驱动（1F0B 用魔改驱动；1F07/1F06 用官方 621.40 / 621.47）",
                "若之前启用了旧版/官方显示配置会先自动复位（Undo 恒频补丁 → -display-disable）再重写",
            ] + (["V19 启用 GSP 仅支持已切换的 1F07 / 1F06（原生 1F0B 会直接报错拒绝）"] if use_gsp else []) \
              + (["J1 DP++ 仅适用于 J1 接被动式 DP→HDMI 转接线/转接头（原生 DP 显示器、有源转换器或 J5 不要勾；"
                  "上游对 1F06 / 0.04 ROM 的物理输出仍待验证）"] if use_dpplus else [])
        if not self._confirm_impacts(
            "确认写入官方显示配置覆盖",
            f"调用 v3.3.0 官方 40HXInstaller.exe {act_txt}：",
            impacts,
            warnings=warns,
        ):
            return

        def task():
            res = core.apply_registry(
                None if use_rtx else (dump or None), log=self.log, force_j5=False,
                gsp=use_gsp, dpplus=use_dpplus, rtx2070_rom=(rtx_rom if use_rtx else None),
            )
            if not use_rtx and not self.stripe_fix.get():
                # 官方 -display-enable 默认写入恒频补丁；未勾选则写完后立即撤销回原版 V19
                core.undo_stripe_fix(log=self.log)
                self.log("未勾选“高刷闪屏修复”：已把 vbios 还原为原版 V19（高刷可能出现局部白条纹）。", "warn")
            return res

        self.run_task("写入官方显示配置", task, on_done=self._after_apply)

    def _after_apply(self, res) -> None:
        extra = f"（{res}）" if isinstance(res, str) and res else ""
        self.lbl_apply.configure(text=f"✔ 官方显示配置已写入{extra}（重启解锁后生效）", fg=OK)
        self._refresh_env()

    def _do_rollback(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认回滚显示配置",
            "Undo 显存恒频补丁 → 官方 -display-disable：按 CMP40HXDisplayBackupV1 还原显示键并写 DISPLAY.CFG=0，"
            "同时清理旧版遗留显示值。",
            [
                "先反向还原 vbios 恒频补丁（恢复原版 V19），再调用官方 -display-disable",
                "官方按 CMP40HXDisplayBackupV1 还原 16 个显示键原始值与 vbios，并写 DISPLAY.CFG=0",
                "清理旧版自建显示配置的残留值（无备份的键）",
            ],
        ):
            return

        def task():
            return core.rollback_registry(log=self.log)

        self.run_task("回滚显示配置", task, on_done=lambda _r: self._after_rollback())

    def _after_rollback(self) -> None:
        self.lbl_apply.configure(text="已回滚显示配置（官方备份已还原，DISPLAY.CFG=0，旧版残留已清理）", fg=MUTED)
        self._refresh_env()

    def _sm_mode_text(self) -> str:
        """当前 EFI / SM 选项的一句话说明（用于确认弹窗 / 状态提示）。"""
        audio_txt = ("音频输出：已勾选（AUDIO.CFG=1，v3.3.0 FULL EFI 内置 HDA 音频步骤）"
                     if bool(self.audio_unlock.get()) else "音频输出：未勾选（AUDIO.CFG=0）")
        if bool(self.sm_unlock.get()):
            return f"SM 解锁：开启（部署官方 v3.3.0 FULL EFI + SM.CFG=1；健康卡 36 SM / 2304 CUDA）；{audio_txt}"
        return (f"SM 解锁：关闭（部署内置自编译 v3.3.0 FULL EFI + SM.CFG=0；跳过 +2 SM 解锁，"
                f"保持 34 SM / 2176 CUDA，DEVID 自动对应 2060 SUPER）；{audio_txt}")

    def _sm_mode_warn(self) -> str | None:
        if bool(self.sm_unlock.get()):
            return None
        return ("已取消勾选“开启 SM 解锁”：将改用程序内置的自编译 v3.3.0 FULL EFI（基于上游官方 v3.3.0 源码，"
                "只多了 SM.CFG 开关，非上游官方发布）；主板开启 Secure Boot 时未签名固件可能不会被执行，"
                "需先在 BIOS 关闭 Secure Boot 或重新勾选本项")

    def _do_deploy_only(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认部署 v3.3.0 FULL EFI",
            "调用官方 40HXInstaller.exe -y -silent -lang zh 部署内置 v3.3.0 FULL EFI：",
            [
                self._sm_mode_text(),
                "按所选功能刷入对应 EFI（官方 v3.3.0 FULL 或自编译 SM 可切换 v3.3.0 FULL）到 \\EFI\\40HX\\40HXUNLK.EFI 并同步到 \\EFI\\Boot\\bootx64.efi（原文件备份 .40hx.bak）",
                "写 \\EFI\\40HX\\SM.CFG（1=开启 +2 SM；0=保持 34 SM）与 REBAR.CFG=0，保留已有 AUDIO.CFG / NOLOG.CFG；清理旧版 GEN3.CFG、RMPcieLinkSpeed=0x5 与旧版 40HX-DIAG 启动项",
                "注册固件启动项 “40HX Unlock”（不改 Windows Boot Manager 的启动顺序）",
            ],
            warnings=[w for w in [
                "不写显示配置 / 恒频补丁 / 电源保护；完整流程请用“一键执行”",
                self._sm_mode_warn(),
            ] if w],
        ):
            return

        def task():
            core.deploy_efi(None, log=self.log, sm_unlock=bool(self.sm_unlock.get()),
                            audio_unlock=bool(self.audio_unlock.get()))
            return core.boot_status(log=self.log)

        self.run_task("部署 v3.3.0 FULL EFI 到 ESP", task, on_done=self._after_oneshot_status_only)

    def _after_oneshot_status_only(self, status_text: str) -> None:
        self._set_boot_text(status_text)
        self.lbl_boot.configure(text="✔ 官方 v3.3.0 FULL EFI 已部署并注册 “40HX Unlock” 启动项。", fg=OK)
        self._refresh_env()

    def _do_oneshot(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认部署并置顶解锁启动项",
            "部署 v3.3.0 FULL EFI，并把 “40HX Unlock” 设为固件第一启动项（每次开机先解锁再进 Windows）。",
            [
                self._sm_mode_text(),
                "写入 \\EFI\\40HX\\40HXUNLK.EFI + \\EFI\\Boot\\bootx64.efi（原文件备份 .40hx.bak）与 SM.CFG / AUDIO.CFG",
                "注册 “40HX Unlock” 并设为 BootOrder 第一位（持久生效，非一次性）",
                "不覆盖 Windows Boot Manager",
            ],
            warnings=[w for w in [
                "请确认已备份 ESP，并准备核显 / 远程桌面 / 恢复 U 盘",
                self._sm_mode_warn(),
            ] if w],
        ):
            return

        def task():
            core.deploy_efi(None, log=self.log, sm_unlock=bool(self.sm_unlock.get()),
                            audio_unlock=bool(self.audio_unlock.get()))
            return core.arm_oneshot(log=self.log)

        self.run_task("部署并置顶 40HX Unlock", task, on_done=self._after_oneshot)

    def _after_oneshot(self, status_text: str) -> None:
        self._set_boot_text(status_text)
        self._refresh_audio_hint()
        self.lbl_boot.configure(text="✔ “40HX Unlock” 已部署并设为第一启动项（每次开机自动解锁）。", fg=OK)
        if messagebox.askyesno(
            "即将重启",
            "“40HX Unlock” 已部署并设为第一启动项（v3.3.0 为持久启动项，不再使用一次性 BootNext）。\n\n"
            "重启后先运行解锁 EFI（约数秒），随后进入 Windows。\n"
            "进入系统后可在“3 · 验证”页运行三级校验与显示状态验证。\n\n"
            "若重启后不亮：接口锈死、氧化、积灰或线材接触不良都可能导致无显示，请先断电清理 / 换线排查。\n\n"
            "是否现在重启（5 秒后）？",
            parent=self,
        ):
            core.shutdown_restart(5, notice=(
                "电脑将在 5 秒后自动重启，并在开机时进入 40HX Unlock 解锁流程。\n\n"
                "请不要关闭电脑，也不要断电。\n（如需取消重启：管理员命令行执行 shutdown /a）"
            ))
            self.log("已发出重启命令（5 秒后重启）。", "warn")

    def _do_install_daily(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认设为日常自动解锁",
            "确保 v3.3.0 FULL EFI 已部署，并把 “40HX Unlock” 置于 BootOrder 第一位。",
            [
                self._sm_mode_text(),
                "部署（或校验）\\EFI\\40HX\\40HXUNLK.EFI 与 \\EFI\\Boot\\bootx64.efi，并写入 SM.CFG / AUDIO.CFG",
                "把 “40HX Unlock” 写入 BootOrder 第一位（每次开机自动解锁）",
                "Windows Boot Manager 保持不变",
            ],
            warnings=[w for w in [
                "若主板固件重置 BootOrder：进 BIOS Setup 把 “40HX Unlock” 设为 Boot Option #1",
                self._sm_mode_warn(),
            ] if w],
        ):
            return

        def task():
            core.deploy_efi(None, log=self.log, sm_unlock=bool(self.sm_unlock.get()),
                            audio_unlock=bool(self.audio_unlock.get()))
            core.install_daily(log=self.log)
            return core.boot_status(log=self.log)

        self.run_task("安装日常自动解锁启动项", task, on_done=self._after_daily)

    def _after_daily(self, status_text: str) -> None:
        self._set_boot_text(status_text)
        self._refresh_audio_hint()
        self.lbl_boot.configure(text="✔ 已设为日常自动解锁启动项（40HX Unlock 位于 BootOrder 第一位）。", fg=OK)
        messagebox.showinfo(
            "完成",
            "已设为日常自动解锁启动项（“40HX Unlock” 位于 BootOrder 第一位）。\n"
            "之后每次开机都会先运行解锁 EFI，再进入 Windows。\n\n"
            "建议连续重启两次确认每次都能自动解锁出图。\n"
            "若下次开机无画面：点“查看启动项”核对第一启动项是否仍是 40HX Unlock —— "
            "若被主板固件重置回 Windows Boot Manager，请用核显/远程桌面进系统，进主板 BIOS Setup "
            "把“40HX Unlock”设为 Boot Option #1 保存。\n\n"
            "提示：显示配置 / Gen3 / 电源保护仍需要“一键执行”，或在下方“手动安装”区的"
            "“常用调优”/“注册表覆盖”中单独应用。",
            parent=self,
        )

    def _do_cancel_next(self) -> None:
        if not self._require_admin():
            return

        def task():
            return core.cancel_next(log=self.log)

        self.run_task("取消一次性 BootNext", task, on_done=lambda _r: self.lbl_boot.configure(text="已清除 BootNext。", fg=MUTED))

    def _do_boot_status(self) -> None:
        if not self._require_admin():
            return

        def task():
            return core.boot_status(log=self.log)

        self.run_task("读取 UEFI 启动项状态", task, on_done=self._set_boot_text)

    def _set_boot_text(self, text: str) -> None:
        self.txt_boot.configure(state="normal")
        self.txt_boot.delete("1.0", "end")
        self.txt_boot.insert("1.0", (text or "（无输出）").strip())
        self.txt_boot.configure(state="disabled")

    def _do_upgrade_efi(self) -> None:
        if not self._require_admin():
            return
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        cur = core.esp_efi_state()
        cur_label = cur.get("label") if cur.get("available") else "无法读取（需要管理员）"
        cur_sha = cur.get("sha256") or ""
        cur_note = f"（SHA256 {cur_sha[:12]}…）" if cur_sha else ""
        sm_state = str(cur.get("sm_cfg") or "missing")
        target_label = ("自编译 v3.3.0 FULL EFI（SM 可切换，SM.CFG=0 保持 34 SM）" if sm_state == "disabled"
                        else "官方 v3.3.0 FULL EFI（含 HDA 音频 / NOLOG）")
        target_sha = (core.custom_sm_efi_sha() if sm_state == "disabled" else core.official_efi_sha()) or ""
        if not self._confirm_impacts(
            "确认只升级 EFI（旧版 → v3.3.0）",
            "只替换 ESP 上的解锁 EFI 为 v3.3.0 FULL EFI 并写 AUDIO.CFG=1；其它设置全部保留。",
            [
                f"当前 ESP 上的 EFI：{cur_label}{cur_note}",
                f"写入 \\EFI\\40HX\\40HXUNLK.EFI（目标：{target_label}，SHA256 {target_sha[:12]}…）",
                "若 \\EFI\\Boot\\bootx64.efi 当前也是 40HX EFI，则同步替换；若是 Windows 启动器或不存在则保持不动",
                "只写 \\EFI\\40HX\\AUDIO.CFG=1；保留 SM.CFG、NOLOG.CFG、REBAR.CFG、DEVID.CFG 等现有配置",
                "不运行官方安装器：不改启动项 / BootOrder、不动显示配置与注册表、不重装驱动；旧版 “40HX Unlock” 启动项继续可用",
                "重启后生效：每次开机在 “40HX Unlock” 内 解锁 → 给 10DE:10F9 分配资源 → Windows；可随时点“关闭音频输出”写回 AUDIO.CFG=0",
            ],
            warnings=[
                "会重新写入 ESP 上的解锁 EFI（约数秒）；请确认 ESP 已备份，并有核显 / 远程桌面 / 恢复 U 盘",
                "音频步骤是对显示引擎相关寄存器的单次易失写入：最坏情况是当次开机黑屏 / 花屏，强制断电重启即恢复；"
                "也可在开机时进 BIOS 启动菜单选 Windows Boot Manager 跳过；未签名自编译 EFI 在 Secure Boot 开启时可能不加载",
            ],
        ):
            return

        def task():
            return core.upgrade_efi_only(log=self.log)

        self.run_task("只升级 EFI（旧版 → v3.3.0）", task, on_done=self._after_upgrade_efi)

    def _after_upgrade_efi(self, res: dict) -> None:
        self.audio_unlock.set(True)
        self._save_cfg()
        self._refresh_audio_hint()
        if res.get("already"):
            self.lbl_boot.configure(text="✔ ESP 上的 EFI 已是 v3.3.0（AUDIO.CFG=1），无需升级", fg=OK)
            messagebox.showinfo(
                "已是最新",
                "ESP 上的解锁 EFI 已经是 v3.3.0 FULL EFI，且 AUDIO.CFG=1，无需重复升级。",
                parent=self,
            )
            return
        prev = res.get("previous_label") or "旧版 EFI"
        target = res.get("target_label") or "v3.3.0 FULL EFI"
        self.lbl_boot.configure(text=f"✔ 只升级 EFI 完成：{prev} → {target}（AUDIO.CFG=1）；重启后生效", fg=OK)
        self._refresh_env()
        boot_note = ("已同步 \\EFI\\Boot\\bootx64.efi；" if res.get("boot_updated")
                     else "未改 \\EFI\\Boot\\bootx64.efi（不是 40HX EFI 或不存在）；")
        messagebox.showinfo(
            "EFI 已升级（重启后生效）",
            f"已只升级 EFI：\n  原 EFI：{prev}\n  新 EFI：{target} + AUDIO.CFG=1\n\n"
            f"只替换了 EFI 文件（{boot_note}）并写 AUDIO.CFG=1；\n"
            "未改动启动项 / BootOrder、REBAR.CFG、SM.CFG、NOLOG.CFG、显示配置与注册表。\n\n"
            "请用“开始菜单 → 重启”重启电脑（不要用“关机再开”，快速启动可能跳过）。\n"
            "重启后 Windows 里应出现 NVIDIA High Definition Audio / 显示器音频输出，把默认播放设备切到显示器即可。\n\n"
            "想关闭：点“关闭音频输出”。",
            parent=self,
        )

    def _refresh_audio_hint(self) -> None:
        lbl = getattr(self, "lbl_audio", None)
        if lbl is None:
            return
        try:
            st = core.audio_output_status()
        except Exception as exc:
            st = f"无法读取（{type(exc).__name__}）"
        active = st.startswith("已启用")
        if active:
            lbl.configure(text="音频输出（HDA 暴露）：" + st + "（每次开机在 “40HX Unlock” 内：音频暴露 → 解锁 → 给音频设备分配资源 → Windows）", fg=OK)
        elif self.audio_unlock.get():
            lbl.configure(text="音频输出（HDA 暴露）：已勾选但尚未生效（" + st + "）—— 请点“启用音频输出”或重新一键执行",
                           fg=AMBER)
        else:
            lbl.configure(text="音频输出（HDA 暴露）：" + st, fg=MUTED)

    def _do_enable_audio(self) -> None:
        if not self._require_admin():
            return
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        if not self._confirm_impacts(
            "确认启用音频输出（HDA 暴露 · v3.3.0 内置音频）",
            "让 40HX 的 DP / HDMI 音频从显示器或电视播出：把显卡里隐藏的 NVIDIA 音频设备（10DE:10F9）露出来，由 Windows 自带的 High Definition Audio 驱动接管。",
            [
                self._sm_mode_text(),
                "写 AUDIO.CFG=1；若 ESP 上的 EFI 还是旧版则同时换成 v3.3.0 FULL EFI（官方或自编译 SM 版，按现有 SM.CFG 决定）",
                "音频步骤已内置在 v3.3.0 FULL EFI 内并并入 “40HX Unlock”，不需要独立音频启动项；会自动清理旧版独立音频启动项",
                "以后每次开机：复核前提 → 完成解锁 → 给 10DE:10F9 分配资源 → 启动 Windows",
                "不改 VBIOS、不写熔丝；所有改动重启 / 断电自动恢复；点“关闭音频输出”可随时写回 AUDIO.CFG=0",
            ],
            warnings=[
                "需要重新写入 ESP 上的解锁 EFI（约数秒）；请确认 ESP 已备份，并有核显 / 远程桌面 / 恢复 U 盘",
                "这是对显示引擎相关寄存器的单次易失写入：最坏情况是当次开机黑屏 / 花屏，强制断电重启即恢复；"
                "也可在开机时进 BIOS 启动菜单选 Windows Boot Manager 跳过；未签名自编译 EFI 在 Secure Boot 开启时可能不加载",
            ],
        ):
            return

        def task():
            return core.enable_audio_output(log=self.log)

        self.run_task("启用音频输出（AUDIO.CFG=1）", task, on_done=self._after_enable_audio)

    def _after_enable_audio(self, res: dict) -> None:
        self.audio_unlock.set(True)
        self._save_cfg()
        self._refresh_audio_hint()
        self.lbl_boot.configure(text="✔ 已启用音频输出（AUDIO.CFG=1，v3.3.0 FULL EFI 内置音频）；重启后生效", fg=OK)
        self._refresh_env()
        messagebox.showinfo(
            "已启用音频输出（重启后生效）",
            "已写入 AUDIO.CFG=1（v3.3.0 FULL EFI 内置 HDA 音频步骤）。\n\n"
            "请用“开始菜单 → 重启”重启电脑（不要用“关机再开”，快速启动可能跳过）。\n"
            "重启后 Windows 里应出现 NVIDIA High Definition Audio / 显示器音频输出，把默认播放设备切到显示器即可。\n\n"
            "想关闭：点“关闭音频输出”（或取消勾选“解锁音频输出”后重新一键执行）。",
            parent=self,
        )

    def _do_disable_audio(self) -> None:
        if not self._require_admin():
            return
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        if not self._confirm_impacts(
            "确认关闭音频输出",
            "写 AUDIO.CFG=0（下次开机起不再执行音频暴露），保持当前 EFI 与 SM 设置不变。",
            [
                self._sm_mode_text(),
                "按当前 SM 解锁选项确保 v3.3.0 FULL EFI（官方或自编译 SM 版），并写 AUDIO.CFG=0（关闭音频步骤）",
                "清理旧版独立 “40HX HDA” 启动项（如有），并确保 “40HX Unlock” 是第一启动项",
            ],
            warnings=["下次开机会回到没有 40HX 音频的状态；本次开机内的音频仍有效到重启"],
        ):
            return

        def task():
            return core.disable_audio_output(log=self.log)

        self.run_task("关闭音频输出（AUDIO.CFG=0）", task, on_done=self._after_disable_audio)

    def _after_disable_audio(self, res: dict) -> None:
        self.audio_unlock.set(False)
        self._save_cfg()
        self._refresh_audio_hint()
        self.lbl_boot.configure(text="✔ 已关闭音频输出（AUDIO.CFG=0），“40HX Unlock” 保持第一启动项（下次开机生效）", fg=OK)
        self._refresh_env()
        messagebox.showinfo(
            "已关闭音频输出",
            "已写入 AUDIO.CFG=0。\n\n"
            "重启后回到普通解锁启动链，音频设备不再出现（如需再次使用，点“启用音频输出”）。",
            parent=self,
        )

    def _refresh_opencl_hint(self) -> None:
        lbl = getattr(self, "lbl_opencl", None)
        if lbl is None:
            return

        def _probe() -> None:
            try:
                txt = core.opencl_status_text()
                ok = txt.startswith("已登记")
            except Exception as exc:
                txt = f"无法检测（{type(exc).__name__}）"
                ok = False
            self.ui_call(lambda t=txt, o=ok: lbl.configure(text="OpenCL：" + t, fg=(OK if o else MUTED)))

        threading.Thread(target=_probe, daemon=True).start()

    def _refresh_power_hint(self) -> None:
        lbl = getattr(self, "lbl_power", None)
        if lbl is None:
            return

        def _probe() -> None:
            try:
                txt = core.power_limit_text()
            except Exception as exc:
                txt = f"无法检测（{type(exc).__name__}）"
            self.ui_call(lambda t=txt: lbl.configure(text="功耗上限：" + t, fg=MUTED))

        threading.Thread(target=_probe, daemon=True).start()

    def _do_repair_opencl(self) -> None:
        if not self._require_admin():
            return
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        if not self._confirm_impacts(
            "确认修复 OpenCL 注册表",
            "让 OpenCL 程序（GPU 计算 / 渲染软件）能识别 NVIDIA 显卡：把最新的 nvopencl64.dll（及同目录 nvopencl32.dll）登记到 Khronos OpenCL Vendors 注册表。",
            [
                "在 DriverStore\\FileRepository 里找最新的 nvopencl64.dll / nvopencl32.dll（按修改时间取最新）",
                "写 HKLM\\SOFTWARE\\Khronos\\OpenCL\\Vendors → \"<nvopencl64.dll 完整路径>\" = 0（已存在则覆盖为 0）",
                "若有 nvopencl32.dll，再写 HKLM\\SOFTWARE\\WOW6432Node\\Khronos\\OpenCL\\Vendors 一条",
                "只改这两处注册表值，不改文件、不装驱动；重启后生效",
            ],
            warnings=["只影响 OpenCL 的显卡发现，不改解锁 / 显示 / 音频设置"],
        ):
            return

        def task():
            return core.repair_opencl(log=self.log)

        def done(res: dict) -> None:
            self._refresh_opencl_hint()
            messagebox.showinfo(
                "OpenCL 注册表已修复（重启后生效）",
                "已把最新的 nvopencl64.dll" + ("（及 nvopencl32.dll）" if res.get("registered32") else "") +
                " 登记到 Khronos OpenCL Vendors 注册表。\n\n"
                f"64 位：{res.get('dll64', '')}\n" +
                (f"32 位：{res.get('dll32', '')}\n" if res.get("registered32") else "") +
                "\n请重启电脑后再测试 OpenCL 程序。",
                parent=self,
            )

        self.run_task("修复 OpenCL 注册表", task, on_done=done)

    def _do_power_status(self) -> None:
        def task():
            return core.power_limit_text()

        def done(txt: str) -> None:
            self.lbl_power.configure(text="功耗上限：" + str(txt), fg=MUTED)

        self.run_task("读取功耗上限状态", task, on_done=done)

    def _do_power_220(self) -> None:
        if not self._require_admin():
            return
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        try:
            cur = core.power_limit_text()
        except Exception:
            cur = "未知"
        w = int(core.POWER_LIMIT_WATTS)
        if not self._confirm_impacts(
            f"确认把功耗上限设为 {w}W",
            "提高显卡的功率上限（默认 184W，最大 220W），让显卡在高负载时不因功耗墙提前降频。",
            [
                f"当前状态：{cur}",
                f"立刻执行 nvidia-smi -i <GPU> -pl {w}（每张 NVIDIA 显卡）并回读确认",
                f"注册开机任务 “{core.POWER_LIMIT_TASK_NAME}”：开机 +20 秒由 SYSTEM 自动重新设为 {w}W"
                "（功耗上限重启后会恢复默认，所以需要这个任务保持）",
                "只是驱动层设置，不改 VBIOS / 熔丝；可随时点“恢复默认功耗”改回",
            ],
            warnings=["提高功耗上限会让显卡功耗、温度与供电压力变大（矿卡供电老化时风险更高），请确认散热与电源余量足够"],
        ):
            return

        def task():
            return core.set_power_limit(w, persist=True, log=self.log)

        def done(res: dict) -> None:
            self._refresh_power_hint()
            gpus = "、".join(f"GPU{g['index']} {g['limit']:.0f}W" for g in res.get("gpus", []))
            messagebox.showinfo(
                f"已设为 {w}W",
                f"功耗上限已设为 {w}W（回读：{gpus}），并注册了开机任务 “{core.POWER_LIMIT_TASK_NAME}”（开机 +20 秒自动重新设置）。\n\n"
                "想改回：点“恢复默认功耗”。",
                parent=self,
            )

        self.run_task(f"设置功耗上限 {w}W", task, on_done=done)

    def _do_power_restore(self) -> None:
        if not self._require_admin():
            return
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        try:
            cur = core.power_limit_text()
        except Exception:
            cur = "未知"
        if not self._confirm_impacts(
            "确认恢复默认功耗上限",
            "把每张 NVIDIA 显卡的功耗上限改回驱动默认值（nvidia-smi 的 power.default_limit），并移除开机任务 “40HX Power Limit 220W”。",
            [
                f"当前状态：{cur}",
                "按 nvidia-smi 读到的默认值（通常 184W）逐张显卡恢复并回读确认",
                f"移除开机任务 “{core.POWER_LIMIT_TASK_NAME}”（如存在）",
            ],
            warnings=["恢复后高负载时显卡会更早受功耗墙限制（回到默认功耗水平）"],
        ):
            return

        def task():
            return core.restore_power_limit(log=self.log)

        def done(res: dict) -> None:
            self._refresh_power_hint()
            gpus = "、".join(f"GPU{g['index']} {g['limit']:.0f}W" for g in res.get("gpus", []))
            messagebox.showinfo(
                "已恢复默认功耗上限",
                f"已把功耗上限恢复为驱动默认值（回读：{gpus}）。"
                + ("\n开机任务 “40HX Power Limit 220W” 已移除。" if res.get("task_removed") else ""),
                parent=self,
            )

        self.run_task("恢复默认功耗上限", task, on_done=done)

    def _do_verify(self) -> None:
        self.status_var.set("正在运行三级校验与显示状态验证（只读）…")
        self.log("▶ 运行三级校验（verify_all）+ 显示状态验证（只读）", "head")

        def task():
            res = core.verify_all(route=None, log=self.log)
            text = ""
            disp_err = ""
            try:
                text = core.verify_display(log=self.log)
            except Exception as exc:
                disp_err = f"{type(exc).__name__}: {exc}"
                self.log(f"显示状态验证失败（不影响三级校验）：{disp_err}", "warn")
            return {"all": res, "display": text, "display_err": disp_err}

        self.run_task("三级校验 + 显示状态验证", task, on_done=self._after_verify)

    def _do_export_verify(self) -> None:
        res = self._verify_result
        if not isinstance(res, dict) or "items" not in res:
            messagebox.showinfo("尚无校验结果", "请先运行一次“运行验证”。", parent=self)
            return
        try:
            default = core.OC_ONE_DIR / "last-verify.json"
            default.parent.mkdir(parents=True, exist_ok=True)
            p = filedialog.asksaveasfilename(
                title="导出三级校验结果 JSON",
                defaultextension=".json",
                initialfile="40hx-verify.json",
                initialdir=str(default.parent),
                filetypes=[("JSON 文件", "*.json"), ("所有文件", "*.*")],
                parent=self,
            )
            if not p:
                return
            saved = core.verify_save_json(res, p)
            self.log(f"已导出三级校验 JSON：{saved}", "ok")
            self.lbl_verify.configure(text=f"✔ 已导出校验结果：{saved}", fg=OK)
        except Exception as exc:
            messagebox.showerror("导出失败", f"{type(exc).__name__}: {exc}", parent=self)

    def _set_verify_text(self, text: str) -> None:
        try:
            self.txt_verify.configure(state="normal")
            self.txt_verify.delete("1.0", "end")
            self.txt_verify.insert("1.0", (text or "（无输出）").strip())
            self.txt_verify.configure(state="disabled")
        except Exception:
            pass

    @staticmethod
    def _parse_verify_fields(text: str) -> dict:
        """从 verify_display_state 输出解析结构化字段：设备 / 分辨率 / 刷新率 / 扫描行。"""
        raw = text or ""
        device = ""
        monitor = ""
        resolution = ""
        refresh = ""
        scanline = ""
        for line in raw.splitlines():
            s = line.strip()
            if not device and s.startswith("GPU["):
                body = s.split("|", 1)[0].strip()
                device = re.sub(r"^GPU\[\d+\]\s*", "", body).strip()
            if not monitor and s.startswith('Monitor:'):
                m = re.search(r'name="([^"]+)"', s)
                if m:
                    monitor = m.group(1).strip()
            if not resolution and s.startswith("Source") and "Target:" in s:
                m = re.search(r"Source\s*:\s*(\d+x\d+)\s*->\s*Target:\s*active=(\d+x\d+)(?:\s+total=(\d+x\d+))?", s)
                if m:
                    src, act, total = m.group(1), m.group(2), m.group(3)
                    resolution = act
                    if src and src != act:
                        resolution += f"（源 {src}）"
                    if total:
                        resolution += f" / total {total}"
            if not refresh and "vSync=" in s:
                m = re.search(r"vSync=([\d.]+)\s*Hz", s)
                if m:
                    refresh = f"{m.group(1)} Hz"
            if not scanline and "ScanLine" in s:
                m = re.search(r"unique=(\d+),\s*vblanks=(\d+)", s)
                if m:
                    scanline = f"动态扫描 · unique={m.group(1)} · vblank={m.group(2)}"
        if not device and monitor:
            device = monitor
        if device and monitor and monitor not in device:
            device = f"{device}（{monitor}）"
        return {
            "device": device or "—",
            "resolution": resolution or "—",
            "refresh": refresh or "—",
            "scanline": scanline or "—",
            "found": bool(resolution or refresh or scanline),
        }

    def _after_verify(self, result) -> None:
        if not isinstance(result, dict) or "all" not in result:
            result = {"all": None, "display": str(result or ""), "display_err": ""}
        res = result.get("all")
        text = result.get("display") or ""
        fields = self._parse_verify_fields(text)
        combined = ""
        if isinstance(res, dict):
            self._verify_result = res
            combined = "\n".join(res.get("lines") or [])
        if text:
            combined = (combined + "\n\n===== 显示状态验证（NVAPI / QDC / 扫描行）=====\n" + text) if combined else text
        elif result.get("display_err"):
            combined = (combined + "\n\n显示状态验证未完成：" + result["display_err"]) if combined else (
                "显示状态验证未完成：" + result["display_err"]
            )
        self._set_verify_text(combined or "（无输出）")
        for key, lbl in self.verify_fields.items():
            val = fields.get(key) or "—"
            color = TEXT if val != "—" else GRAY
            if key == "scanline" and val != "—":
                color = OK
            try:
                lbl.configure(text=val, fg=color)
            except Exception:
                pass
        if isinstance(res, dict):
            try:
                core.verify_save_json(res)
            except Exception:
                pass
            status = res.get("status")
            counts = res.get("counts") or {}
            summary = (
                f"通过 {counts.get('ok', 0)} · 提醒 {counts.get('warn', 0)} · "
                f"未通过 {counts.get('fail', 0)} · 跳过 {counts.get('skip', 0)}"
            )
            if status == "pass":
                self.lbl_verify.configure(text=f"✔ 校验通过（{summary}）：安装完整，全部功能就绪", fg=OK)
            elif status == "warn":
                self.lbl_verify.configure(
                    text=f"▲ 校验通过（有提醒项，{summary}）：核心功能就绪，请查看下方输出与提醒项", fg=AMBER
                )
            else:
                self.lbl_verify.configure(
                    text=f"✘ 校验未通过（{summary}）：请按下方“建议”修复，或直接重跑“一键安装 / 修复”", fg=BAD
                )
        elif fields["found"]:
            self.lbl_verify.configure(
                text="✔ 已读取活动显示路径：" + core.summarize_verify(text), fg=OK
            )
        else:
            self.lbl_verify.configure(
                text="未读取到活动显示路径（可能尚未解锁或 CMP 40HX 当前无输出）；完整输出见下方。",
                fg=AMBER,
            )

    @staticmethod
    def _task_mode_text(mode: str | None) -> str:
        return {
            "retry": "自动重试模式",
            "official": "官方 -gen3 模式",
            "missing": "未注册",
            "broken": "动作异常",
        }.get(mode or "", "未检测")

    def _do_gen3_apply(self) -> None:
        if not self._require_admin():
            return
        installer = self.installer_exe.get().strip() or None
        if installer and not Path(installer).is_file():
            messagebox.showwarning(
                "找不到官方安装器", f"指定的 40HXInstaller.exe 不存在：\n{installer}\n请重新选择或清空该栏。", parent=self
            )
            return
        rebar = bool(self.enable_rebar.get())
        devid = bool(self.devid_swap.get())
        power_plan = bool(self.apply_power_plan.get())
        if devid and not self._confirm_devid_driver():
            return
        have_installer = bool(installer) or core.bundled_installer_path() is not None
        impacts = [
            ("清理旧 PCIe 设置：官方 -gen3-disable -silent 移除旧 “40HX PCIe Gen3 Bring-up” 任务与 RMPcieLinkSpeed=0x5"
             "（保留自定义值）；v3.3.0 不再注册 Gen3 登录任务，自动调速请用 RTX 2070 软件 VBIOS 配置"
             if have_installer else "未找到 v3.3.0 安装器：无法调用 -gen3-disable 清理旧 PCIe 任务"),
            "电源保护：保存快照 → 关闭 PCIe ASPM（交流/直流=0）· 睡眠设为“从不”· 关闭快速启动 HiberbootEnabled=0 · 关闭休眠",
            "电源计划：" + (
                "切换为“高性能”（已勾选）" if power_plan else "保持当前不变（未勾选，默认）"
            ),
            "ESP 策略：REBAR.CFG=" + ("1（实验性）" if rebar else "0")
            + " · DEVID.CFG=" + ("1（2070 / 2060S 模式）" if devid else "0（原生 1F0B）")
            + "（旧版 GEN3.CFG 若残留会删除；AUDIO.CFG / NOLOG.CFG 保持不动）",
        ]
        warns: list[str] = []
        if devid:
            warns.append(
                "DEVID 模式重启后设备变为 1F07 / 1F06：需安装官方未修改驱动 621.40 / 621.47；未装好前不要反复重启"
            )
        if rebar:
            warns.append("实验性 ReBAR：主板固件不接受时可能无法启动 / 黑屏，请确保能从固件启动菜单选回 Windows")
        warns.append("首次应用前自动保存原始状态备份（gen3-env-*.json + power\\snapshot.json），可用“按备份还原”恢复")
        if not self._confirm_impacts(
            "确认应用调优设置（电源保护 · 策略 · 清理旧 PCIe）",
            "写入电源保护 / ESP 策略并清理旧 PCIe 设置，回读校验（约 5 项）。",
            impacts,
            warnings=warns,
        ):
            return

        def task():
            return core.apply_gen3_environment(
                enable_rebar=rebar,
                include_esp=True,
                installer_exe=installer,
                devid_swap=devid,
                apply_power_plan=power_plan,
                pcie_mode=("gen2" if bool(self.pcie_gen2.get()) else "gen3"),
                log=self.log,
            )

        self.run_task("应用调优设置", task, on_done=self._after_gen3_apply)

    def _do_power_plan_only(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认仅切换高性能电源计划",
            "只把当前 Windows 电源计划切换为“高性能”并回读校验。",
            ["切换当前电源计划为高性能"],
            warnings=["不修改 PCIe / 电源保护项（ASPM / 睡眠 / 休眠 / 快速启动）或显示配置"],
        ):
            return

        def task():
            return core.apply_power_plan_high_perf(log=self.log)

        def done(res: dict) -> None:
            self.lbl_gen3.configure(
                text="✔ 已单独切换电源计划为“高性能”（快速启动 / ASPM / PCIe 未改动）", fg=OK
            )
            self._refresh_env()

        self.run_task("仅切换高性能电源计划", task, on_done=done)

    def _after_gen3_apply(self, res: dict) -> None:
        dstate = res.get("devid_state") or "unknown"
        self._devid_state = dstate
        legacy = res.get("legacy_cleanup") or {}
        if legacy.get("ok"):
            legacy_txt = "旧 PCIe 设置已清理"
        else:
            legacy_txt = "旧 PCIe 设置清理有提示（" + ("；".join(legacy.get("errors") or []) or "见日志") + "）"
        msg = (
            "✔ 已应用并回读通过：电源保护（快速启动关闭 · ASPM 关闭 · 睡眠从不 · 休眠关闭）"
            + (" · 高性能电源" if res.get("apply_power_plan") else " · 电源计划未改动")
            + " · REBAR.CFG=" + ("1" if res.get("enable_rebar") else "0")
            + " · DEVID.CFG=" + DEVID_STATE_LABELS.get(dstate, dstate)
            + " · " + legacy_txt
            + "；v3.3.0 自动 PCIe 调速请用 RTX 2070 软件 VBIOS 配置或“手动 Gen3”"
        )
        fg = OK if legacy.get("ok", True) else AMBER
        self._refresh_devid_hint()
        self.lbl_gen3.configure(text=msg, fg=fg)
        self._refresh_env()

    def _do_pcie_request(self, target: int) -> None:
        """手动请求一次 PCIe 链路切换（-gen2-only / -gen3；不改任务 / 注册表）。"""
        if not self._require_admin():
            return
        installer = self.installer_exe.get().strip() or None
        if installer and not Path(installer).is_file():
            messagebox.showwarning(
                "找不到官方安装器", f"指定的 40HXInstaller.exe 不存在：\n{installer}\n请重新选择或清空该栏。", parent=self
            )
            return
        arg = "-gen2-only" if target == 2 else "-gen3"
        goal = "仅 Gen2（-gen2-only）" if target == 2 else "Gen3（-gen3）"
        if not self._confirm_impacts(
            f"确认手动请求 PCIe {goal}",
            f"调用 v3.3.0 官方 40HXInstaller.exe {arg} -silent：立即通过 nvlddmkm RM 请求一次 PCIe 链路切换。",
            [
                "只请求一次：不改计划任务、不改注册表、不改 ESP 策略",
                "若显卡处于“PCIe 暂停保护”状态会拒绝请求（需先彻底断电并“清除 PCIe 暂停”）",
                "建议在已走 40HX Unlock 启动且驱动已就绪时使用；结果看“PCIe 基准测试”/“运行验证”或日志",
            ],
            warnings=["PCIe 链路训练失败可能触发暂停保护（需彻底断开显卡电源后再清除暂停）"],
        ):
            return
        self.run_task(
            f"请求 PCIe {goal}",
            lambda: core._run_official_ok(
                [arg, "-silent"], f"官方 {arg}", installer_exe=installer, deploy=False, timeout=180, log=self.log
            ),
            on_done=lambda _r: self._after_pcie_request(target),
        )

    def _after_pcie_request(self, target: int) -> None:
        goal = "Gen2" if target == 2 else "Gen3"
        pauses = core.pcie_pauses()
        extra = ("；注意：仍存在 PCIe 暂停记录：" + "；".join(p["bdf"] for p in pauses)) if pauses else ""
        self.lbl_gen3.configure(
            text=f"✔ 已手动请求 PCIe {goal}（{'-gen2-only' if target == 2 else '-gen3'} -silent）{extra}；"
                 "请查看日志 / 运行“只读检测”或“运行验证”确认链路代数",
            fg=OK if not pauses else AMBER,
        )
        self._refresh_env()

    def _do_pcie_resume(self) -> None:
        """清除 HKLM\\SOFTWARE\\CMP40HX\\PCIePaused 下的暂停记录（等价 -pcie-resume）。"""
        if not self._require_admin():
            return
        pauses = core.pcie_pauses()
        if not pauses:
            messagebox.showinfo(
                "没有 PCIe 暂停记录",
                "当前 HKLM\\SOFTWARE\\CMP40HX\\PCIePaused 下没有暂停记录，无需清除。",
                parent=self,
            )
            self.log("PCIe 暂停记录：无", "ok")
            return
        detail = "\n".join("• " + p["text"] for p in pauses)
        if not messagebox.askyesno(
            "清除 PCIe 暂停保护",
            "检测到以下 PCIe 暂停记录：\n\n" + detail + "\n\n"
            "清除前请确认：已彻底断开显卡电源（拔电源线等待 30 秒）并重新上电，且已走 40HX Unlock 启动。\n"
            "清除后登录任务 / 手动请求才会再次向驱动发送 PCIe 速度切换。\n\n是否清除全部暂停记录？",
            parent=self,
            icon="warning",
        ):
            return

        def task():
            return [core.resume_pcie(p["bdf"], log=self.log) for p in pauses]

        self.run_task("清除 PCIe 暂停", task, on_done=self._after_pcie_resume)

    def _after_pcie_resume(self, res) -> None:
        items = res if isinstance(res, list) else []
        bad = [x.get("bdf") for x in items if isinstance(x, dict) and not x.get("ok")]
        if bad:
            self.lbl_gen3.configure(text="▲ 清除 PCIe 暂停未完全成功：" + ", ".join(str(x) for x in bad), fg=AMBER)
        else:
            self.lbl_gen3.configure(
                text="✔ 已清除 PCIe 暂停记录（" + ", ".join(str(x.get("bdf")) for x in items if isinstance(x, dict)) + "）；"
                     "下次登录 / 手动请求会重新允许 PCIe 速度切换",
                fg=OK,
            )
        self._refresh_env()

    def _do_gen3_report(self) -> None:
        def task():
            return core.gen3_report(include_esp=True, log=self.log)

        self.run_task("只读检测 Gen3/电源/模式环境", task, on_done=self._after_gen3_report)

    def _after_gen3_report(self, rep: dict) -> None:
        self._devid_state = rep.get("devid_cfg") or "unknown"
        self._refresh_devid_hint()
        self._validate_installer_ui(quiet=True)
        notes = rep.get("notes") or []
        note_txt = ("；提示：" + "；".join(notes)) if notes else ""
        pauses = rep.get("pcie_pauses") or []
        pause_txt = ("；⚠ PCIe 暂停保护：" + "；".join(p["text"] for p in pauses)) if pauses else ""
        if rep["ok"]:
            scheme_txt = (
                "高性能电源"
                if rep.get("scheme") == core.HIGH_PERF_GUID
                else "电源计划未切换（可选）"
            )
            legacy_cnt = int(rep.get("legacy_links") or 0)
            link_txt = (f"发现旧版 RMPcieLinkSpeed=0x5 × {legacy_cnt}（v3.3.0 不需要，可清理）" if legacy_cnt
                        else "未发现旧版 PCIe 遗留")
            self.lbl_gen3.configure(
                text="✔ PCIe/电源/模式环境正常：" + link_txt + " · " + scheme_txt + " · 快速启动关闭 · ASPM 关闭 · "
                "睡眠从不 · ESP 策略文件正常（DEVID.CFG="
                + DEVID_STATE_LABELS.get(self._devid_state, self._devid_state) + "）"
                + note_txt + pause_txt,
                fg=OK if not pauses else AMBER,
            )
        else:
            self.lbl_gen3.configure(
                text=f"✘ 发现 {len(rep['issues'])} 项待处理：" + "；".join(rep["issues"]) + note_txt + pause_txt, fg=AMBER
            )
        self._refresh_env()

    def _do_gen3_restore(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认还原 Gen3/电源设置",
            "按首次应用前的备份还原 PCIe / 电源相关设置。",
            [
                "RMPcieLinkSpeed（全部 CMP 候选键）",
                "电源快照：原电源方案 · PCIe ASPM · 睡眠超时 · 休眠 · HiberbootEnabled（快速启动）",
                "ESP 策略文件：移除旧版 GEN3.CFG（v3.3.0 不使用；REBAR.CFG / DEVID.CFG 不在此备份内）",
                "移除旧 “40HX RMPcieLinkSpeed Guard” / Gen3 任务",
            ],
            warnings=["不会还原官方显示配置（请用“回滚注册表 / 回滚全部改动”）"],
        ):
            return

        def task():
            return core.restore_gen3_settings(log=self.log)

        def done(res: dict) -> None:
            if res.get("restored"):
                self._devid_state = None
                self._refresh_devid_hint()
                self.lbl_gen3.configure(
                    text="✔ 已按备份还原 PCIe/电源设置（RMPcieLinkSpeed 全部候选键、快速启动、电源/ASPM），"
                    "并移除旧 PCIe 任务",
                    fg=OK,
                )
            else:
                self.lbl_gen3.configure(text="未找到 PCIe/电源环境备份，无需还原。", fg=MUTED)
            self._refresh_env()

        self.run_task("还原 Gen3/电源设置", task, on_done=done)

    def _do_devid_toggle(self, enabled: bool) -> None:
        if not self._require_admin():
            return
        if enabled and not self._confirm_devid_driver():
            return
        if enabled:
            confirmed = self._confirm_impacts(
                "确认开启 DEVID 模式",
                "先复位官方显示配置，再调用 v3.3.0 官方 -devid-swap 写 DEVID.CFG=1（2070 / 2060 SUPER 模式）。",
                [
                    "完全关机重启并走 40HX Unlock 后，设备 ID 变为 1F07（36 SM → RTX 2070）或 1F06（34 SM → RTX 2060 SUPER）",
                    "需要 v3.3.0 官方 FULL EFI 与官方未修改驱动（621.40 / 621.47）；显示配置需重启后再重新启用",
                ],
                warnings=["已有显示配置会先被复位（DISPLAY.CFG=0、恒频补丁撤销）；重装好官方驱动后再运行“一键执行”或在“注册表覆盖”中写入覆盖"],
            )
        else:
            confirmed = self._confirm_impacts(
                "确认关闭 DEVID 模式",
                "先复位官方显示配置，再调用 v3.3.0 官方 -nodevid-swap 写 DEVID.CFG=0（恢复原生 1F0B）。",
                ["完全关机重启并走 40HX Unlock 后，设备恢复原生 1F0B"],
                warnings=["需使用支持 1F0B 的驱动（如魔改驱动）；已有显示配置会先被复位，需重新写入"],
            )
        if not confirmed:
            return

        def task():
            return core.set_devid_swap(enabled, log=self.log, installer_exe=self.installer_exe.get().strip() or None)

        def done(res: dict) -> None:
            self._devid_state = res.get("state", "unknown")
            self._refresh_devid_hint()
            self.lbl_gen3.configure(
                text=f"✔ 已写入 \\EFI\\40HX\\DEVID.CFG：{'1（2070 / 2060 SUPER 模式）' if enabled else '0（保持原生 1F0B）'}"
                f"，回读状态 {self._devid_state}；完全关机重启后生效。",
                fg=OK,
            )
            self._refresh_env()

        self.run_task("切换 DEVID 模式", task, on_done=done)

    def _do_recover_native(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认恢复原生 1F0B",
            "复位官方显示配置 + 官方 -nodevid-swap；失败时直接写 ESP 兜底（DEVID.CFG=0、REBAR.CFG=0、DISPLAY.CFG=0）。",
            [
                "DEVID.CFG = 0（关闭 2070 / 2060 SUPER 模式，恢复原生 1F0B）",
                "REBAR.CFG = 0（关闭实验性 ReBAR）",
                "DISPLAY.CFG = 0（已启用的官方显示配置会被复位，恒频补丁撤销）",
            ],
            warnings=["用于开启 2070 模式后“不认卡”（错误 28）或黑屏；写入后完全关机再开机走 40HX Unlock，设备恢复 1F0B，原 1F0B 驱动重新接管显卡"],
        ):
            return

        def task():
            return core.recover_native_mode(log=self.log, installer_exe=self.installer_exe.get().strip() or None)

        def done(res: dict) -> None:
            self.devid_swap.set(False)
            self.enable_rebar.set(False)
            self._save_cfg()
            self._devid_state = res.get("devid_cfg", "disabled")
            self._refresh_devid_hint()
            self.lbl_gen3.configure(
                text="✔ 已写入原生 1F0B 策略：DEVID.CFG=0 · REBAR.CFG=0 · DISPLAY.CFG=0；"
                "请完全关机后再开机走 40HX Unlock，让设备恢复 1F0B（由 1F0B 驱动重新接管显卡）",
                fg=OK,
            )
            self._refresh_env()
            if messagebox.askyesno(
                "即将重启",
                "已写入恢复原生 1F0B 的 ESP 策略（DEVID.CFG=0、REBAR.CFG=0、DISPLAY.CFG=0）。\n\n"
                "重启后解锁 EFI 按原生 1F0B 启动，Windows 用 1F0B 驱动重新识别显卡；"
                "若仍显示 1F07/1F06，请完全关机（断电 10 秒）后再开机。\n\n"
                "进入桌面后显示解锁配置已被复位：需要出图请重新点“一键执行”（方案 B）。\n\n是否现在重启（5 秒后）？",
                parent=self,
            ):
                core.shutdown_restart(5, notice=(
                    "电脑将在 5 秒后自动重启，让设备恢复原生 1F0B。\n\n"
                    "请不要关闭电脑，也不要断电。\n（如需取消重启：管理员命令行执行 shutdown /a）"
                ))
                self.log("已发出重启命令（5 秒后重启）。", "warn")

        self.run_task("一键恢复原生 1F0B", task, on_done=done)

    def _do_uninstall_driver(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认卸载 NVIDIA 显卡驱动",
            "彻底卸载 NVIDIA 显卡驱动（加强版，等同第三方“显卡驱动卸载”）：停服务 → 删全部 NVIDIA 驱动包 → 清显示类键残留与安装缓存。",
            [
                "停止 NVIDIA 服务：NVDisplay.ContainerLocalSystem / NvContainerLocalSystem / NvTelemetryContainer / nvlddmkm",
                "用 pnputil 删除 DriverStore 里【全部】NVIDIA 驱动包（nv_dispi / nv_dispig / nvhda / nvppc / nvvad / nvpcf 等）并复检残留",
                "删除遗留的 NVIDIA 显示类键（0001/0002/0003…：含旧的 RMPcieLinkSpeed=5、vbios、显示键、旧驱动记录）；删除前自动导出 .reg 备份",
                "清理 NVIDIA 安装缓存（ProgramData\\NVIDIA Corporation\\Downloader、Installer2、C:\\NVIDIA）",
                "重新扫描设备（pnputil /scan-devices）；设备会变成「3D 视频控制器」/无驱动状态",
            ],
            warnings=[
                "卸载期间屏幕可能闪烁或黑一下、分辨率会临时变化，请不要关闭电脑，等完成后再重启",
                "卸载后需要重启电脑；重启后再点“一键执行”，它会重新安装 NVIDIA 官方驱动并重写 2070 / DP / Gen3 全部解锁键",
                "本机若有多张 NVIDIA 显卡，它们的驱动也会被一并卸载；EFI 解锁配置和启动项不受影响",
            ],
            default_yes=False,
        ):
            return

        def task():
            return core.uninstall_nvidia_driver(log=self.log)

        self.run_task("卸载 NVIDIA 显卡驱动", task, on_done=self._after_uninstall_driver)

    def _after_uninstall_driver(self, res: dict) -> None:
        res = res if isinstance(res, dict) else {"ok": False, "error": "未知错误"}
        summary = res.get("summary") or (
            f"驱动包已删 {len(res.get('removed') or [])} 个（复检残留 {len(res.get('left') or [])} 个），"
            f"显示类键已清 {len(res.get('class_removed') or [])} 个"
        )
        left = res.get("left") or []
        if res.get("ok"):
            self.lbl_gen3.configure(
                text=f"✔ 已卸载 NVIDIA 显卡驱动：{summary}"
                     + ("（仍有残留，可重启后再卸载一次）" if left else "")
                     + "；请重启后重新点“一键执行”装回官方驱动",
                fg=AMBER if left else OK,
            )
            self._refresh_env()
            extra = ""
            if res.get("backup_dir"):
                extra += f"\n显示类键备份：{res['backup_dir']}"
            msg = (
                f"卸载完成：{summary}。\n\n"
                "设备现在应为「3D 视频控制器」/无驱动状态（分辨率可能临时变化、屏幕可能黑一下，属正常）。\n"
                "请重启电脑；重启后点“一键执行”，程序会重新安装 NVIDIA 官方驱动并重写 2070 / DP / Gen3 全部解锁键。"
                + extra
            )
            if messagebox.askyesno("卸载完成", msg + "\n\n是否现在重启（5 秒后）？", parent=self):
                core.shutdown_restart(5)
                self.log("已发出重启命令（5 秒后重启）。", "warn")
        else:
            err = res.get("error") or "请查看日志"
            self.lbl_gen3.configure(text=f"▲ 卸载显卡驱动未完成：{err}", fg=AMBER)
            self._refresh_env()
            messagebox.showwarning(
                "卸载未完成",
                f"卸载 NVIDIA 显卡驱动失败：{err}\n\n请查看界面日志后重试。",
                parent=self,
            )

    def _confirm_devid_driver(self) -> bool:
        """开启 2070 / 2060 SUPER（DEVID 切换）前检查已安装驱动是否声明 1F07 / 1F06。"""
        sup = core.installed_driver_devid_support()
        if sup.get("supports_any"):
            return True
        infs = "、".join(sup.get("driver_infs") or []) or "未发现 NVIDIA 驱动 INF"
        return self._confirm_impacts(
            "驱动不支持 1F07：开启后会不认卡",
            f"已安装的 NVIDIA 驱动（{infs}）未声明 DEV_1F07 / DEV_1F06；强行开启后重启会不认卡。",
            [
                "EFI 把设备切到 1F07 / 1F06，但现有驱动无法接管",
                "设备管理器变为“3D 视频控制器（错误 28）”，nvlddmkm 不启动，nvidia-smi 与 Gen3 任务失败",
            ],
            warnings=[
                "建议保持 DEVID 关闭（原生 1F0B），或先安装官方未修改驱动 621.40 / 621.47 再开启",
                "已开启并出现不认卡：到“1 · 一键运行”页的“常用调优”区点“恢复原生 1F0B”后重启",
            ],
            default_yes=False,
        )

    def _collect_oneclick_opts(self) -> dict:
        route = (self.driver_route.get() or DEFAULT_DRIVER_ROUTE).upper()
        if route not in ("A", "B"):
            route = "B"
        return {
            "route": route,
            "stripe_fix": bool(self.stripe_fix.get()),
            "resume": bool(self.resume_after_reboot.get()),
            "guard": True,
            "enable_rebar": bool(self.enable_rebar.get()),
            "driver_exe": self.driver_exe.get().strip(),
            "pcie_mode": "gen2" if bool(self.pcie_gen2.get()) else "gen3",
            "display_gsp": bool(self.display_gsp.get()),
            "display_dpplus": bool(self.display_dpplus.get()),
            "audio_unlock": bool(self.audio_unlock.get()),
            "vbios_dump": self.vbios_dump.get().strip(),
            "sm_unlock": bool(self.sm_unlock.get()),
            "clean_driver": bool(self.clean_driver.get()),
        }

    def _do_clear_all(self) -> None:
        if not self._require_admin():
            return
        if self.busy:
            messagebox.showinfo("请稍候", "当前有任务正在执行，请等待完成。", parent=self)
            return
        if not self._confirm_impacts(
            "确认清除所有改动（彻底还原到初始状态）",
            "把本工具以及官方 / 第三方 40HX 工具在本机写入的全部改动清掉，恢复到第一次使用本工具之前的状态"
            "（与 CMP40HX_Reset_All 共用同一套 reset_all.py 完整实现，包含逐项清理与重置后复核）。",
            [
                "显示配置：按写前备份还原注册表；没有备份时也用官方 -display-disable / -nodevid-swap 复位，"
                "并兜底清除残留的 V19 / DP++ vbios、显示实验值、RMPcieLinkSpeed=0x5、RmForceEnableGen2 与冲突键",
                "解锁 EFI 与启动项：清除 BootNext、移除全部 40HX 固件启动项（扫描全部 BootXXXX 槽位）、还原 bootx64.efi，"
                "清理 ESP 上的 \\EFI\\40HX、\\EFI\\40HX-DIAG、\\EFI\\Boot 与根目录的 40HX 残留",
                "Gen3 / 电源 / 快速启动 / ASPM：按首次备份还原，移除 RMPcieLinkSpeed 等覆盖；删除官方 PCIe 暂停记录"
                "（HKLM\\SOFTWARE\\CMP40HX\\PCIePaused）",
                "计划任务：删除 “40HX PCIe Gen3 Bring-up”“40HX RMPcieLinkSpeed Guard”“40HX OneClick Resume” 等全部 40HX 任务"
                "（按名称与任务动作双重匹配）",
                "旧版残留：清理 HKLM\\SOFTWARE\\40HXUnlock 策略键；卸载 ThrottleStop / WinRing0 / 40hx_bridge 等旧驱动服务与文件；"
                "清理 Run / RunOnce 启动项与临时日志",
                "工具数据：删除 C:\\ProgramData\\CMP40HX-Unlock、C:\\ProgramData\\40HXUnlock、%LOCALAPPDATA%\\CMP40HX-Unlock 等目录；"
                "重置后复核目录 / 任务 / 服务 / 注册表 / ESP / 启动项，仍有残留会明确报未完成",
            ],
            warnings=[
                "清除后下次开机回到未解锁状态，CMP 40HX 矿卡可能没有显示输出！请先确认有核显 / 远程桌面 / 恢复 U 盘",
                "清除前会自动把当前状态（含注册表、策略键、任务、ESP 文件）完整备份到 reset-backups 文件夹",
                "不会自动重启电脑；完成后请关闭本工具并手动重启；清除期间不要关闭本工具",
            ],
            default_yes=False,
        ):
            return
        backup_base = reset_all.default_workspace_root() / "reset-backups"
        try:
            if self.log_file is not None:
                self.log_file.flush()
                self.log_file.close()
        except Exception:
            pass
        # 还原会删除 %LOCALAPPDATA%\CMP40HX-Unlock（含本工具日志文件与 config.json）：
        # 释放日志句柄避免目录被占用删不掉；并禁止清除后自动写回配置。
        self.log_file = None
        self._suppress_cfg_save = True
        self.lbl_one_click.configure(text="正在清除所有改动（先完整备份，再逐项还原）…", fg="#b45309")

        def task():
            try:
                rc = reset_all.run_reset(
                    keep_unlock=False,
                    log_sink=self.log,
                    backup_base=backup_base,
                    include_self=False,
                )
                return {
                    "rc": int(rc),
                    "backup": str(reset_all.LAST_BACKUP or ""),
                    "log": str(reset_all.LOG_PATH or ""),
                }
            except Exception as exc:
                return {
                    "rc": 1,
                    "error": f"{type(exc).__name__}: {exc}",
                    "backup": str(reset_all.LAST_BACKUP or ""),
                    "log": str(reset_all.LOG_PATH or ""),
                }

        self.run_task("清除所有改动（还原初始状态）", task, on_done=self._after_clear_all)

    def _reopen_log_file_if_possible(self) -> None:
        """清除失败且数据目录仍在时，重新打开文件日志，便于继续排查。"""
        if self.log_file is not None:
            return
        try:
            if not core.WORK_DIR.is_dir():
                return
            logs = core.WORK_DIR / "logs"
            logs.mkdir(parents=True, exist_ok=True)
            self.log_file = open(logs / f"run-{time.strftime('%Y%m%d-%H%M%S')}.log", "a", encoding="utf-8")
        except Exception:
            self.log_file = None

    def _after_clear_all(self, res: dict) -> None:
        if not isinstance(res, dict):
            res = {"rc": 1}
        rc = int(res.get("rc", 1))
        backup = res.get("backup") or ""
        rlog = res.get("log") or ""
        err = res.get("error") or ""
        if core.WORK_DIR.is_dir():
            # 数据目录还在（清除失败）：恢复文件日志和配置保存，便于继续使用 / 排查
            self._suppress_cfg_save = False
            self._reopen_log_file_if_possible()
        if rc == 0:
            self.lbl_one_click.configure(
                text="✔ 已清除所有改动并复核通过：显示配置 / 策略键 / EFI / 启动项 / 旧 PCIe 设置 / 电源 / 任务 / 旧驱动 / 数据目录均已还原（重启后完全生效）",
                fg=OK,
            )
            self.lbl_apply.configure(text="显示配置已还原（DISPLAY.CFG=0）", fg=MUTED)
            self.lbl_boot.configure(text="已移除全部 40HX 启动项并还原 bootx64.efi，ESP 上的 40HX 文件已清理", fg=MUTED)
            self.lbl_gen3.configure(text="已还原电源 / 旧 PCIe 设置 / 快速启动 / ASPM，已删除计划任务、旧驱动残留与工具数据目录", fg=MUTED)
            self._devid_state = "disabled"
            self.devid_swap.set(False)
            self.audio_unlock.set(False)
            try:
                self._refresh_devid_hint()
            except Exception:
                pass
            try:
                self._refresh_audio_hint()
            except Exception:
                pass
            try:
                self._refresh_env()
            except Exception:
                pass
            messagebox.showinfo(
                "清除完成",
                "所有改动已清除，本机已回到使用本工具之前的状态。\n\n"
                + (f"清除前状态已备份到：\n{backup}\n\n" if backup else "")
                + (f"完整日志：\n{rlog}\n\n" if rlog else "")
                + "请关闭本工具并手动重启电脑，才会完全生效。\n"
                "重启后 CMP 40HX 可能没有显示输出，请确认手里有核显 / 远程桌面 / 恢复 U 盘。",
                parent=self,
            )
        else:
            self.lbl_one_click.configure(
                text="▲ 清除所有改动未完成：" + (err[:80] if err else "请查看日志中的 FAIL 项后重试")
                + (f"（备份：{Path(backup).name}）" if backup else ""),
                fg=AMBER,
            )
            messagebox.showwarning(
                "清除未完成",
                "清除过程中有步骤失败，为保留恢复数据，活动数据目录暂未删除。\n\n"
                + (f"错误：{err}\n\n" if err else "")
                + (f"清除前备份：\n{backup}\n\n" if backup else "")
                + (f"完整日志：\n{rlog}\n\n" if rlog else "")
                + "请查看日志中的 FAIL 项，处理后再重新点“清除所有改动”。",
                parent=self,
            )

    def _one_click(self) -> None:
        if not self._require_admin():
            return
        opts = self._collect_oneclick_opts()
        route = opts["route"]
        if route == "A":
            drv = self._driver_package()
            if drv is None and not self._official_driver_already_bound():
                title, msg = self._driver_missing_message()
                messagebox.showwarning(title, msg, parent=self)
                self._refresh_driver_hint(log=True)
                return
            if drv is not None:
                opts["driver_exe"] = str(drv)
        try:
            impacts = core.oneclick_plan(opts)
        except Exception as exc:
            impacts = [f"（生成计划失败：{type(exc).__name__}: {exc}）"]
        warns = [
            "请确认已备份 ESP，并有核显 / 远程桌面 / Windows 恢复 U 盘",
            "写入显示配置前会先复位已有官方显示配置（Undo 恒频补丁 → -display-disable）",
        ]
        if route == "A":
            warns.append("方案 A 会切 DEVID.CFG=1：需官方驱动 621.40 / 621.47；驱动不在自动回滚范围内，需手动重装")
            if opts.get("clean_driver"):
                warns.append("方案 A 装官方驱动前会先清理旧 NVIDIA 驱动残留（仅在电脑只有一张 NVIDIA 显卡时执行，多 N 卡自动跳过）")
        if opts.get("display_gsp") and route != "A":
            warns.append("“V19 启用 GSP”仅对方案 A（1F07 / 1F06）生效；方案 B 原生 1F0B 会忽略该选项")
        if opts.get("display_dpplus"):
            warns.append("已勾选“J1 DP++（被动 DP→HDMI 转接线）”：只适合显示器接 J1 DP 口并使用无源（被动式）DP→HDMI 转接线/转接头；"
                         "原生 DP 显示器、带芯片的有源转换器或 J5（DVI/HDMI）不要勾。"
                         "上游对 2060S 模式（1F06）与 0.04 版 ROM 的转接线输出仍待验证")
            if opts.get("display_gsp") and route != "A":
                warns.append("同时勾选了“V19 启用 GSP”但当前是方案 B：GSP 会被忽略，只写入 J1 DP++ 镜像（GSP 关）")
        if opts.get("audio_unlock"):
            warns.append("已勾选“解锁音频输出（HDA 暴露）”：会写 AUDIO.CFG=1（v3.3.0 FULL EFI 内置 HDA 音频步骤，并入 “40HX Unlock” 主启动项，"
                         "每次开机临时扩展根端口内存窗口 1 MiB，重启 / 断电自动恢复）；需重启后生效。"
                         "取消勾选后再一键执行会写 AUDIO.CFG=0")
        if opts.get("pcie_mode") == "gen2":
            warns.append("已勾选“仅 Gen2（Gen2-only）”：v3.3.0 不再提升 Gen3 / 不注册登录任务（仅用于一次性 -gen2-only 提示与验证），"
                         "需要 Gen3 请用 RTX 2070 软件 VBIOS 配置或维护区“手动 Gen3”")
        sm_warn = self._sm_mode_warn()
        if sm_warn:
            warns.append(sm_warn)
        if not self.sm_unlock.get():
            warns.append("保持 34 SM：生效后设备 ID 会自动对应 RTX 2060 SUPER（34 SM + DEVID 切换），显存/算力驱动与 36 SM 模式一致")
        if not self._confirm_impacts(
            f"确认一键安装 / 修复（方案 {route}）",
            "按以下顺序执行（任一步失败会自动回滚已做的改动）：",
            impacts,
            warnings=warns,
        ):
            return
        self._oneclick_opts = dict(opts)
        try:
            lp = core.begin_install_log()
            self.log(f"本次安装日志将同步保存到桌面：{lp}", "head")
        except Exception:
            pass
        self.lbl_one_click.configure(text=f"正在执行一键安装 / 修复（方案 {route}）…", fg="#1e40af")
        self.run_task(
            f"一键安装 / 修复（方案 {route}）",
            lambda: core.oneclick_run(opts, log=self.log),
            on_done=self._after_one_click,
        )

    def _after_one_click(self, res: dict) -> None:
        route = res.get("route") or (getattr(self, "_oneclick_opts", None) or {}).get("route") or DEFAULT_DRIVER_ROUTE
        needs = bool(res.get("needs_reboot"))
        deferred = bool(res.get("deferred"))
        stage = res.get("stage") or ""
        state = res.get("state") or {}
        resume_reg = bool(state.get("resume_task_registered"))
        pre = res.get("result") or {}
        counts = pre.get("counts") or {}
        summary = (
            f"预检 通过 {counts.get('ok', 0)} / 提醒 {counts.get('warn', 0)} / "
            f"未通过 {counts.get('fail', 0)} / 跳过 {counts.get('skip', 0)}"
        )
        # 同步界面上的 DEVID / 模式显示
        self.devid_swap.set(route == "A")
        self._devid_state = "enabled" if route == "A" else "disabled"
        self._save_cfg()
        self._refresh_devid_hint()
        if state.get("audio_unlock"):
            boot_txt = ("✔ v3.3.0 FULL EFI 已部署并设为第一启动项（AUDIO.CFG=1；每次开机：解锁 → "
                        "给音频设备分配资源 → Windows；重启后生效）")
        else:
            boot_txt = ("✔ “40HX Unlock” 已部署并设为第一启动项（"
                        + ("官方 v3.3.0 FULL · SM 解锁开启 36 SM" if bool(state.get("sm_unlock", True))
                           else "自编译 v3.3.0 FULL · SM.CFG=0 保持 34 SM") + "）")
        self.lbl_boot.configure(text=boot_txt, fg=OK)
        self._refresh_audio_hint()
        self.lbl_apply.configure(
            text=("✔ 官方显示配置已写入（V19 + 16 显示键 + 备份 + DISPLAY.CFG）" if not deferred
                  else "显示解锁已延后：重启并装好官方驱动后由续跑任务调用官方 -display-enable-swap 写入"),
            fg=OK if not deferred else AMBER,
        )
        self.lbl_gen3.configure(
            text="✔ 已清理旧 PCIe 设置（v3.3.0 不注册 Gen3 登录任务；自动 PCIe 调速请用 RTX 2070 软件 VBIOS 配置）"
            + " · 电源保护（保持原方案 / ASPM 关 / 睡眠从不 / 快速启动关 / 休眠关）",
            fg=OK,
        )
        lp = core.install_log_path()
        log_hint = f"\n本次安装日志已保存到桌面：{lp}" if lp else ""
        if needs:
            parts = [f"✔ 已完成当前阶段（方案 {route}，{summary}）"]
            if route == "A" and stage == "driver":
                parts.append("下一步：重启后静默安装官方驱动 → 官方显示解锁 → 再次重启")
            elif deferred:
                parts.append("显示解锁已延后到重启后续跑")
            else:
                parts.append("重启后生效")
            if resume_reg:
                parts.append("已注册续跑任务 “40HX OneClick Resume”（登录 25 秒后自动续跑并完整校验）")
            else:
                parts.append("未注册续跑任务（重启登录后可再次一键或运行 --resume）")
            self.lbl_one_click.configure(text="；".join(parts), fg=OK)
            body = (
                f"一键流程当前阶段已完成（方案 {route}；{summary}）。\n\n"
                + ("显示解锁将在重启并装好官方驱动后由续跑任务自动完成。\n" if deferred else "")
                + ("重启后会静默安装 NVIDIA 官方驱动（可能黑屏闪屏数次，请勿断电），随后自动完成显示解锁并再次重启。\n"
                   if route == "A" and stage == "driver" else "")
                + ("登录后 25 秒“40HX OneClick Resume”会自动续跑并做完整校验（失败自动回滚）。\n" if resume_reg
                   else "未注册续跑任务：重启登录后请再次运行“一键执行”，或手动运行 程序 --resume。\n")
                + log_hint
                + "\n\n是否现在重启（15 秒后，可用 shutdown /a 取消）？"
            )
            self._refresh_env()
            if messagebox.askyesno("即将重启", body, parent=self):
                # 第一次重启：用户刚在这里确认过重启，不再重复弹出“请不要关闭电脑”提示框；
                # 第二次重启（重启登录后自动续跑）会弹出带动画进度条 + 步骤的“请不要关闭电脑”提示。
                core.shutdown_restart(15)
                self.log("已发出重启命令（15 秒后重启，可用 shutdown /a 取消）。", "warn")
        else:
            self.lbl_one_click.configure(text=f"✔ 一键安装 / 修复完成（方案 {route}，{summary}），无需重启", fg=OK)
            self._refresh_env()
            messagebox.showinfo(
                "完成",
                f"一键安装 / 修复已完成（方案 {route}；{summary}）。\n"
                "官方显示配置、高刷恒频修复、电源保护与旧 PCIe 清理均已应用并回读通过。\n\n"
                "可在“3 · 验证”页运行三级校验确认安装完整。"
                + log_hint,
                parent=self,
            )
        try:
            core.finish_install_log(None, note="第一阶段完成，等待重启后续跑" if needs else "安装完成")
        except Exception:
            pass

    def _rollback_all(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认回滚全部改动",
            "回滚全部安装与调优改动（官方显示配置 → DEVID=0 → 电源快照 → 旧 PCIe 设置 → 任务 → 续跑状态）。",
            [
                "Undo 显存恒频补丁 → 官方 -display-disable（还原 16 显示键与 vbios，DISPLAY.CFG=0）并清理旧版残留",
                "官方 -nodevid-swap 写回 DEVID.CFG=0（兜底直接写 ESP）",
                "按电源快照还原：原电源方案、PCIe ASPM、睡眠超时、休眠、快速启动",
                "按备份还原 RMPcieLinkSpeed / 旧版遗留，REBAR.CFG=0，清理旧版 GEN3.CFG / Gen3 任务 / LinkSpeed 守护",
                "移除 “40HX OneClick Resume” 续跑任务与旧版自建启动项",
                "续跑状态标记为 rolled-back",
            ],
            warnings=[
                "显卡驱动与 ESP 上官方 40HX Unlock 启动项 / EFI 不在回滚范围（彻底卸载请用官方 40HXUninstaller.exe -y -silent）",
                "回滚前会先撤销显存恒频补丁（否则官方可能报 vbios changed since installation）",
            ],
            default_yes=False,
        ):
            return

        def task():
            return core.rollback_all(log=self.log, installer_exe=self.installer_exe.get().strip() or None)

        self.run_task("回滚全部改动", task, on_done=self._after_rollback_all)

    def _after_rollback_all(self, res=None) -> None:
        if isinstance(res, dict) and not res.get("ok", True):
            errs = res.get("errors") or []
            self.lbl_one_click.configure(text="▲ 回滚部分失败：" + "；".join(errs[:4]), fg=AMBER)
        else:
            self.lbl_one_click.configure(
                text="✔ 已回滚全部改动（显示配置 / DEVID / 电源 / 旧 PCIe 设置 / 任务 / 续跑状态）", fg=OK
            )
        self.lbl_apply.configure(text="已回滚显示配置（官方备份已还原，DISPLAY.CFG=0）", fg=MUTED)
        self.lbl_boot.configure(text="已清理旧版启动项（官方 40HX Unlock 由官方卸载器管理，保持不变）", fg=MUTED)
        self.lbl_gen3.configure(text="已按快照还原电源 / PCIe 设置，并移除旧 Gen3 任务 / 续跑任务；SM.CFG 保持不变", fg=MUTED)
        self._devid_state = "disabled"
        self.devid_swap.set(False)
        self._refresh_devid_hint()
        self._refresh_env()

    # ------------------------------------------------------------------ #
    # 启动风险提示弹窗（扁平化浅色主题）
    # ------------------------------------------------------------------ #
    def _show_startup_risk(self) -> None:
        if getattr(self, "_risk_win", None) is not None:
            try:
                if self._risk_win.winfo_exists():
                    self._risk_win.lift()
                    return
            except Exception:
                pass
        win = tk.Toplevel(self)
        self._risk_win = win
        win.title(STARTUP_RISK_TITLE)
        win.configure(bg=CARD)
        win.transient(self)
        win.resizable(False, False)
        try:
            ico = core.resource_path("assets/icon.ico")
            if ico.is_file():
                win.iconbitmap(str(ico))
        except Exception:
            pass

        head = tk.Frame(win, bg=NAVY)
        head.pack(fill="x")
        tk.Label(
            head, text="⚠ " + STARTUP_RISK_TITLE, font=(self.font, 12, "bold"), bg=NAVY, fg="#ffffff"
        ).pack(anchor="w", padx=18, pady=(11, 0))
        tk.Label(
            head,
            text=f"小小怪40HX一键解锁工具 · v{core.APP_VERSION} · 操作前请完整阅读",
            font=(self.font, 8),
            bg=NAVY,
            fg="#94a3b8",
        ).pack(anchor="w", padx=18, pady=(2, 10))

        body = tk.Frame(win, bg=CARD)
        body.pack(fill="both", expand=True, padx=18, pady=(12, 4))
        for heading, desc in STARTUP_RISK_SECTIONS:
            tk.Label(
                body, text=heading, font=(self.font, 10, "bold"), bg=CARD, fg=ACCENT_DARK, anchor="w"
            ).pack(fill="x", pady=(2, 2))
            tk.Label(
                body,
                text=desc,
                font=(self.font, 9),
                bg=CARD,
                fg="#334155",
                anchor="w",
                justify="left",
                wraplength=660,
            ).pack(fill="x", pady=(0, 8))

        tk.Frame(win, bg=BORDER, height=1).pack(fill="x")
        foot = tk.Frame(win, bg=CARD)
        foot.pack(fill="x", padx=18, pady=12)
        tk.Label(
            foot,
            text="点击“我已知晓，继续”表示你已阅读并自行承担操作风险。",
            font=(self.font, 8),
            bg=CARD,
            fg=MUTED,
        ).pack(side="left")
        self._btn(foot, "退出程序", self._on_close, "ghost", small=True, action=False).pack(side="right")
        self._btn(foot, "我已知晓，继续", self._close_startup_risk, "primary", action=False).pack(
            side="right", padx=(0, 8)
        )

        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        try:
            x = self.winfo_rootx() + max(0, (self.winfo_width() - w) // 2)
            y = self.winfo_rooty() + max(0, (self.winfo_height() - h) // 2)
        except Exception:
            x, y = 140, 100
        win.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        win.protocol("WM_DELETE_WINDOW", self._close_startup_risk)
        try:
            win.grab_set()
            win.focus_force()
        except Exception:
            pass

    def _close_startup_risk(self) -> None:
        win = getattr(self, "_risk_win", None)
        self._risk_win = None
        if win is not None:
            try:
                win.grab_release()
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass
        if self._startup_popup:
            try:
                self.after(150, self._startup_driver_reminder)
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    # 文档 / 日志辅助
    # ------------------------------------------------------------------ #
    def _open_usage(self) -> None:
        p = core.resource_path("assets/使用说明.txt")
        if p.is_file():
            core.open_path(p)
        else:
            messagebox.showwarning("找不到文档", f"未找到 {p}", parent=self)

    def _open_doc(self, name: str) -> None:
        p = core.docs_dir() / name
        if p.is_file():
            core.open_path(p)
        else:
            messagebox.showwarning("找不到文档", f"未找到 {p}", parent=self)

    def _open_log_dir(self) -> None:
        core.open_path(self.work_dir / "logs")

    def _clear_log(self) -> None:
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")


def run_gui() -> None:
    try:
        core.set_app_user_model_id()
    except Exception:
        pass
    app = App()
    app.mainloop()
