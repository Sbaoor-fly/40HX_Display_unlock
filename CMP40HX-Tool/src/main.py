"""CMP40HX 显示解锁一键工具 —— 入口（GUI + 自检模式）。"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import struct
import sys
import tempfile
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent))


def _write_report(lines: list[str], out_path: str | None) -> None:
    text = "\n".join(lines)
    if out_path:
        try:
            Path(out_path).write_text(text + "\n", encoding="utf-8")
        except Exception:
            pass
    if sys.stdout is not None:
        try:
            print(text)
        except Exception:
            pass


def run_selftest(out_path: str | None = None) -> int:
    import core

    lines: list[str] = []
    ok = True

    def chk(name: str, fn) -> None:
        nonlocal ok
        try:
            r = fn()
            lines.append(f"PASS  {name}" + (f"  ->  {r}" if r is not None else ""))
        except Exception as exc:
            ok = False
            lines.append(f"FAIL  {name}  ->  {type(exc).__name__}: {exc}")

    def t_assets():
        v = core.vendor_dir()
        need = [
            "patch_vbios.py",
            "apply_registry_overrides.ps1",
            "rollback_registry_overrides.ps1",
            "verify_display_state.py",
            "uefi_boot_helper.py",
            "register_gen3_task.ps1",
            "gen3_retry_run.ps1",
            "gen3_retry_install.ps1",
            "linkspeed_guard_run.ps1",
            "linkspeed_guard_install.ps1",
            "cmpunlocker-v3.0.0-pdisp-7gate.patch",
            "cmpunlocker-v3.1.0-0001-asset-staging.patch",
            "cmpunlocker-v3.1.0-0002-silent-console.patch",
            "cmpunlocker-v3.1.0-0003-display-7gate.patch",
            "cmpunlocker-v3.1.5-display-swapfix.patch",
            "efi/40HXUNLK-v3.1.5-allinone-silent-display.efi",
            "efi/40HXUNLK-v3.1.0-silent-display.efi",
            "efi/40HXUNLK-v3.0.0-7gate-display.efi",
            "40HXInstaller-v3.1.5.exe",
        ]
        missing = [n for n in need if not (v / n).is_file()]
        if missing:
            raise AssertionError(f"missing vendor files: {missing}")
        if not core.resource_path("assets/使用说明.txt").is_file():
            raise AssertionError("missing assets/使用说明.txt")
        if any(core.bundled_efi_path(k) is None for k in ("allinone", "v310", "v300")):
            raise AssertionError("bundled EFI missing or SHA256 mismatch")
        if core.bundled_efi_path("v315") is not None:
            raise AssertionError("upstream integrated EFI should not be bundled")
        if core.bundled_installer_path() is None:
            raise AssertionError("bundled 40HXInstaller v3.1.5 missing or SHA256 mismatch")
        return (
            f"{len(need)} vendor files + usage txt present; bundled EFI hashes OK (allinone/v310/v300); "
            "bundled 40HXInstaller v3.1.5 hash OK"
        )

    def t_icon():
        ico = core.resource_path("assets/icon.ico")
        png = core.resource_path("assets/icon.png")
        if not ico.is_file() or not png.is_file():
            raise AssertionError("missing assets/icon.ico or assets/icon.png")
        raw = ico.read_bytes()
        if len(raw) < 6 or raw[0:4] != b"\x00\x00\x01\x00":
            raise AssertionError("icon.ico is not a valid ICO file")
        count = struct.unpack_from("<H", raw, 4)[0]
        dims = sorted({raw[6 + i * 16] or 256 for i in range(count)})
        if 16 not in dims or 256 not in dims:
            raise AssertionError(f"icon.ico missing small/large frames: {dims}")
        return f"icon.ico {len(raw)}B frames={dims}, icon.png {png.stat().st_size}B"

    def t_imports():
        a = core._vendor_module("patch_vbios")
        core._vendor_module("uefi_boot_helper")
        core._vendor_module("verify_display_state")
        if not hasattr(a, "patch_vbios"):
            raise AssertionError("patch_vbios() missing")
        if not hasattr(a, "EXPECTED_V19_SHA256") or not hasattr(a, "EXPECTED_V17_SHA256"):
            raise AssertionError("profile SHA256 constants missing")
        for prof in ("v19", "v17", "v16"):
            if prof not in core.VBIOS_PROFILES:
                raise AssertionError(f"profile {prof} missing in core.VBIOS_PROFILES")
        try:
            core.patch_vbios("nonexistent.bin", "out.bin", profile="v99")
        except ValueError as exc:
            if "档位" not in str(exc) and "profile" not in str(exc).lower():
                raise AssertionError(f"unexpected invalid-profile error: {exc}")
        else:
            raise AssertionError("invalid profile should be rejected")
        return "vendor modules import OK (v19/v17/v16 profiles)"

    def t_ps_task_action_variable():
        """计划任务脚本里的局部变量不能与 param() 同名（PowerShell 不区分大小写）。

        `linkspeed_guard_install.ps1` 曾用 `$action = New-ScheduledTaskAction ...`，
        与参数 `[ValidateSet(...)][string]$Action` 冲突，导致登录守护始终注册失败。
        对现有计划任务脚本做静态防回归，同时校验相关脚本能被 PowerShell 解析。
        """
        v = core.vendor_dir()
        scripts = ("linkspeed_guard_install.ps1", "register_gen3_task.ps1", "gen3_retry_install.ps1")
        for name in scripts:
            text = (v / name).read_text(encoding="utf-8")
            m = re.search(r"(?is)\bparam\s*\((.*?)\)", text)
            params = {x.casefold() for x in re.findall(r"\$([A-Za-z_]\w*)", m.group(1))} if m else set()
            for lm in re.finditer(r"(?im)^\s*\$([A-Za-z_]\w*)\s*=\s*New-ScheduledTaskAction\b", text):
                if lm.group(1).casefold() in params:
                    raise AssertionError(f"{name}: local ${lm.group(1)} shadows param ${lm.group(1)}")
        guard = (v / "linkspeed_guard_install.ps1").read_text(encoding="utf-8")
        if "$taskAction = New-ScheduledTaskAction" not in guard or "-Action $taskAction" not in guard:
            raise AssertionError("linkspeed_guard_install.ps1: task action assignment/use not fixed")
        return f"{len(scripts)} scheduled-task scripts: no param/local variable shadowing"

    def _fake_vbios(path: Path) -> None:
        buf = bytearray(core.EXPECTED_VBIOS_LEN)
        buf[0:2] = b"\x55\xaa"
        struct.pack_into("<H", buf, 0x18, 0x40)
        buf[0x40:0x44] = b"PCIR"
        struct.pack_into("<HH", buf, 0x44, core.TARGET_VID, core.TARGET_DID)
        # 让 5 个 ROM 分段的 sum8 都归零，模拟结构自洽的裸镜像
        for _name, s, e in core.ROM_SEGMENTS:
            buf[e - 1] = (256 - (sum(buf[s : e - 1]) & 0xFF)) & 0xFF
        path.write_bytes(buf)

    def t_bad_vbios():
        p = Path(tempfile.gettempdir()) / "cmp40hx_selftest_bad.bin"
        p.write_bytes(b"\x00" * 2048)
        try:
            core.validate_vbios_file(p)
        except ValueError:
            return "invalid VBIOS rejected"
        finally:
            p.unlink(missing_ok=True)
        raise AssertionError("invalid VBIOS should be rejected")

    def t_good_vbios_and_patch_reject():
        d = Path(tempfile.mkdtemp(prefix="cmp40hx-st-"))
        try:
            src = d / "stock.bin"
            out = d / "out.bin"
            _fake_vbios(src)
            res = core.validate_vbios_file(src)
            assert res["size"] == core.EXPECTED_VBIOS_LEN and res["exact_stock"] is False
            try:
                core.patch_vbios(src, out)
            except ValueError as exc:
                assert "拒绝" in str(exc) or "补丁" in str(exc)
                return "header validation OK; mismatched layout rejected safely"
            raise AssertionError("mismatched VBIOS should be rejected by patch")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def t_efi_validation():
        def _fake_efi(markers: bool = False, machine: int = 0x8664, subsys: int = 10) -> bytes:
            buf = bytearray(9002)
            buf[0:2] = b"MZ"
            struct.pack_into("<I", buf, 0x3C, 0x40)
            buf[0x40:0x44] = b"PE\x00\x00"
            struct.pack_into("<H", buf, 0x44, machine)
            opt = 0x40 + 24
            struct.pack_into("<H", buf, opt, 0x20B)
            struct.pack_into("<H", buf, opt + 68, subsys)
            if markers:
                blob = (
                    core.EFI_POLICY_MARKERS[0] + b"\x00"
                    + core.EFI_POLICY_MARKERS[1] + b"\x00"
                    + core.ESP_GEN3_CFG.encode("utf-16le") + b"\x00\x00"
                    + core.ESP_REBAR_CFG.encode("utf-16le") + b"\x00\x00"
                )
                buf[0x200 : 0x200 + len(blob)] = blob
            return bytes(buf)

        d = Path(tempfile.mkdtemp(prefix="cmp40hx-st-"))
        try:
            good = d / "cmp40-unlock-full.efi"
            good.write_bytes(_fake_efi(markers=True))
            res = core.validate_efi_file(good)
            assert res["size"] == 9002
            assert res["policy_markers"] is True
            assert all(res["policy"].values())
            zero = d / "cmp40-unlock-zero.efi"
            zero.write_bytes(_fake_efi())
            arm = d / "arm64.efi"
            arm.write_bytes(_fake_efi(machine=0xAA64))
            nonapp = d / "console.efi"
            nonapp.write_bytes(_fake_efi(subsys=3))
            no_pe = d / "notpe.efi"
            no_pe.write_bytes(b"MZ" + b"\x00" * 9000)
            for bad in (zero, arm, nonapp, no_pe):
                try:
                    core.validate_efi_file(bad)
                except ValueError:
                    continue
                raise AssertionError(f"{bad.name} should be rejected")
            b310 = core.bundled_efi_path("v310")
            if b310 is None:
                raise AssertionError("bundled EFI missing or SHA256 mismatch")
            r310 = core.validate_efi_file(b310)
            if r310["devid_capable"] or not r310["gates7"] or not r310["policy_markers"]:
                raise AssertionError(f"bundled v3.1.0 markers unexpected: {r310}")
            if "3.1.0" not in r310["variant"] or not r310["silent"]:
                raise AssertionError(f"unexpected v3.1.0 variant: {r310['variant']}")
            b300 = core.bundled_efi_path("v300")
            if b300 is None:
                raise AssertionError("bundled v3.0.0 EFI missing or SHA256 mismatch")
            r300 = core.validate_efi_file(b300)
            if (
                r300["devid_capable"]
                or r300["tpc_unlock"]
                or not r300["gates7"]
                or not r300["policy_markers"]
                or r300["silent"]
            ):
                raise AssertionError(f"bundled v3.0.0 markers unexpected: {r300}")
            if "3.0.0" not in r300["variant"]:
                raise AssertionError(f"unexpected v3.0.0 variant: {r300['variant']}")
            ball = core.bundled_efi_path("allinone")
            if ball is None:
                raise AssertionError("bundled all-in-one EFI missing or SHA256 mismatch")
            rall = core.validate_efi_file(ball)
            if not (
                rall["devid_capable"]
                and rall["tpc_unlock"]
                and rall["gates7"]
                and rall["silent"]
                and rall["allinone"]
            ):
                raise AssertionError(f"bundled all-in-one markers unexpected: {rall}")
            if "全功能" not in rall["variant"]:
                raise AssertionError(f"unexpected all-in-one variant: {rall['variant']}")
            return (
                "PE32+ x86-64 EFI accepted + policy markers; ZERO/ARM64/non-EFI rejected; "
                "bundled all-in-one (J5+TPC+DEVID+silent) / v3.1.0 / v3.0.0 verified"
            )
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def t_cfg_and_power_parsers():
        assert core.parse_gen3_cfg(core.GEN3_CFG_ENABLE) == "enabled"
        assert core.parse_gen3_cfg(core.GEN3_CFG_DISABLE) == "disabled"
        assert core.parse_gen3_cfg(b"garbage") == "invalid"
        assert core.parse_gen3_cfg(None) == "missing"
        assert core.parse_rebar_cfg(core.REBAR_CFG_ENABLE) == "enabled"
        assert core.parse_rebar_cfg(core.REBAR_CFG_DISABLE) == "disabled"
        assert core.parse_rebar_cfg(b"") == "invalid"
        aspm_txt = (
            "Power Scheme GUID: a1841308-3541-4fab-bc81-f71556f20b4a  (Power saver)\n"
            "  Subgroup GUID: 501a4d13-42af-4429-9fd1-a8218c268e20  (PCI Express)\n"
            "    Power Setting GUID: ee12f906-d277-404b-b6da-e5fa1a576df5  (Link State Power Management)\n"
            "      Current AC Power Setting Index: 0x00000001\n"
            "      Current DC Power Setting Index: 0x00000002\n"
        )
        st = core._parse_aspm_text(aspm_txt)
        assert st == {"ac": 1, "dc": 2}, st
        assert core._parse_aspm_text("no setting here") is None
        task = core._parse_gen3_task_output(
            "STATE=Ready\nEXECUTE=C:\\ProgramData\\CMP40HX-Unlock\\Agent\\40HXInstaller.exe\nARGS=-gen3 -silent\n"
        )
        assert task == {
            "exists": True,
            "state": "Ready",
            "execute": r"C:\ProgramData\CMP40HX-Unlock\Agent\40HXInstaller.exe",
            "arguments": "-gen3 -silent",
        }, task
        assert core._parse_gen3_task_output("MISSING")["exists"] is False
        assert core.parse_devid_cfg(core.DEVID_CFG_ENABLE) == "enabled"
        assert core.parse_devid_cfg(core.DEVID_CFG_DISABLE) == "disabled"
        assert core.parse_devid_cfg(b"garbage") == "invalid"
        assert core.parse_devid_cfg(None) == "missing"
        assert core.gen3_task_mode({"exists": False}) == "missing"
        assert core.linkspeed_guard_mode({"exists": False}) == "missing"
        assert core.linkspeed_guard_mode({"exists": None}) == "unknown"
        assert core.linkspeed_guard_mode(
            {
                "exists": True,
                "execute": r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
                "arguments": f'-File "C:\\ProgramData\\CMP40HX-Unlock\\Agent\\{core.LINKSPEED_GUARD_SCRIPT}"',
            }
        ) == "installed"
        assert core.linkspeed_guard_mode(
            {"exists": True, "execute": r"C:\x.exe", "arguments": "-gen3 -silent"}
        ) == "broken"
        assert core.gen3_task_mode(
            {
                "exists": True,
                "execute": r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
                "arguments": f'-File "C:\\ProgramData\\CMP40HX-Unlock\\Agent\\{core.RETRY_WRAPPER_NAME}"',
            }
        ) == "retry"
        assert core.gen3_task_mode(
            {
                "exists": True,
                "execute": r"C:\ProgramData\CMP40HX-Unlock\Agent\40HXInstaller.exe",
                "arguments": "-gen3 -silent",
            }
        ) == "official"
        assert core.gen3_task_mode(
            {"exists": True, "execute": r"C:\x.exe", "arguments": "-foo"}
        ) == "broken"
        return "GEN3/REBAR/DEVID CFG + ASPM + scheduled-task parsers/modes OK"

    def t_installer_kind():
        d = Path(tempfile.mkdtemp(prefix="cmp40hx-st-"))
        try:
            a = d / "inst315.exe"
            a.write_bytes(b"MZ" + b"\x00" * 100 + b"-gen3-enable -devid-swap DEVID.CFG")
            ra = core.detect_installer_kind(a)
            assert ra["exists"] is True and ra["kind"] == "v3.1.5" and ra["devid_aware"] is True, ra
            b = d / "inst310.exe"
            b.write_bytes(b"MZ" + b"\x00" * 100 + b"-task -y -gen3")
            rb = core.detect_installer_kind(b)
            assert rb["kind"] == "v3.1.0" and rb["devid_aware"] is False, rb
            # 旧版官方安装器：有 -gen3-enable / GEN3.CFG，但不支持 DEVID（只认 1F0B）
            e = d / "inst_legacy.exe"
            e.write_bytes(b"MZ" + b"\x00" * 100 + b"-gen3-enable -gen3-disable GEN3.CFG")
            re_ = core.detect_installer_kind(e)
            assert re_["kind"] == "legacy" and re_["devid_aware"] is False, re_
            # DEVID 切换后的 1F07/1F06 必须用支持 DEVID 的安装器；原生 1F0B 不限制
            assert core.installer_devid_problem(re_, "1f07") and core.installer_devid_problem(rb, "1f06")
            assert core.installer_devid_problem(re_, "1f0b") is None
            assert core.installer_devid_problem(ra, "1f07") is None
            c = d / "other.exe"
            c.write_bytes(b"MZ" + b"\x00" * 50)
            assert core.detect_installer_kind(c)["kind"] == "unknown"
            assert core.detect_installer_kind(d / "missing.exe")["exists"] is False
            bi = core.bundled_installer_info()
            assert bi["exists"] is True and bi["bundled"] is True, bi
            assert bi["kind"] == "v3.1.5" and bi["devid_aware"] is True, bi
            assert bi["size"] == core.BUNDLED_INSTALLERS["v315"]["size"], bi
            assert bi["sha256"] == core.BUNDLED_INSTALLERS["v315"]["sha256"], bi
            assert core.installer_devid_problem(bi, "1f07") is None
            return (
                "installer v3.1.5 / v3.1.0 / legacy(old, no DEVID) / unknown / missing detected; "
                "bundled v3.1.5 installer size/SHA256/devid_aware OK"
            )
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def t_gen3_report_smoke():
        rep = core.gen3_report(include_esp=False)
        assert isinstance(rep["ok"], bool) and isinstance(rep["issues"], list)
        for key in (
            "task_mode", "devid_cfg", "task", "candidate_links", "guard", "guard_mode",
            "deployed_installer", "bundled_installer", "gen3_status",
        ):
            assert key in rep, f"gen3_report missing {key}"
        assert isinstance(rep["candidate_links"], list)
        assert isinstance(rep["deployed_installer"].get("devid_aware"), bool)
        assert rep["bundled_installer"].get("exists") is True and rep["bundled_installer"].get("kind") == "v3.1.5"
        assert rep["gen3_status"].get("state") in ("missing", "success", "failed", "empty", "other", "error")
        return (
            f"read-only gen3 report: ok={rep['ok']} issues={len(rep['issues'])} "
            f"task_mode={rep['task_mode']} installer={rep['deployed_installer'].get('kind')} "
            f"bundled={rep['bundled_installer'].get('kind')} "
            f"gen3_status={rep['gen3_status'].get('state')}"
        )

    def t_container_vbios():
        d = Path(tempfile.mkdtemp(prefix="cmp40hx-st-"))
        try:
            raw = d / "stock.bin"
            _fake_vbios(raw)
            blob = raw.read_bytes()
            cont = d / "dump.rom"
            cont.write_bytes(b"NVGI" + b"\x11" * (0x2000 - 4) + blob + b"\xff" * 0x400)
            res = core.validate_vbios_file(cont)
            assert res["embedded"] is True and res["offset"] == 0x2000, res
            assert res["size"] == core.EXPECTED_VBIOS_LEN and res["sha256"] == core.validate_vbios_file(raw)["sha256"]
            bad = d / "drop.rom"
            bad.write_bytes(b"NVGI" + b"\x11" * 0x4000 + blob[: 0x4FE00 - 0x100])
            try:
                core.validate_vbios_file(bad)
            except ValueError:
                return "IFR container auto-extracted @0x2000; truncated container rejected"
            raise AssertionError("truncated container should be rejected")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def t_env():
        info = core.detect_env()
        for key in (
            "admin", "os", "firmware", "secure_boot", "fast_startup", "cmp_pci",
            "cmp_devids", "live_cmp", "display_keys", "pcie_link", "power_plan", "aspm",
            "cmp_devids_present", "gpu_problems", "gpu_driver_ok", "devid_no_driver",
            "driver_support",
        ):
            assert key in info
        for item in info.get("live_cmp") or []:
            for k in ("instance", "dev", "present", "started", "problem"):
                assert k in item, item
        return (
            f"admin={info['admin']} os={info['os']} fw={info['firmware']} "
            f"devs={info.get('cmp_devids')} present={info.get('cmp_devids_present')} "
            f"cmp_keys={len(info['cmp_display_keys'])} problems={len(info.get('gpu_problems') or [])}"
        )

    def t_driver_support():
        """已安装 NVIDIA 驱动 INF 的 1F07/1F06 支持探测（只读、不依赖当前显卡状态）。"""
        sup = core.installed_driver_devid_support()
        for k in ("supports_1f07", "supports_1f06", "supports_any", "driver_infs", "scanned"):
            assert k in sup, sup
        assert isinstance(sup["supports_1f07"], bool) and isinstance(sup["supports_1f06"], bool)
        assert sup["supports_any"] == (sup["supports_1f07"] or sup["supports_1f06"])
        # SetupAPI 只读查询：不存在的实例应返回 present=False 或 present=None，不能抛异常
        st = core._cm_devnode_state(r"PCI\VEN_10DE&DEV_1F07&SUBSYS_00000000&REV_00\0&0&0&0&0&0&0")
        assert isinstance(st, dict) and "present" in st
        prob_txt = core.cm_problem_label(28)
        assert "28" in prob_txt, prob_txt
        return (
            f"scanned={sup['scanned']} nvidia_infs={sup['driver_infs']} "
            f"support_1f07={sup['supports_1f07']} support_1f06={sup['supports_1f06']}"
        )

    def t_summary():
        sample = (
            '  Monitor: name="M27P20" fromEdid=1\n'
            "    Source : 3840x2160 -> Target: active=3840x2160 total=4000x2222 pclk=594.000 MHz\n"
            "    ScanLine (48 samples over 55ms): unique=10, vblanks=1\n"
        )
        s = core.summarize_verify(sample)
        assert "M27P20" in s and "594.000" in s, s
        return s[:80]

    def t_build_guard():
        d = Path(tempfile.mkdtemp(prefix="cmp40hx-st-"))
        try:
            (d / "windows" / "efi-rust").mkdir(parents=True)
            (d / "windows" / "efi-rust" / "build_installer_efi.sh").write_text("#!/bin/sh\n", encoding="utf-8")
            try:
                core.build_efi_from_source(d)
            except RuntimeError as exc:
                assert "固件资产" in str(exc), str(exc)
                return "missing-assets guard OK"
            raise AssertionError("expected missing-assets error")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def t_default_choices():
        """首次启动（无 config）必须默认选 allinone EFI，且默认不勾选强制连接 J5（v1.3.13）。"""
        import app as app_mod

        assert app_mod.DEFAULT_FORCE_J5 is False
        assert app_mod.DEFAULT_GEN3_IN_ONECLICK is True
        assert app_mod.DEFAULT_POWER_PLAN is False
        assert app_mod.DEFAULT_EFI_BUILTIN == "allinone"
        assert core.bundled_efi_path("allinone") is not None
        if not getattr(sys, "frozen", False):
            # PyInstaller 冻结后 __file__ 位于临时解包目录但没有 .py 源码，只做常量/资源断言。
            src = Path(app_mod.__file__).read_text(encoding="utf-8")
            assert "self.force_j5 = tk.BooleanVar(value=DEFAULT_FORCE_J5)" in src
            assert "self.gen3_in_oneclick = tk.BooleanVar(value=DEFAULT_GEN3_IN_ONECLICK)" in src
            assert "self.apply_power_plan = tk.BooleanVar(value=DEFAULT_POWER_PLAN)" in src
            assert "self.efi_path = tk.StringVar(value=str(_default_efi)" in src
            assert 'if "force_j5" in c:\n            self.force_j5.set(bool(c.get("force_j5")))' in src
        return "default allinone EFI + gen3_in_oneclick=True + apply_power_plan=False (fresh/old config); saved v2 choices respected"

    chk("bundled assets", t_assets)
    chk("app icon", t_icon)
    chk("vendor imports", t_imports)
    chk("PowerShell task-action variable scope", t_ps_task_action_variable)
    chk("VBIOS invalid rejection", t_bad_vbios)
    chk("VBIOS header + safe patch rejection", t_good_vbios_and_patch_reject)
    chk("VBIOS IFR container auto-extract", t_container_vbios)
    chk("EFI validation", t_efi_validation)
    chk("GEN3/REBAR/DEVID/ASPM parsers", t_cfg_and_power_parsers)
    chk("installer kind detection", t_installer_kind)
    chk("environment detection", t_env)
    chk("installed driver DEVID support probe", t_driver_support)
    chk("Gen3 read-only report smoke", t_gen3_report_smoke)
    chk("verify summary parser", t_summary)
    chk("build guard", t_build_guard)
    chk("default choices (allinone EFI + force J5)", t_default_choices)
    lines.append("SELFTEST RESULT: " + ("PASS" if ok else "FAIL"))
    _write_report(lines, out_path)
    return 0 if ok else 1


def run_gui_selftest(hold: float, out_path: str | None, tab: int = 0) -> int:
    import app as app_mod

    result = {"ok": False}

    try:
        win = app_mod.App(startup_popup=False)
        # 不受用户历史 config.json 影响，固定检查默认推荐项与按钮文案
        win.persist_unlock.set(True)
        win.installer_exe.set("")
        win._validate_installer_ui(quiet=True)

        if 0 < tab < win.nb.index("end"):
            win.after(350, lambda: win.nb.select(tab))

        def finish() -> None:
            try:
                win.update_idletasks()
                persist_ok = bool(win.persist_unlock.get()) and (
                    "永久解锁" in win.btn_one_click.cget("text")
                )
                gen3_ok = bool(getattr(win, "gen3_in_oneclick", None) is not None) and hasattr(
                    win, "btn_gen3_apply"
                ) and ("Gen3" in win.btn_gen3_apply.cget("text"))
                devid_ok = (
                    hasattr(win, "devid_swap")
                    and hasattr(win, "lbl_devid")
                    and hasattr(win, "btn_gen3_retry")
                    and "DEVID" in win.lbl_devid.cget("text")
                )
                retry_ok = hasattr(win, "btn_gen3_retry") and "Gen3" in win.btn_gen3_retry.cget("text")
                theme_ok = (
                    app_mod.BG == "#eef2f7"
                    and app_mod.NAVY == "#0f172a"
                    and app_mod.ACCENT == "#1d4ed8"
                )
                risk_text_ok = len(app_mod.STARTUP_RISK_SECTIONS) == 2 and all(
                    k in app_mod.STARTUP_RISK_TEXT
                    for k in ("操作有风险", "锈", "不干净", "接触不良", "S3")
                )
                popup_ok = False
                popup_err = ""
                try:
                    win._show_startup_risk()
                    win.update_idletasks()
                    rw = getattr(win, "_risk_win", None)
                    popup_ok = bool(rw is not None and rw.winfo_exists())
                    win._close_startup_risk()
                except Exception as exc:
                    popup_err = f"{type(exc).__name__}: {exc}"
                win.nb.select(1)
                win.update_idletasks()
                win.update()
                btn = win.btn_one_click
                bx0 = btn.winfo_rootx()
                bx1 = bx0 + btn.winfo_width()
                wx0 = win.winfo_rootx()
                wx1 = wx0 + win.winfo_width()
                oneclick_ok = bool(
                    btn.winfo_ismapped() and btn.winfo_width() > 0 and bx0 >= wx0 and bx1 <= wx1
                )
                bundled_buttons_ok = bool(
                    hasattr(win, "btn_bundled_allinone")
                    and hasattr(win, "btn_bundled_v300")
                    and "全功能" in win.btn_bundled_allinone.cget("text")
                    and "v3.0.0" in win.btn_bundled_v300.cget("text")
                )
                inst_lbl = win.lbl_installer_kind.cget("text") if hasattr(win, "lbl_installer_kind") else ""
                bundled_installer_ok = bool(
                    "内置" in inst_lbl and "v3.1.5" in inst_lbl and (win._installer_info or {}).get("bundled") is True
                )
                author_links = getattr(win, "author_link_labels", {}) or {}

                def _author_link_text(key: str) -> str:
                    try:
                        lbl = author_links.get(key)
                        return lbl.cget("text") if lbl is not None else ""
                    except Exception:
                        return ""

                author_ok = bool(
                    hasattr(win, "tab_author")
                    and win.nb.index("end") == 4
                    and "Sbaoor-fly" in _author_link_text("author")
                    and "40HX_Display_unlock" in _author_link_text("project")
                    and "cmp40hx-display-unlock" in _author_link_text("cat3399")
                    and "cmpunlocker" in _author_link_text("cyridd")
                )
                all_ok = bool(
                    persist_ok
                    and gen3_ok
                    and devid_ok
                    and retry_ok
                    and theme_ok
                    and risk_text_ok
                    and popup_ok
                    and oneclick_ok
                    and bundled_buttons_ok
                    and bundled_installer_ok
                    and author_ok
                )
                lines = [
                    "GUI_OK" if all_ok else "GUI_FAIL one-click/Gen3/DEVID/retry/theme/popup/bundled check failed",
                    f"title={win.title()}",
                    f"tabs={win.nb.index('end')}",
                    f"env_items={len(win.env_items)}",
                    f"geometry={win.winfo_width()}x{win.winfo_height()}",
                    f"admin={win.env_cache.get('admin')}",
                    f"os={win.env_cache.get('os')}",
                    f"icon_loaded={getattr(win, '_icon_loaded', False)}",
                    f"persist_unlock={win.persist_unlock.get()}",
                    f"force_j5={win.force_j5.get()}",
                    f"efi_builtin={win._efi_builtin or ''}",
                    f"oneclick_button={btn.cget('text')}",
                    f"gen3_in_oneclick={win.gen3_in_oneclick.get()}",
                    f"apply_power_plan={win.apply_power_plan.get()}",
                    f"gen3_button={win.btn_gen3_apply.cget('text')}",
                    f"rebar_default={win.enable_rebar.get()}",
                    f"devid_swap={win.devid_swap.get()}",
                    f"devid_hint={win.lbl_devid.cget('text')[:140]}",
                    f"retry_button={win.btn_gen3_retry.cget('text')}",
                    f"theme=color BG={app_mod.BG} NAVY={app_mod.NAVY} ACCENT={app_mod.ACCENT}",
                    f"risk_text_ok={risk_text_ok}",
                    f"popup_ok={popup_ok}" + (f" ({popup_err})" if popup_err else ""),
                    f"oneclick_visible={oneclick_ok} btn_x={bx0}-{bx1} win_x={wx0}-{wx1}",
                    f"allinone_button={win.btn_bundled_allinone.cget('text') if hasattr(win, 'btn_bundled_allinone') else 'missing'}",
                    f"v300_button={win.btn_bundled_v300.cget('text') if hasattr(win, 'btn_bundled_v300') else 'missing'}",
                    f"installer_label={inst_lbl}",
                    f"bundled_installer_ok={bundled_installer_ok}",
                    f"author_tab={author_ok} author_link={_author_link_text('author')}",
                    f"project_link={_author_link_text('project')}",
                    f"upstream_links=cat3399:{_author_link_text('cat3399')} cyridd:{_author_link_text('cyridd')}",
                    f"efi_hint={win.lbl_efi.cget('text')[:140]}",
                ]
                _write_report(lines, out_path)
                result["ok"] = all_ok
            finally:
                try:
                    win._close_startup_risk()
                except Exception:
                    pass
                win.destroy()

        win.after(int(max(0.4, hold) * 1000), finish)
        win.mainloop()
        return 0 if result["ok"] else 1
    except Exception as exc:
        _write_report([f"GUI_FAIL {type(exc).__name__}: {exc}"], out_path)
        return 1


def run_check_vbios(rom_path: str, out_path: str | None = None) -> int:
    """只读检查一个 VBIOS 文件（含 IFR 整卡转储），把结论写入报告。"""
    import core

    lines: list[str] = []
    rc = 1
    try:
        res = core.validate_vbios_file(rom_path)
        lines.append("CHECK: VALID")
        lines.append(f"file          : {res['path']}")
        lines.append(f"file_size     : {res['file_size']} bytes")
        lines.append(f"file_sha256   : {res['file_sha256']}")
        lines.append(f"embedded_ifr  : {res['embedded']}")
        if res.get("embedded"):
            offs = ", ".join(f"0x{o:X}" for o in res.get("offset_list", []))
            lines.append(f"embedded_at   : {offs} ({len(res.get('offset_list', []))} copies)")
        lines.append(f"vbios_size    : {res['size']} bytes")
        lines.append(f"vbios_sha256  : {res['sha256']}")
        lines.append(f"pci_id        : {res['vid']:04X}:{res['did']:04X}")
        lines.append(f"version       : {res.get('version') or '?'}")
        lines.append(f"sum8_ok       : {res.get('sum8_ok')}")
        lines.append(f"matches_ref   : {res['exact_stock']}")
        rc = 0
    except Exception as exc:
        lines.append(f"CHECK: INVALID -> {exc}")
    _write_report(lines, out_path)
    return rc


def run_patch_vbios(
    rom_path: str, out_rom: str, out_report: str | None = None, profile: str = "v19"
) -> int:
    """命令行模式：调用官方 patch_vbios.py 生成 V19/V17/V16 镜像（与界面“生成补丁 VBIOS”等价）。"""
    import core

    lines: list[str] = []
    rc = 1
    logs: list[str] = []

    def _log(msg: str, level: str = "info") -> None:
        logs.append(f"[{level}] {msg}")

    try:
        res = core.patch_vbios(rom_path, out_rom, profile=profile, log=_log)
        lines.extend(logs)
        lines.append("PATCH: OK")
        lines.append(f"profile       : {res['profile']}")
        lines.append(f"output        : {res['output']}")
        lines.append(f"output_sha256 : {res['sha256']}")
        lines.append(f"bytes_changed : {res['diff']}")
        lines.append(f"variant       : {res['variant']}")
        lines.append(f"verified_ref  : {res['verified']}")
        rc = 0
    except Exception as exc:
        lines.extend(logs)
        lines.append(f"PATCH: FAILED -> {exc}")
    _write_report(lines, out_report)
    return rc


def run_gen3_report(out_path: str | None = None) -> int:
    """只读检测 Windows 侧 PCIe Gen3 / 电源环境与 ESP 策略文件，写入报告。"""
    import core

    lines: list[str] = []
    rc = 1
    try:
        rep = core.gen3_report(include_esp=True, log=lambda m, lvl="info": lines.append(f"[{lvl}] {m}"))
        lines.append("GEN3_REPORT: " + ("OK" if rep["ok"] else "ISSUES"))
        lines.append(f"issues_count  : {len(rep['issues'])}")
        for issue in rep["issues"]:
            lines.append(f"  - {issue}")
        lines.append(f"rm_link_speed : {rep['link']!r} (expect 5 / 0x5)")
        links = rep.get("candidate_links") or []
        if links:
            lines.append("candidate_links (RMPcieLinkSpeed per CMP display class key):")
            for c in links:
                lines.append(
                    f"  - key {c['index']} dev_{c.get('dev')}: {c.get('rm_link')!r} "
                    f"({'OK' if c.get('ok') else 'expect 5 / 0x5'})"
                )
        else:
            lines.append("candidate_links: (none - no CMP 40HX display class key)")
        guard = rep.get("guard")
        if guard is not None:
            lines.append(
                f"linkspeed_guard: exists={guard.get('exists')} mode={rep.get('guard_mode')} "
                f"execute={guard.get('execute')!r} args={guard.get('arguments')!r}"
            )
            lines.append("  (task '40HX RMPcieLinkSpeed Guard': rewrites RMPcieLinkSpeed=5 at logon when reset)")
        scheme = rep["scheme"]
        lines.append(
            f"power_plan    : {scheme} ({core.POWER_SCHEME_NAMES.get(str(scheme).lower(), '非高性能/未知')})"
        )
        lines.append(f"fast_startup  : {rep['fast_startup']} (expect False)")
        lines.append(f"aspm          : {rep['aspm']} (expect ac=0, dc=0)")
        t = rep["task"]
        lines.append(
            f"gen3_task     : exists={t.get('exists')} state={t.get('state')!r} "
            f"execute={t.get('execute')!r} args={t.get('arguments')!r}"
        )
        lines.append(f"gen3_task_mode: {rep.get('task_mode')} (official / retry / missing / broken)")
        inst = rep.get("deployed_installer") or {}
        lines.append(
            f"installer     : exists={inst.get('exists')} kind={inst.get('kind')} "
            f"devid_aware={inst.get('devid_aware')} sha256={str(inst.get('sha256') or '')[:16]} "
            f"path={inst.get('path')!r}"
        )
        if inst.get("note"):
            lines.append(f"  note: {inst['note']}")
        binst = rep.get("bundled_installer") or {}
        lines.append(
            f"bundled_inst  : exists={binst.get('exists')} kind={binst.get('kind')} "
            f"devid_aware={binst.get('devid_aware')} sha256={str(binst.get('sha256') or '')[:16]} "
            f"size={binst.get('size')}"
        )
        g3s = rep.get("gen3_status") or {}
        lines.append(
            f"gen3_status   : state={g3s.get('state')} exists={g3s.get('exists')} "
            f"last={g3s.get('last_line')!r}"
        )
        esp = rep.get("esp")
        if esp:
            lines.append(f"gen3_cfg      : {esp['gen3_cfg']['state']} (expect enabled)")
            lines.append(f"rebar_cfg     : {esp['rebar_cfg']['state']}")
            lines.append(
                f"devid_cfg     : {esp.get('devid_cfg', {}).get('state', 'unknown')} "
                "(enabled=2070/2060S mode, disabled=1F0B)"
            )
        else:
            lines.append("esp_policy    : not checked (非管理员或读取失败)")
        rc = 0
    except Exception as exc:
        lines.append(f"GEN3_REPORT: ERROR -> {type(exc).__name__}: {exc}")
    _write_report(lines, out_path)
    return rc


def _instance_mutex_handle():
    """返回 (是否本实例独占, 互斥量句柄)；句柄需保持引用防止被回收。"""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        k32.CloseHandle.restype = ctypes.c_bool
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        ctypes.set_last_error(0)
        handle = k32.CreateMutexW(None, False, "Local\\CMP40HX_DisplayUnlock_Tool_SingleInstance")
        if not handle:
            return True, None  # 无法创建时不阻止启动
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(handle)
            return False, None
        return True, handle
    except Exception:
        return True, None


def main() -> int:
    argv = sys.argv[1:]
    if argv and argv[0] == "--selftest":
        return run_selftest(argv[1] if len(argv) > 1 else None)
    if argv and argv[0] == "--check-vbios":
        rom = argv[1] if len(argv) > 1 else ""
        out = argv[2] if len(argv) > 2 else None
        return run_check_vbios(rom, out)
    if argv and argv[0] == "--patch-vbios":
        rom = argv[1] if len(argv) > 1 else ""
        out_rom = argv[2] if len(argv) > 2 else ""
        out_report = argv[3] if len(argv) > 3 else None
        profile = "v19"
        rest = argv[4:]
        if "--pure-dvid" in rest:
            profile = "v16"
        if "--profile" in rest:
            i = rest.index("--profile")
            if i + 1 < len(rest):
                profile = rest[i + 1]
        return run_patch_vbios(rom, out_rom, out_report, profile=profile)
    if argv and argv[0] == "--gen3-report":
        out = argv[1] if len(argv) > 1 else None
        return run_gen3_report(out)
    if argv and argv[0] == "--gui-selftest":
        hold = float(argv[1]) if len(argv) > 1 else 1.5
        out = argv[2] if len(argv) > 2 else None
        tab = int(argv[3]) if len(argv) > 3 else 0
        return run_gui_selftest(hold, out, tab)
    import app as app_mod

    _maybe_elevate()
    ok, handle = _instance_mutex_handle()
    if not ok:
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                "CMP40HX 显示解锁一键工具已在运行。\n"
                "请切换到已打开的窗口；不要同时运行两个实例修改注册表 / ESP / 启动项。",
                "已有一个实例在运行",
                0x40,
            )
        except Exception:
            pass
        return 1
    globals()["_INSTANCE_MUTEX_HANDLE"] = handle  # 保持句柄存活至进程退出
    app_mod.run_gui()
    return 0


def _maybe_elevate() -> None:
    """双击启动时若未提权，用 UAC 重新以管理员身份启动自己（用户拒绝则继续普通权限）。"""
    try:
        import ctypes

        if ctypes.windll.shell32.IsUserAnAdmin():
            return
        if os.environ.get("CMP40HX_ELEVATED") == "1":
            return
        if getattr(sys, "frozen", False):
            exe = sys.executable
            params = None
        else:
            exe = sys.executable
            params = f'"{Path(__file__).resolve()}"'
        os.environ["CMP40HX_ELEVATED"] = "1"
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, str(Path(exe).resolve().parent), 1)
        if rc > 32:
            sys.exit(0)
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main())
