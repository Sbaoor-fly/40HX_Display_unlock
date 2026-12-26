"""CMP40HX 显示解锁一键工具 —— Tkinter 图形界面。"""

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
DEFAULT_EFI_BUILTIN = "allinone"
DEFAULT_FORCE_J5 = False
# v1.3.15：Gen3 与“电源计划”拆开：Gen3 优化默认勾选；切换高性能电源计划单独一项且默认不勾选。
DEFAULT_GEN3_IN_ONECLICK = True
DEFAULT_POWER_PLAN = False
# 配置迁移版本：<2 的旧 config.json（v1.3.14 及更早）在 v1.3.15 首次读取时按新默认处理 Gen3 / 电源计划。
CFG_VERSION = 2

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

# 作者与项目链接（“4 · 关于作者”页）
AUTHOR_NAME = "sbaoor"
AUTHOR_GITHUB = "https://github.com/Sbaoor-fly"
PROJECT_REPO_URL = "https://github.com/Sbaoor-fly/40HX_Display_unlock"
PROJECT_RELEASES_URL = PROJECT_REPO_URL + "/releases"
PROJECT_ISSUES_URL = PROJECT_REPO_URL + "/issues"
PROJECT_ACTIONS_URL = PROJECT_REPO_URL + "/actions"
UPSTREAM_CAT3399_URL = "https://github.com/cat3399/cmp40hx-display-unlock"
UPSTREAM_CYRIDD_URL = "https://github.com/Cyridd/cmpunlocker"


class App(tk.Tk):
    def __init__(self, startup_popup: bool = True) -> None:
        super().__init__()
        self._startup_popup = bool(startup_popup)
        self._risk_win = None
        self._efi_info: dict | None = None
        _default_efi = core.bundled_efi_path(DEFAULT_EFI_BUILTIN)
        self._efi_builtin: str | None = DEFAULT_EFI_BUILTIN if _default_efi is not None else None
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

        self.cfg = self._load_cfg()
        self._q: queue.Queue = queue.Queue()
        self.busy = False
        self._action_buttons: list[tk.Button] = []
        self._out_custom = False
        self._last_patch: dict | None = None
        self.env_cache: dict = {}
        self._chip_states: dict[str, tuple[str, str]] = {}
        self._env_expanded = False
        self._log_expanded = True
        self._log_sash: int | None = None
        self._tab_yview: dict[int, float] = {}
        self._tab_inited: set[int] = set()
        self._current_tab = 0
        self._efi_buttons: dict[str, tk.Button] = {}
        self.author_link_labels: dict[str, tk.Label] = {}
        self._tooltips: dict[tk.Misc, str] = {}
        self._tip_win = None
        self._tip_after = None
        self._inputs_setting = False

        # 变量
        self.vbios_in = tk.StringVar()
        self.vbios_out = tk.StringVar()
        self.vbios_profile = tk.StringVar(value="v19")
        self.force_j5 = tk.BooleanVar(value=DEFAULT_FORCE_J5)
        self.persist_unlock = tk.BooleanVar(value=True)
        self.gen3_in_oneclick = tk.BooleanVar(value=DEFAULT_GEN3_IN_ONECLICK)
        self.apply_power_plan = tk.BooleanVar(value=DEFAULT_POWER_PLAN)
        self.enable_rebar = tk.BooleanVar(value=False)
        self.devid_swap = tk.BooleanVar(value=False)
        self.installer_exe = tk.StringVar()
        self.efi_path = tk.StringVar(value=str(_default_efi) if _default_efi is not None else "")
        self.src_dir = tk.StringVar()
        self.status_var = tk.StringVar(value="就绪")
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
        legacy_cfg = "profile" not in c
        if c.get("vbios_in"):
            self.vbios_in.set(c["vbios_in"])
        if c.get("profile") in core.VBIOS_PROFILES:
            self.vbios_profile.set(c["profile"])
        elif c.get("pure_dvid"):
            self.vbios_profile.set("v16")
        if c.get("vbios_out"):
            self.vbios_out.set(c["vbios_out"])
            # 旧版配置（无 profile 键）的输出名是 _V17.bin，升级后默认 V19，自动改回默认命名
            self._out_custom = not legacy_cfg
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
        if c.get("devid_swap"):
            self.devid_swap.set(True)
        if c.get("installer_exe") and Path(c["installer_exe"]).is_file():
            self.installer_exe.set(c["installer_exe"])
        # EFI 默认选 allinone；已保存的显式内置其它版本/自定义路径仍然优先。
        saved_builtin = str(c.get("efi_builtin") or "")
        saved_efi_path = str(c.get("efi_path") or "")
        if saved_builtin:
            if saved_builtin == "v315":
                saved_builtin = "allinone"
            bp = core.bundled_efi_path(saved_builtin)
            if bp is not None:
                self._efi_builtin = saved_builtin
                self.efi_path.set(str(bp))
            else:
                # 保存的内置版本失效时回到默认 allinone，而不是留下空选择。
                fallback = core.bundled_efi_path(DEFAULT_EFI_BUILTIN)
                self._efi_builtin = DEFAULT_EFI_BUILTIN if fallback is not None else None
                self.efi_path.set(str(fallback) if fallback is not None else "")
        elif saved_efi_path:
            self._efi_builtin = None
            self.efi_path.set(saved_efi_path)
        # else: 空配置/旧配置未记录 EFI → 保持 __init__ 中的 allinone 默认值。
        if c.get("src_dir"):
            self.src_dir.set(c["src_dir"])
        if self.vbios_in.get().strip() and not self._out_custom:
            self._update_out_path()
        self._refresh_profile_hint()
        self._validate_vbios_ui(quiet=True)
        self._validate_vbios_out_ui(quiet=True)
        self._validate_efi_ui(quiet=True)
        self._validate_installer_ui(quiet=True)
        self._refresh_devid_hint()

    def _save_cfg(self) -> None:
        efi_raw = self.efi_path.get().strip()
        builtin = self._efi_builtin
        if builtin:
            bp = core.bundled_efi_path(builtin)
            if bp is None or efi_raw != str(bp):
                builtin = None
                self._efi_builtin = None
        data = {
            "vbios_in": self.vbios_in.get().strip(),
            "vbios_out": self.vbios_out.get().strip(),
            "profile": self.vbios_profile.get(),
            "force_j5": bool(self.force_j5.get()),
            "persist_unlock": bool(self.persist_unlock.get()),
            "gen3_in_oneclick": bool(self.gen3_in_oneclick.get()),
            "apply_power_plan": bool(self.apply_power_plan.get()),
            "cfg_version": CFG_VERSION,
            "enable_rebar": bool(self.enable_rebar.get()),
            "devid_swap": bool(self.devid_swap.get()),
            "installer_exe": self.installer_exe.get().strip(),
            "efi_path": "" if builtin else efi_raw,
            "efi_builtin": builtin or "",
            "src_dir": self.src_dir.get().strip(),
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
        try:
            self.log_file.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}][{level}] {msg}\n")
            self.log_file.flush()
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
        self._build_warning()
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
        self.tab_prepare = tk.Frame(self.nb, bg=BG)
        self.tab_install = tk.Frame(self.nb, bg=BG)
        self.tab_verify = tk.Frame(self.nb, bg=BG)
        self.tab_author = tk.Frame(self.nb, bg=BG)
        self.nb.add(self.tab_prepare, text="  1 · 准备 VBIOS 与 EFI  ")
        self.nb.add(self.tab_install, text="  2 · 写入并试跑  ")
        self.nb.add(self.tab_verify, text="  3 · 验证与文档  ")
        self.nb.add(self.tab_author, text="  4 · 关于作者  ")
        self._build_tab_prepare()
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
        header = tk.Frame(self, bg=NAVY, height=88)
        header.pack(fill="x")
        header.pack_propagate(False)
        left = tk.Frame(header, bg=NAVY)
        left.pack(side="left", padx=24, pady=13)
        tk.Label(
            left, text="CMP 40HX 显示输出解锁工具", font=(self.font, 17, "bold"), fg="#f8fafc", bg=NAVY
        ).pack(anchor="w")
        tk.Label(
            left,
            text="纯软件方案 · 不刷 SPI · 不烧熔丝 · 不改驱动文件 · 内置 v3.1.5 / v3.1.0 解锁 EFI（可选）",
            font=(self.font, 9),
            fg="#94a3b8",
            bg=NAVY,
        ).pack(anchor="w", pady=(4, 0))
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
        self._btn(header, "↑ 回到顶部", self._scroll_current_to_top, "ghost", small=True, action=False).pack(
            side="right", padx=(0, 10)
        )
        self.btn_header_author = self._btn(
            header, "关于作者", lambda: self.nb.select(self.tab_author), "ghost", small=True, action=False
        )
        self.btn_header_author.pack(side="right", padx=(0, 6))
        self._attach_tooltip(self.btn_header_author, "查看作者 GitHub、项目仓库与引用项目")

    def _build_warning(self) -> None:
        bar = tk.Frame(self, bg=SOFT_AMBER, height=32)
        bar.pack(fill="x")
        bar.pack_propagate(False)
        tk.Label(
            bar,
            text="⚠ 硬门槛：ASUS CMP 40HX · 以管理员身份运行 · UEFI 启动（关闭 Secure Boot）",
            font=(self.font, 9),
            fg="#9a3412",
            bg=SOFT_AMBER,
            anchor="w",
        ).pack(side="left", padx=16)
        self._btn(bar, "风险说明", self._show_startup_risk, "ghost", small=True, action=False).pack(
            side="right", padx=12, pady=3
        )

    def _build_statusbar(self) -> None:
        bar = tk.Frame(self, bg="#dbe3ef", height=26)
        bar.pack(side="bottom", fill="x")
        bar.pack_propagate(False)
        tk.Label(
            bar, textvariable=self.status_var, font=(self.font, 9), bg="#dbe3ef", fg="#1e293b", anchor="w"
        ).pack(side="left", padx=14)
        tk.Label(
            bar,
            text=f"v{core.APP_VERSION} · 脚本来源 cat3399/cmp40hx-display-unlock (MIT) · 整合 2070/官驱",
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
            ("gen3_task", "Gen3 登录任务"),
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
                "请到“2 · 写入并试跑”页 ⑥ 常用调优区点“恢复原生 1F0B”后重启，或装官方驱动 621.40 / 621.47"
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
            self._set_chip("gen3_task", "未注册（可选：40HXInstaller.exe）", AMBER)
            self._update_env_summary()
            return
        mode = core.gen3_task_mode(info)
        if mode == "retry":
            self._set_chip("gen3_task", "已注册 · 自动重试（每 ~5 秒）", OK)
            self._update_env_summary()
            return
        exe = info.get("execute") or ""
        args = info.get("arguments") or ""
        try:
            ok_exe = bool(exe) and Path(exe).is_file()
        except OSError:
            ok_exe = False
        if not ok_exe:
            self._set_chip("gen3_task", f"指向程序不存在：{Path(exe).name if exe else '空'}", BAD)
        elif mode == "official":
            self._set_chip("gen3_task", f"已注册（{info.get('state') or 'Ready'} · 官方 -gen3）", OK)
        else:
            self._set_chip("gen3_task", "动作异常（缺 -gen3）", BAD)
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
            self._set_chip("pcie_link", "RMPcieLinkSpeed 缺失（应为 0x5）", AMBER)
        elif int(link) != core.GEN3_LINK_SPEED_DWORD:
            self._set_chip("pcie_link", f"RMPcieLinkSpeed=0x{int(link):X}（应为 0x5）", AMBER)
        else:
            self._set_chip("pcie_link", "RMPcieLinkSpeed=0x5", OK)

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
                "处理方法：“2 · 写入并试跑”页 ⑥ 常用调优区点“恢复原生 1F0B”后重启；"
                "或安装官方未修改驱动 621.40 / 621.47 再使用 2070 / 2060 SUPER 模式。",
                "warn",
            )

    # ------------------------------------------------------------------ #
    # Tab 1 · 准备
    # ------------------------------------------------------------------ #
    def _build_tab_prepare(self) -> None:
        inner = self._scrollable(self.tab_prepare)
        tab = tk.Frame(inner, bg=BG)
        tab.pack(fill="both", expand=True, padx=4, pady=10)

        # ① 原始 VBIOS
        b = self._card(tab)
        self._card_title(
            b,
            "① 原始 VBIOS",
            "GPU-Z 导出的本卡原版 ROM（327,168 字节 .rom / .bin）",
            details="GPU-Z → Advanced（高级）→ NVIDIA BIOS → Save to file，得到 327,168 字节的 .rom / .bin 文件；"
            "也支持约 1 MB 带 NVGI(IFR) 头的整卡转储，会自动定位并提取内嵌 PCI ROM。"
            "本工具只读取它生成补丁镜像，不会刷写显卡 SPI。",
        )
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x")
        self.e_vbios = self._entry(row, self.vbios_in)
        self.e_vbios.pack(side="left", fill="x", expand=True, ipady=4)
        self.e_vbios.bind("<FocusOut>", lambda _e: self._validate_vbios_ui(quiet=True))
        self.e_vbios.bind("<Return>", lambda _e: self._validate_vbios_ui(quiet=False))
        self._btn(row, "选择文件…", self._pick_vbios).pack(side="left", padx=(8, 0))
        self.lbl_vbios = self._status_label(b, text="尚未选择文件", fg=MUTED)

        # ② 补丁 VBIOS
        b = self._card(tab)
        self._card_title(
            b,
            "② 生成补丁 VBIOS",
            "纯软件覆盖生成补丁镜像（不刷写 SPI）",
            details="调用仓库官方 patch_vbios.py（V19 / V17 / V16）：恢复 DCB / Connector / GPIO、PMU 安全时钟、"
            "TU106 完整 TMDS SOR_PLL；默认 V19 同时补齐 DP PHY / PLL / LEVELS，解锁 J5 HDMI 2.0b 与 J1 原生 DP 1.4a。",
        )
        row_out = tk.Frame(b, bg=CARD)
        row_out.pack(fill="x")
        tk.Label(row_out, text="输出文件", font=(self.font, 9), bg=CARD, fg=MUTED).pack(side="left", padx=(0, 8))
        self.e_vbios_out = self._entry(row_out, self.vbios_out)
        self.e_vbios_out.pack(side="left", fill="x", expand=True, ipady=4)
        self.e_vbios_out.bind("<FocusOut>", self._on_out_focus_out)
        self.e_vbios_out.bind("<Return>", self._on_out_focus_out)
        self.e_vbios_out.bind("<KeyRelease>", self._on_out_key)
        self._btn(row_out, "浏览…", self._pick_out, "ghost", small=True, action=False).pack(side="left", padx=(6, 0))
        self.lbl_out = self._status_label(b, text="", fg=MUTED, pady=(4, 0))

        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x", pady=(6, 0))
        tk.Label(row, text="补丁档位", font=(self.font, 9), bg=CARD, fg=MUTED).pack(side="left", padx=(0, 8))
        for val, txt in (
            ("v19", "V19 双口（默认）"),
            ("v17", "V17 J5 HDMI"),
            ("v16", "V16 纯 DVI-D"),
        ):
            tk.Radiobutton(
                row,
                text=txt,
                value=val,
                variable=self.vbios_profile,
                command=self._on_profile_toggle,
                bg=CARD,
                activebackground=CARD,
                selectcolor="#ffffff",
                font=(self.font, 9),
                fg="#334155",
                anchor="w",
                cursor="hand2",
                takefocus=0,
            ).pack(side="left", padx=(0, 10))
        self._btn(row, "生成补丁", self._do_patch, "primary").pack(side="right")
        self.lbl_profile = self._status_label(b, text="", fg=MUTED, pady=(4, 0))
        self._collapsible(
            b,
            "J1 DP 使用提示与限制",
            bg=CARD,
            expanded=False,
            text="J1 原生 DP 使用提示：需选 V19（V17/V16 不含 DP 修复）；矿卡 J1 母座 Pin 15（AUX+）/Pin 17（AUX-）易氧化，"
            "需先清理至导通；用 DP 线直连显示器（不要用 DP→HDMI 转接）；使用 J1 DP 时不要勾选“强制连接 J5”。"
            "若接口锈死、氧化、积灰不干净或接触不良，请先断电清理 / 换线排查（详见启动风险提示）。"
            "Windows 下 4K60 / 4K95Hz 已实测，4K120 / 4K144Hz 仍是上游 WIP（可能周期性黑屏/掉线）。",
        )
        self.lbl_patch = self._status_label(b, text="尚未生成", fg=MUTED, pady=(6, 0))

        # ③ EFI
        b = self._card(tab)
        self._card_title(
            b,
            "③ UEFI 解锁程序",
            "内置镜像（SHA256 校验）或自备 .efi",
            details="可直接使用本工具内置、带 SHA256 校验的三个镜像（与 release 目录同一份，均为本机编译）：\n"
            "• v3.1.5 全功能静默版（推荐）：7-Gate 显示解锁 + J5 GPIO/AUX0/I2C3 交权 + TPC +2 SM + "
            "DEVID 切换（36 SM→1F07 RTX 2070 / 34 SM→1F06 RTX 2060 SUPER，官方驱动 621.40 / 621.47）+ 默认静默；\n"
            "• v3.1.0 静默版：7-Gate 显示解锁 + J5 交权，默认静默（不支持 DEVID / 2060S 模式）；\n"
            "• v3.0.0 旧版（7-Gate）：开机打印状态码（对照 / 排障用）。\n"
            "也可选择你自编译的 cmp40-unlock-full.efi（不要选 ZERO / 测试镜像）。",
        )
        tk.Label(b, text="内置镜像", font=(self.font, 9), bg=CARD, fg=MUTED).pack(anchor="w")
        row_b = tk.Frame(b, bg=CARD)
        row_b.pack(fill="x", pady=(4, 8))
        self.btn_bundled_allinone = self._btn(
            row_b, "v3.1.5 全功能（推荐）", lambda: self._use_bundled_efi("allinone"), "ghost", small=True
        )
        self.btn_bundled_allinone.pack(side="left")
        self.btn_bundled_v310 = self._btn(
            row_b, "v3.1.0 静默版", lambda: self._use_bundled_efi("v310"), "ghost", small=True
        )
        self.btn_bundled_v310.pack(side="left", padx=(6, 0))
        self.btn_bundled_v300 = self._btn(
            row_b, "v3.0.0 旧版", lambda: self._use_bundled_efi("v300"), "ghost", small=True
        )
        self.btn_bundled_v300.pack(side="left", padx=(6, 0))
        self._efi_buttons = {
            "allinone": self.btn_bundled_allinone,
            "v310": self.btn_bundled_v310,
            "v300": self.btn_bundled_v300,
        }
        self._attach_tooltip(
            self.btn_bundled_allinone,
            "v3.1.5 全功能静默版：7-Gate 显示解锁 + J5 交权 + TPC +2 SM + DEVID（2070/2060S）",
        )
        self._attach_tooltip(self.btn_bundled_v310, "v3.1.0 静默版：7-Gate 显示解锁 + J5 交权，不含 DEVID")
        self._attach_tooltip(self.btn_bundled_v300, "v3.0.0 旧版：7-Gate + 开机状态码输出")
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x")
        self.e_efi = self._entry(row, self.efi_path)
        self.e_efi.pack(side="left", fill="x", expand=True, ipady=4)
        self.e_efi.bind("<FocusOut>", lambda _e: self._validate_efi_ui(quiet=True))
        self._btn(row, "选择 .EFI…", self._pick_efi).pack(side="left", padx=(8, 0))
        self.lbl_efi = self._status_label(
            b, text="尚未选择 EFI 文件（可点上方内置镜像，或选择自编译的 .efi）", fg=MUTED
        )

        tk.Frame(b, bg=BORDER, height=1).pack(fill="x", pady=(8, 4))
        src_sec = self._collapsible(
            b, "高级：从源码打补丁并构建 EFI（可选）", bg=CARD, expanded=False,
        )
        src_body = src_sec["body"]
        hint = tk.Label(
            src_body,
            text="需要本机已装 Rust（rustup + x86_64-unknown-uefi）、Git Bash、Python 3；"
            "源码目录为 cmpunlocker 检出目录，且 windows/tools/unlock40x 下已备齐 5 个固件资产（需自备）。"
            "支持 v3.0.0 与 v3.1.0：v3.1.0 自动依次应用 0001/0002/0003 补丁并构建默认静默的显示解锁 EFI"
            "（含 J5 GPIO/AUX0 交权，J5+J1 双口）。",
            font=(self.font, 8), bg=CARD, fg=MUTED, anchor="w", justify="left", wraplength=0,
        )
        hint.pack(fill="x", pady=(2, 4))
        self._wrap_label(hint, min_wrap=240)
        row = tk.Frame(src_body, bg=CARD)
        row.pack(fill="x")
        self.e_src = self._entry(row, self.src_dir)
        self.e_src.pack(side="left", fill="x", expand=True, ipady=4)
        self._btn(row, "选择源码…", self._pick_src).pack(side="left", padx=(8, 0))
        self._btn(row, "构建 EFI", self._do_build, "secondary").pack(side="left", padx=(6, 0))
        self.lbl_build = tk.Label(
            src_body, text="", font=(self.font, 9), bg=CARD, fg=MUTED, anchor="w", justify="left", wraplength=0
        )
        self.lbl_build.pack(fill="x", pady=(6, 0))
        self._wrap_label(self.lbl_build, min_wrap=240)

    _PROFILE_HINTS = {
        "v19": "V19（默认，推荐）：双口同时解锁 —— J5（DVI-D→HDMI）原生 HDMI 2.0b（4K60 / 2K120）"
        "+ J1 原生 DisplayPort 1.4a（HBR3 32.4 Gbps，4K60 / 4K95Hz 已实测可用，4K120/144 仍 WIP）。相对 V17 仅多改 96 字节，完整保留 J5 补丁。",
        "v17": "V17：仅解锁 J5 的 HDMI 2.0b（4K60 / 2K120），不含 J1 原生 DP 的 PHY / PLL / LEVELS 修复；"
        "如果你只用 J5、或想复现早期 V17 基线，可选此档。",
        "v16": "V16：仅 J5 纯单链路 DVI-D 基线（HDMI=0，上限 1080p60），一般仅作对照 / 排障用，不推荐日常使用。",
    }

    def _refresh_profile_hint(self) -> None:
        p = self.vbios_profile.get()
        self.lbl_profile.configure(text=self._PROFILE_HINTS.get(p, self._PROFILE_HINTS["v19"]))

    def _on_profile_toggle(self) -> None:
        self._refresh_profile_hint()
        if not self._out_custom:
            self._update_out_path()
        self._save_cfg()

    def _update_out_path(self) -> None:
        raw = self.vbios_in.get().strip()
        if not raw:
            return
        p = Path(raw)
        info = core.VBIOS_PROFILES.get(self.vbios_profile.get(), core.VBIOS_PROFILES["v19"])
        self.vbios_out.set(str(p.with_name(p.stem + info["suffix"])))

    def _pick_vbios(self) -> None:
        p = filedialog.askopenfilename(
            title="选择用 GPU-Z 导出的原始 VBIOS",
            filetypes=[("VBIOS ROM", "*.rom *.bin"), ("所有文件", "*.*")],
            parent=self,
        )
        if not p:
            return
        self.vbios_in.set(p)
        self._out_custom = False
        self._update_out_path()
        self._validate_vbios_ui(quiet=False)
        self._validate_vbios_out_ui(quiet=True)
        self._save_cfg()

    def _pick_out(self) -> None:
        cur = self.vbios_out.get().strip()
        p = filedialog.asksaveasfilename(
            title="补丁 VBIOS 另存为",
            defaultextension=".bin",
            initialfile=Path(cur).name if cur else "cmp40hx_v19.bin",
            initialdir=str(Path(cur).parent) if cur else None,
            filetypes=[("BIN 文件", "*.bin"), ("ROM 文件", "*.rom")],
            parent=self,
        )
        if p:
            self.vbios_out.set(p)
            self._out_custom = True
            self._validate_vbios_out_ui(quiet=False)
            self._save_cfg()

    def _on_out_key(self, _event=None) -> None:
        """用户手动编辑输出路径：标记为自定义并即时校验。"""
        if getattr(self, "_inputs_setting", False):
            return
        self._out_custom = True
        self._validate_vbios_out_ui(quiet=True)

    def _on_out_focus_out(self, _event=None) -> bool:
        ok = self._validate_vbios_out_ui(quiet=False)
        self._save_cfg()
        return ok

    def _validate_vbios_out_ui(self, quiet: bool = False) -> bool:
        """输出路径校验：非空 / 目录存在 / 后缀 / 与原始 VBIOS 重名冲突 / 将覆盖已有文件。"""
        if not hasattr(self, "lbl_out"):
            return True
        out = self.vbios_out.get().strip()
        if not out:
            self.lbl_out.configure(text="✘ 输出路径为空（请填写 .bin / .rom 输出路径）", fg=BAD)
            return False
        raw_p = Path(out)
        name = raw_p.name
        bad_chars = set('<>"|?*')
        if not name or any(ch in bad_chars for ch in name) or (":" in name):
            self.lbl_out.configure(text="✘ 输出路径含非法字符，请重新填写", fg=BAD)
            return False
        if not raw_p.parent.exists():
            self.lbl_out.configure(text=f"✘ 输出目录不存在：{raw_p.parent}", fg=BAD)
            return False
        suffix = raw_p.suffix.lower()
        warn = ""
        if suffix not in (".bin", ".rom"):
            warn = "▲ 建议使用 .bin / .rom 后缀（当前后缀可能不方便后续识别）"
        vice = self.vbios_in.get().strip()
        if vice:
            try:
                same = raw_p.resolve() == Path(vice).resolve()
            except Exception:
                same = str(raw_p).lower() == str(Path(vice)).lower()
            if same:
                self.lbl_out.configure(text="✘ 输出文件与原始 VBIOS 重名（不能覆盖原文件），请另存为其他文件名", fg=BAD)
                return False
        if raw_p.exists() and raw_p.is_dir():
            self.lbl_out.configure(text=f"✘ 输出路径是目录，请指定文件名：{name}", fg=BAD)
            return False
        if raw_p.exists() and suffix in (".bin", ".rom"):
            text = f"▲ 文件已存在，生成时将被覆盖：{name}"
            self.lbl_out.configure(text=(warn + "；" + text) if warn else text, fg=AMBER)
            if not quiet:
                self.log(f"输出路径已存在同名文件，后续生成将覆盖：{raw_p}", "warn")
            return True
        if warn:
            self.lbl_out.configure(text=warn, fg=AMBER)
            return True
        self.lbl_out.configure(text=f"✔ 输出路径可用：{name}", fg=OK)
        return True

    def _validate_vbios_ui(self, quiet: bool = False) -> bool:
        raw = self.vbios_in.get().strip()
        if not raw:
            self.lbl_vbios.configure(text="尚未选择文件", fg=MUTED)
            return False
        try:
            res = core.validate_vbios_file(raw)
        except Exception as exc:
            self.lbl_vbios.configure(text=f"✘ {exc}", fg=BAD)
            if not quiet:
                self.log(f"VBIOS 校验失败：{exc}", "err")
            return False
        note = "与参考原版摘要一致" if res["exact_stock"] else "摘要与参考原版不同，补丁将逐字节严格校验"
        extra = ""
        if res.get("embedded"):
            extra = f" · IFR转储，已提取内嵌 ROM@0x{res['offset']:X}"
        elif res.get("version"):
            extra = f" · v{res['version']}"
        self.lbl_vbios.configure(
            text=f"✔ 有效 VBIOS：{res['size']} 字节 · PCI 10DE:1F0B{extra} · SHA256 {res['sha256'][:16]}… · {note}",
            fg=OK if res["exact_stock"] else AMBER,
        )
        if not self.vbios_out.get().strip():
            self._update_out_path()
        if not quiet:
            if res.get("embedded"):
                self.log(
                    "VBIOS 校验通过（整卡转储）：文件 {} 字节，偏移 0x{:X} 处提取到 {} 字节 PCI ROM，"
                    "副本 {} 处，镜像 SHA256={}（{}）".format(
                        res["file_size"],
                        res["offset"],
                        res["size"],
                        len(res.get("offset_list", [])),
                        res["sha256"],
                        note,
                    ),
                    "ok",
                )
            else:
                self.log(f"VBIOS 校验通过：{res['sha256']}（{note}）", "ok")
        return True

    def _pick_efi(self) -> None:
        p = filedialog.askopenfilename(
            title="选择已编译的 UEFI 解锁器（cmp40-unlock-full.efi）",
            filetypes=[("EFI 应用", "*.efi"), ("所有文件", "*.*")],
            parent=self,
        )
        if not p:
            return
        self._efi_builtin = None
        self.efi_path.set(p)
        self._validate_efi_ui(quiet=False)
        self._save_cfg()

    def _use_bundled_efi(self, kind: str) -> None:
        p = core.bundled_efi_path(kind)
        if p is None:
            meta = core.BUNDLED_EFIS.get(kind, {})
            messagebox.showwarning(
                "内置 EFI 不可用",
                f"未找到内置 EFI 或 SHA256 校验失败：\n{meta.get('file', kind)}",
                parent=self,
            )
            return
        self._efi_builtin = kind
        self.efi_path.set(str(p))
        self._validate_efi_ui(quiet=False)
        self._save_cfg()
        self.log(f"已选择内置 EFI：{p}（SHA256 校验通过）", "ok")

    def _refresh_efi_buttons(self) -> None:
        """内置 EFI 三个快捷按钮选中态高亮（当前选中 = primary 蓝底，其余 ghost 白底）。"""
        for kind, btn in (self._efi_buttons or {}).items():
            try:
                self._set_btn_kind(btn, "primary" if self._efi_builtin == kind else "ghost")
            except Exception:
                pass

    def _validate_efi_ui(self, quiet: bool = False) -> bool:
        raw = self.efi_path.get().strip()
        if not raw:
            self._efi_info = None
            self._efi_builtin = None
            self.lbl_efi.configure(text="尚未选择 EFI 文件（可点上方内置镜像，或选择自编译的 .efi）", fg=MUTED)
            self._set_tooltip(self.lbl_efi, "")
            self._refresh_efi_buttons()
            self._refresh_devid_hint()
            return False
        # 以实际路径反推内置镜像选中态：手动改成其它路径时自动取消高亮
        try:
            raw_norm = str(Path(raw)).lower()
        except Exception:
            raw_norm = raw.lower()
        self._efi_builtin = None
        for _kind in ("allinone", "v310", "v300"):
            try:
                _bp = core.bundled_efi_path(_kind)
            except Exception:
                _bp = None
            if _bp is not None and str(_bp).lower() == raw_norm:
                self._efi_builtin = _kind
                break
        try:
            res = core.validate_efi_file(raw)
        except Exception as exc:
            self._efi_info = None
            self.lbl_efi.configure(text=f"✘ EFI 校验失败：{exc}", fg=BAD)
            self._set_tooltip(self.lbl_efi, str(exc))
            self._refresh_efi_buttons()
            if not quiet:
                self.log(f"EFI 校验失败：{exc}", "err")
            self._refresh_devid_hint()
            return False
        self._efi_info = res
        complete = bool(res.get("policy_markers") or res.get("devid_capable"))
        variant = res.get("variant") or "未知版本"
        extra = ""
        if res.get("gates7"):
            extra += " · 7-Gate"
        if res.get("tpc_unlock"):
            extra += " · TPC +2 SM"
        if res.get("silent"):
            extra += " · 静默"
        devid_txt = "DEVID 支持" if res.get("devid_capable") else "DEVID 不支持"
        sha_ok = bool(res.get("policy_markers")) or complete
        if complete:
            text = (
                f"✔ 版本 {variant}{extra} · {devid_txt} · SHA256 校验={'通过' if sha_ok else '未确认'}"
                f"（{res['sha256'][:16]}…）· {res['size']} 字节"
            )
            color = OK
        else:
            text = f"⚠ {variant} · SHA256 校验未确认 · 策略读取标记不全（可能不是完整解锁镜像）"
            color = AMBER
        self.lbl_efi.configure(text=text, fg=color)
        self._set_tooltip(
            self.lbl_efi,
            f"{res['path']}\n大小：{res['size']} 字节\nSHA256：{res['sha256']}\n版本：{variant} · {devid_txt}",
        )
        self._refresh_efi_buttons()
        if not quiet:
            self.log(
                f"EFI 校验通过：PE32+ x86-64 / Subsystem=10，{res['size']} 字节，SHA256={res['sha256']}，"
                f"版本={variant}，策略标记={'齐全' if res.get('policy_markers') else '不全'}，"
                f"DEVID 切换={'支持' if res.get('devid_capable') else '不支持'}，"
                f"TPC={'支持' if res.get('tpc_unlock') else '无'}，7-Gate={'是' if res.get('gates7') else '否'}",
                "ok" if complete else "warn",
            )
            if res.get("devid_capable"):
                self.log(
                    f"该 EFI 支持 DEVID 切换{'（全功能静默版：含 J5 交权 + TPC + DEVID，推荐）' if res.get('allinone') else ''}："
                    "可在“2 · 写入并试跑”页 ⑥ 常用调优区开启 2070 / 2060 SUPER 模式（写入 DEVID.CFG=1）。",
                    "info",
                )
        self._refresh_devid_hint()
        return True

    def _refresh_devid_hint(self) -> None:
        if not hasattr(self, "lbl_devid"):
            return
        want = bool(self.devid_swap.get())
        info = self._efi_info
        if info is None:
            efi_txt = "未选择 EFI"
            cap: bool | None = None
        elif info.get("devid_capable"):
            efi_txt = f"当前 EFI 支持 DEVID（{info.get('variant')}）"
            cap = True
        else:
            efi_txt = f"当前 EFI 不含 DEVID（{info.get('variant')}）"
            cap = False
        state_txt = DEVID_STATE_LABELS.get(self._devid_state or "", "未检测（点只读检测 / 应用后更新）")
        txt = (
            f"DEVID 模式：{'开启（2070 / 2060S）' if want else '关闭（原生 1F0B）'} · "
            f"ESP DEVID.CFG 状态：{state_txt} · {efi_txt}"
        )
        fg = MUTED
        if want and cap is False:
            txt += " · ⚠ 当前 EFI 不含 DEVID，勾选不会生效（请改用内置 v3.1.5 全功能版）"
            fg = AMBER
        self.lbl_devid.configure(text=txt, fg=fg)

    def _on_devid_toggle(self) -> None:
        self._refresh_devid_hint()
        self._save_cfg()

    def _pick_src(self) -> None:
        p = filedialog.askdirectory(title="选择 cmpunlocker 源码目录（应包含 windows/efi-rust）", parent=self)
        if p:
            self.src_dir.set(p)
            self._save_cfg()

    def _pick_installer(self) -> None:
        p = filedialog.askopenfilename(
            title="选择自定义 40HXInstaller.exe（留空则使用内置 v3.1.5）",
            filetypes=[("可执行文件", "*.exe"), ("所有文件", "*.*")],
            parent=self,
        )
        if p:
            self.installer_exe.set(p)
            self._validate_installer_ui(quiet=False)
            self._save_cfg()

    def _validate_installer_ui(self, quiet: bool = False) -> dict | None:
        raw = self.installer_exe.get().strip()
        if not raw:
            b = core.bundled_installer_info()
            self._installer_info = b if b.get("exists") else None
            if hasattr(self, "lbl_installer_kind"):
                if b.get("exists"):
                    self.lbl_installer_kind.configure(
                        text=(
                            f"✔ 默认使用内置官方安装器 v3.1.5（{b['size']:,} 字节 · SHA256 {b['sha256'][:16]}… · "
                            f"{b.get('note') or ''}）；上方留空即用内置，也可选择自定义文件覆盖"
                        ),
                        fg=OK,
                    )
                else:
                    self.lbl_installer_kind.configure(
                        text=f"✘ 内置官方安装器不可用：{b.get('note') or '缺失'}（请选择自备 v3.1.5 40HXInstaller.exe）",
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
            if devid_problem:
                self.lbl_installer_kind.configure(
                    text=f"✘ 与当前 dev_{live_dev} 不兼容（只认 1F0B，需换 v3.1.5）· {txt}", fg=BAD
                )
            elif kind == "v3.1.5":
                self.lbl_installer_kind.configure(text=f"✔ 识别为 {kind} · {txt}", fg=OK)
            elif kind in ("v3.1.0", "legacy"):
                self.lbl_installer_kind.configure(text=f"▲ 识别为 {kind}（旧版，无 DEVID 支持）· {txt}", fg=AMBER)
            else:
                self.lbl_installer_kind.configure(text=f"▲ 未识别版本 · {txt}", fg=AMBER)
        if not quiet:
            if devid_problem:
                self.log(f"官方安装器不兼容当前设备：{devid_problem}", "err")
            else:
                self.log(f"官方安装器识别：{kind} · {txt}", "ok" if kind == "v3.1.5" else "warn")
            if kind == "v3.1.5":
                self.log(
                    "提示：v3.1.5 安装器自带 “40HX Unlock” 启动项与 -gen3-enable / -devid-swap 等整套流程；"
                    "本工具只把它复制到固定目录并用于注册/修复 SYSTEM 登录任务，请勿与本工具 BootOrder 流程混用。",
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
            return "内置 v3.1.5（SHA256 校验通过）"
        return "未找到可用安装器"

    # ------------------------------------------------------------------ #
    # Tab 2 · 写入并试跑
    # ------------------------------------------------------------------ #
    def _build_tab_install(self) -> None:
        inner = self._scrollable(self.tab_install)
        tab = tk.Frame(inner, bg=BG)
        tab.pack(fill="both", expand=True, padx=4, pady=10)

        # 一键卡片（浅蓝高亮）
        outer = tk.Frame(tab, bg=SOFT_BLUE, highlightthickness=1, highlightbackground=SOFT_BLUE_BORDER)
        outer.pack(fill="x", pady=(0, 8))
        body = tk.Frame(outer, bg=SOFT_BLUE)
        body.pack(fill="x", padx=14, pady=10)
        # 先 pack 右侧按钮列，再 pack 左侧说明，避免左侧 expand 把按钮挤出可见区域
        right = tk.Frame(body, bg=SOFT_BLUE)
        right.pack(side="right", padx=(14, 0))
        left = tk.Frame(body, bg=SOFT_BLUE)
        left.pack(side="left", fill="both", expand=True)
        tk.Label(
            left, text="▶ 一键执行（推荐）", font=(self.font, 11, "bold"), bg=SOFT_BLUE, fg="#1e3a8a"
        ).pack(anchor="w")
        sub = tk.Label(
            left, text="补丁 → 注册表 → 部署 EFI → 永久解锁 → Gen3 优化；所有改动可回滚。",
            font=(self.font, 9), bg=SOFT_BLUE, fg="#1e40af", anchor="w", justify="left", wraplength=0,
        )
        sub.pack(anchor="w", fill="x", pady=(3, 0))
        self._wrap_label(sub, min_wrap=280, pad=10)
        self._check(
            left,
            "永久解锁",
            self.persist_unlock,
            hint="写入 BootOrder 第一位，每次开机自动解锁；取消勾选退化为一次性 BootNext（仅本次重启生效）",
            bg=SOFT_BLUE,
            fg="#1e40af",
            activefg="#1e3a8a",
            command=self._save_cfg,
            pady=(6, 0),
        )
        self._check(
            left,
            "应用 Gen3 优化",
            self.gen3_in_oneclick,
            hint="默认勾选：写 RMPcieLinkSpeed=0x5 / GEN3.CFG=1 / 关快速启动与 ASPM / 注册 Gen3 任务与守护（不改电源计划）",
            bg=SOFT_BLUE,
            fg="#1e40af",
            activefg="#1e3a8a",
            command=self._save_cfg,
            pady=(4, 0),
        )
        self._check(
            left,
            "切换高性能电源计划",
            self.apply_power_plan,
            hint="默认不勾选，与 Gen3 拆开：只勾此项则仅切电源计划；不勾选保持当前电源计划",
            bg=SOFT_BLUE,
            fg="#1e40af",
            activefg="#1e3a8a",
            command=self._save_cfg,
            pady=(4, 0),
        )
        self.btn_one_click = self._btn(right, "▶ 一键执行（含永久解锁）", self._one_click, "primary")
        self.btn_one_click.pack(fill="x")
        self._btn(right, "回滚全部改动", self._rollback_all, "danger").pack(fill="x", pady=(8, 0))

        # ④ 注册表
        b = self._card(tab)
        self._card_title(
            b,
            "④ 注册表覆盖",
            "自动匹配 1F0B / 1F07 / 1F06 显示类键，写入前自动备份",
            details="调用官方 apply_registry_overrides.ps1（-DevId auto）：按在位设备自动选择 1F0B、1F07（RTX 2070 模式）"
            "或 1F06（RTX 2060 SUPER 模式）的显示类键（非 1F0B 需带 SUBSYS_88041043 或 CMP 40HX 标识，避免误伤同型号真卡）；"
            "写入 vbios = 第②步镜像 + 16 个 RM 键（含 RMPcieLinkSpeed=0x5、RMDisableOptimalPowerForPadlinkPll=1、"
            "RMI2cValidatedPortMask=0x3FF、RMI2cRevalidateDdcPortWAR=1、RMEnableIMP=0、RmDisableGspLoad=1、"
            "EnableMsHybrid=0 等），并删除 RmDisableGsp / RmDisableDisplay / EdidLock 风险键。写入前自动 reg export 备份全部候选键。",
        )
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x")
        self._btn(row, "写入覆盖", self._do_apply, "primary").pack(side="left")
        self._btn(row, "回滚注册表", self._do_rollback, "secondary").pack(side="left", padx=(8, 0))
        self._check(
            b,
            "强制连接 J5",
            self.force_j5,
            hint="默认不勾选：仅 J5 无信号且 EDID 读不到时手动启用（写 DevicesConnected=0x100）；使用 J1 原生 DP 请保持不勾选",
            command=self._save_cfg,
            pady=(8, 0),
        )
        self.lbl_apply = self._status_label(b, text="未执行", fg=MUTED)

        # ⑤ 部署与启动项
        b = self._card(tab)
        self._card_title(
            b,
            "⑤ 部署与启动项",
            "部署 EFI 到 ESP 并设置 UEFI 启动项",
            details="官方 uefi_boot_helper.py：EFI 会先写同目录暂存文件并回读 SHA256 校验，再备份旧文件后原子替换到 ESP 的 "
            "\\EFI\\40HX-DIAG\\40HX-DISP.EFI，并通过 UEFI NVRAM 设置一次性 BootNext 试跑；不覆盖 Windows Boot Manager。"
            "“一次性试跑”= 只生效一次，异常时再次重启会自动回到 Windows。",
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

        # ⑥ 常用调优
        b = self._card(tab)
        self._card_title(
            b,
            "⑥ 常用调优",
            "Gen3 优化 · 电源计划 · ReBAR · DEVID（可选）",
            details="Gen3：写入 RMPcieLinkSpeed=0x5（同步写入全部匹配的 1F0B / 1F07 / 1F06 显示类键）、ESP 的 "
            "\\EFI\\40HX\\GEN3.CFG=1 与 REBAR.CFG、关闭快速启动 HiberbootEnabled=0、关闭 PCIe ASPM（交流/直流=0），"
            "全部回读校验；并注册 SYSTEM 登录任务 “40HX PCIe Gen3 Bring-up”（登录后 15 秒执行 40HXInstaller.exe -gen3 -silent，"
            "按版本必要时回退 -gen3-enable / -task -y）与 LinkSpeed 登录守护任务 “40HX RMPcieLinkSpeed Guard”"
            "（每次登录 5 秒后把缺失或被重置的 0x5 写回）。\n"
            "“切换高性能电源计划”是单独可选项（默认不勾选）：不勾选则保持当前电源计划，与 Gen3 互不绑定。\n"
            "重启后 0x5 看似失效的两种常见情况：① 驱动更新/重装或 DEVID 切换后值被重置 → 守护任务自动写回；"
            "② 值仍在 0x5 但链路仍停在 Gen1/Gen2 → 需 Gen3 登录任务每次重启后重训。\n"
            "安装器留空即用内置官方 40HXInstaller.exe v3.1.5（7,675,392 字节，SHA256 78e9b034…，支持 1F07 / 1F06）；"
            "工具会复制到 C:\\ProgramData\\CMP40HX-Unlock\\Agent 并校验。官方安装器会装另一套 “40HX Unlock” 启动项，"
            "请勿与本工具流程混用。\n"
            "首次应用前自动保存原始状态到 backups\\gen3-env-*.json，可一键还原。",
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
            text="默认使用内置官方安装器 v3.1.5（留空即用内置，也可选择自定义文件覆盖）",
            fg=MUTED,
            pady=(4, 0),
        )

        self._check(
            b,
            "ReBAR（实验性）",
            self.enable_rebar,
            hint="写 REBAR.CFG=1（冷启动生效）；主板固件不接受时可能黑屏，默认关闭",
            command=self._save_cfg,
            pady=(8, 0),
        )
        self._check(
            b,
            "切换高性能电源计划",
            self.apply_power_plan,
            hint="默认不勾选，与 Gen3 拆开：不勾选保持当前电源计划；只勾此项可用下方“仅切电源”单独执行",
            command=self._save_cfg,
        )
        row_g = tk.Frame(b, bg=CARD)
        row_g.pack(fill="x", pady=(8, 0))
        self.btn_gen3_apply = self._btn(row_g, "应用 Gen3 优化", self._do_gen3_apply, "primary")
        self.btn_gen3_apply.pack(side="left")
        self._attach_tooltip(
            self.btn_gen3_apply,
            "写入并校验 RMPcieLinkSpeed=0x5、GEN3.CFG=1、REBAR/DEVID 策略、关闭快速启动与 ASPM；"
            "电源计划仅在上方勾选时切换。",
        )
        self._btn(row_g, "仅切电源", self._do_power_plan_only, "secondary").pack(side="left", padx=(8, 0))

        tk.Frame(b, bg=BORDER, height=1).pack(fill="x", pady=(8, 6))
        self._check(
            b,
            "2070 / 2060S 模式",
            self.devid_swap,
            hint="写 DEVID.CFG=1（需 v3.1.5 EFI 与 621 驱动；36 SM→1F07 / 34 SM→1F06）；不勾选 = 原生 1F0B",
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
            b, "任务与维护（自动重试 · 只读检测 · 按备份还原）", bg=CARD, expanded=False, pady=(4, 0)
        )
        mb = maint["body"]
        row_m1 = tk.Frame(mb, bg=CARD)
        row_m1.pack(fill="x", pady=(2, 0))
        self.btn_gen3_retry = self._btn(
            row_m1, "安装 Gen3 自动重试", self._do_gen3_retry_install, "secondary", small=True
        )
        self.btn_gen3_retry.pack(side="left")
        self._attach_tooltip(
            self.btn_gen3_retry,
            "Gen3 登录任务自动重试：每 ~5 秒运行 40HXInstaller.exe -gen3 -silent，最多 20 分钟，检测到 Gen3 即停。",
        )
        self._btn(row_m1, "还原任务动作", self._do_gen3_retry_restore, "ghost", small=True).pack(
            side="left", padx=(6, 0)
        )
        row_m2 = tk.Frame(mb, bg=CARD)
        row_m2.pack(fill="x", pady=(4, 0))
        self._btn(row_m2, "只读检测", self._do_gen3_report, "secondary", small=True).pack(side="left")
        self._btn(row_m2, "按备份还原", self._do_gen3_restore, "ghost", small=True).pack(
            side="left", padx=(6, 0)
        )

        # 注意事项（短提示条）
        outer = tk.Frame(tab, bg=SOFT_AMBER, highlightthickness=1, highlightbackground=SOFT_AMBER_BORDER)
        outer.pack(fill="x")
        note = tk.Label(
            outer,
            text="⚠ 勿设 RmDisableGsp=1（蓝屏 0x3B）· 勿写寄存器 0xE1B8 / 0xE288 / 0x132A00 / 0x610800 · "
            "操作前备份 ESP 并备好核显 / 恢复 U 盘 · 解锁为易失性，勿用睡眠 S3",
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
    # Tab 3 · 验证与文档
    # ------------------------------------------------------------------ #
    def _build_tab_verify(self) -> None:
        inner = self._scrollable(self.tab_verify)
        tab = tk.Frame(inner, bg=BG)
        tab.pack(fill="both", expand=True, padx=4, pady=8)

        b = self._card(tab)
        self._card_title(
            b,
            "显示状态验证",
            "只读：NVAPI / QDC / 扫描行（官方 verify_display_state.py）",
            details="通过 NVAPI / Windows QDC / EDID / 分辨率枚举 / D3DKMTGetScanLine 真实扫描行，"
            "确认 CMP 40HX（原生 1F0B / 2070 模式 1F07 / 2060 SUPER 模式 1F06）是否已被系统识别、"
            "是否跑出目标分辨率与像素时钟（如 3840x2160@60Hz / 594 MHz）。",
        )
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x")
        self._btn(row, "运行验证", self._do_verify, "primary").pack(side="left")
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
        self._btn(row, "DP 取证", lambda: self._open_doc("06-displayport-j1-forensics.md"), "ghost").pack(
            side="left", padx=(8, 0)
        )
        tk.Label(
            b,
            text="仓库：https://github.com/cat3399/cmp40hx-display-unlock　·　上游：https://github.com/Cyridd/cmpunlocker",
            font=(self.font, 8),
            bg=CARD,
            fg=MUTED,
            anchor="w",
        ).pack(fill="x", pady=(8, 0))

    # ------------------------------------------------------------------ #
    # “4 · 关于作者”页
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
            info, text="项目作者 / 维护者 · ASUS CMP 40HX 显示输出解锁工具",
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

        # 引用项目与致谢卡片
        b = self._card(tab)
        self._card_title(
            b,
            "引用项目与开源致谢",
            "底层解锁脚本与补丁来自以下 MIT 开源项目，版权归原作者所有",
            details="本工具没有重写底层解锁原理：VBIOS 补丁、注册表覆盖、UEFI 启动项助手、"
                    "显示状态验证与解锁 EFI 补丁均来自上游项目；本仓库负责图形界面封装、一键流程编排、"
                    "故障排查与文档整理。",
        )
        self._author_link_row(
            b, "cat3399/cmp40hx-display-unlock", UPSTREAM_CAT3399_URL,
            "MIT · 上游解锁方案：VBIOS 补丁、注册表脚本、UEFI 启动助手与显示验证脚本（同步至提交 4312b98）。",
            key="cat3399",
        )
        self._author_link_row(
            b, "Cyridd/cmpunlocker", UPSTREAM_CYRIDD_URL,
            "MIT · 解锁 EFI 补丁基础：v3.0.0 7-gate、v3.1.0 静默、v3.1.5 swapfix（全功能静默 + DEVID 切换）。",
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
            "官方 40HXInstaller.exe 与解锁 EFI 镜像（v3.1.5 / v3.1.0 / v3.0.0）仅用于本工具的一键部署流程，版权归原作者所有；"
            "仓库不分发 VBIOS 原始转储、个人配置与注册表备份。",
            "社区设计参考：40HX-Silent-Boot-v3.1.0 与 40hx解锁整合(2070,DP,官驱)测试版v2（仅致谢思路，未随仓库分发）。",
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
        messagebox.showerror("操作失败", msg, parent=self)

    # ------------------------------------------------------------------ #
    # 具体动作
    # ------------------------------------------------------------------ #
    def _do_patch(self) -> None:
        if not self._validate_vbios_ui():
            messagebox.showwarning("VBIOS 无效", "请先选择有效的 CMP 40HX 原始 VBIOS 文件。", parent=self)
            return
        out = self.vbios_out.get().strip()
        if not out:
            self._update_out_path()
            out = self.vbios_out.get().strip()
        if not self._validate_vbios_out_ui(quiet=False):
            messagebox.showwarning(
                "输出路径不可用",
                "请检查输出文件路径（不能为空、不能与原版 VBIOS 重名、目录需存在）。",
                parent=self,
            )
            return

        def task():
            return core.patch_vbios(
                self.vbios_in.get().strip(), out, profile=self.vbios_profile.get(), log=self.log
            )

        self.run_task("生成补丁 VBIOS", task, on_done=self._after_patch)

    def _after_patch(self, res: dict) -> None:
        self._last_patch = res
        verified = " · 与参考摘要一致" if res["verified"] else ""
        self.lbl_patch.configure(
            text=f"✔ 已生成：{res['output']}（{res['variant']}，改动 {res['diff']} 字节{verified}）", fg=OK
        )

    def _do_build(self) -> None:
        src = self.src_dir.get().strip()
        if not src:
            messagebox.showwarning(
                "缺少源码目录", "请先选择 cmpunlocker 源码目录（应包含 windows/efi-rust）。", parent=self
            )
            return
        self.lbl_build.configure(text="正在打补丁并构建，编译日志见下方……", fg=MUTED)
        self._save_cfg()

        def task():
            return core.build_efi_from_source(src, log=self.log)

        def done(out_path) -> None:
            self._efi_builtin = None
            self.efi_path.set(str(out_path))
            self._validate_efi_ui(quiet=False)
            self.lbl_build.configure(text=f"✔ 构建成功：{out_path}", fg=OK)
            self._save_cfg()

        self.run_task("打补丁并构建 UEFI 解锁器", task, on_done=done)

    def _do_apply(self) -> None:
        if not self._require_admin():
            return
        vb = self.vbios_out.get().strip()
        if not vb or not Path(vb).is_file():
            messagebox.showwarning(
                "缺少补丁 VBIOS", "请先在“1 · 准备”页生成补丁 VBIOS（第②步），再写入注册表。", parent=self
            )
            self.nb.select(0)
            return
        if not self._confirm_impacts(
            "确认写入注册表覆盖",
            "向 HKLM 显示类键（自动匹配 1F0B / 1F07 / 1F06）写入 vbios 与 16 个 RM 实验键。",
            [
                f"vbios = {Path(vb).name}",
                "16 个 RM 键（含 RMPcieLinkSpeed=0x5、RMDisableOptimalPowerForPadlinkPll=1、"
                "RMI2cValidatedPortMask=0x3FF、RMI2cRevalidateDdcPortWAR=1、RMEnableIMP=0、RmDisableGspLoad=1、EnableMsHybrid=0 等）",
                "删除 RmDisableGsp / RmDisableDisplay / EdidLock 风险键",
            ] + (["DevicesConnected = 0x100（已勾选“强制连接 J5”）"] if self.force_j5.get() else []),
            warnings=["写入前自动 reg export 备份全部候选键；非 1F0B 需带 SUBSYS_88041043 或 CMP 40HX 标识"],
        ):
            return

        def task():
            return core.apply_registry(vb, log=self.log, force_j5=bool(self.force_j5.get()))

        self.run_task("写入注册表覆盖", task, on_done=self._after_apply)

    def _after_apply(self, _res) -> None:
        extra = "（含 DevicesConnected=0x100 强制 J5 连接）" if self.force_j5.get() else ""
        self.lbl_apply.configure(text=f"✔ 已写入注册表覆盖{extra}（下次启动解锁 EFI 后生效）", fg=OK)
        self._refresh_env()

    def _do_rollback(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认回滚注册表",
            "移除本工具写入的 VBIOS 覆盖与实验性 RM 键，恢复原厂设置。",
            [
                "移除 vbios 覆盖与全部实验性 RM 键",
                "恢复 AdapterType=1、EnableMsHybrid=1",
                "若存在写入前导出的备份：一并还原 vbios（原厂镜像）、RMI2cValidatedPortMask 等原始值",
            ],
        ):
            return

        def task():
            return core.rollback_registry(log=self.log)

        self.run_task("回滚注册表", task, on_done=lambda _r: self._after_rollback())

    def _after_rollback(self) -> None:
        self.lbl_apply.configure(text="已回滚注册表（实验键已移除，原始值已按备份还原）", fg=MUTED)
        self._refresh_env()

    def _do_deploy_only(self) -> None:
        if not self._require_admin() or not self._validate_efi_ui():
            if not self.efi_path.get().strip():
                messagebox.showwarning("缺少 EFI", "请先在“1 · 准备”页选择已编译的 cmp40-unlock-full.efi。", parent=self)
                self.nb.select(0)
            return

        def task():
            return core.deploy_efi(self.efi_path.get().strip(), log=self.log)

        self.run_task("部署 EFI 到 ESP", task, on_done=lambda path: None)

    def _do_oneshot(self) -> None:
        if not self._require_admin():
            return
        if not self._validate_efi_ui():
            messagebox.showwarning("缺少 EFI", "请先在“1 · 准备”页选择已编译的 cmp40-unlock-full.efi。", parent=self)
            self.nb.select(0)
            return
        if not self._confirm_impacts(
            "确认一次性试跑",
            "把当前 EFI 部署到 ESP 并设置一次性 BootNext（仅本次重启先运行解锁 EFI）。",
            [
                "复制 EFI 到 \\EFI\\40HX-DIAG\\40HX-DISP.EFI",
                "设置一次性 BootNext（异常时再次重启会自动回到 Windows）",
                "不覆盖 Windows Boot Manager",
            ],
            warnings=["请确认已备份 ESP，并准备核显 / 远程桌面 / 恢复 U 盘"],
        ):
            return

        def task():
            core.deploy_efi(self.efi_path.get().strip(), log=self.log)
            core.arm_oneshot(log=self.log)
            return core.boot_status(log=self.log)

        self.run_task("部署并设置一次性 BootNext", task, on_done=self._after_oneshot)

    def _after_oneshot(self, status_text: str) -> None:
        self._set_boot_text(status_text)
        self.lbl_boot.configure(text="✔ 一次性 BootNext 已生效：重启后先运行解锁 EFI 再进入 Windows。", fg=OK)
        if messagebox.askyesno(
            "即将重启",
            "一次性 BootNext 已设置完成。\n\n重启后先运行解锁 EFI（约数秒），随后进入 Windows。\n"
            "进入系统后可在“3 · 验证”页运行显示状态验证。\n\n"
            "⚠ 重要：一次性 BootNext 只在这一次重启生效！之后再次重启不会运行解锁 EFI，"
            "画面会再次变黑（解锁是易失性的）。确认出图稳定后，请务必点击“设为日常自动解锁”。\n\n"
            "是否现在重启（5 秒后）？",
            parent=self,
        ):
            core.shutdown_restart(5)
            self.log("已发出重启命令（5 秒后重启）。", "warn")

    def _do_install_daily(self) -> None:
        if not self._require_admin():
            return
        if not self._validate_efi_ui():
            messagebox.showwarning("缺少 EFI", "请先在“1 · 准备”页选择已编译的 cmp40-unlock-full.efi。", parent=self)
            self.nb.select(0)
            return
        if not self._confirm_impacts(
            "确认设为日常自动解锁",
            "把解锁 EFI 注册为 BootOrder 第一项（每次开机自动解锁，不写一次性 BootNext）。",
            [
                "把 “40HX Display Unlock Test” 写入 BootOrder 第一位",
                "ESP 原有 Windows 引导项保持不变",
                "仅写 BootOrder，不写 BootNext（避免部分固件重置 BootOrder 导致第二次重启黑屏）",
            ],
            warnings=[
                "仅在“一次性试跑”已验证稳定后再使用",
                "若主板仍重置 BootOrder：进 BIOS Setup 把 “40HX Display Unlock Test” 设为 Boot Option #1",
            ],
        ):
            return

        def task():
            core.deploy_efi(self.efi_path.get().strip(), log=self.log)
            core.install_daily(log=self.log)
            return core.boot_status(log=self.log)

        self.run_task("安装日常自动解锁启动项", task, on_done=self._after_daily)

    def _after_daily(self, status_text: str) -> None:
        self._set_boot_text(status_text)
        self.lbl_boot.configure(text="✔ 已设为日常自动解锁启动项（BootOrder 第一位）。", fg=OK)
        messagebox.showinfo(
            "完成",
            "已设为日常自动解锁启动项（BootOrder 第一位，不使用一次性 BootNext）。\n"
            "之后每次开机都会先运行解锁 EFI，再进入 Windows。\n\n"
            "建议连续重启两次确认每次都能自动解锁出图。\n"
            "若下次开机无画面：点“查看启动项”核对 BootOrder 第一项是否仍是本解锁项 —— "
            "若被主板固件重置回 Windows Boot Manager，请用核显/远程桌面进系统，进主板 BIOS Setup "
            "把“40HX Display Unlock Test”设为 Boot Option #1 保存。",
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

    def _do_verify(self) -> None:
        self.status_var.set("正在运行显示状态验证（只读）…")
        self.log("▶ 运行显示状态验证（只读）", "head")

        def task():
            return core.verify_display(log=self.log)

        self.run_task("显示状态验证", task, on_done=self._after_verify)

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

    def _after_verify(self, text: str) -> None:
        fields = self._parse_verify_fields(text)
        self._set_verify_text(text)
        for key, lbl in self.verify_fields.items():
            val = fields.get(key) or "—"
            color = TEXT if val != "—" else GRAY
            if key == "scanline" and val != "—":
                color = OK
            try:
                lbl.configure(text=val, fg=color)
            except Exception:
                pass
        if fields["found"]:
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
            "RMPcieLinkSpeed = 0x5（全部匹配的 1F0B / 1F07 / 1F06 显示类键）",
            "HiberbootEnabled = 0（关闭快速启动）· 关闭 PCIe ASPM（交流/直流=0）",
            "电源计划：" + (
                "切换为“高性能”（已勾选）" if power_plan else "保持当前不变（未勾选，默认）"
            ),
            "ESP 策略：GEN3.CFG=1 · REBAR.CFG=" + ("1（实验性）" if rebar else "0")
            + " · DEVID.CFG=" + ("1（2070 / 2060S 模式）" if devid else "0（原生 1F0B）"),
            (
                f"部署 40HXInstaller.exe（{self._installer_desc()}）并注册 SYSTEM 登录任务 “40HX PCIe Gen3 Bring-up”"
                if have_installer
                else "未找到 40HXInstaller.exe：不注册 Gen3 登录任务"
            ),
            "安装/更新 LinkSpeed 登录守护任务 “40HX RMPcieLinkSpeed Guard”（可在还原时移除）",
        ]
        warns: list[str] = []
        if devid:
            info = self._efi_info
            if info is not None and not info.get("devid_capable"):
                warns.append(
                    f"当前 EFI（{info.get('variant')}）不含 DEVID；勾选 2070 / 2060S 模式不会生效，请改用内置 v3.1.5 全功能版"
                )
            warns.append(
                "DEVID 模式重启后设备变为 1F07 / 1F06：需安装官方未修改驱动 621.40 / 621.47；未装好前不要反复重启"
            )
        if rebar:
            warns.append("实验性 ReBAR：主板固件不接受时可能无法启动 / 黑屏，请确保能从固件启动菜单选回 Windows")
        warns.append("首次应用前自动保存原始状态备份，可用“按备份还原”恢复")
        if not self._confirm_impacts(
            "确认应用 Gen3 优化",
            "写入 Gen3 相关注册表 / ESP 策略并回读校验（约 6 项）。",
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
                log=self.log,
            )

        self.run_task("应用 Gen3 优化", task, on_done=self._after_gen3_apply)

    def _do_power_plan_only(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认仅切换高性能电源计划",
            "只把当前 Windows 电源计划切换为“高性能”并回读校验。",
            ["切换当前电源计划为高性能"],
            warnings=["不修改 Gen3（RMPcieLinkSpeed / GEN3.CFG / 登录任务）、快速启动或 PCIe ASPM"],
        ):
            return

        def task():
            return core.apply_power_plan_high_perf(log=self.log)

        def done(res: dict) -> None:
            self.lbl_gen3.configure(
                text="✔ 已单独切换电源计划为“高性能”（Gen3 / 快速启动 / ASPM 未改动）", fg=OK
            )
            self._refresh_env()

        self.run_task("仅切换高性能电源计划", task, on_done=done)

    def _after_gen3_apply(self, res: dict) -> None:
        task_info = res.get("task")
        if res.get("task_missing"):
            task_txt = "未注册 Gen3 登录任务（未找到可用 40HXInstaller.exe）"
            fg = AMBER
        else:
            mode = core.gen3_task_mode(task_info) if task_info else "official"
            task_txt = f"Gen3 登录任务已注册（{self._task_mode_text(mode)}）"
            fg = OK
        dstate = res.get("devid_state") or "unknown"
        self._devid_state = dstate
        guard_info = res.get("guard")
        guard_err = res.get("guard_error")
        if guard_info is not None:
            guard_txt = "LinkSpeed 登录守护已安装"
        elif guard_err:
            guard_txt = f"LinkSpeed 登录守护安装失败（{guard_err}）"
            fg = AMBER
        else:
            guard_txt = "LinkSpeed 登录守护未安装"
        msg = (
            "✔ 已应用并回读通过：RMPcieLinkSpeed=0x5 · GEN3.CFG=1 · REBAR.CFG="
            + ("1" if res.get("enable_rebar") else "0")
            + " · DEVID.CFG=" + DEVID_STATE_LABELS.get(dstate, dstate)
            + (" · 高性能电源" if res.get("apply_power_plan") else " · 电源计划未改动")
            + " · 快速启动关闭 · ASPM 关闭；" + task_txt + "；" + guard_txt
        )
        if not res.get("task_missing") and not (guard_err or guard_info is None):
            fg = OK
        self._refresh_devid_hint()
        self.lbl_gen3.configure(text=msg, fg=fg)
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
        if rep["ok"]:
            scheme_txt = (
                "高性能电源"
                if rep.get("scheme") == core.HIGH_PERF_GUID
                else "电源计划未切换（可选）"
            )
            self.lbl_gen3.configure(
                text="✔ Gen3/模式环境正常：RMPcieLinkSpeed=0x5 · " + scheme_txt + " · 快速启动关闭 · ASPM 关闭 · "
                "Gen3 登录任务（" + self._task_mode_text(rep.get("task_mode")) + "）正常 · ESP 策略文件正常（DEVID.CFG="
                + DEVID_STATE_LABELS.get(self._devid_state, self._devid_state) + "）· LinkSpeed 登录守护已安装"
                + note_txt,
                fg=OK,
            )
        else:
            self.lbl_gen3.configure(
                text=f"✘ 发现 {len(rep['issues'])} 项待处理：" + "；".join(rep["issues"]) + note_txt, fg=AMBER
            )
        self._refresh_env()

    def _do_gen3_restore(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认还原 Gen3/电源设置",
            "按首次应用前的备份还原 Gen3 相关设置。",
            [
                "RMPcieLinkSpeed（全部 CMP 候选键）",
                "HiberbootEnabled（快速启动）· 电源计划 · PCIe ASPM",
                "ESP 策略文件 GEN3.CFG / REBAR.CFG / DEVID.CFG",
                "移除 “40HX RMPcieLinkSpeed Guard” 登录守护任务",
            ],
            warnings=["不会删除官方 Gen3 登录任务与固定运行组件"],
        ):
            return

        def task():
            return core.restore_gen3_settings(log=self.log)

        def done(res: dict) -> None:
            if res.get("restored"):
                self._devid_state = None
                self._refresh_devid_hint()
                self.lbl_gen3.configure(
                    text="✔ 已按备份还原 Gen3/电源/模式设置（RMPcieLinkSpeed 全部候选键、快速启动、电源/ASPM、"
                    "ESP 策略文件含 DEVID.CFG），已移除 LinkSpeed 登录守护",
                    fg=OK,
                )
            else:
                self.lbl_gen3.configure(text="未找到 Gen3/电源环境备份，无需还原。", fg=MUTED)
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
                "只写入 ESP 的 \\EFI\\40HX\\DEVID.CFG = 1（2070 / 2060 SUPER 模式）。",
                [
                    "重启后设备 ID 变为 1F07（36 SM → RTX 2070）或 1F06（34 SM → RTX 2060 SUPER）",
                    "需要 v3.1.5 全功能版 EFI 与官方未修改驱动（621.40 / 621.47）",
                ],
                warnings=["不修改 GEN3 / REBAR / 注册表；驱动未匹配时请在设备管理器重新安装驱动或扫描硬件改动"],
            )
        else:
            confirmed = self._confirm_impacts(
                "确认关闭 DEVID 模式",
                "只写入 ESP 的 \\EFI\\40HX\\DEVID.CFG = 0（恢复原生 1F0B）。",
                ["重启并运行解锁 EFI 后设备恢复原生 1F0B"],
                warnings=["需使用对应 1F0B 的驱动配置；不修改 GEN3 / REBAR / 注册表"],
            )
        if not confirmed:
            return

        def task():
            return core.set_devid_swap(enabled, log=self.log)

        def done(res: dict) -> None:
            self._devid_state = res.get("state", "unknown")
            self._refresh_devid_hint()
            self.lbl_gen3.configure(
                text=f"✔ 已写入 \\EFI\\40HX\\DEVID.CFG：{'1（2070 / 2060 SUPER 模式）' if enabled else '0（保持原生 1F0B）'}"
                f"，回读状态 {self._devid_state}；重启后生效。",
                fg=OK,
            )

        self.run_task("切换 DEVID 模式", task, on_done=done)

    def _do_recover_native(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认恢复原生 1F0B",
            "只写 ESP 策略文件（不写注册表、不依赖显卡驱动，nvlddmkm 未运行时也能执行）。",
            [
                "GEN3.CFG = 1（保留 Gen3 解锁）",
                "REBAR.CFG = 0（关闭实验性 ReBAR）",
                "DEVID.CFG = 0（关闭 2070 / 2060 SUPER 模式，恢复原生 1F0B）",
            ],
            warnings=["用于开启 2070 模式后“不认卡”（错误 28）或黑屏；写入后重启，解锁 EFI 会按原生 1F0B 启动，原驱动重新接管显卡"],
        ):
            return

        def task():
            return core.recover_native_mode(log=self.log)

        def done(res: dict) -> None:
            self.devid_swap.set(False)
            self.enable_rebar.set(False)
            self._save_cfg()
            self._devid_state = res.get("devid_cfg", "disabled")
            self._refresh_devid_hint()
            self.lbl_gen3.configure(
                text="✔ 已写入原生 1F0B 策略：GEN3.CFG=1 · REBAR.CFG=0 · DEVID.CFG=0；"
                "请重启使设备恢复 1F0B（重启后先跑解锁 EFI，再由 1F0B 驱动重新接管显卡）",
                fg=OK,
            )
            self._refresh_env()
            if messagebox.askyesno(
                "即将重启",
                "已写入恢复原生 1F0B 的 ESP 策略（DEVID.CFG=0、REBAR.CFG=0、GEN3.CFG=1）。\n\n"
                "重启后解锁 EFI 按原生 1F0B 启动，Windows 用 1F0B 驱动重新识别显卡；"
                "进入桌面后请等约 15 秒让 Gen3 登录任务完成重训。\n\n是否现在重启（5 秒后）？",
                parent=self,
            ):
                core.shutdown_restart(5)
                self.log("已发出重启命令（5 秒后重启）。", "warn")

        self.run_task("一键恢复原生 1F0B", task, on_done=done)

    def _do_gen3_retry_install(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认安装 Gen3 自动重试",
            "把 “40HX PCIe Gen3 Bring-up” 登录任务的动作改为自动重试脚本。",
            [
                "动作改为 powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden "
                "-File C:\\ProgramData\\CMP40HX-Unlock\\Agent\\gen3_retry_run.ps1",
                "登录后每 ~5 秒运行 40HXInstaller.exe -gen3 -silent，最多 20 分钟，检测到 Gen3 即停",
                "保留原触发器与 SYSTEM 账户；日志 C:\\ProgramData\\CMP40HX-Unlock\\logs\\gen3_retry.log",
            ],
            warnings=["要求任务已存在，且固定目录 Agent\\40HXInstaller.exe 已就位"],
        ):
            return

        def task():
            return core.install_gen3_retry(log=self.log)

        self.run_task("安装 Gen3 自动重试", task, on_done=self._after_gen3_retry_install)

    def _after_gen3_retry_install(self, info: dict) -> None:
        self.lbl_gen3.configure(
            text="✔ Gen3 登录任务已切换为自动重试模式（每 ~5 秒，最多 20 分钟，检测到 Gen3 即停；"
            "日志 C:\\ProgramData\\CMP40HX-Unlock\\logs\\gen3_retry.log）",
            fg=OK,
        )
        self._refresh_env()

    def _do_gen3_retry_restore(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认还原 Gen3 任务动作",
            "把 Gen3 登录任务动作还原为官方形式。",
            ["动作还原为 40HXInstaller.exe -gen3 -silent，并移除自动重试包装"],
        ):
            return

        def task():
            return core.restore_gen3_retry(log=self.log)

        self.run_task("还原 Gen3 任务动作", task, on_done=self._after_gen3_retry_restore)

    def _after_gen3_retry_restore(self, _info: dict) -> None:
        self.lbl_gen3.configure(text="✔ Gen3 登录任务已还原为官方动作（40HXInstaller.exe -gen3 -silent）。", fg=OK)
        self._refresh_env()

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
                "已开启并出现不认卡：到“2 · 写入并试跑”页 ⑥ 常用调优区点“恢复原生 1F0B”后重启",
            ],
            default_yes=False,
        )

    def _one_click(self) -> None:
        if not self._require_admin():
            return
        if not self._validate_vbios_ui():
            messagebox.showwarning("缺少有效 VBIOS", "请先在“1 · 准备”页选择有效的原始 VBIOS。", parent=self)
            self.nb.select(0)
            return
        if not self._validate_efi_ui():
            messagebox.showwarning("缺少有效 EFI", "请先在“1 · 准备”页选择已编译的 cmp40-unlock-full.efi。", parent=self)
            self.nb.select(0)
            return
        out = self.vbios_out.get().strip()
        if not out:
            self._update_out_path()
            out = self.vbios_out.get().strip()
        if not self._validate_vbios_out_ui(quiet=False):
            messagebox.showwarning(
                "输出路径不可用",
                "请检查输出文件路径（不能为空、不能与原版 VBIOS 重名、目录需存在）。",
                parent=self,
            )
            self.nb.select(0)
            return
        efi = self.efi_path.get().strip()
        persist = bool(self.persist_unlock.get())
        do_gen3 = bool(self.gen3_in_oneclick.get())
        do_power_plan = bool(self.apply_power_plan.get())
        devid = bool(self.devid_swap.get())
        installer = self.installer_exe.get().strip()
        if do_gen3 and installer and not Path(installer).is_file():
            messagebox.showwarning(
                "找不到官方安装器",
                f"“官方 40HXInstaller.exe（可选）”指定的文件不存在：\n{installer}\n请重新选择、清空该栏或取消勾选“同时应用 Gen3 优化”。",
                parent=self,
            )
            return
        if do_gen3 and devid and not self._confirm_devid_driver():
            return
        have_installer = bool(installer) or core.bundled_installer_path() is not None
        efi_info = self._efi_info
        impacts = [
            f"生成补丁 VBIOS（{self.vbios_profile.get().upper()}）：{Path(out).name}",
            "备份并写入注册表覆盖（HKLM，自动匹配 1F0B / 1F07 / 1F06）"
            + ("，含 DevicesConnected=0x100（强制 J5）" if self.force_j5.get() else ""),
            "部署 EFI 到 ESP：\\EFI\\40HX-DIAG\\40HX-DISP.EFI",
            (
                "写入 BootOrder 永久解锁（排第一，每次开机自动解锁，不写一次性 BootNext）"
                if persist
                else "仅设置一次性 BootNext（只对本次重启生效，之后重启不会运行解锁 EFI）"
            ),
        ]
        if do_gen3:
            impacts.append(
                "应用 Gen3 优化：RMPcieLinkSpeed=0x5、GEN3.CFG=1、REBAR.CFG="
                + ("1" if self.enable_rebar.get() else "0")
                + "、DEVID.CFG=" + ("1（2070 / 2060S 模式）" if devid else "0（原生 1F0B）")
                + "、关快速启动与 PCIe ASPM"
                + (
                    f"；通过 40HXInstaller.exe（{self._installer_desc()}）注册 Gen3 登录任务"
                    if have_installer
                    else "（未找到 40HXInstaller.exe，不注册 Gen3 登录任务）"
                )
                + "；安装/更新 LinkSpeed 登录守护任务"
            )
        else:
            impacts.append("未勾选 Gen3 优化：跳过该步（不改 DEVID.CFG）")
        if do_power_plan:
            impacts.append(
                "切换高性能电源计划" + ("（随 Gen3 一起）" if do_gen3 else "（仅切换电源计划，不改 Gen3 / 快速启动 / ASPM）")
            )
        else:
            impacts.append("未勾选切换高性能电源计划：保持当前电源计划不变")
        confirms: list[str] = []
        if not persist:
            confirms.append("你取消了“永久解锁”：一次性 BootNext 仅本次有效，出图后请及时点“设为日常解锁”")
        if do_gen3 and devid and efi_info is not None and not efi_info.get("devid_capable"):
            confirms.append(
                f"当前 EFI 为 {efi_info.get('variant')}，不含 DEVID 切换；勾选 2070 / 2060S 模式不会生效，请改用内置 v3.1.5 全功能版"
            )
        if do_gen3 and devid:
            confirms.append("开启 DEVID 后重启设备变为 1F07 / 1F06，需安装官方未修改驱动 621.40 / 621.47")
        confirms.append("请确认已备份 ESP，并有核显 / 远程桌面 / Windows 恢复 U 盘")
        if not self._confirm_impacts("确认一键执行", "依次执行以下步骤：", impacts, warnings=confirms):
            return
        self._oneclick_persist = persist
        self._oneclick_gen3 = do_gen3
        self._oneclick_power_plan = do_power_plan
        self._oneclick_rebar = bool(self.enable_rebar.get())
        self._oneclick_devid = devid
        self._oneclick_installer = installer or None
        rebar_now = bool(self.enable_rebar.get())

        def task():
            res = core.patch_vbios(
                self.vbios_in.get().strip(), out, profile=self.vbios_profile.get(), log=self.log
            )
            core.apply_registry(res["output"], log=self.log, force_j5=bool(self.force_j5.get()))
            core.deploy_efi(efi, log=self.log)
            if persist:
                core.install_daily(log=self.log)
            else:
                core.arm_oneshot(log=self.log)
            if do_gen3:
                try:
                    gres = core.apply_gen3_environment(
                        enable_rebar=rebar_now,
                        include_esp=True,
                        installer_exe=installer or None,
                        devid_swap=devid,
                        apply_power_plan=do_power_plan,
                        log=self.log,
                    )
                    res["_gen3"] = gres
                except Exception as exc:
                    res["_gen3_error"] = f"{type(exc).__name__}: {exc}"
                    self.log(f"Gen3 优化未完成（不影响显示解锁）：{res['_gen3_error']}", "err")
            elif do_power_plan:
                try:
                    res["_power_plan"] = core.apply_power_plan_high_perf(log=self.log)
                except Exception as exc:
                    res["_power_plan_error"] = f"{type(exc).__name__}: {exc}"
                    self.log(f"电源计划切换未完成（不影响显示解锁）：{res['_power_plan_error']}", "err")
            return res

        extra = (" → Gen3" if do_gen3 else "") + (" → 高性能电源" if do_power_plan else "")
        label = "一键执行（补丁 → 注册表 → 部署 → 永久解锁" + (extra + "/模式" if do_gen3 else extra) + "）" if persist else "一键执行（补丁 → 注册表 → 部署 → BootNext" + (extra + "/模式" if do_gen3 else extra) + "）"
        self.run_task(label, task, on_done=self._after_one_click)

    def _after_one_click(self, res: dict) -> None:
        self._last_patch = res
        persist = getattr(self, "_oneclick_persist", True)
        self.lbl_patch.configure(text=f"✔ 已生成：{res['output']}（{res['variant']}）", fg=OK)
        self.lbl_apply.configure(
            text="✔ 已写入注册表覆盖" + ("（含 DevicesConnected=0x100 强制 J5 连接）" if self.force_j5.get() else ""),
            fg=OK,
        )
        if persist:
            self.lbl_boot.configure(text="✔ 已设为日常自动解锁（永久解锁，BootOrder 第一位）", fg=OK)
            body = (
                "一键流程全部完成：补丁已生成、注册表已写入、EFI 已部署，并已写入 BootOrder 永久解锁。\n\n"
                "重启后先运行解锁 EFI（约数秒），随后进入 Windows；以后每次开机都会自动先解锁，"
                "不会再出现“重启一次就不亮”。\n\n"
                "提示：若主板固件仍把 BootOrder 重置回 Windows，请进 BIOS Setup 把 "
                "“40HX Display Unlock Test” 设为第一启动项（详见使用说明 Q13）。\n\n是否现在重启（5 秒后）？"
            )
        else:
            self.lbl_boot.configure(text="✔ 一次性 BootNext 已生效（仅本次重启）", fg=OK)
            body = (
                "一键流程全部完成：补丁已生成、注册表已写入、EFI 已部署、一次性 BootNext 已设置。\n\n"
                "重启后先运行解锁 EFI（约数秒），随后进入 Windows。\n\n"
                "⚠ 重要：你取消了“永久解锁”，一次性 BootNext 只在这一次重启生效！之后再次重启不会运行解锁 EFI，"
                "画面会再次变黑（解锁是易失性的）。进入系统确认出图稳定后，请务必点击"
                "“设为日常自动解锁”，否则无法承受下一次重启。\n\n是否现在重启（5 秒后）？"
            )
        power_res = res.get("_power_plan")
        power_err = res.get("_power_plan_error")
        gen3_res = res.get("_gen3")
        gen3_err = res.get("_gen3_error")
        if gen3_res is not None:
            dstate = gen3_res.get("devid_state") or "unknown"
            self._devid_state = dstate
            devid_txt = DEVID_STATE_LABELS.get(dstate, dstate)
            task_info = gen3_res.get("task")
            task_mode = core.gen3_task_mode(task_info) if task_info else "official"
            guard_res = gen3_res.get("guard")
            guard_err = gen3_res.get("guard_error")
            if guard_res is not None:
                guard_txt = "；LinkSpeed 登录守护已安装"
                guard_tail = "LinkSpeed 登录守护任务已安装（每次登录 5 秒后把缺失或被重置的 RMPcieLinkSpeed 写回 5）。\n"
            elif guard_err:
                guard_txt = f"；⚠ LinkSpeed 登录守护安装失败（{guard_err}）"
                guard_tail = f"⚠ LinkSpeed 登录守护未能安装：{guard_err}\n"
            else:
                guard_txt = "；LinkSpeed 登录守护未安装"
                guard_tail = ""
            pp_txt = "高性能电源" if gen3_res.get("apply_power_plan") else "电源计划未改动"
            gmsg = (
                "✔ Gen3/模式优化已应用并回读通过：RMPcieLinkSpeed=0x5 · GEN3.CFG=1 · REBAR.CFG="
                + ("1" if gen3_res.get("enable_rebar") else "0")
                + " · DEVID.CFG=" + devid_txt
                + " · " + pp_txt + " · 快速启动关闭 · ASPM 关闭"
                + guard_txt
            )
            if gen3_res.get("task_missing"):
                gmsg += "；⚠ 未注册 Gen3 登录任务（未提供官方 40HXInstaller.exe）"
                self.lbl_gen3.configure(text=gmsg, fg=AMBER)
                gen3_tail = (
                    "Gen3/模式优化已应用：RMPcieLinkSpeed=0x5、GEN3.CFG=1、REBAR.CFG="
                    + ("1" if gen3_res.get("enable_rebar") else "0")
                    + "、DEVID.CFG=" + devid_txt + "、" + pp_txt + "、快速启动关闭、ASPM 关闭。\n"
                    + guard_tail
                    + "⚠ 未注册 Gen3 登录任务（未指定官方 40HXInstaller.exe）；仅写 RMPcieLinkSpeed 不会在每次重启后"
                    "自动重训到 Gen3（重启后仍可能停在 Gen1/Gen2），如需重启后自动恢复 Gen3，"
                    "请在“2 · 写入并试跑”页 ⑥ 指定官方安装器后重新应用。"
                )
            else:
                mode_txt = "自动重试模式" if task_mode == "retry" else "官方 -gen3 模式"
                self.lbl_gen3.configure(text=gmsg + f"；Gen3 登录任务已注册（{mode_txt}）", fg=OK)
                gen3_tail = (
                    "Gen3/模式优化已应用：RMPcieLinkSpeed=0x5、GEN3.CFG=1、REBAR.CFG="
                    + ("1" if gen3_res.get("enable_rebar") else "0")
                    + "、DEVID.CFG=" + devid_txt + "、" + pp_txt + "、快速启动关闭、ASPM 关闭；Gen3 登录任务已注册（"
                    + mode_txt + "）。\n"
                    + guard_tail
                    + (
                        "2070 / 2060 SUPER 模式已写入 DEVID.CFG：重启并选解锁项后设备变为 1F07 / 1F06，"
                        "请安装官方未修改驱动（621.40 / 621.47）；当前 EFI 必须为 v3.1.5 全功能版。\n"
                        if gen3_res.get("devid_swap")
                        else ""
                    )
                    + "Gen3 修改的原始状态已备份，可在 ⑥ 或“回滚全部改动”中还原。"
                )
        elif gen3_err:
            self.lbl_gen3.configure(text=f"✘ Gen3 优化未完成（不影响显示解锁）：{gen3_err}", fg=AMBER)
            gen3_tail = (
                f"⚠ Gen3 优化未能完成（不影响上面的显示解锁结果）：\n{gen3_err}\n"
                "可稍后在“2 · 写入并试跑”页 ⑥ 单独点击“应用 Gen3 优化”重试。"
            )
        elif power_res is not None:
            self.lbl_gen3.configure(
                text="✔ 已单独切换电源计划为“高性能”（未勾选 Gen3：Gen3 / 快速启动 / ASPM 均未改动）", fg=OK
            )
            gen3_tail = "本次未勾选“同时应用 Gen3 优化”，仅把电源计划切换为“高性能”（未改 Gen3 / 快速启动 / ASPM）。"
        elif power_err:
            self.lbl_gen3.configure(text=f"✘ 电源计划切换未完成（不影响显示解锁）：{power_err}", fg=AMBER)
            gen3_tail = f"⚠ 电源计划未能切换为高性能（不影响上面的显示解锁结果）：\n{power_err}"
        else:
            self.lbl_gen3.configure(
                text="本次未勾选“同时应用 Gen3 优化”：Gen3 未修改，电源计划也未改动。", fg=MUTED
            )
            gen3_tail = "本次未勾选“同时应用 Gen3 优化”，Gen3 与电源计划均未改动。"
        self._refresh_devid_hint()
        body = body.replace(
            "是否现在重启（5 秒后）？",
            "⚠ 若重启后不亮：接口锈死、氧化、积灰不干净或线材接触不良都可能导致无显示，"
            "请先断电清理接口 / 换线排查，不一定是解锁失败。\n\n"
            + gen3_tail + "\n\n是否现在重启（5 秒后）？",
        )
        self._refresh_env()
        if messagebox.askyesno("即将重启", body, parent=self):
            core.shutdown_restart(5)
            self.log("已发出重启命令（5 秒后重启）。", "warn")

    def _rollback_all(self) -> None:
        if not self._require_admin():
            return
        if not self._confirm_impacts(
            "确认回滚全部改动",
            "将回滚全部解锁与调优改动，系统恢复为未解锁状态（下次开机不再自动运行解锁 EFI）。",
            [
                "回滚注册表：移除实验键，并按写入前备份还原原始 vbios / RMI2cValidatedPortMask 等值",
                "清除一次性 BootNext（若不存在则跳过）",
                "移除日常自动解锁启动项（从 BootOrder 去掉 “40HX Display Unlock Test” 并删除该 Boot 项，不动 Windows Boot Manager）",
                "删除 ESP 上的 \\EFI\\40HX-DIAG 目录（解锁 EFI；保留 \\EFI\\40HX\\LOGS 日志）",
                "若曾应用 Gen3 / 电源 / 模式优化：按首次备份还原 RMPcieLinkSpeed（全部 CMP 候选键）、快速启动、电源计划与 ASPM、"
                "ESP 策略文件（GEN3.CFG / REBAR.CFG / DEVID.CFG），并移除 “40HX RMPcieLinkSpeed Guard” 登录守护任务"
                "（保留官方 Gen3 登录任务与固定运行组件）",
            ],
            default_yes=False,
        ):
            return

        def task():
            core.rollback_registry(log=self.log)
            core.cancel_next(log=self.log)
            core.remove_daily(log=self.log)
            core.remove_deployed_efi(log=self.log)
            try:
                core.restore_gen3_settings(log=self.log)
            except Exception as exc:
                self.log(f"还原 Gen3/电源设置失败（其余回滚已完成）：{exc}", "warn")
            return True

        self.run_task("回滚全部改动", task, on_done=lambda _r: self._after_rollback_all())

    def _after_rollback_all(self) -> None:
        self.lbl_apply.configure(text="已回滚注册表（原始值按备份还原）", fg=MUTED)
        self.lbl_boot.configure(text="已清除 BootNext、移除日常解锁启动项并删除 ESP 上的 \\EFI\\40HX-DIAG", fg=MUTED)
        self.lbl_gen3.configure(text="已按备份还原 Gen3/电源/模式设置并移除 LinkSpeed 登录守护（若曾应用；官方 Gen3 登录任务保留）", fg=MUTED)
        self._devid_state = None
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
            text=f"CMP40HX 显示输出解锁工具 · v{core.APP_VERSION} · 操作前请完整阅读",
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
    app = App()
    app.mainloop()
