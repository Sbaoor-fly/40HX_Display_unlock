"""小小怪40HX一键解锁工具 —— 入口（GUI + 自检模式）。"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import struct
import sys
import tempfile
import time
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
        v330 = v / "v330"
        need = [
            "uefi_boot_helper.py",
            "register_gen3_task.ps1",
            "register_resume_task.ps1",
            "gen3_retry_run.ps1",
            "gen3_retry_install.ps1",
            "linkspeed_guard_run.ps1",
            "linkspeed_guard_install.ps1",
            "cmpunlocker-v3.0.0-pdisp-7gate.patch",
            "cmpunlocker-v3.1.0-0001-asset-staging.patch",
            "cmpunlocker-v3.1.0-0002-silent-console.patch",
            "cmpunlocker-v3.1.0-0003-display-7gate.patch",
            "cmpunlocker-v3.1.5-display-swapfix.patch",
            "cmpunlocker-v3.2.1-sm-toggle.patch",
            "LICENSE-upstream-cat3399.txt",
        ]
        need_v330 = [
            "40HXInstaller.exe",
            "40HXCheck.exe",
            "40HXUninstaller.exe",
            "efi/40HXUNLK-v3.3.0-full.efi",
            "efi/40HXUNLK-v3.3.0-sm.efi",
            "v19/cmp40hx_v19.bin",
            "display/patch_vbios.py",
            "display/verify_display_state.py",
            "display/LICENSE",
            "HDA_AUDIO-upstream-v3.3.0.md",
            "README-upstream-v3.3.0.md",
            "README-package-v3.3.0.md",
            "EFI_RECOVERY-upstream-v3.3.0.md",
            "FORK_CHANGES-upstream-v3.3.0.md",
            "SHA256SUMS-upstream-v3.3.0.txt",
        ]
        missing = [n for n in need if not (v / n).is_file()]
        missing += [f"v330/{n}" for n in need_v330 if not (v330 / n).is_file()]
        if missing:
            raise AssertionError(f"missing vendor files: {missing}")
        # 旧自编译 EFI / 旧安装器 / 旧注册表脚本 / 旧版本目录必须已移除（v1.7.0 统一使用上游 v3.3.0）
        stale = [
            n for n in (
                "efi", "40HXInstaller-v3.1.5.exe", "patch_vbios.py", "verify_display_state.py",
                "apply_registry_overrides.ps1", "rollback_registry_overrides.ps1", "v320", "v321",
            )
            if (v / n).exists()
        ]
        if stale:
            raise AssertionError(f"stale v1.3.x / old-version vendor files still present: {stale}")
        if not core.resource_path("assets/使用说明.txt").is_file():
            raise AssertionError("missing assets/使用说明.txt")
        if core.bundled_efi_path("v330") is None:
            raise AssertionError("bundled v3.3.0 FULL EFI missing or SHA256 mismatch")
        if core.bundled_efi_path("v330_sm") is None:
            raise AssertionError("bundled self-built v3.3.0 SM FULL EFI missing or SHA256 mismatch")
        if core.bundled_efi_path("v310") is not None or core.bundled_efi_path("v300") is not None:
            raise AssertionError("old self-compiled EFIs should not be bundled anymore")
        if core.bundled_installer_path() is None:
            raise AssertionError("bundled 40HXInstaller v3.3.0 missing or SHA256 mismatch")
        if core.bundled_check_path() is None or core.bundled_uninstaller_path() is None:
            raise AssertionError("bundled 40HXCheck / 40HXUninstaller missing or SHA256 mismatch")
        if core.bundled_v19_path() is None:
            raise AssertionError("bundled V19 vbios missing or SHA256 mismatch")
        return (
            f"{len(need) + len(need_v330)} vendor files + usage txt present; "
            "bundled v3.3.0 installer / check / uninstaller / FULL EFI / SM EFI / V19 hashes OK; old dirs removed"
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
        scripts = (
            "linkspeed_guard_install.ps1", "register_gen3_task.ps1",
            "gen3_retry_install.ps1", "register_resume_task.ps1",
        )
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
        def _fake_efi(kind: str = "none", machine: int = 0x8664, subsys: int = 10) -> bytes:
            buf = bytearray(9002)
            buf[0:2] = b"MZ"
            struct.pack_into("<I", buf, 0x3C, 0x40)
            buf[0x40:0x44] = b"PE\x00\x00"
            struct.pack_into("<H", buf, 0x44, machine)
            opt = 0x40 + 24
            struct.pack_into("<H", buf, opt, 0x20B)
            struct.pack_into("<H", buf, opt + 68, subsys)
            if kind == "v330":
                blob = (
                    core.ESP_DISPLAY_CFG.encode("utf-16le") + b"\x00\x00"
                    + b"CMPUNLOCKER-DISPLAY: POLICY file=" + b"\x00"
                    + b"FUSE_DISPLAY_V2 READY devid=" + b"\x00"
                    + b"version=3.3.0" + b"\x00"
                    + core.ESP_NOLOG_CFG.encode("utf-16le") + b"\x00\x00"
                    + core.EFI_AUDIO_MARKER + b"\x00"
                    + core.EFI_NOLOG_MARKER + b"\x00"
                )
                buf[0x200 : 0x200 + len(blob)] = blob
            elif kind == "v321":
                blob = (
                    core.ESP_DISPLAY_CFG.encode("utf-16le") + b"\x00\x00"
                    + b"CMPUNLOCKER-DISPLAY: POLICY file=" + b"\x00"
                    + b"FUSE_DISPLAY_V2 READY devid=" + b"\x00"
                    + b"version=3.2.1" + b"\x00"
                )
                buf[0x200 : 0x200 + len(blob)] = blob
            elif kind == "v320":
                blob = (
                    core.ESP_DISPLAY_CFG.encode("utf-16le") + b"\x00\x00"
                    + b"CMPUNLOCKER-DISPLAY: POLICY file=" + b"\x00"
                    + b"FUSE_DISPLAY_V2 READY devid=" + b"\x00"
                    + b"version=3.2.0" + b"\x00"
                )
                buf[0x200 : 0x200 + len(blob)] = blob
            elif kind == "legacy":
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
            good = d / "official-v330.efi"
            good.write_bytes(_fake_efi("v330"))
            res = core.validate_efi_file(good)
            assert res["size"] == 9002
            assert res["official_full"] is True and res["devid_capable"] is True, res
            assert res["official_v330"] is True and res["audio_capable"] is True and res["nolog_capable"] is True, res
            assert "3.3.0" in res["variant"], res["variant"]
            old321 = d / "official-v321.efi"
            old321.write_bytes(_fake_efi("v321"))
            r321 = core.validate_efi_file(old321)
            assert r321["official_full"] is True and r321["official_v330"] is False, r321
            assert "3.2.1" in r321["variant"], r321["variant"]
            old320 = d / "official-v320.efi"
            old320.write_bytes(_fake_efi("v320"))
            r320 = core.validate_efi_file(old320)
            assert r320["official_full"] is True, r320
            assert "3.2.0" in r320["variant"], r320["variant"]
            legacy = d / "cmp40-unlock-full.efi"
            legacy.write_bytes(_fake_efi("legacy"))
            rl = core.validate_efi_file(legacy)
            assert rl["official_full"] is False and rl["policy_markers"] is True, rl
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
            b330 = core.bundled_efi_path("v330")
            if b330 is None:
                raise AssertionError("bundled v3.3.0 FULL EFI missing or SHA256 mismatch")
            r330 = core.validate_efi_file(b330)
            if not (r330["official_full"] and r330["official_v330"] and r330["devid_capable"]
                    and r330["display_cfg_reader"] and r330["audio_capable"] and r330["nolog_capable"]):
                raise AssertionError(f"bundled v3.3.0 markers unexpected: {r330}")
            if "3.3.0" not in r330["variant"] or r330["custom_build"]:
                raise AssertionError(f"unexpected v3.3.0 variant: {r330['variant']}")
            bsm = core.bundled_efi_path("v330_sm")
            if bsm is None:
                raise AssertionError("bundled v3.3.0 SM EFI missing or SHA256 mismatch")
            rsm = core.validate_efi_file(bsm)
            if not (rsm["official_v330"] and rsm["custom_build"] and rsm["sm_toggle_capable"]
                    and rsm["audio_capable"] and rsm["nolog_capable"]):
                raise AssertionError(f"bundled v3.3.0 SM markers unexpected: {rsm}")
            return (
                "PE32+ x86-64 EFI accepted; v3.3.0 official markers detected (fake + bundled FULL / SM hash OK); "
                "v3.2.1 / v3.2.0 EFI still accepted as old; legacy EFI flagged not-official; ZERO/ARM64/non-EFI rejected"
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
            {
                "exists": True,
                "execute": r"C:\ProgramData\CMP40HX-Unlock\Agent\40HXInstaller.exe",
                "arguments": "-gen2-only -silent",
            }
        ) == "official"
        assert core.gen3_task_mode(
            {"exists": True, "execute": r"C:\x.exe", "arguments": "-foo"}
        ) == "broken"
        # v3.2.1：任务目标解析（Gen3 / 仅 Gen2 / 重试包装 -TargetGen）
        assert core.gen3_task_target({"exists": False}) == 0
        assert core.gen3_task_target(
            {"exists": True, "execute": r"C:\a\40HXInstaller.exe", "arguments": "-gen3 -silent"}
        ) == 3
        assert core.gen3_task_target(
            {"exists": True, "execute": r"C:\a\40HXInstaller.exe", "arguments": "-gen2-only -silent"}
        ) == 2
        assert core.gen3_task_target(
            {"exists": True, "execute": r"C:\ps.exe",
             "arguments": f'-File "C:\\ProgramData\\CMP40HX-Unlock\\Agent\\{core.RETRY_WRAPPER_NAME}" -TargetGen 2'}
        ) == 2
        assert core.gen3_task_target(
            {"exists": True, "execute": r"C:\ps.exe",
             "arguments": f'-File "C:\\ProgramData\\CMP40HX-Unlock\\Agent\\{core.RETRY_WRAPPER_NAME}" -TargetGen 3'}
        ) == 3
        return "GEN3/REBAR/DEVID CFG + ASPM + scheduled-task parsers/modes/targets OK"

    def t_installer_kind():
        d = Path(tempfile.mkdtemp(prefix="cmp40hx-st-"))
        try:
            # v3.3.0 官方安装器特征：显示栈 + DP++ + -audio / -noaudio + AUDIO.CFG + NOLOG.CFG + 222744/RTX 2070
            v330 = d / "inst330.exe"
            v330.write_bytes(
                b"MZ" + b"\x00" * 100
                + b"-display-enable-swap -display-enable -display-enable-swap-gsp -display-status -devid-swap "
                  b"-audio -noaudio -gen2-only -pcie-resume -gen3-delay-ms DEVID.CFG DISPLAY.CFG "
                  b"-display-enable-dpplus -display-enable-dpplus-gsp AUDIO.CFG NOLOG.CFG CMP40HX_NOLOG_V1 222744"
            )
            r330 = core.detect_installer_kind(v330)
            assert r330["exists"] is True and r330["kind"] == "v3.3.0", r330
            assert r330["devid_aware"] is True and r330["display_aware"] is True, r330
            assert r330["has_audio"] is True and r330["has_nolog"] is True and r330["has_rtx2070"] is True, r330
            assert r330["has_gen3_enable"] is False, r330
            v321 = d / "inst321.exe"
            v321.write_bytes(
                b"MZ" + b"\x00" * 100
                + b"-display-enable-swap -display-enable -display-enable-swap-gsp -display-status -devid-swap "
                  b"-gen3-enable -gen2-only -gen2-enable -pcie-resume -gen3-delay-ms DEVID.CFG DISPLAY.CFG"
            )
            r321 = core.detect_installer_kind(v321)
            assert r321["exists"] is True and r321["kind"] == "v3.2.1", r321
            assert r321["devid_aware"] is True and r321["display_aware"] is True, r321
            assert r321["has_gen2"] is True and r321["has_gsp"] is True and r321["has_pcie_resume"] is True, r321
            assert r321["has_dpplus"] is False and r321["has_audio"] is False, r321
            # 上游 7d56b33 起：带 J1 DP++ 的新版安装器（仍识别为 v3.2.1 + has_dpplus）
            v321d = d / "inst321d.exe"
            v321d.write_bytes(
                b"MZ" + b"\x00" * 100
                + b"-display-enable-swap -display-enable -display-enable-swap-gsp -display-status -devid-swap "
                  b"-gen3-enable -gen2-only -gen2-enable -pcie-resume -gen3-delay-ms DEVID.CFG DISPLAY.CFG "
                  b"-display-enable-dpplus -display-enable-dpplus-gsp"
            )
            r321d = core.detect_installer_kind(v321d)
            assert r321d["exists"] is True and r321d["kind"] == "v3.2.1" and r321d["has_dpplus"] is True, r321d
            assert "DP++" in r321d["note"], r321d
            # v3.2.0 官方安装器（无 Gen2-only / GSP / pcie-resume）：仍识别为兼容旧版
            v320 = d / "inst320.exe"
            v320.write_bytes(
                b"MZ" + b"\x00" * 100
                + b"-display-enable-swap -display-enable -display-status -devid-swap -gen3-enable DEVID.CFG DISPLAY.CFG"
            )
            r320 = core.detect_installer_kind(v320)
            assert r320["exists"] is True and r320["kind"] == "v3.2.0", r320
            assert r320["devid_aware"] is True and r320["display_aware"] is True, r320
            assert r320["has_gen2"] is False and r320["has_gsp"] is False, r320
            a = d / "inst315.exe"
            a.write_bytes(b"MZ" + b"\x00" * 100 + b"-gen3-enable -devid-swap DEVID.CFG")
            ra = core.detect_installer_kind(a)
            assert ra["exists"] is True and ra["kind"] == "v3.1.5" and ra["devid_aware"] is True, ra
            assert ra["display_aware"] is False, ra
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
            assert core.installer_devid_problem(r330, "1f06") is None
            assert core.installer_devid_problem(r321, "1f06") is None
            assert core.installer_devid_problem(r320, "1f06") is None
            c = d / "other.exe"
            c.write_bytes(b"MZ" + b"\x00" * 50)
            assert core.detect_installer_kind(c)["kind"] == "unknown"
            assert core.detect_installer_kind(d / "missing.exe")["exists"] is False
            bi = core.bundled_installer_info()
            assert bi["exists"] is True and bi["bundled"] is True, bi
            assert bi["kind"] == "v3.3.0" and bi["devid_aware"] is True and bi["display_aware"] is True, bi
            assert bi["has_audio"] is True and bi["has_nolog"] is True and bi["has_rtx2070"] is True, bi
            assert bi["has_dpplus"] is True and "DP++" in bi["note"], bi
            assert bi["size"] == core.BUNDLED_INSTALLERS["v330"]["size"], bi
            assert bi["sha256"] == core.BUNDLED_INSTALLERS["v330"]["sha256"], bi
            assert core.installer_devid_problem(bi, "1f07") is None
            return (
                "installer v3.3.0 (audio/nolog/rtx2070/dpplus) / v3.2.1 / v3.2.0 / v3.1.5 / v3.1.0 / legacy(old, no DEVID) / "
                "unknown / missing detected; bundled v3.3.0 installer size/SHA256/devid+display+audio+nolog aware OK"
            )
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def t_gen3_report_smoke():
        rep = core.gen3_report(include_esp=False)
        assert isinstance(rep["ok"], bool) and isinstance(rep["issues"], list)
        for key in (
            "task_mode", "devid_cfg", "task", "links", "guard_mode",
            "display_cfg", "rebar_cfg", "scheme", "power", "notes",
        ):
            assert key in rep, f"gen3_report missing {key}"
        assert isinstance(rep["links"], list)
        assert isinstance(rep["power"], dict)
        assert rep["rebar_cfg"] in ("enabled", "disabled", "invalid", "missing", "")
        assert rep["devid_cfg"] in ("enabled", "disabled", "invalid", "missing", "unknown")
        return (
            f"read-only gen3 report: ok={rep['ok']} issues={len(rep['issues'])} "
            f"task_mode={rep['task_mode']} guard_mode={rep['guard_mode']} "
            f"devid_cfg={rep['devid_cfg']} links={len(rep['links'])}"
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
        """首次启动（无 config）必须默认选 v3.2.1 官方 FULL EFI；高刷修复/续跑默认开；默认 2070 模式（方案 A + DEVID）。"""
        import app as app_mod

        assert app_mod.DEFAULT_FORCE_J5 is False
        assert app_mod.DEFAULT_GEN3_IN_ONECLICK is True
        assert app_mod.DEFAULT_POWER_PLAN is False
        assert app_mod.DEFAULT_STRIPE_FIX is True
        assert app_mod.DEFAULT_RESUME is True
        assert app_mod.DEFAULT_DRIVER_ROUTE == "A"
        assert app_mod.DEFAULT_DEVID_SWAP is True
        assert app_mod.CFG_VERSION >= 4
        assert core.bundled_efi_path("v321") is not None
        if not getattr(sys, "frozen", False):
            # PyInstaller 冻结后 __file__ 位于临时解包目录但没有 .py 源码，只做常量/资源断言。
            src = Path(app_mod.__file__).read_text(encoding="utf-8")
            assert "self.force_j5 = tk.BooleanVar(value=DEFAULT_FORCE_J5)" in src
            assert "self.gen3_in_oneclick = tk.BooleanVar(value=DEFAULT_GEN3_IN_ONECLICK)" in src
            assert "self.apply_power_plan = tk.BooleanVar(value=DEFAULT_POWER_PLAN)" in src
            assert "self.stripe_fix = tk.BooleanVar(value=DEFAULT_STRIPE_FIX)" in src
            assert "self.resume_after_reboot = tk.BooleanVar(value=DEFAULT_RESUME)" in src
            assert "self.driver_route = tk.StringVar(value=DEFAULT_DRIVER_ROUTE)" in src
            assert "self.devid_swap = tk.BooleanVar(value=DEFAULT_DEVID_SWAP)" in src
            assert "def _remind_driver_if_missing" in src
            assert "_startup_driver_reminder" in src
            assert "tab_prepare" not in src and "_build_tab_prepare" not in src
            assert "efi_path = tk.StringVar" not in src
            # v1.4.6：标题副标题行（纯软件方案）与顶部硬门槛警告条已删除；第一页有手动安装分隔提示
            assert "纯软件方案" not in src
            assert "硬门槛" not in src
            assert "_build_warning" not in src
            assert "无特殊情况不需要手动安装" in src
            # v1.4.7：顶栏删除“回到顶部”“关于作者”快捷按钮（作者页仍在）；启动模式选择 + 自动下载驱动
            assert "btn_top" not in src
            assert "btn_header_author" not in src
            assert "def _startup_mode_dialog" in src
            assert "def _start_driver_download" in src
            assert "自动下载 NVIDIA 官方驱动" in src
            # v1.4.7 修正：驱动路线单选 A 在前、B 在后；驱动缺失判定不再因“官方驱动已接管”而跳过
            assert '("A", "方案 A · 切官方驱动（2070 / 2060S）"),' in src
            assert src.index('("A", "方案 A · 切官方驱动') < src.index('("B", "方案 B · 保留现有魔改驱动')
            assert "return not self._official_driver_already_bound()" not in src
            assert 'if "force_j5" in c:\n            self.force_j5.set(bool(c.get("force_j5")))' in src
        return (
            "default v321 EFI (bundled, no prepare tab) + stripe_fix=True + resume=True + driver_route=A + "
            "devid_swap=True (2070/2060S default, missing-driver popup) + gen3_in_oneclick=True + apply_power_plan=False"
        )

    def t_stripe_fix():
        """高刷显存恒频补丁：12 字节改写 + ROM[3] 校验和 + 哈希锁定 + 幂等 + 可逆 + 篡改拒绝。"""
        import hashlib

        v19p = core.bundled_v19_path()
        if v19p is None:
            raise AssertionError("bundled V19 vbios missing or SHA256 mismatch")
        orig = v19p.read_bytes()
        assert len(orig) == core.EXPECTED_V19_LEN, len(orig)
        assert hashlib.sha256(orig).hexdigest() == core.BUNDLED_V19["sha256"]
        fixed = core.stripe_fix_bytes(orig)
        fix_sha = hashlib.sha256(fixed).hexdigest()
        assert fix_sha == core.EXPECTED_V19_STRIPE_SHA256, fix_sha
        assert core.stripe_fix_bytes(fixed) == fixed, "stripe_fix must be idempotent"
        undone = core.stripe_undo_bytes(fixed)
        assert undone == orig, "stripe undo must restore original V19 byte-for-byte"
        assert core.stripe_undo_bytes(orig) == orig, "stripe undo on unpatched V19 must be idempotent"
        tampered = bytearray(fixed)
        tampered[core.STRIPE_PS0_OFF] ^= 0x01
        try:
            core.stripe_fix_bytes(bytes(tampered))
        except ValueError:
            pass
        else:
            raise AssertionError("tampered patched vbios should be rejected")
        st_orig = core.vbios_state(orig)
        st_fix = core.vbios_state(fixed)
        assert st_orig["original"] and not st_orig["patched"], st_orig
        assert st_fix["patched"] and not st_fix["original"], st_fix
        return f"V19 stripe fix sha={fix_sha[:16]}…; undo restores dfe7ed94…; tamper rejected"

    def t_dry_run_plan():
        """一键计划 / 命令（纯函数）与只读预演（wrote=False，不写盘）。"""
        plan_b = core.oneclick_plan({"route": "B"})
        plan_a = core.oneclick_plan({"route": "A"})
        cmds_b = core.oneclick_plan_commands({"route": "B"})
        cmds_a = core.oneclick_plan_commands({"route": "A"})
        assert isinstance(plan_b, list) and len(plan_b) >= 8, plan_b
        assert isinstance(cmds_b, list) and len(cmds_b) >= 6, cmds_b
        assert any("恒频" in s for s in plan_b), plan_b
        assert any("-display-enable " in c for c in cmds_b), cmds_b
        assert any("-display-enable-swap" in s for s in plan_a), plan_a
        assert any("-display-enable-swap" in c for c in cmds_a), cmds_a
        assert any("-devid-swap" in c for c in cmds_a) and any("-nodevid-swap" in c for c in cmds_b)
        assert core._norm_opts({"route": "a"})["route"] == "A"
        assert core._norm_opts({"route": "x"})["route"] == "B"
        assert core._norm_opts(None)["stripe_fix"] is True
        res = core.dry_run(opts={"route": "B"})
        assert res.get("dry_run") is True and res.get("wrote") is False, res.keys()
        assert isinstance(res.get("items"), list) and res["items"], res
        assert res.get("status") in ("pass", "warn", "fail"), res.get("status")
        for it in res["items"]:
            assert set(("id", "title", "level", "detail")) <= set(it), it
        return f"dry_run route=B status={res['status']} items={len(res['items'])} wrote=False; plan B/A + commands OK"

    def t_verify_schema():
        """verify_all 只读冒烟：schema / counts / items / lines 结构正确。"""
        res = core.verify_all(route=None, pre_reboot=True, do_check=False)
        assert res.get("schema") == "40hx-oneclick-verify/v1", res.get("schema")
        assert res.get("status") in ("pass", "warn", "fail"), res.get("status")
        for k in ("items", "lines", "checks", "counts", "failures", "warnings"):
            assert k in res, f"verify_all missing {k}"
        assert isinstance(res["lines"], list) and isinstance(res["items"], list)
        for it in res["items"]:
            assert set(("id", "title", "level", "detail")) <= set(it), it
            assert it["level"] in ("ok", "warn", "fail", "skip"), it
        js = core.verify_json(res)
        assert js.lstrip().startswith("{") and '"schema"' in js
        return (
            f"verify_all schema OK: status={res['status']} "
            f"ok={res['counts']['ok']} warn={res['counts']['warn']} "
            f"fail={res['counts']['fail']} skip={res['counts']['skip']}"
        )

    def t_startup_integrity():
        """关键组件完整性报告：5 个哈希组件 + 验证脚本全部 ok。"""
        rep = core.startup_integrity_report()
        assert rep["ok"], rep["bad"]
        assert len(rep["items"]) >= 6, len(rep["items"])
        assert all(it["state"] == "ok" for it in rep["items"])
        assert Path(rep["assets_dir"]).is_dir()
        return f"{len(rep['items'])} assets ok; assets_dir={rep['assets_dir']}"

    def t_resource_path_embedded():
        """单文件 exe（v1.4.6）：冻结后资源一律从 _MEIPASS 解压目录读取。"""
        orig_frozen = getattr(sys, "frozen", None)
        orig_exe = sys.executable
        had_meipass = hasattr(sys, "_MEIPASS")
        orig_meipass = getattr(sys, "_MEIPASS", None)
        with tempfile.TemporaryDirectory() as td:
            base = Path(td).resolve()
            meipass = base / "meipass"
            (meipass / "assets").mkdir(parents=True)
            (meipass / "assets" / "probe.txt").write_text("embedded", encoding="utf-8")
            # exe 同级即使残留旧版外置 assets 也不应被读取
            (base / "assets").mkdir()
            (base / "assets" / "probe.txt").write_text("external", encoding="utf-8")
            fake_exe = base / "Tool.exe"
            fake_exe.write_bytes(b"")
            try:
                sys.frozen = True
                sys.executable = str(fake_exe)
                sys._MEIPASS = str(meipass)
                p = core.resource_path("assets/probe.txt")
                assert p.resolve() == (meipass / "assets" / "probe.txt").resolve(), p
                # 内嵌缺失时仍指向 _MEIPASS（不回退 exe 同级，便于完整性检查发现被隔离）
                p_missing = core.resource_path("assets/missing.bin")
                assert p_missing.resolve() == (meipass / "assets" / "missing.bin").resolve(), p_missing
            finally:
                if orig_frozen is None:
                    try:
                        del sys.frozen
                    except Exception:
                        pass
                else:
                    sys.frozen = orig_frozen
                sys.executable = orig_exe
                if had_meipass:
                    sys._MEIPASS = orig_meipass
                else:
                    try:
                        del sys._MEIPASS
                    except Exception:
                        pass
        return "frozen resources read from _MEIPASS (single-file embedded assets)"

    def t_driver_lookup():
        """v1.4.9：下载驱动前先查询 NVIDIA 官方最新版链接（API 解析 / 镜像变体 / 失败回退 / 环境开关）。"""
        import http.server
        import json as _json
        import socketserver
        import threading as _th
        import urllib.parse

        assert core.is_supported_driver_filename("621.40-desktop-win10-win11-64bit-international-dch-whql.exe")
        assert core.is_supported_driver_filename("621.47-desktop-win10-win11-64bit-international-dch-whql.exe")
        assert core.is_supported_driver_filename("630.10-desktop-win10-win11-64bit-international-dch-whql.exe")
        assert not core.is_supported_driver_filename("566.36-desktop-win10-win11-64bit-international-dch-whql.exe")
        assert not core.is_supported_driver_filename("621.47-readme.txt")
        assert core.driver_version_tuple("621.47") == (621, 47) and core.driver_version_tuple("nope") is None

        payload = {
            "Success": "3",
            "IDS": [
                {"downloadInfo": {"Version": "621.40", "Name": "GeForce Game Ready Driver",
                                  "DownloadURL": "https://us.download.nvidia.com/Windows/621.40/"
                                                  "621.40-desktop-win10-win11-64bit-international-dch-whql.exe",
                                  "ReleaseDateTime": "Tue Nov 24, 2026", "DownloadURLFileSize": "1.04 GB"}},
                {"downloadInfo": {"Version": "621.47", "Name": "GeForce Game Ready Driver",
                                  "DownloadURL": "https://us.download.nvidia.com/Windows/621.47/"
                                                  "621.47-desktop-win10-win11-64bit-international-dch-whql.exe",
                                  "ReleaseDateTime": "Tue Dec 01, 2026", "DownloadURLFileSize": "1.04 GB"}},
                # 非官方域名（冒充）必须被忽略
                {"downloadInfo": {"Version": "999.99", "DownloadURL": "https://evil.example.com/Windows/999.99/"
                                                                       "999.99-desktop-win10-win11-64bit-international-dch-whql.exe"}},
            ],
        }
        seen_qs: list[str] = []

        class _H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen_qs.append(self.path)
                if self.path.startswith("/lookup"):
                    body = _json.dumps(payload).encode("utf-8")
                else:
                    body = b"<html>oops</html>"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        srv = socketserver.TCPServer(("127.0.0.1", 0), _H)
        port = srv.server_address[1]
        _th.Thread(target=srv.serve_forever, daemon=True).start()
        old_url = os.environ.get("CMP40HX_DRIVER_LOOKUP_URL")
        old_off = os.environ.get("CMP40HX_DRIVER_LOOKUP_DISABLE")
        try:
            os.environ.pop("CMP40HX_DRIVER_LOOKUP_DISABLE", None)
            os.environ["CMP40HX_DRIVER_LOOKUP_URL"] = f"http://127.0.0.1:{port}/lookup"
            info = core.nvidia_latest_driver(refresh=True)
            assert info.get("ok") is True, info
            assert info["version"] == "621.47", info
            assert info["filename"] == "621.47-desktop-win10-win11-64bit-international-dch-whql.exe", info
            assert info["size"] == "1.04 GB" and info["release_date"] == "Tue Dec 01, 2026", info
            assert any(q.startswith("/lookup?") and "func=DriverManualLookup" in q
                       and "psid=107" in q and "pfid=880" in q and "dch=1" in q
                       for q in seen_qs), seen_qs
            ms = info.get("mirrors") or []
            assert ms and ms[0] == ("https://us.download.nvidia.com/Windows/621.47/"
                                    "621.47-desktop-win10-win11-64bit-international-dch-whql.exe"), ms
            assert any("international.download.nvidia.com" in u for u in ms), ms
            assert any("cn.download.nvidia.cn" in u for u in ms), ms
            assert all("evil.example.com" not in u for u in ms), ms
            # driver_download_mirrors：最新版官方地址优先，再追加内置备用镜像
            mirrors = core.driver_download_mirrors()
            assert mirrors[0] == ms[0] and len(mirrors) >= 5, mirrors
            assert any("621.40" in u for u in mirrors), mirrors
            # 返回内容异常 → ok=False，仍回退到内置镜像
            os.environ["CMP40HX_DRIVER_LOOKUP_URL"] = f"http://127.0.0.1:{port}/bad"
            bad = core.nvidia_latest_driver(refresh=True)
            assert bad.get("ok") is False and bad.get("error"), bad
            fb = core.driver_download_mirrors()
            assert len(fb) >= 5 and fb[0].startswith("https://us.download.nvidia.com/Windows/621.40/"), fb
            # 环境变量禁用网络查询 → 直接用内置镜像
            os.environ["CMP40HX_DRIVER_LOOKUP_DISABLE"] = "1"
            assert core.nvidia_latest_driver(refresh=True).get("ok") is False
            assert core.driver_download_mirrors() == fb, "disabled lookup should return builtin mirrors"
        finally:
            if old_url is None:
                os.environ.pop("CMP40HX_DRIVER_LOOKUP_URL", None)
            else:
                os.environ["CMP40HX_DRIVER_LOOKUP_URL"] = old_url
            if old_off is None:
                os.environ.pop("CMP40HX_DRIVER_LOOKUP_DISABLE", None)
            else:
                os.environ["CMP40HX_DRIVER_LOOKUP_DISABLE"] = old_off
            srv.shutdown()
            srv.server_close()
        return "official latest-driver lookup: 621.47 picked, us/intl/cn mirrors, fallback + env disable OK"

    def t_driver_download():
        """官方驱动自动下载（v1.4.7）：镜像列表、流式进度/速度回调、MZ 校验、复用、取消清理。"""
        import http.server
        import socketserver
        import threading as _th
        import urllib.parse

        old_off = os.environ.get("CMP40HX_DRIVER_LOOKUP_DISABLE")
        os.environ["CMP40HX_DRIVER_LOOKUP_DISABLE"] = "1"
        try:
            mirrors = core.driver_download_mirrors()
        finally:
            if old_off is None:
                os.environ.pop("CMP40HX_DRIVER_LOOKUP_DISABLE", None)
            else:
                os.environ["CMP40HX_DRIVER_LOOKUP_DISABLE"] = old_off
        assert len(mirrors) >= 3 and all("nvidia" in u for u in mirrors), mirrors
        assert "MB/s" in core.format_speed(2 * 1024 * 1024), core.format_speed(2 * 1024 * 1024)
        assert core.format_eta(75).startswith("1 分"), core.format_eta(75)
        assert core.format_speed(0) and core.format_eta(None) == "--"
        ddir = core.driver_download_dir()
        assert ddir.name.lower() == "downloads", ddir

        fname = "621.40-desktop-win10-win11-64bit-international-dch-whql.exe"
        payload = b"MZ" + (bytes(range(256)) * 4096)  # 1 MB + 2 B

        class _H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if urllib.parse.urlparse(self.path).path != "/" + fname:
                    self.send_error(404)
                    return
                # 模拟 NVIDIA CDN：缺少 Referer 时返回 403（真实 CDN 即如此，v1.4.7 修正）
                if "nvidia.com" not in (self.headers.get("Referer") or ""):
                    self.send_error(403, "Forbidden")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                for i in range(0, len(payload), 65536):
                    try:
                        self.wfile.write(payload[i:i + 65536])
                    except OSError:
                        return

            def log_message(self, *args):
                pass

        srv = socketserver.TCPServer(("127.0.0.1", 0), _H)
        port = srv.server_address[1]
        _th.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                dst = Path(td) / "driver"
                url = f"http://127.0.0.1:{port}/{fname}"
                evs: list[dict] = []
                got = core.download_driver_package(
                    progress=evs.append, urls=[url], dest_dir=dst, min_bytes=1024, timeout=10
                )
                assert got.is_file() and got.read_bytes() == payload, got
                phases = [e["phase"] for e in evs]
                assert "done" in phases and "downloading" in phases, phases
                dl_evs = [e for e in evs if e["phase"] == "downloading"]
                assert dl_evs[-1]["total"] == len(payload) and dl_evs[-1]["percent"] == 100.0
                assert dl_evs[-1]["speed"] > 0, dl_evs[-1]
                assert not list(dst.glob("*.part")), list(dst.glob("*.part"))
                # 已有完整包 → 直接复用（不发请求）
                evs2: list[dict] = []
                got2 = core.download_driver_package(
                    progress=evs2.append, urls=[url], dest_dir=dst, min_bytes=1024, timeout=10
                )
                assert got2 == got and len(evs2) == 1 and evs2[0]["phase"] == "done", evs2
                # 取消 → 抛 DriverDownloadCancelled 且清理 .part
                dst2 = Path(td) / "driver2"
                cancel = _th.Event()

                def _prog(msg):
                    if msg.get("phase") == "downloading":
                        cancel.set()

                try:
                    core.download_driver_package(
                        progress=_prog, cancel_event=cancel, urls=[url], dest_dir=dst2,
                        min_bytes=1024, timeout=10,
                    )
                except core.DriverDownloadCancelled:
                    pass
                else:
                    raise AssertionError("cancel should raise DriverDownloadCancelled")
                assert not list(dst2.glob("*.part")), list(dst2.glob("*.part"))
                # 全部镜像失败 → RuntimeError 且不残留 .part
                dst3 = Path(td) / "driver3"
                try:
                    core.download_driver_package(
                        urls=["http://127.0.0.1:1/nope.exe"], dest_dir=dst3, min_bytes=1, timeout=3
                    )
                except RuntimeError as exc:
                    assert "下载失败" in str(exc), exc
                else:
                    raise AssertionError("all mirrors failing should raise RuntimeError")
                assert not list(dst3.glob("*.part")), list(dst3.glob("*.part"))
        finally:
            srv.shutdown()
            srv.server_close()
        return f"{len(mirrors)} mirrors; progress/speed/eta + reuse + cancel cleanup OK"

    def t_driver_download_dir():
        """v1.4.7：自动下载保存到系统“下载”文件夹；Downloads 只认受支持的官方驱动（≥621.40 DCH WHQL）。"""
        import os as _os

        orig_env = _os.environ.get("CMP40HX_DOWNLOADS_DIR")
        orig_min = core.DRIVER_MIN_BYTES
        try:
            with tempfile.TemporaryDirectory() as td:
                _os.environ["CMP40HX_DOWNLOADS_DIR"] = td
                core.DRIVER_MIN_BYTES = 1024
                d = core.driver_download_dir()
                assert d.resolve() == Path(td).resolve(), d
                decoy = Path(td) / "566.36-desktop-win10-win11-64bit-international-dch-whql.exe"
                decoy.write_bytes(b"MZ" + b"\0" * 4096)
                assert core.find_driver_package(None) is None, "older than 621.40 whql exe in Downloads must be ignored"
                good = Path(td) / "621.40-desktop-win10-win11-64bit-international-dch-whql.exe"
                good.write_bytes(b"MZ" + b"\0" * 4096)
                assert core.find_driver_package(None) == good, core.find_driver_package(None)
                assert str(Path(td)) in core.driver_manual_hint()
                evs: list[dict] = []
                got = core.download_driver_package(
                    progress=evs.append, urls=["http://127.0.0.1:1/x.exe"], dest_dir=d, min_bytes=1024, timeout=3
                )
                assert got == good and evs and evs[0]["phase"] == "done", (got, evs)
        finally:
            core.DRIVER_MIN_BYTES = orig_min
            if orig_env is None:
                _os.environ.pop("CMP40HX_DOWNLOADS_DIR", None)
            else:
                _os.environ["CMP40HX_DOWNLOADS_DIR"] = orig_env
        return "downloads dir env override + strict >=621.40 DCH WHQL match + reuse OK"

    def t_v321_features():
        """上游 v3.2.1 新特性：0.04 V19 变体 / GSP 显示配置 / Gen2-only / PCIe 暂停 / 自动重启提示弹窗。"""
        import inspect as _inspect

        # 1) V19 生成表（patch_vbios.py）包含 0.04 变体映射
        pv = core._vendor_module("patch_vbios")
        by_stock = getattr(pv, "OUTPUTS_BY_STOCK", {})
        assert by_stock.get(core.STOCK_04_SHA256, {}).get("v19") == core.V19_04_SHA256, by_stock
        assert by_stock.get(core.EXPECTED_STOCK_SHA256, {}).get("v19") == core.EXPECTED_V19_SHA256, by_stock
        assert hasattr(pv, "profile_edits"), "patch_vbios.profile_edits missing (v3.2.1)"
        # 2) 0.04 V19 不支持显存恒频补丁；非 V19 一律拒绝
        try:
            core.stripe_fix_bytes(bytes(core.EXPECTED_V19_LEN))
        except ValueError:
            pass
        else:
            raise AssertionError("all-zero vbios should be rejected by stripe_fix_bytes")
        try:
            csrc = Path(core.__file__).read_text(encoding="utf-8")
        except OSError:
            csrc = ""  # 冻结（单文件 exe）时 _MEIPASS 内没有 .py 源码，跳过源码文本断言
        if csrc:
            assert "V19_04_SHA256" in csrc and "stripe_capable" in csrc
        # 3) GSP 显示配置：EnableGpuFirmware=1 且移除 RmDisableGspLoad
        prof_gsp = core.display_profile_for(gsp=True)
        assert prof_gsp.get("EnableGpuFirmware") == 1 and "RmDisableGspLoad" not in prof_gsp, prof_gsp
        prof_off = core.display_profile_for(gsp=False)
        assert prof_off.get("EnableGpuFirmware") == 0 and prof_off.get("RmDisableGspLoad") == 1, prof_off
        # 4) 一键默认选项 / Gen2-only / GSP 计划与命令
        o = core._norm_opts(None)
        assert o["pcie_mode"] == "gen3" and o["display_gsp"] is False and o["display_dpplus"] is False and o["vbios_dump"] == "", o
        assert o["audio_unlock"] is False, o
        assert core._norm_opts({"pcie_mode": "gen2-only"})["pcie_mode"] == "gen2"
        plan2 = core.oneclick_plan({"route": "B", "pcie_mode": "gen2"})
        cmds2 = core.oneclick_plan_commands({"route": "B", "pcie_mode": "gen2"})
        assert any("-gen3-disable" in s for s in plan2), plan2
        assert any("-gen3-disable" in c for c in cmds2), cmds2
        assert any("-gen2-only" in c for c in cmds2), cmds2
        cmds_gsp = core.oneclick_plan_commands({"route": "A", "display_gsp": True})
        assert any("-display-enable-swap-gsp" in c for c in cmds_gsp), cmds_gsp
        # 5) PCIe 暂停记录（与上游 pcie_guard_windows.go 对齐）
        assert core.PCIE_SLOT_RE.match("0000:01:00.0") and core.PCIE_SLOT_RE.match("0000:AF:1F.0")
        assert not core.PCIE_SLOT_RE.match("01:00.0") and not core.PCIE_SLOT_RE.match("0000:01:00.1")
        assert core.PCIE_PAUSED_KEY == r"SOFTWARE\CMP40HX\PCIePaused"
        assert isinstance(core.pcie_pauses(), list)
        try:
            core.resume_pcie("bad-bdf")
        except ValueError:
            pass
        else:
            raise AssertionError("resume_pcie must reject invalid BDF")
        # 6) 自定义 V19 / 原始 dump 解析：传入已生成的 V19 直接使用
        v19p = core.bundled_v19_path()
        got, sha, src = core.resolve_v19_for_write(dump_path=str(v19p))
        assert got == v19p and sha == core.EXPECTED_V19_SHA256 and "自定义 V19" in src, (got, sha, src)
        # 7) 状态文件目标判定（Gen2-only 时 Gen2 即成功；Gen3 目标不把 Gen2 成功当达标）
        assert core._gen3_target_met({"fresh_success": True, "reached_gen": 2}, 2) is True
        assert core._gen3_target_met({"fresh_success": True, "reached_gen": 2}, 3) is False
        assert core._gen3_target_met({"fresh_success": True, "reached_gen": 3}, 3) is True
        assert core._gen3_target_met({"fresh_success": True, "reached_gen": 0}, 3) is True
        # 8) 自动重启 / 静默装驱动提示弹窗
        sig = _inspect.signature(core.shutdown_restart)
        assert "notice" in sig.parameters, sig
        assert hasattr(core, "popup_notice") and hasattr(core, "_NoticePopup")
        if csrc:
            assert "请不要关闭电脑" in csrc and "正在自动安装 NVIDIA 官方显卡驱动" in csrc
        if not getattr(sys, "frozen", False):
            import app as app_mod

            asrc = Path(app_mod.__file__).read_text(encoding="utf-8")
            assert "请不要关闭电脑" in asrc
            assert "self.pcie_gen2 = tk.BooleanVar" in asrc
            assert "self.display_gsp = tk.BooleanVar" in asrc
            assert "def _do_pcie_request" in asrc and "def _do_pcie_resume" in asrc
            assert "def _pick_vbios_dump" in asrc
        return (
            "v3.2.1: 0.04 V19 map / GSP profile / gen2-only plan+cmd / PCIe pause regex / "
            "notice popup (请不要关闭电脑) OK"
        )

    def t_sm_toggle():
        """v1.4.8+ / v1.7.0：SM 解锁可切换（自编译 v3.3.0 FULL EFI + SM.CFG）· 驱动残留清理 · NOLOG / 基准接口。"""
        import inspect as _inspect

        # 1) 内置自编译 SM EFI：校验 + 标记识别（必须与官方 EFI 区分开）
        sm_path = core.bundled_efi_path("v330_sm")
        assert sm_path is not None, "bundled v330_sm EFI missing / sha mismatch"
        info = core.validate_efi_file(sm_path)
        assert info["official_full"] is True and info["custom_build"] is True, info
        assert info["official_v330"] is True and info["sm_toggle_capable"] is True and info["sm_cfg_reader"] is True, info
        assert info["audio_capable"] is True and info["nolog_capable"] is True, info
        for k in ("display_cfg_reader", "display_policy", "fuse_display_v2", "devid_policy", "devid_cfg_reader",
                  "audio_policy", "nolog_policy", "nolog_cfg_reader"):
            assert info["policy"].get(k) is True, (k, info["policy"])
        assert info["policy"].get("image_v330") is True, info["policy"]
        off_info = core.validate_efi_file(core.bundled_efi_path("v330"))
        assert off_info["custom_build"] is False and off_info["sm_toggle_capable"] is False, off_info
        assert off_info["audio_capable"] is True and off_info["nolog_capable"] is True, off_info
        assert info["sha256"] != off_info["sha256"]
        assert "自编译" in info["variant"], info["variant"]

        # 2) SM.CFG 解析 / 模式解析纯函数（音频不再改变 EFI 选择）
        assert core.ESP_SM_CFG.lower() == r"\efi\40hx\sm.cfg"
        assert core.parse_sm_cfg(core.SM_CFG_ENABLE) == "enabled"
        assert core.parse_sm_cfg(core.SM_CFG_DISABLE) == "disabled"
        assert core.parse_sm_cfg(b"garbage") == "invalid" and core.parse_sm_cfg(None) == "missing"
        assert core.efi_meta_for_mode(True) is core.BUNDLED_EFIS["v330"]
        assert core.efi_meta_for_mode(False) is core.BUNDLED_EFIS["v330_sm"]
        assert core.efi_meta_for_mode(True, True) is core.BUNDLED_EFIS["v330"]
        assert core.efi_meta_for_mode(False, True) is core.BUNDLED_EFIS["v330_sm"]
        assert core.efi_kind_for_mode(True) == "v330"
        assert core.efi_kind_for_mode(False) == "v330_sm"
        assert core.efi_kind_for_mode(True, True) == "v330"
        assert core.efi_kind_for_mode(False, True) == "v330_sm"
        assert core.current_efi_mode(True) is True and core.current_efi_mode(False) is False
        assert core.custom_sm_efi_sha() == info["sha256"] and core.official_efi_sha() == off_info["sha256"]
        assert core.custom_audio_efi_sha() == ""
        rt = core.runtime_efi_info()
        assert set(rt) >= {"path", "exists", "mode", "sha256"}, rt

        # 3) 默认选项 / 归一 / 计划与预演
        o = core._norm_opts(None)
        assert o["sm_unlock"] is True and o["clean_driver"] is True, o
        o2 = core._norm_opts({"sm_unlock": 0, "clean_driver": 0})
        assert o2["sm_unlock"] is False and o2["clean_driver"] is False, o2
        cmds_on = core.oneclick_plan_commands({"route": "A"})
        cmds_off = core.oneclick_plan_commands({"route": "A", "sm_unlock": False, "clean_driver": False})
        assert not any("-efi " in c for c in cmds_on), cmds_on
        assert any("-efi " in c and "40HXUNLK.EFI" in c for c in cmds_off), cmds_off
        assert any("SM.CFG=0" in c for c in cmds_off), cmds_off
        assert not any("pnputil /enum-drivers" in c for c in cmds_off), cmds_off
        assert any("pnputil /enum-drivers" in c for c in cmds_on), cmds_on
        plan_on = core.oneclick_plan({"route": "A"})
        plan_off = core.oneclick_plan({"route": "A", "sm_unlock": False})
        assert any("官方原版" in s for s in plan_on), plan_on
        assert any("自编译 SM 可切换版" in s for s in plan_off), plan_off
        assert any("34 SM" in s for s in plan_off), plan_off
        dr = core.dry_run(opts={"route": "A", "sm_unlock": False, "clean_driver": False})
        by_id = {x["id"]: x for x in dr.get("items") or []}
        assert "sm_unlock" in by_id and by_id["sm_unlock"]["level"] == "ok", by_id.get("sm_unlock")
        assert "34 SM" in by_id["sm_unlock"]["detail"], by_id["sm_unlock"]
        assert "clean_driver" not in by_id, by_id.get("clean_driver")
        dr2 = core.dry_run(opts={"route": "A"})
        by_id2 = {x["id"]: x for x in dr2.get("items") or []}
        assert by_id2["sm_unlock"]["level"] == "ok" and "36 SM" in by_id2["sm_unlock"]["detail"]
        assert by_id2["clean_driver"]["level"] == "ok", by_id2["clean_driver"]

        # 4) 驱动残留清理 / 常驻重试 / 自编译 EFI 注入
        assert callable(core.clean_nvidia_driver_residue)
        sig = _inspect.signature(core.deploy_efi)
        assert "sm_unlock" in sig.parameters and "audio_unlock" in sig.parameters, sig
        sig2 = _inspect.signature(core.install_runtime_copy)
        assert "sm_unlock" in sig2.parameters and "audio_unlock" in sig2.parameters, sig2
        try:
            csrc = Path(core.__file__).read_text(encoding="utf-8")
        except OSError:
            csrc = ""
        if csrc:
            for needle in ("clean_nvidia_driver_residue", "ESP_SM_CFG", "CMPUNLOCKER-SM: POLICY file=", "SM_CFG_DISABLE"):
                assert needle in csrc, needle
        run_ps = core.vendor_dir() / "gen3_retry_run.ps1"
        ins_ps = core.vendor_dir() / "gen3_retry_install.ps1"
        rtxt = run_ps.read_text(encoding="utf-8")
        itxt = ins_ps.read_text(encoding="utf-8")
        assert "-efi" in rtxt and "40HXUNLK.EFI" in rtxt and "FastMinutes" in rtxt, rtxt[:200]
        assert "RepetitionInterval" in itxt and "AtStartup" in itxt and "-TargetGen" in itxt, itxt[:200]
        assert "MaxMinutes" not in rtxt and "MaxMinutes" not in itxt
        if not getattr(sys, "frozen", False):
            import app as app_mod

            asrc = Path(app_mod.__file__).read_text(encoding="utf-8")
            for needle in ("self.sm_unlock = tk.BooleanVar", "self.clean_driver = tk.BooleanVar",
                           "开启 SM 解锁", "装驱动前清理旧 NVIDIA 驱动残留", "_sm_mode_text", "_sm_mode_warn"):
                assert needle in asrc, needle
            assert asrc.count("sm_unlock=bool(self.sm_unlock.get())") >= 3, "deploy_efi sm_unlock not wired"
        return (
            "SM toggle: custom EFI markers OK (sha=" + info["sha256"][:12] + "…); SM.CFG parse OK; "
            "plan/dry-run 34/36 SM OK; clean_driver OK; gen3 persistent retry + -efi OK"
        )

    def t_clear_all():
        """「清除所有改动」按钮接入 reset_all（与 CMP40HX-Reset-All 共用实现），并移除界面预演按钮。"""
        import inspect as _inspect
        import reset_all

        sig = _inspect.signature(reset_all.run_reset)
        for name in ("keep_unlock", "log_sink", "backup_base", "include_self"):
            assert name in sig.parameters, sig
        assert "include_self" in _inspect.signature(reset_all.stop_running).parameters
        for func in ("make_backup", "rollback_registry_direct", "cleanup_esp", "remove_tool_tasks",
                     "remove_extra_boot_entries", "remove_startup_values", "remove_legacy_drivers",
                     "cleanup_state_dirs", "verify_after", "dry_run",
                     "scan_40hx_boot_slots", "scan_startup_values", "cleanup_policy_keys",
                     "cleanup_leftover_display_registry", "_kill_writer_processes"):
            assert callable(getattr(reset_all, func)), func
        for task_name in ("40HX PCIe Gen3 Bring-up", "40HX RMPcieLinkSpeed Guard", "40HX Unlock",
                          "40HX Display Unlock Test"):
            assert task_name in reset_all.TASK_NAMES, task_name
        # 完整 resetall 新增清理项：旧驱动 / 策略键 / 显示兜底值 / 全 BootXXXX 扫描
        for fn in ("40hx_bridge.sys", "40hx_early.sys", "40hx_early-d.sys"):
            assert fn in reset_all.LEGACY_DRIVER_FILES, fn
        assert any(k[1].lower().endswith("40hxunlock") for k in reset_all.POLICY_REG_KEYS), reset_all.POLICY_REG_KEYS
        assert any(k[1].lower().endswith("cmp40hx") for k in reset_all.POLICY_REG_KEYS), reset_all.POLICY_REG_KEYS
        for v in ("DisableDynamicPstate", "RmForceEnableGen2", "RMPcieLinkSpeed"):
            assert v in reset_all.DISPLAY_EXPERIMENTAL_VALUES, v
        import struct as _struct

        class _FakeBootH:
            def read_var(self, name):
                if name == "BootOrder":
                    return _struct.pack("<2H", 0x0001, 0x0012)
                if name == "Boot0012":
                    return b"raw"
                return None

            def parse_load_option(self, raw):
                return (1, "40HX Unlock", b"\x00")

        _hits, _order = reset_all.scan_40hx_boot_slots(_FakeBootH())
        assert _hits == [0x12] and _order == [0x0001, 0x0012], (_hits, _order)

        # BCD 里的 40HX 固件对象（官方安装器用 bcdedit 建的 “40HX Unlock”）：只删 NVRAM 的
        # Boot#### 会被后续 bcdedit /enum 重新同步回来（“Boot0000 删不掉”）；须先 bcdedit /delete。
        _fw_sample = (
            "Windows 启动管理器\n--------------------\n标识符                  {bootmgr}\n"
            "description             Windows Boot Manager\n\n"
            "固件应用程序(101fffff)\n--------------------\n"
            "标识符                  {11111111-2222-3333-4444-555555555555}\n"
            "description             40HX Unlock\n"
            "path                    \\EFI\\40HX\\40HXUNLK.EFI\n\n"
            "固件应用程序(101fffff)\n--------------------\n"
            "标识符                  {aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee}\n"
            "描述                    Windows 启动管理器\n"
            "path                    \\EFI\\Microsoft\\Boot\\bootmgfw.efi\n"
        )
        _fw_targets = reset_all._firmware_40hx_blocks(_fw_sample)
        assert _fw_targets == [("{11111111-2222-3333-4444-555555555555}", "40HX Unlock")], _fw_targets

        class _FakeBCD:
            def __init__(self):
                self.vars = {
                    "Boot0000": _struct.pack("<IH", 1, 6) + "40HX Unlock\x00".encode("utf-16le") + b"\x00\x00",
                    "Boot0001": _struct.pack("<IH", 1, 6) + "Windows Boot Manager\x00".encode("utf-16le") + b"\x00\x00",
                    "BootOrder": _struct.pack("<2H", 0x0000, 0x0001),
                }
            def read_var(self, n): return self.vars.get(n)
            def write_var(self, n, d):
                if d == b"": self.vars.pop(n, None)
                else: self.vars[n] = d
            def enable_sysenv_priv(self): pass
            def parse_load_option(self, raw):
                return 1, raw[6:].decode("utf-16le", "ignore").rstrip("\x00"), b"\x00"

        _fh = _FakeBCD(); _calls = []
        _orig = (reset_all.core._vendor_module, reset_all.core._bcd_firmware_raw, reset_all.core._run_capture, reset_all.time.sleep)
        reset_all.core._vendor_module = lambda name: _fh
        reset_all.core._bcd_firmware_raw = lambda: _fw_sample
        reset_all.core._run_capture = lambda argv, timeout=20, cwd=None: (_calls.append(list(argv)) or (0, ""))
        reset_all.time.sleep = lambda s: None
        try:
            reset_all.remove_extra_boot_entries()
            assert any(c[:3] == ["bcdedit.exe", "/delete", "{11111111-2222-3333-4444-555555555555}"] for c in _calls), _calls
            assert "Boot0000" not in _fh.vars and _fh.vars.get("BootOrder") == _struct.pack("<1H", 0x0001), _fh.vars
            reset_all.remove_extra_boot_entries(final=True)
        finally:
            (reset_all.core._vendor_module, reset_all.core._bcd_firmware_raw, reset_all.core._run_capture, reset_all.time.sleep) = _orig
        try:
            rsrc = Path(reset_all.__file__).read_text(encoding="utf-8")
        except OSError:
            rsrc = ""
        if rsrc:
            assert "range(0x100)" in rsrc, "boot scan must cover Boot0000..Boot00FF"
            assert "def cleanup_policy_keys" in rsrc and "def cleanup_leftover_display_registry" in rsrc
            assert "def scan_startup_values" in rsrc and "def scan_40hx_boot_slots" in rsrc
            assert "def _firmware_40hx_blocks" in rsrc and "def remove_40hx_bcd_objects" in rsrc
            assert "bcdedit.exe" in rsrc and "remove_extra_boot_entries(final=True)" in rsrc
            # v1.6.3：先删计划任务 → 杀常驻脚本/续跑实例 → 收尾再杀一次 + 再清一次显示/Gen3 残留
            assert "def _kill_writer_processes" in rsrc and "--resume" in rsrc
            assert "gen3_retry_run" in rsrc and "linkspeed_guard_run" in rsrc
            _i_run = rsrc.index("def _run_reset_inner")
            _run_src = rsrc[_i_run:]
            assert _run_src.index("remove_tool_tasks(backup)") < _run_src.index("recover_native_mode(")
            assert _run_src.count("cleanup_leftover_display_registry()") >= 2
            assert _run_src.count("_kill_writer_processes()") >= 1
            assert "策略注册表键仍存在" in rsrc and "仍残留 V19 / DP++ vbios" in rsrc
            assert "RmForceEnableGen2" in rsrc and "DisableDynamicPstate" in rsrc
        if not getattr(sys, "frozen", False):
            root = reset_all.default_workspace_root()
            assert root == Path(__file__).resolve().parents[2], root
            assert (root / "CMP40HX-Tool").is_dir(), root
            import app as app_mod

            asrc = Path(app_mod.__file__).read_text(encoding="utf-8")
            for bad in ("btn_dry_run", "_do_dry_run", "_after_dry_run", "预演（只读"):
                assert bad not in asrc, bad
            for needle in ("btn_clear_all", "清除所有改动", "reset_all.run_reset", "include_self=False",
                           "_suppress_cfg_save", "log_sink=self.log"):
                assert needle in asrc, needle
            wrapper = (root / "CMP40HX-Reset-All.py").read_text(encoding="utf-8")
            assert "import reset_all" in wrapper and "reset_all.run_reset(" in wrapper, "wrapper"
        return ("clear-all button -> reset_all.run_reset (full shared impl: policy keys / display leftovers / "
                "legacy drivers / 256-slot UEFI scan / post-verify) OK; dry-run button removed; wrapper shares module")

    def t_driver_uninstall_progress():
        """卸载显卡驱动按钮 / 移植的 NVIDIA 驱动卸载 / 第二次重启进度弹窗 / 第一次重启不弹提示。"""
        import inspect as _inspect

        # 1) 卸载驱动：解析器（中英文 pnputil 输出）+ 入口函数
        sample = (
            "Microsoft PnP 工具\n\n"
            "发布名称:          oem11.inf\n"
            "原始名称:          nv_dispi.inf\n"
            "提供程序名称:      NVIDIA\n"
            "类名称:            显示\n"
            "驱动程序版本:      32.0.15.6140\n\n"
            "Published Name:     oem21.inf\n"
            "Original Name:      nvhda.inf\n"
            "Provider Name:      NVIDIA\n"
            "Class Name:         Sound, video and game controllers\n\n"
            "发布名称:          oem33.inf\n"
            "原始名称:          igdlh64.inf\n"
            "提供程序名称:      Intel Corporation\n"
            "类名称:            显示\n"
        )
        parsed = core.parse_pnputil_drivers(sample)
        assert len(parsed) == 3, parsed
        assert parsed[0]["inf"] == "oem11.inf" and parsed[0]["original"] == "nv_dispi.inf", parsed[0]
        nv = core._all_nvidia_driver_packages(sample)
        assert {p["inf"] for p in nv} == {"oem11.inf", "oem21.inf"}, nv
        sig = _inspect.signature(core.uninstall_nvidia_driver)
        assert list(sig.parameters) == ["log"], sig
        for svc in ("NVDisplay.ContainerLocalSystem", "NvContainerLocalSystem", "NvTelemetryContainer", "nvlddmkm"):
            assert svc in core.NVIDIA_UNINSTALL_SERVICES, svc
        assert callable(core._nvidia_display_class_keys)

        # 2) 进度弹窗：流动动画进度条 + 当前步骤（不显示百分比数字）；延时关闭；非 daemon
        sig_p = _inspect.signature(core.popup_notice)
        for name in ("progress", "daemon", "step", "items"):
            assert name in sig_p.parameters, sig_p
        p = core._NoticePopup("请不要关闭电脑", "测试", progress=0, daemon=False,
                              step="步骤 1 / 4 · 检查新设备")
        assert p.progress == 0 and "步骤 1 / 4" in p.step
        p.set_progress(55, text="正在安装驱动", step="步骤 2 / 4 · 正在安装 NVIDIA 官方显卡驱动")
        assert p.progress == 55 and "正在安装驱动" in p.text and "步骤 2 / 4" in p.step
        p.set_progress(150, step="步骤 4 / 4 · 即将进行第 2 次重启")
        assert p.progress == 100
        p.set_close_after(0.01)
        assert p._close_at is not None and hasattr(p, "set_close_after")

        # 2b) 结果清单：把 verify_all 条目按“部分”汇总（成功 / 提醒 / 未通过 / 跳过）
        fake_res = {
            "passed": False,
            "counts": {"ok": 3, "warn": 0, "fail": 1, "skip": 0},
            "items": [
                core._vitem("efi_deployed", "解锁 EFI 部署", "ok", "ok"),
                core._vitem("boot_entry", "固件启动项", "ok", "ok"),
                core._vitem("device_live", "显卡设备与驱动", "ok", "ok"),
                core._vitem("display_registry", "显示解锁注册表 (V19)", "fail", "vbios 非 V19"),
            ],
        }
        rows = core.result_report_rows(fake_res)
        by_title = {r["title"]: r for r in rows}
        assert "解锁固件与启动项" in by_title and by_title["解锁固件与启动项"]["level"] == "ok", rows
        assert "显卡与官方驱动" in by_title and by_title["显卡与官方驱动"]["level"] == "ok", rows
        assert "显示解锁配置" in by_title and by_title["显示解锁配置"]["level"] == "fail", rows
        assert "vbios" in by_title["显示解锁配置"]["detail"], rows
        assert hasattr(core, "popup_result_report")
        # 2b2) 第二次重启安装驱动失败弹窗（err 图标 + 失败原因 / 处理建议；NO_POPUP 时为空操作）
        sig_f = _inspect.signature(core._fail_resume)
        for name in ("popup", "popup_title"):
            assert name in sig_f.parameters, sig_f
        assert callable(core.popup_resume_failure)
        p_fail = core._NoticePopup("显卡驱动自动安装失败", "测试失败", icon="err", daemon=False,
                                   seconds=300, items=[{"title": "失败原因", "level": "fail", "detail": "x"},
                                                       {"title": "处理建议", "level": "warn", "detail": "y"}])
        assert p_fail.icon == "err" and len(p_fail.items or []) == 2 and p_fail.seconds == 300
        old_no_popup = os.environ.get("CMP40HX_NO_POPUP")
        os.environ["CMP40HX_NO_POPUP"] = "1"
        try:
            assert core.popup_result_report(fake_res) is None
            assert core.popup_resume_failure("测试失败", "请重试") is None
        finally:
            if old_no_popup is None:
                os.environ.pop("CMP40HX_NO_POPUP", None)
            else:
                os.environ["CMP40HX_NO_POPUP"] = old_no_popup

        # 2c) 单次安装日志写到桌面：路径 / 写入 / 结束清理（用临时目录，不碰真实桌面）
        tmpd = tempfile.mkdtemp(prefix="cmp40hx-desk-")
        old_desk = os.environ.get("CMP40HX_DESKTOP_DIR")
        try:
            os.environ["CMP40HX_DESKTOP_DIR"] = tmpd
            lp = core.desktop_install_log_path()
            assert Path(lp).parent.resolve() == Path(tmpd).resolve(), lp
            assert Path(lp).name.startswith("40HX安装日志-") and str(lp).endswith(".log"), lp
            core.begin_install_log(lp)
            core.install_log_append("测试日志行：安装开始", "head")
            core.install_log_append("第二行", "ok")
            core.finish_install_log(True, "测试")
            assert core.install_log_path() is None
            txt = Path(lp).read_text(encoding="utf-8")
            assert "CMP40HX 安装日志" in txt and "测试日志行：安装开始" in txt and "第二行" in txt, txt[:200]
            assert "成功完成" in txt, txt[-200:]
        finally:
            core.set_install_log(None)
            if old_desk is None:
                os.environ.pop("CMP40HX_DESKTOP_DIR", None)
            else:
                os.environ["CMP40HX_DESKTOP_DIR"] = old_desk
            shutil.rmtree(tmpd, ignore_errors=True)

        # 3) 源码断言：第一次重启不弹提示；第二次重启用动画步骤弹窗；结果弹窗；桌面日志；界面按钮位置
        try:
            csrc = Path(core.__file__).read_text(encoding="utf-8")
        except OSError:
            csrc = ""
        if csrc:
            assert "set_progress(100, text=restart_txt, step=restart_step)" in csrc
            assert "第 2 次重启" in csrc and "daemon=False" in csrc
            assert "步骤 2 / 4 · 正在自动安装 NVIDIA 官方显卡驱动" in csrc
            assert "lbl_pct" not in csrc, "百分比数字已移除"
            assert "icon.ico" in csrc and "iconbitmap" in csrc and "set_app_user_model_id" in csrc
            assert "def result_report_rows" in csrc and "def popup_result_report" in csrc
            assert "popup_result_report(res, log=log)" in csrc
            assert "def user_desktop_dir" in csrc and "def desktop_install_log_path" in csrc
            assert "def install_log_append" in csrc and "def finish_install_log" in csrc
            assert '"install_log": str(install_log_path() or "")' in csrc
            assert "def uninstall_nvidia_driver" in csrc and "pnputil.exe" in csrc
            assert "/delete-driver" in csrc and "/scan-devices" in csrc
            assert "NVIDIA Corporation" in csrc and "Downloader" in csrc and "Installer2" in csrc
            # 第二次重启安装驱动失败弹窗（原因 + 建议 + 日志路径；异常也兜底）
            assert "def popup_resume_failure" in csrc and "显卡驱动自动安装失败" in csrc
            assert "popup=True" in csrc and 'popup_title="显卡驱动自动安装失败"' in csrc
            assert "NVIDIA 官方驱动静默安装异常" in csrc and "续跑驱动阶段异常" in csrc
            assert "target_dev=dev_id" in csrc
        if not getattr(sys, "frozen", False):
            import app as app_mod

            asrc = Path(app_mod.__file__).read_text(encoding="utf-8")
            assert "写入并试跑" not in asrc and "一键运行" in asrc
            assert "core.shutdown_restart(15)" in asrc, "first restart should not pop notice"
            assert "core.shutdown_restart(15, notice=" not in asrc, "first restart notice popup still present"
            assert "core.install_log_append" in asrc and "core.begin_install_log" in asrc
            assert "core.finish_install_log" in asrc
            # “卸载显卡驱动”按钮已从“常用调优”移到右侧“回滚全部改动”下方
            i_clear = asrc.index("self.btn_clear_all =")
            i_uninst = asrc.index("self.btn_uninstall_driver =")
            i_manual = asrc.index('text="手 动 安 装"')
            assert i_clear < i_uninst < i_manual, (i_clear, i_uninst, i_manual)
            assert asrc.count("self.btn_uninstall_driver =") == 1
            for needle in ("btn_uninstall_driver", "卸载显卡驱动", "def _do_uninstall_driver",
                           "def _after_uninstall_driver", "core.uninstall_nvidia_driver"):
                assert needle in asrc, needle
        return ("driver uninstall parser/entry OK; animated step popup OK; result popup OK; driver-fail popup OK; "
                "desktop log OK; first restart w/o notice; second restart animated steps; uninstall button moved; tab=一键运行")

    def t_dpplus():
        """v1.5.0（上游 7d56b33）：J1 DP++（被动 DP→HDMI 转接线）镜像 / 恒频补丁 / 参数选择 / 计划与状态。"""
        import hashlib

        # 1) 上游 patch_vbios.py DP++ 映射与内置常量一致；由标准 V19 生成 DP++ 镜像
        pv = core._vendor_module("patch_vbios")
        by_v19 = getattr(pv, "DPPLUS_BY_V19", {})
        assert by_v19.get(core.EXPECTED_V19_SHA256) == core.EXPECTED_V19_DPPLUS_SHA256, by_v19
        assert by_v19.get(core.V19_04_SHA256) == core.V19_04_DPPLUS_SHA256, by_v19
        v19p = core.bundled_v19_path()
        assert v19p is not None, "bundled V19 missing"
        v19 = v19p.read_bytes()
        dp = bytes(pv.dpplus_image(v19))
        dp_sha = hashlib.sha256(dp).hexdigest()
        assert dp_sha == core.EXPECTED_V19_DPPLUS_SHA256, dp_sha
        assert getattr(pv, "profile_edits", None) and len(getattr(pv, "DPPLUS_EDITS", ())) == 8

        # 2) 状态识别：DP++ 原版 / DP++ + 恒频补丁（仅 0.06 变体）
        st_dp = core.vbios_state(dp)
        assert st_dp["is_v19"] and st_dp["dpplus"] and st_dp["original"] and not st_dp["patched"], st_dp
        assert st_dp["variant"] == "0.06" and st_dp["stripe_capable"], st_dp
        fixed = core.stripe_fix_bytes(dp)
        dp_fix_sha = hashlib.sha256(fixed).hexdigest()
        assert dp_fix_sha == core.EXPECTED_V19_DPPLUS_STRIPE_SHA256, dp_fix_sha
        assert core.stripe_fix_bytes(fixed) == fixed, "DP++ stripe fix must be idempotent"
        st_fix = core.vbios_state(fixed)
        assert st_fix["is_v19"] and st_fix["dpplus"] and st_fix["patched"] and not st_fix["original"], st_fix
        assert core.stripe_undo_bytes(fixed) == dp, "DP++ stripe undo must restore DP++ image"
        assert core.stripe_undo_bytes(dp) == dp, "DP++ stripe undo on unpatched image must be idempotent"
        tampered = bytearray(dp)
        tampered[0x53EF] ^= 0x01
        for bad in (bytes(tampered), dp[:-1] + b"\x00"):
            try:
                core.stripe_fix_bytes(bad)
            except ValueError:
                pass
            else:
                raise AssertionError("tampered DP++ vbios should be rejected")

        # 3) 官方参数选择：标准 / GSP / DP++ / DP++ + GSP
        cases = [
            ("1f0b", False, False, "-display-enable"),
            ("1f0b", False, True, "-display-enable-dpplus"),
            ("1f07", False, False, "-display-enable-swap"),
            ("1f07", True, False, "-display-enable-swap-gsp"),
            ("1f07", False, True, "-display-enable-dpplus"),
            ("1f07", True, True, "-display-enable-dpplus-gsp"),
            ("1f06", True, True, "-display-enable-dpplus-gsp"),
            ("1f06", False, True, "-display-enable-dpplus"),
        ]
        for dev, gsp, dpp, want in cases:
            got = core.display_action_for(dev, gsp=gsp, dpplus=dpp)
            assert got == want, (dev, gsp, dpp, got, want)
        for gsp, dpp in ((True, False), (True, True)):
            try:
                core.display_action_for("1f0b", gsp=gsp, dpplus=dpp)
            except ValueError:
                pass
            else:
                raise AssertionError("GSP on 1F0B must be rejected")

        # 4) 一键默认选项 / 计划 / 命令
        o = core._norm_opts(None)
        assert o["display_dpplus"] is False, o
        cmds_b = core.oneclick_plan_commands({"route": "B", "display_dpplus": True})
        assert any("-display-enable-dpplus " in c and "dpplus-gsp" not in c for c in cmds_b), cmds_b
        cmds_a = core.oneclick_plan_commands({"route": "A", "display_dpplus": True})
        assert any("-display-enable-dpplus " in c for c in cmds_a), cmds_a
        cmds_ag = core.oneclick_plan_commands({"route": "A", "display_dpplus": True, "display_gsp": True})
        assert any("-display-enable-dpplus-gsp" in c for c in cmds_ag), cmds_ag
        plan_a = core.oneclick_plan({"route": "A", "display_dpplus": True})
        plan_ag = core.oneclick_plan({"route": "A", "display_dpplus": True, "display_gsp": True})
        assert any("J1 DP++" in x for x in plan_a) and any("被动" in x for x in plan_a), plan_a
        assert any("-display-enable-dpplus-gsp" in x for x in plan_ag), plan_ag
        cmds_bg = core.oneclick_plan_commands({"route": "B", "display_dpplus": True, "display_gsp": True})
        assert any("-display-enable-dpplus " in c and "swap-gsp" not in c for c in cmds_bg), cmds_bg

        # 5) 自定义 VBIOS：DP++ 镜像仅在勾选 DP++ 时接受；传标准 V19 仍走标准解析
        tmpd = Path(tempfile.mkdtemp(prefix="cmp40hx-dpplus-"))
        try:
            dpp = tmpd / "v19_dpplus.bin"
            dpp.write_bytes(dp)
            got_p, got_sha, got_src = core.resolve_v19_for_write(dump_path=str(dpp), dpplus=True)
            assert got_p == dpp and got_sha == dp_sha and "DP++" in got_src, (got_p, got_sha, got_src)
            try:
                core.resolve_v19_for_write(dump_path=str(dpp))
            except RuntimeError:
                pass
            else:
                raise AssertionError("DP++ image must be rejected when dpplus is not requested")
            got_v, sha_v, src_v = core.resolve_v19_for_write(dump_path=str(v19p), dpplus=True)
            assert got_v == v19p and sha_v == core.EXPECTED_V19_SHA256 and "自定义 V19" in src_v, (got_v, sha_v, src_v)
        finally:
            shutil.rmtree(tmpd, ignore_errors=True)

        # 6) 内置安装器能力 / 结果分组
        info = core.bundled_installer_info()
        assert info["exists"] and info["kind"] == "v3.3.0" and info["has_dpplus"] is True, info
        assert "DP++" in info.get("note", ""), info
        grp = {g[0]: g[2] for g in core.RESULT_GROUP_DEFS}
        assert "display_dpplus" in grp["display"], grp

        # 7) 源码 / 界面断言
        try:
            csrc = Path(core.__file__).read_text(encoding="utf-8")
        except OSError:
            csrc = ""
        if csrc:
            for needle in ("display_action_for", "EXPECTED_V19_DPPLUS_SHA256", "EXPECTED_V19_DPPLUS_STRIPE_SHA256",
                           "display_dpplus", "-display-enable-dpplus-gsp", "J1 DP++"):
                assert needle in csrc, needle
        if not getattr(sys, "frozen", False):
            import app as app_mod
            asrc = Path(app_mod.__file__).read_text(encoding="utf-8")
            assert "self.display_dpplus = tk.BooleanVar" in asrc
            assert "J1 DP++（被动 DP→HDMI 转接线）" in asrc
            assert "display_dpplus" in asrc and "-display-enable-dpplus" in asrc
        return (f"J1 DP++: image={dp_sha[:12]}… / stripe={dp_fix_sha[:12]}… / 8 action combos / "
                "plan A+B+GSP / custom image gate / bundled installer has_dpplus OK")

    def t_audio_chain():
        """v1.6.1：音频输出合并进自编译音频版 FULL EFI（AUDIO.CFG）· 旧版 “40HX HDA” 启动项清理 · HDAEXP 解析 · 计划 / 预演 / 校验 / 界面断言。"""
        class FakeH:
            def __init__(self, order, boot):
                self.vars = {"BootOrder": struct.pack(f"<{len(order)}H", *order)}
                self.vars.update(boot)
            def read_var(self, n):
                return self.vars.get(n)
            def write_var(self, n, d):
                if d == b"":
                    self.vars.pop(n, None)
                else:
                    self.vars[n] = d
            def enable_sysenv_priv(self):
                pass
            def parse_load_option(self, raw):
                attrs, fpl_len = struct.unpack_from("<IH", raw, 0)
                pos = 6
                desc = bytearray()
                while pos + 2 <= len(raw):
                    ch = raw[pos:pos + 2]
                    pos += 2
                    if ch == b"\x00\x00":
                        break
                    desc.extend(ch)
                return attrs, desc.decode("utf-16le", errors="replace"), raw[pos:pos + fpl_len]
            def build_load_option(self, hd_node, desc, path):
                d = (desc + "\0").encode("utf-16le")
                p = (path + "\0").encode("utf-16le")
                fp = struct.pack("<BBH", 4, 4, 4 + len(p)) + p
                fpl = hd_node + fp + struct.pack("<BBH", 0x7F, 0xFF, 4)
                return struct.pack("<IH", 1, len(fpl)) + d + fpl
            def find_esp_hd_node(self):
                return b"HDNODE"

        # 1) 旧版独立音频启动项（40HX HDA → 40HXHDA.EFI）清理 + 恢复 40HX Unlock 第一
        mk = FakeH([], {})
        wbm = mk.build_load_option(b"HDNODE", "Windows Boot Manager", r"\EFI\Microsoft\Boot\bootmgfw.efi")
        unl = mk.build_load_option(b"HDNODE", "40HX Unlock", r"\EFI\40HX\40HXUNLK.EFI")
        hda = mk.build_load_option(b"HDNODE", core.AUDIO_BOOT_DESC, core.ESP_AUDIO_EFI)
        h = FakeH([3, 0, 5], {"Boot0000": wbm, "Boot0005": unl, "Boot0003": hda})
        orig_helper = core._audio_boot_helper
        core._audio_boot_helper = lambda: h
        try:
            st = core.audio_boot_state()
            assert st["available"] and st["slots"] == [3] and st["first"], st
            assert core.remove_audio_boot_entries() == [3]
            assert h.read_var("Boot0003") is None
            order = core._boot_slots_order(h)
            assert order == [5, 0], order
            st = core.audio_boot_state()
            assert st["available"] and st["slots"] == [] and st["unlock_first"], st
            assert core.remove_audio_boot_entries() == []
        finally:
            core._audio_boot_helper = orig_helper

        # 2) v3.3.0 EFI 资产 / 策略标记 / 模式解析 / AUDIO.CFG 解析（音频不再改变 EFI 选择）
        a_path = core.bundled_efi_path("v330")
        assert a_path is not None, "bundled v330 EFI missing / sha mismatch"
        a_info = core.validate_efi_file(a_path)
        assert a_info["official_full"] and a_info["official_v330"] and a_info["custom_build"] is False, a_info
        assert a_info["audio_capable"] and a_info["audio_cfg_reader"] and a_info["audio_policy"], a_info
        assert a_info["nolog_capable"] and a_info["nolog_cfg_reader"] and a_info["nolog_policy"], a_info
        assert "音频" in a_info["variant"] and a_info["sha256"] == core.official_efi_sha(), a_info
        sm_info = core.validate_efi_file(core.bundled_efi_path("v330_sm"))
        assert sm_info["audio_capable"] and sm_info["nolog_capable"] and sm_info["custom_build"], sm_info
        assert core.efi_meta_for_mode(True) is core.BUNDLED_EFIS["v330"]
        assert core.efi_meta_for_mode(False) is core.BUNDLED_EFIS["v330_sm"]
        assert core.efi_meta_for_mode(True, True) is core.BUNDLED_EFIS["v330"]
        assert core.efi_meta_for_mode(False, True) is core.BUNDLED_EFIS["v330_sm"]
        assert core.efi_kind_for_mode(True, True) == "v330" and core.efi_kind_for_mode(False, True) == "v330_sm"
        assert core.ESP_AUDIO_CFG.lower() == r"\efi\40hx\audio.cfg"
        assert core.parse_audio_cfg(core.AUDIO_CFG_ENABLE) == "enabled"
        assert core.parse_audio_cfg(core.AUDIO_CFG_DISABLE) == "disabled"
        assert core.parse_audio_cfg(b"x") == "invalid" and core.parse_audio_cfg(None) == "missing"
        # NOLOG.CFG 解析（v3.3.0）
        assert core.ESP_NOLOG_CFG.lower() == r"\efi\40hx\nolog.cfg"
        assert core.parse_nolog_cfg(core.NOLOG_CFG_DISABLE) == "disabled"
        assert core.parse_nolog_cfg(core.NOLOG_CFG_ENABLE) == "enabled"
        assert core.parse_nolog_cfg(None) == "missing"
        assert core.parse_nolog_cfg(b"x") == "invalid"

        # 3) HDAEXP.TXT 解析（新版 EXPOSED_AND_ASSIGNED / 旧版 NOT_VISIBLE）
        sep = "=" * 80
        block_new = ("\n" + sep + "\nCMPUNLOCKER-HDA-CHAIN version=3.2.1  time=2026-12-31 19:30:00  GPU_REGISTER_WRITES=at_most_1\n"
                     + sep + "\nNVIDIA_DISPLAY_TARGETS=1\nRESULT: EXPOSED_AND_ASSIGNED\n\n"
                     "EXPOSE_SUMMARY targets=1 unlock_state=ok result=EXPOSED_AND_ASSIGNED\n")
        block_old = ("\n" + sep + "\nCMPUNLOCKER-HDA-EXPOSE version=3.2.1  time=2026-12-31 18:48:32  GPU_REGISTER_WRITES=at_most_1\n"
                     + sep + "\nNVIDIA_DISPLAY_TARGETS=1\nRESULT: NOT_VISIBLE readback=0x4000000F fn1=0xffffffff\n")
        p_new = core.parse_audio_log_result(block_old + block_new)
        assert p_new["found"] and p_new["result"] == "EXPOSED_AND_ASSIGNED", p_new
        assert "result=EXPOSED_AND_ASSIGNED" in p_new["summary"], p_new
        p_old = core.parse_audio_log_result(block_old)
        assert p_old["found"] and p_old["result"] == "NOT_VISIBLE", p_old
        assert core.parse_audio_log_result("")["found"] is False
        assert core.parse_audio_log_result("nothing here")["found"] is False

        # 4) 选项 / 计划 / 命令 / 预演 / 结果分组 / 校验（重启前跳过）
        assert core.ONE_CLICK_DEFAULTS["audio_unlock"] is False
        assert core._norm_opts({})["audio_unlock"] is False
        assert core._norm_opts({"audio_unlock": True})["audio_unlock"] is True
        pl = core.oneclick_plan({"route": "B", "audio_unlock": True})
        assert any("音频输出" in x and "AUDIO.CFG=1" in x for x in pl), pl
        assert any("内置 HDA 音频" in x and "AUDIO.CFG=1" in x for x in pl), pl
        cm = core.oneclick_plan_commands({"route": "B", "audio_unlock": True})
        assert any("AUDIO.CFG=1" in x and "SM.CFG=1" in x for x in cm), cm
        cm_sm_off = core.oneclick_plan_commands({"route": "B", "audio_unlock": True, "sm_unlock": False})
        assert any("-efi " in x and "AUDIO.CFG=1" in x and "SM.CFG=0" in x for x in cm_sm_off), cm_sm_off
        cm_audio_off = core.oneclick_plan_commands({"route": "B"})
        assert not any("AUDIO.CFG=1" in x for x in cm_audio_off), cm_audio_off
        assert any("bcdedit /set {fwbootmgr} displayorder <40HX Unlock GUID> /addfirst" in x for x in cm_audio_off), cm_audio_off
        grp = {g[0]: g[2] for g in core.RESULT_GROUP_DEFS}
        assert "audio_result" in grp["efi"] and "cfg_audio" in grp["efi"], grp
        dr = core.dry_run(opts={"route": "B", "audio_unlock": True})
        a_item = [x for x in dr["items"] if x["id"] == "audio"]
        assert a_item and a_item[0]["level"] == "ok" and "AUDIO.CFG=1" in a_item[0]["detail"], a_item
        assets_item = [x for x in dr["items"] if x["id"] == "assets"]
        assert assets_item and "FULL EFI" in assets_item[0]["detail"], assets_item
        va = core.verify_all(route=None, pre_reboot=True, do_check=False, audio_unlock=True)
        ai = [x for x in va["items"] if x["id"] == "audio_result"]
        assert ai and ai[0]["level"] == "skip", ai
        assert [x for x in va["items"] if x["id"] == "cfg_audio"], "cfg_audio item missing"
        assert [x for x in va["items"] if x["id"] == "boot_entry"], "boot_entry item missing"

        # 5) 源码 / 界面断言
        try:
            csrc = Path(core.__file__).read_text(encoding="utf-8")
        except OSError:
            csrc = ""
        if csrc:
            for needle in ("remove_audio_boot_entries", "enable_audio_output", "disable_audio_output",
                           "parse_audio_log_result", "parse_audio_cfg", "ESP_AUDIO_CFG", "AUDIO_CFG_ENABLE",
                           "CMPUNLOCKER-AUDIO: POLICY file=", "v321_audio", "audio_unlock"):
                assert needle in csrc, needle
            assert "ensure_audio_boot_first" not in csrc and "deploy_audio_efi" not in csrc
        if not getattr(sys, "frozen", False):
            import app as app_mod
            asrc = Path(app_mod.__file__).read_text(encoding="utf-8")
            assert "self.audio_unlock = tk.BooleanVar" in asrc
            assert "解锁音频输出（HDA 暴露" in asrc
            assert "self.btn_enable_audio" in asrc and "self.btn_disable_audio" in asrc
        return ("audio merged EFI: legacy boot slot cleanup / AUDIO.CFG parse / v321_audio markers+mode / "
                "HDAEXP parse / plan+commands / dry-run audio item / verify audio_result skip OK")

    def t_v330_features():
        """v1.7.0（上游 v3.3.0）：RTX 2070 软件 VBIOS / NOLOG.CFG / 旧 PCIe 清理 / PCIe 基准 / 自定义值保留。"""
        # 1) 显示动作：RTX 2070 配置（gsp 开 → -display-enable-gsp；关 → -display-enable-nogsp）
        assert core.display_action_for("1f0b", gsp=False, rtx2070=True) == "-display-enable-nogsp"
        assert core.display_action_for("1f0b", gsp=True, rtx2070=True) == "-display-enable-gsp"
        assert core.display_action_for("1f07", gsp=True, rtx2070=True) == "-display-enable-gsp"
        assert core.display_action_for("1f06", gsp=False, rtx2070=True) == "-display-enable-nogsp"
        assert core.display_action_for("1f0b", dpplus=True, rtx2070=True) == "-display-enable-nogsp"
        # 2) NOLOG.CFG 解析 + 常量
        assert core.NOLOG_CFG_DISABLE == b"CMP40HX_NOLOG_V1=1\n"
        assert core.NOLOG_CFG_ENABLE == b"CMP40HX_NOLOG_V1=0\n"
        assert core.parse_nolog_cfg(core.NOLOG_CFG_DISABLE) == "disabled"
        assert core.parse_nolog_cfg(core.NOLOG_CFG_ENABLE) == "enabled"
        assert core.parse_nolog_cfg(None) == "missing" and core.parse_nolog_cfg(b"junk") == "invalid"
        for fn in ("nolog_cfg_state", "set_nolog_cfg", "run_check_benchmark", "cleanup_legacy_pcie"):
            assert callable(getattr(core, fn)), fn
        # 3) RTX 2070 VBIOS 尺寸常量
        assert core.RTX2070_ROM_SIZE == 328192 and core.RTX2070_DUMP_SIZE == 1047040
        # 4) 一键计划 / 命令：清理旧 PCIe（-gen3-disable），不再 -gen3-enable / 注册登录任务
        cmds = core.oneclick_plan_commands({"route": "A"})
        assert any("-gen3-disable" in c for c in cmds), cmds
        assert not any("-gen3-enable" in c or "-gen2-enable" in c for c in cmds), cmds
        pl = core.oneclick_plan({"route": "A"})
        assert any("RTX 2070" in x and "Gen3" in x for x in pl), pl
        # 5) 预演（dry_run）：PCIe 项说明 v3.3.0 新方案；内置资产项标题 v3.3.0
        dr = core.dry_run(opts={"route": "A"})
        by_id = {x["id"]: x for x in dr["items"]}
        assert "pcie_target" in by_id and "RTX 2070" in by_id["pcie_target"]["detail"], by_id.get("pcie_target")
        assert "assets" in by_id and "v3.3.0" in by_id["assets"]["title"], by_id.get("assets")
        assert "text_assets" not in by_id
        # 6) 旧版 EFI 识别为 legacy（用于状态卡黄色提示）
        legacy_sha = next(iter(core._LEGACY_EFI_SHAS))
        assert core._classify_esp_efi_kind(legacy_sha) == "legacy"
        assert core._classify_esp_efi_kind(core.official_efi_sha()) == "official"
        assert core._classify_esp_efi_kind(core.custom_sm_efi_sha()) == "custom_sm"
        # 7) 界面源码断言（新卡片 / 新方法）
        if not getattr(sys, "frozen", False):
            import app as app_mod
            asrc = Path(app_mod.__file__).read_text(encoding="utf-8")
            for needle in ("rtx2070_mode", "rtx2070_rom", "_do_check_benchmark", "run_check_benchmark",
                           "_do_set_nolog", "set_nolog_cfg", "_do_cleanup_pcie", "cleanup_legacy_pcie",
                           "PCIe 基准测试", "RTX 2070 软件 VBIOS", "NOLOG.CFG", "v3.3.0"):
                assert needle in asrc, needle
            assert "btn_gen3_retry" not in asrc and "_do_gen3_retry_install" not in asrc
        try:
            csrc = Path(core.__file__).read_text(encoding="utf-8")
        except OSError:
            csrc = ""
        if csrc:
            for needle in ("RTX2070_ROM_SIZE", "ESP_NOLOG_CFG", "NOLOG_CFG_DISABLE", "run_check_benchmark",
                           "cleanup_legacy_pcie", "EFI_NOLOG_MARKER", "has_rtx2070"):
                assert needle in csrc, needle
        return "v3.3.0: RTX 2070 actions / NOLOG.CFG parse / -gen3-disable cleanup / verify nolog item / UI wiring OK"

    def t_upgrade_efi():
        import shutil as _shutil
        import tempfile as _tempfile

        off_path = core.bundled_efi_path("v330")
        sm_path = core.bundled_efi_path("v330_sm")
        assert off_path and sm_path, "bundled EFI missing"
        off_sha = core.official_efi_sha()
        sm_sha = core.custom_sm_efi_sha()
        legacy_sha = next(iter(core._LEGACY_EFI_SHAS))
        assert core._classify_esp_efi_kind("") == "missing"
        assert core._classify_esp_efi_kind(off_sha) == "official"
        assert core._classify_esp_efi_kind(sm_sha) == "custom_sm"
        assert core._classify_esp_efi_kind(legacy_sha) == "legacy"
        assert core._classify_esp_efi_kind("0" * 64) == "unknown"
        assert "旧版" in core.ESP_EFI_KIND_LABELS["legacy"] and "v3.3.0" in core.ESP_EFI_KIND_LABELS["official"]
        assert "v3.3.0" in core.ESP_EFI_KIND_LABELS["custom_sm"]

        tmp = Path(_tempfile.mkdtemp(prefix="cmp_upgrade_efi_"))
        try:
            # 1) 旧版 EFI（未知 / 旧 v3.2.1 内容）+ 40HX 自己的旧 bootx64.efi（这里用自编译 SM EFI 代表已知 40HX EFI）
            #    → 升级为官方 v3.3.0，保留其它配置
            root = tmp / "esp1"
            d40 = root / "EFI" / "40HX"
            dboot = root / "EFI" / "Boot"
            d40.mkdir(parents=True)
            dboot.mkdir(parents=True)
            old_efi = b"MZ" + b"old-v321-efi-fixture" * 16
            (d40 / "40HXUNLK.EFI").write_bytes(old_efi)
            (dboot / "bootx64.efi").write_bytes(Path(sm_path).read_bytes())
            (d40 / "REBAR.CFG").write_bytes(core.REBAR_CFG_DISABLE)
            (d40 / "DEVID.CFG").write_bytes(b"CMP40HX_DEVID_V1=1\n")
            st0 = core._esp_efi_state_at(root)
            assert st0["kind"] == "unknown" and st0["audio_cfg"] == "missing" and st0["sm_cfg"] == "missing", st0
            r = core._upgrade_esp_efi_at(root, Path(off_path))
            assert r["changed"] and not r["already"] and r["previous_kind"] == "unknown", r
            assert r["boot_updated"] and not r["boot_skipped"], r
            assert core.ESP_EFI_PATH in r["wrote"] and core.ESP_AUDIO_CFG in r["wrote"], r
            assert r["audio_cfg"] == "enabled" and r["sm_cfg"] == "missing", r
            assert (d40 / "40HXUNLK.EFI").read_bytes() == Path(off_path).read_bytes()
            assert (dboot / "bootx64.efi").read_bytes() == Path(off_path).read_bytes()
            assert (d40 / "AUDIO.CFG").read_bytes() == core.AUDIO_CFG_ENABLE
            assert not (d40 / "SM.CFG").exists()
            assert (d40 / "REBAR.CFG").read_bytes() == core.REBAR_CFG_DISABLE
            assert (d40 / "DEVID.CFG").read_bytes() == b"CMP40HX_DEVID_V1=1\n"
            assert not (dboot / "bootx64.efi.40hx.bak").exists()
            st1 = core._esp_efi_state_at(root)
            assert st1["kind"] == "official" and st1["audio_cfg"] == "enabled" and st1["boot_sha256"] == off_sha, st1
            # 重复执行 → 已是最新，不写任何东西
            r2 = core._upgrade_esp_efi_at(root, Path(off_path))
            assert r2["already"] and not r2["changed"] and r2["wrote"] == [], r2

            # 2) 自编译 SM 版（SM.CFG=0）+ bootx64 是 Windows 启动器（非 40HX）→ 只补写 AUDIO.CFG，保留 SM.CFG、bootx64 不动
            root2 = tmp / "esp2"
            (root2 / "EFI" / "40HX").mkdir(parents=True)
            (root2 / "EFI" / "Boot").mkdir(parents=True)
            (root2 / "EFI" / "40HX" / "40HXUNLK.EFI").write_bytes(Path(sm_path).read_bytes())
            boot_foreign = b"MZ" + b"windows-bootmgr" * 16
            (root2 / "EFI" / "Boot" / "bootx64.efi").write_bytes(boot_foreign)
            (root2 / "EFI" / "40HX" / "SM.CFG").write_bytes(core.SM_CFG_DISABLE)
            r3 = core._upgrade_esp_efi_at(root2, Path(sm_path))
            assert r3["changed"] and r3["previous_kind"] == "custom_sm", r3
            assert not r3["boot_updated"] and r3["boot_skipped"], r3
            assert r3["wrote"] == [core.ESP_AUDIO_CFG], r3
            assert r3["sm_cfg"] == "disabled", r3
            assert (root2 / "EFI" / "Boot" / "bootx64.efi").read_bytes() == boot_foreign
            assert (root2 / "EFI" / "40HX" / "SM.CFG").read_bytes() == core.SM_CFG_DISABLE
            assert (root2 / "EFI" / "40HX" / "AUDIO.CFG").read_bytes() == core.AUDIO_CFG_ENABLE

            # 3) 已是 v3.3.0 SM EFI 但 AUDIO.CFG=0 → 只补写 AUDIO.CFG=1
            root2b = tmp / "esp2b"
            (root2b / "EFI" / "40HX").mkdir(parents=True)
            (root2b / "EFI" / "40HX" / "40HXUNLK.EFI").write_bytes(Path(sm_path).read_bytes())
            (root2b / "EFI" / "40HX" / "AUDIO.CFG").write_bytes(core.AUDIO_CFG_DISABLE)
            r4 = core._upgrade_esp_efi_at(root2b, Path(sm_path))
            assert r4["changed"] and r4["wrote"] == [core.ESP_AUDIO_CFG], r4
            assert (root2b / "EFI" / "40HX" / "AUDIO.CFG").read_bytes() == core.AUDIO_CFG_ENABLE

            # 4) ESP 上没有 40HXUNLK.EFI → 明确报错提示先部署
            root3 = tmp / "esp3"
            root3.mkdir()
            try:
                core._upgrade_esp_efi_at(root3, Path(off_path))
                raise AssertionError("missing ESP EFI should fail")
            except RuntimeError as exc:
                assert "未找到" in str(exc) and "部署" in str(exc), exc
        finally:
            _shutil.rmtree(tmp, ignore_errors=True)

        # 源码 / 界面断言
        try:
            csrc = Path(core.__file__).read_text(encoding="utf-8")
        except OSError:
            csrc = ""
        if csrc:
            for needle in ("upgrade_efi_only", "esp_efi_state", "_upgrade_esp_efi_at", "_esp_efi_state_at",
                           "_write_esp_file_verified", "只升级 EFI", "boot_updated", "ESP_EFI_KIND_LABELS"):
                assert needle in csrc, needle
        if not getattr(sys, "frozen", False):
            import app as app_mod
            asrc = Path(app_mod.__file__).read_text(encoding="utf-8")
            assert "self.btn_upgrade_efi" in asrc and "只升级 EFI" in asrc
            assert "_do_upgrade_efi" in asrc and "upgrade_efi_only" in asrc
            assert "_after_upgrade_efi" in asrc
        return "EFI-only upgrade: old/unknown -> v3.3.0 EFI + AUDIO.CFG=1; keeps SM/REBAR/DEVID/bootx64; idempotent OK"

    def t_deploy_mode():
        """v1.6.7：已安装 / 未安装判定 → 第一页「修改界面 / 安装界面」（纯逻辑 + 源码/界面结构断言）。"""
        c = core.classify_deployment(True, True, True)
        assert c["installed"] is True and not c["partial"], c
        c = core.classify_deployment(False, False, True)
        assert c["installed"] is False and not c["partial"], c
        c = core.classify_deployment(False, False, False)
        assert c["installed"] is None and "管理员" in c["notes"][0], c
        c = core.classify_deployment(True, False, True)
        assert c["installed"] is True and c["partial"] and "残留" in c["notes"][0], c
        c = core.classify_deployment(False, True, True)
        assert c["installed"] is True and c["partial"], c
        assert core.deployment_mode({"installed": True}) == "modify"
        assert core.deployment_mode({"installed": False}) == "install"
        assert core.deployment_mode({"installed": None}) == "unknown"
        assert core.deployment_mode(None) == "unknown"

        st = {
            "available": True, "installed": True, "partial": False,
            "efi_exists": True, "efi_sha256": "a" * 64, "efi_size": 551424,
            "efi_kind": "custom_sm", "efi_label": "v3.3.0 自编译 FULL EFI（SM 解锁可切换）",
            "audio_cfg": "enabled", "sm_cfg": "disabled", "rebar_cfg": "disabled", "devid_cfg": "missing",
            "boot_entry_present": True, "boot_entry_first": True, "notes": [],
        }
        txt = core.deployment_state_summary(st)
        assert "v3.3.0" in txt and "自编译" in txt and "AUDIO.CFG=启用" in txt and "SM.CFG=关闭" in txt, txt
        assert "BootOrder 第 1 位" in txt and "40HX Unlock" in txt, txt
        st2 = dict(st, boot_entry_present=False, boot_entry_first=False, efi_exists=False, audio_cfg="missing")
        txt2 = core.deployment_state_summary(st2)
        assert "未注册" in txt2 and "没有" in txt2 and "AUDIO.CFG=未写入" in txt2, txt2
        txt3 = core.deployment_state_summary({"available": False})
        assert "管理员" in txt3, txt3

        # deployment_state() 只读、不抛异常、字段完整（非管理员 / 真机都能调用）
        live = core.deployment_state()
        for k in ("installed", "partial", "available", "notes", "efi_exists", "efi_kind", "boot_entry_present",
                  "audio_cfg", "sm_cfg", "rebar_cfg", "devid_cfg"):
            assert k in live, k
        assert live["installed"] in (True, False, None)
        assert core.deployment_mode(live) in ("install", "modify", "unknown")
        for k in ("dpplus", "gsp", "stripe_fix", "display_dev", "display_key"):
            assert k in live, k

        # 功能重设（不重装驱动）：目标 vs 当前 → 只改有差异的项
        base = {
            "efi_kind": "official", "audio_cfg": "disabled", "sm_cfg": "enabled",
            "rebar_cfg": "disabled", "dpplus": False, "gsp": False, "display_dev": "1f0b",
        }
        p1 = core.plan_reapply({"audio": True, "sm_unlock": True, "dpplus": False, "gsp": False, "rebar": False}, base)
        assert p1["need_efi"] and not p1["need_display"] and not p1["need_rebar"] and p1["want_kind"] == "official", p1
        assert not p1["noop"], p1
        p2 = core.plan_reapply({"audio": False, "sm_unlock": True, "dpplus": True, "gsp": False, "rebar": False}, base)
        assert (not p2["need_efi"]) and p2["need_display"] and (not p2["need_rebar"]), p2
        p3 = core.plan_reapply({"audio": False, "sm_unlock": True, "dpplus": False, "gsp": False, "rebar": False}, base)
        assert p3["noop"] and not p3["need_efi"] and not p3["need_display"], p3
        st_audio = dict(base, efi_kind="custom_sm", audio_cfg="enabled", sm_cfg="disabled")
        p4 = core.plan_reapply({"audio": False, "sm_unlock": False, "dpplus": False, "gsp": False, "rebar": False}, st_audio)
        assert p4["need_efi"] and p4["want_kind"] == "custom_sm" and not p4["need_display"], p4
        p5 = core.plan_reapply({"audio": True, "sm_unlock": False, "dpplus": False, "gsp": False, "rebar": True}, st_audio)
        assert (not p5["need_efi"]) and p5["need_rebar"] and (not p5["need_display"]), p5
        p6 = core.plan_reapply({"audio": True, "sm_unlock": True, "dpplus": False, "gsp": False, "rebar": False}, st_audio)
        assert p6["need_efi"] and not p6["need_display"] and p6["want_kind"] == "official", p6  # SM.CFG 0 -> 1
        p7 = core.plan_reapply({"audio": False, "sm_unlock": True, "dpplus": False, "gsp": True, "rebar": False}, base)
        assert p7["gsp_effective"] is False and p7["warnings"] and p7["noop"], p7  # 1F0B 下 GSP 按关处理
        st_2070 = dict(base, display_dev="1f07")
        p8 = core.plan_reapply({"audio": False, "sm_unlock": True, "dpplus": False, "gsp": True, "rebar": False}, st_2070)
        assert p8["gsp_effective"] is True and p8["need_display"] and not p8["warnings"], p8
        st_unknown = dict(base, dpplus=None, gsp=None)
        p9 = core.plan_reapply({"audio": False, "sm_unlock": True, "dpplus": False, "gsp": False, "rebar": False}, st_unknown)
        assert p9["need_display"] and not p9["display_known"], p9  # 读不到当前显示配置 -> 重写

        # 功能注册表（core.REAPPLY_FEATURES）：表驱动 plan / reapply / 界面；manual 条目不参与重设
        reg = list(core.REAPPLY_FEATURES)
        mod = core.reapply_modifiable_features()
        man = core.reapply_manual_features()
        assert len({f.key for f in reg}) == len(reg), "功能注册表 key 重复"
        assert {f.key for f in mod} == {"audio", "dpplus", "gsp", "sm_unlock", "rebar"}, [f.key for f in mod]
        assert {f.key for f in man} == {"devid", "boot", "rtx2070", "tune", "driver"}, [f.key for f in man]
        assert all(f.channel in ("efi", "policy", "display") for f in mod)
        assert all(f.channel == "manual" and f.where for f in man)
        for f in mod:
            assert f.key in p3, f.key  # plan_reapply 输出包含每个可重设功能的目标值
            assert f.label and f.hint and f.impact_label and f.impact_on and f.impact_off, f.key
            assert f.default in (True, False), f.key
            assert f.key not in ("devid", "boot", "rtx2070", "tune", "driver"), f.key
            if f.channel == "efi":
                assert f.cfg_name and f.cfg_state_key and f.deploy_arg, f.key
                assert (f.kind_on or f.kind_off) or f.key == "audio", f.key  # audio 只控 AUDIO.CFG，不切换 EFI 种类
            elif f.channel == "policy":
                assert f.cfg_name and f.cfg_state_key and f.policy_arg, f.key
            elif f.channel == "display":
                assert f.apply_arg and f.state_key and f.short, f.key
        assert "manual" not in {f.channel for f in mod}
        # 注册表 read = 界面预填值：按当前状态反推目标 → 应无差异（noop）；读不到时返回 None
        cur_targets = {f.key: bool(core.reapply_feature_current(f, base)) for f in mod}
        assert cur_targets == {"audio": False, "dpplus": False, "gsp": False, "sm_unlock": True, "rebar": False}, cur_targets
        p10 = core.plan_reapply(cur_targets, base)
        assert p10["noop"] and not p10["warnings"], p10
        by_key = {f.key: f for f in mod}
        assert core.reapply_feature_current(by_key["audio"], st_audio) is True
        assert core.reapply_feature_current(by_key["audio"], base) is False
        assert core.reapply_feature_current(by_key["gsp"], st_unknown) is None
        assert core.reapply_feature_current(by_key["dpplus"], st_unknown) is None
        assert core.reapply_feature_current(by_key["rebar"], {"rebar_cfg": "missing"}) is None
        assert core.reapply_feature_current(by_key["sm_unlock"], base) is True
        # 每个 display 功能都参与 effective / need_display；每个 policy 功能都参与 need_policy
        assert set(p8["effective"]) == {f.key for f in mod if f.channel == "display"}, p8
        assert set(p5["need_policy"]) == {f.key for f in mod if f.channel == "policy"}, p5

        if not getattr(sys, "frozen", False):
            import app as app_mod

            assert app_mod.PAGE_LAYOUT_INSTALL[0] == "oneshot"
            assert app_mod.PAGE_LAYOUT_MODIFY[0] == "state"
            assert "state" in app_mod.PAGE_LAYOUT_MODIFY and "restore" in app_mod.PAGE_LAYOUT_MODIFY
            assert "state" not in app_mod.PAGE_LAYOUT_INSTALL and "restore" not in app_mod.PAGE_LAYOUT_INSTALL
            assert "manual_sep" in app_mod.PAGE_LAYOUT_INSTALL and "manual_sep" not in app_mod.PAGE_LAYOUT_MODIFY
            assert app_mod.PAGE_LAYOUT_INSTALL.index("tools") < app_mod.PAGE_LAYOUT_INSTALL.index("manual_sep")
            # 无论安装界面还是修改界面：实用工具紧跟在“一键执行”下面，是下面第一个卡片
            assert app_mod.PAGE_LAYOUT_INSTALL.index("tools") == app_mod.PAGE_LAYOUT_INSTALL.index("oneshot") + 1
            assert app_mod.PAGE_LAYOUT_MODIFY.index("tools") == app_mod.PAGE_LAYOUT_MODIFY.index("oneshot") + 1
            # 修改界面：“还原与清理”紧跟在“当前部署状态”下面
            assert app_mod.PAGE_LAYOUT_MODIFY.index("restore") == app_mod.PAGE_LAYOUT_MODIFY.index("state") + 1
            assert "oneshot" in app_mod.PAGE_LAYOUT_INSTALL and "oneshot" in app_mod.PAGE_LAYOUT_MODIFY
            assert "note" in app_mod.PAGE_LAYOUT_INSTALL and "note" in app_mod.PAGE_LAYOUT_MODIFY
            asrc = Path(app_mod.__file__).read_text(encoding="utf-8")
            for needle in ("_apply_page_mode", "_apply_deploy_state", "_refresh_deploy_state",
                           "_do_redetect_deploy", "_do_switch_page_mode", "_register_page_widget",
                           "btn_page_redetect", "btn_page_switch", "lbl_page_mode", "lbl_deploy_state",
                           "box_state_upgrade", "lbl_state_upgrade_hint",
                           "当前部署状态", "还原与清理",
                           "plan_reapply", "reapply_features", "box_state_upgrade",
                           # 功能重设卡片由功能注册表驱动（不得再硬编码复选框列表）
                           "REAPPLY_FEATURES", "reapply_modifiable_features", "reapply_manual_features",
                           "reapply_feature_current", "ro_vars", "lbl_reapply_manual"):
                assert needle in asrc, needle
            # 状态卡黄色字只陈述异常状态：不再放“升级到有声版 / 启用音频输出”按钮，也不写解决办法
            for bad in ("btn_state_upgrade", "点下面按钮", "升级到有声版（只升级 EFI）"):
                assert bad not in asrc, bad
            # 部署状态摘要 / 残留提示只描述状态，不给解决办法
            for bad in ("建议点“一键执行”修复", "以管理员身份重新打开本工具后点"):
                assert bad not in Path(core.__file__).read_text(encoding="utf-8"), bad
        return "deploy mode: installed->modify / not installed->install / unknown->install(default); state summary OK; reapply plan OK"

    def t_utils():
        import os as _os
        import reset_all
        import shutil as _shutil
        import tempfile as _tempfile

        # 1) OpenCL：在 DriverStore\FileRepository 里找最新 nvopencl64/32.dll（只看 nv* 目录、按修改时间取最新）
        tmp = Path(_tempfile.mkdtemp(prefix="cmp_opencl_"))
        try:
            old_dir = tmp / "nv_old.inf_amd64_1"
            new_dir = tmp / "nv_new.inf_amd64_2"
            other_dir = tmp / "intel_whatever"
            for d in (old_dir, new_dir, other_dir):
                d.mkdir(parents=True)
            (old_dir / "nvopencl64.dll").write_bytes(b"old")
            (old_dir / "nvopencl32.dll").write_bytes(b"old32")
            (new_dir / "nvopencl64.dll").write_bytes(b"new")
            (new_dir / "nvopencl32.dll").write_bytes(b"new32")
            (other_dir / "nvopencl64.dll").write_bytes(b"other")
            _os.utime(old_dir / "nvopencl64.dll", (1000, 1000))
            _os.utime(old_dir / "nvopencl32.dll", (1000, 1000))
            _os.utime(new_dir / "nvopencl64.dll", (2000, 2000))
            _os.utime(new_dir / "nvopencl32.dll", (2000, 2000))
            _os.utime(other_dir / "nvopencl64.dll", (3000, 3000))
            orig_repo = core._driverstore_repository
            core._driverstore_repository = lambda: tmp
            try:
                found = core.find_opencl_dlls()
                assert found["found"] and Path(found["dll64"]) == new_dir / "nvopencl64.dll", found
                assert Path(found["dll32"]) == new_dir / "nvopencl32.dll", found
            finally:
                core._driverstore_repository = orig_repo
        finally:
            _shutil.rmtree(tmp, ignore_errors=True)

        # 2) repair_opencl：写两条注册表值（64 + WOW6432Node），回读复核；无 dll 时明确报错
        reg: dict = {core.OPENCL_KEY_64: set(), core.OPENCL_KEY_32: set()}
        orig = (core.find_opencl_dlls, core._opencl_value_exists, core._set_reg_dword_create, core.require_admin)
        logs: list = []
        core.find_opencl_dlls = lambda: {"dll64": r"C:\Drv\nv_dispi\nvopencl64.dll", "dll32": r"C:\Drv\nv_dispi\nvopencl32.dll", "found": True}
        core._opencl_value_exists = lambda key, name: name in reg.get(key, set())

        def _fake_set(key, name, value):
            assert value == 0
            reg.setdefault(key, set()).add(name)

        core._set_reg_dword_create = _fake_set
        core.require_admin = lambda: None
        try:
            assert core.opencl_status()["ok"] is False
            assert "未登记" in core.opencl_status_text()
            res = core.repair_opencl(log=lambda m, l="info": logs.append(m))
            assert res["ok"] and res["registered64"] and res["registered32"], res
            assert r"C:\Drv\nv_dispi\nvopencl64.dll" in reg[core.OPENCL_KEY_64]
            assert r"C:\Drv\nv_dispi\nvopencl32.dll" in reg[core.OPENCL_KEY_32]
            assert any("已写入 64 位 OpenCL 注册表" in x for x in logs), logs
            assert "已登记" in core.opencl_status_text()
            core.find_opencl_dlls = lambda: {"dll64": "", "dll32": "", "found": False}
            try:
                core.repair_opencl()
                raise AssertionError("missing dll should fail")
            except RuntimeError as exc:
                assert "nvopencl64.dll" in str(exc)
        finally:
            (core.find_opencl_dlls, core._opencl_value_exists, core._set_reg_dword_create, core.require_admin) = orig

        # 3) 功耗上限：set / 拒绝超上限 / restore / 开机任务
        state = {"limit": 184.0, "default": 184.0, "max": 220.0, "min": 110.0, "task": False, "ps1": None}

        def _fake_run(argv, timeout=20, cwd=None):
            a = " ".join(argv)
            if "--query-gpu=" in a:
                return 0, "0, NVIDIA GeForce RTX 2070, %.2f, %.2f, %.2f, %.2f\n" % (
                    state["limit"], state["default"], state["max"], state["min"])
            if "-pl" in argv:
                w = int(argv[argv.index("-pl") + 1])
                if w > state["max"]:
                    return 1, "Requested power limit is above the maximum"
                state["limit"] = float(w)
                return 0, "Power limit for GPU 00000000:01:00.0 was set to %d.00 W" % w
            return 1, "unexpected"

        orig = (core._run_capture, core._get_task_info, core._run_ps1, core.require_admin)
        core._run_capture = _fake_run
        core._get_task_info = lambda name, timeout=20: (
            {"exists": state["task"]} if name == core.POWER_LIMIT_TASK_NAME else {"exists": False})

        def _fake_ps1(script, extra, timeout=300):
            state["ps1"] = [str(script)] + list(extra)
            if "-Action" in extra and extra[extra.index("-Action") + 1] == "Install":
                state["task"] = True
            elif "-Action" in extra and extra[extra.index("-Action") + 1] == "Remove":
                state["task"] = False
            return 0, "OK"

        core._run_ps1 = _fake_ps1
        core.require_admin = lambda: None
        try:
            st = core.power_limit_status()
            assert st["ok"] and st["gpus"][0]["limit"] == 184.0 and st["gpus"][0]["max"] == 220.0, st
            assert "当前 184W" in core.power_limit_text() and "未开启" in core.power_limit_text()
            res = core.set_power_limit(220, persist=True)
            assert res["watts"] == 220 and state["limit"] == 220.0 and state["task"] is True, (res, state)
            assert "开机自动保持：已开启" in core.power_limit_text()
            assert state["ps1"] and state["ps1"][0].endswith("power_limit_install.ps1") and "Install" in state["ps1"], state["ps1"]
            try:
                core.set_power_limit(260, persist=False)
                raise AssertionError("260W should be rejected")
            except RuntimeError as exc:
                assert "超过" in str(exc)
            res2 = core.restore_power_limit()
            assert res2["task_removed"] and state["limit"] == 184.0 and state["task"] is False, (res2, state)
            assert "开机自动保持：未开启" in core.power_limit_text()
        finally:
            (core._run_capture, core._get_task_info, core._run_ps1, core.require_admin) = orig

        # 4) 源码 / 资产断言
        try:
            csrc = Path(core.__file__).read_text(encoding="utf-8")
            rsrc = Path(reset_all.__file__).read_text(encoding="utf-8")
        except OSError:
            csrc, rsrc = "", ""
        if csrc:
            for needle in ("OPENCL_KEY_64", "OPENCL_KEY_32", "def find_opencl_dlls", "def repair_opencl",
                           "def opencl_status_text", "POWER_LIMIT_TASK_NAME", "POWER_LIMIT_RUN_SCRIPT",
                           "def power_limit_status", "def set_power_limit", "def restore_power_limit",
                           "power_limit_install.ps1"):
                assert needle in csrc, needle
        if rsrc:
            assert "40HX Power Limit 220W" in rsrc
        for rel in ("assets/vendor/power_limit_install.ps1", "assets/vendor/power_limit_run.ps1"):
            fp = core.resource_path(rel)
            assert fp.is_file() and fp.stat().st_size > 300, rel
            # Windows PowerShell 5.1 会把无 BOM 的 UTF-8 脚本当 ANSI 读：中文注释可能吞掉换行，脚本必须纯 ASCII
            assert all(b < 128 for b in fp.read_bytes()), rel + " must be pure ASCII"
        ps_txt = core.resource_path("assets/vendor/power_limit_install.ps1").read_text(encoding="ascii")
        assert "$taskAction" in ps_txt
        # 变量名不区分大小写：脚本里不能出现 `$action = ...` 赋值（会与 [ValidateSet] 参数 $Action 冲突）
        for _ln in ps_txt.splitlines():
            _s = _ln.strip().lower()
            assert not (_s.startswith("$action =") or _s.startswith("$action=")), "power_limit_install.ps1 assigns $action"
        # 真实跑一次脚本的 Remove 分支（不存在的任务名，只读安全）：能正常返回 MISSING 说明参数绑定 / 动作对象创建正常
        import subprocess as _sp
        _r = _sp.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(core.resource_path("assets/vendor/power_limit_install.ps1")),
             "-Action", "Remove", "-TaskName", "CMP40HX Selftest NoSuch Task"],
            stdout=_sp.PIPE, stderr=_sp.STDOUT, timeout=40, creationflags=core.CREATE_NO_WINDOW,
        )
        _out = _r.stdout.decode("utf-8", "replace")
        assert _r.returncode == 0 and "MISSING" in _out and "ValidateSetFailure" not in _out, _out
        if not getattr(sys, "frozen", False):
            import app as app_mod
            asrc = Path(app_mod.__file__).read_text(encoding="utf-8")
            # 实用工具卡片放在“手动安装”分隔条上方；副标题不再写“与平台无关的小工具”
            assert app_mod.PAGE_LAYOUT_INSTALL.index("tools") < app_mod.PAGE_LAYOUT_INSTALL.index("manual_sep"), "utilities card must be above manual section"
            assert "（与平台无关的小工具）" not in asrc
        return "opencl dll discovery / registry write / power limit set+reject+restore / boot task / sources OK"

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
    chk("default choices (v3.2.1 EFI + stripe/resume/route defaults)", t_default_choices)
    chk("V19 high-refresh stripe fix (12-byte + checksum, reversible)", t_stripe_fix)
    chk("one-click plan / dry-run (read-only)", t_dry_run_plan)
    chk("three-level verify_all schema", t_verify_schema)
    chk("startup integrity (embedded assets)", t_startup_integrity)
    chk("resource_path embedded _MEIPASS", t_resource_path_embedded)
    chk("driver latest lookup (official API / fallback)", t_driver_lookup)
    chk("official driver download (stream/speed/cancel)", t_driver_download)
    chk("driver download dir (system Downloads)", t_driver_download_dir)
    chk("upstream v3.2.1 features (V19 0.04/GSP/Gen2/PCIe pause/notice popup)", t_v321_features)
    chk("SM unlock toggle (custom EFI + SM.CFG) / driver cleanup / persistent Gen3 retry", t_sm_toggle)
    chk("clear-all button (reset_all) / dry-run button removed", t_clear_all)
    chk("driver uninstall / progress popup / first-restart no notice / tab rename", t_driver_uninstall_progress)
    chk("J1 DP++ (passive DP->HDMI adapter) / DP++ stripe fix / display action combos", t_dpplus)
    chk("audio output (merged audio EFI: AUDIO.CFG / legacy slot cleanup / HDAEXP parse / plan / dry-run / verify)", t_audio_chain)
    chk("upstream v3.3.0 features (RTX 2070 VBIOS / NOLOG.CFG / legacy PCIe cleanup / PCIe benchmark)", t_v330_features)
    chk("EFI-only upgrade (old EFI -> audio version, other settings untouched)", t_upgrade_efi)
    chk("deploy mode (installed -> modify UI / not installed -> install UI)", t_deploy_mode)
    chk("utilities (OpenCL registry repair + 220W power limit)", t_utils)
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
        import core

        if 0 < tab < win.nb.index("end"):
            win.after(350, lambda: win.nb.select(tab))

        def finish() -> None:
            try:
                # v1.6.7：自检固定从「安装界面」开始检查（用户机若已安装部署也不影响），后面再模拟切到修改界面
                win._page_mode_override = "install"
                win._page_mode = "install"
                win._apply_page_mode()
                win.update_idletasks()
                persist_ok = bool(win.persist_unlock.get()) and (
                    "永久解锁" in win.btn_one_click.cget("text")
                )
                gen3_ok = bool(
                    getattr(win, "gen3_in_oneclick", None) is not None
                    and hasattr(win, "btn_gen3_apply")
                    and hasattr(win, "btn_cleanup_pcie")
                    and "调优" in win.btn_gen3_apply.cget("text")
                    and "旧 PCIe" in win.btn_cleanup_pcie.cget("text")
                )
                devid_ok = (
                    hasattr(win, "devid_swap")
                    and hasattr(win, "lbl_devid")
                    and "DEVID" in win.lbl_devid.cget("text")
                )
                nolog_ok = bool(
                    hasattr(win, "btn_nolog_disable")
                    and hasattr(win, "btn_nolog_enable")
                    and hasattr(win, "lbl_nolog")
                    and "EFI 日志" in win.btn_nolog_disable.cget("text")
                    and "NOLOG.CFG" in win.lbl_nolog.cget("text")
                )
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
                win.nb.select(0)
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
                    core.bundled_efi_path("v330") is not None
                    and core.bundled_efi_path("v330_sm") is not None
                    and not hasattr(win, "tab_prepare")
                    and not hasattr(win, "btn_bundled_allinone")
                    and win.nb.index("end") == 3
                )
                inst_lbl = win.lbl_installer_kind.cget("text") if hasattr(win, "lbl_installer_kind") else ""
                bundled_installer_ok = bool(
                    "内置" in inst_lbl
                    and "v3.3.0" in inst_lbl
                    and (win._installer_info or {}).get("bundled") is True
                    and (win._installer_info or {}).get("kind") == "v3.3.0"
                )
                new_opts_ok = bool(
                    hasattr(win, "stripe_fix")
                    and hasattr(win, "resume_after_reboot")
                    and hasattr(win, "driver_route")
                    and hasattr(win, "driver_exe")
                    and hasattr(win, "lbl_driver")
                    and hasattr(win, "lbl_one_click")
                    and hasattr(win, "btn_clear_all")
                    and "清除所有改动" in win.btn_clear_all.cget("text")
                    and not hasattr(win, "btn_dry_run")
                    # 驱动路线会随用户 config.json 持久化（本机实测可能已是 A），自检只校验取值合法
                    and win.driver_route.get() in ("A", "B")
                    and win.stripe_fix.get() in (True, False)
                    and win.resume_after_reboot.get() in (True, False)
                    # v1.4.8（上游 v3.2.1）：仅 Gen2 / V19 GSP / 原始 VBIOS dump / PCIe 暂停恢复
                    and hasattr(win, "pcie_gen2")
                    and hasattr(win, "display_gsp")
                    and hasattr(win, "display_dpplus")
                    and hasattr(win, "vbios_dump")
                    and hasattr(win, "btn_pcie_gen2")
                    and hasattr(win, "btn_pcie_gen3")
                    and hasattr(win, "btn_pcie_resume")
                    and hasattr(win, "lbl_vbios_dump")
                    and win.pcie_gen2.get() in (True, False)
                    and win.display_gsp.get() in (True, False)
                    and win.display_dpplus.get() in (True, False)
                    and isinstance(win.vbios_dump.get(), str)
                    and "清除 PCIe 暂停" in win.btn_pcie_resume.cget("text")
                    and win._collect_oneclick_opts().get("pcie_mode") in ("gen2", "gen3")
                    and "display_gsp" in win._collect_oneclick_opts()
                    and "display_dpplus" in win._collect_oneclick_opts()
                    and "vbios_dump" in win._collect_oneclick_opts()
                    # v1.6.1：音频输出合并进自编译音频版 FULL EFI（AUDIO.CFG）
                    and hasattr(win, "audio_unlock")
                    and hasattr(win, "btn_enable_audio")
                    and hasattr(win, "btn_disable_audio")
                    and hasattr(win, "lbl_audio")
                    and win.audio_unlock.get() in (True, False)
                    and "audio_unlock" in win._collect_oneclick_opts()
                    and "启用音频输出" in win.btn_enable_audio.cget("text")
                    and "关闭音频输出" in win.btn_disable_audio.cget("text")
                    and hasattr(win, "btn_upgrade_efi")
                    and "只升级 EFI" in win.btn_upgrade_efi.cget("text")
                    # v1.7.0（上游 v3.3.0）：RTX 2070 软件 VBIOS / PCIe 基准测试 / NOLOG 开关 / 清理旧 PCIe
                    and hasattr(win, "rtx2070_mode")
                    and hasattr(win, "rtx2070_rom")
                    and hasattr(win, "lbl_rtx2070")
                    and hasattr(win, "btn_benchmark")
                    and hasattr(win, "lbl_benchmark")
                    and win.rtx2070_mode.get() in (True, False)
                    and isinstance(win.rtx2070_rom.get(), str)
                    and "PCIe 基准测试" in win.btn_benchmark.cget("text")
                    and not hasattr(win, "btn_gen3_retry")
                    # v1.6.7：安装界面 / 修改界面（顶部横幅 + 重新检测 / 切换）
                    and hasattr(win, "lbl_page_mode")
                    and hasattr(win, "lbl_page_mode_hint")
                    and hasattr(win, "btn_page_redetect")
                    and hasattr(win, "btn_page_switch")
                    and hasattr(win, "lbl_deploy_state")
                    and "重新检测" in win.btn_page_redetect.cget("text")
                    and hasattr(win, "box_state_upgrade")
                    and hasattr(win, "lbl_state_upgrade_hint")
                    and not hasattr(win, "btn_state_upgrade")
                    # v1.6.8：功能重设（不重装驱动）
                    and hasattr(win, "btn_reapply")
                    and hasattr(win, "lbl_reapply")
                    and hasattr(win, "ro_audio")
                    and hasattr(win, "ro_dpplus")
                    and hasattr(win, "ro_gsp")
                    and hasattr(win, "ro_sm")
                    and hasattr(win, "ro_rebar")
                    and "应用重设" in win.btn_reapply.cget("text")
                    # 功能重设复选框由功能注册表自动生成 + 只读提示（DEVID 等不在重设范围）
                    and hasattr(win, "ro_vars")
                    and len(win.ro_vars) == len(core.reapply_modifiable_features())
                    and hasattr(win, "lbl_reapply_manual")
                    and "DEVID" in win.lbl_reapply_manual.cget("text")
                    # v1.6.4：实用工具（OpenCL 注册表修复 · 功耗上限 220W）
                    and hasattr(win, "btn_repair_opencl")
                    and hasattr(win, "btn_power_220")
                    and hasattr(win, "btn_power_restore")
                    and hasattr(win, "lbl_opencl")
                    and hasattr(win, "lbl_power")
                    and "OpenCL" in win.btn_repair_opencl.cget("text")
                    and "220W" in win.btn_power_220.cget("text")
                    and "恢复默认" in win.btn_power_restore.cget("text")
                    # v1.4.8：SM 解锁切换 / 驱动残留清理
                    and hasattr(win, "sm_unlock")
                    and hasattr(win, "clean_driver")
                    and win.sm_unlock.get() in (True, False)
                    and win.clean_driver.get() in (True, False)
                    and win._collect_oneclick_opts().get("sm_unlock") in (True, False)
                    and win._collect_oneclick_opts().get("clean_driver") in (True, False)
                    # v1.4.9：标签页改为“一键运行” / 卸载显卡驱动按钮（已移到右侧回滚按钮下方）
                    and "一键运行" in win.nb.tab(0, "text")
                    and "写入并试跑" not in win.nb.tab(0, "text")
                    and hasattr(win, "btn_uninstall_driver")
                    and "卸载" in win.btn_uninstall_driver.cget("text")
                    and win.btn_uninstall_driver.winfo_parent() == win.btn_clear_all.winfo_parent()
                )
                layout_ok = bool(
                    not hasattr(win, "btn_top")
                    and not hasattr(win, "btn_header_author")
                    and hasattr(win, "btn_risk")
                    and "风险说明" in win.btn_risk.cget("text")
                    and hasattr(win, "lbl_manual_sep")
                    and "无特殊情况不需要手动安装" in win.lbl_manual_sep.cget("text")
                )
                verify_ok = bool(
                    hasattr(win, "lbl_verify")
                    and hasattr(win, "btn_export_verify")
                    and "JSON" in win.btn_export_verify.cget("text")
                    and hasattr(win, "lbl_devid")
                    and "DEVID" in win.lbl_devid.cget("text")
                )
                mode_ok = False
                mode_detail = ""
                try:
                    fake_installed = {
                        "installed": True, "partial": False, "available": True, "notes": [],
                        "efi_exists": True, "efi_sha256": "a" * 64, "efi_size": 551424,
                        "efi_kind": "custom_sm", "efi_label": "v3.3.0 自编译 FULL EFI（SM 解锁可切换）",
                        "boot_exists": True, "boot_sha256": "",
                        "audio_cfg": "enabled", "sm_cfg": "disabled", "rebar_cfg": "disabled",
                        "devid_cfg": "missing", "nolog_cfg": "missing",
                        "audio_capable": True, "nolog_capable": True,
                        "boot_entry_present": True, "boot_entry_first": True,
                        "boot_guid": "{x}", "boot_order": [],
                        "dpplus": True, "gsp": False, "stripe_fix": True,
                        "display_dev": "1f07", "display_key": "0001",
                    }
                    fake_install = dict(
                        fake_installed, installed=False, partial=False, efi_exists=False, efi_sha256="",
                        efi_size=0, efi_kind="missing", efi_label="未找到 EFI", boot_entry_present=False,
                        boot_entry_first=False, audio_cfg="missing", sm_cfg="missing", rebar_cfg="missing",
                        devid_cfg="missing", notes=["ESP 上没有 40HXUNLK.EFI"],
                    )
                    win._page_mode_override = None
                    win._apply_deploy_state(fake_installed)
                    win.update_idletasks()
                    def _card_shown(key: str) -> bool:
                        item = (getattr(win, "_page_widgets", {}) or {}).get(key)
                        return bool(item is not None and item[0].winfo_manager() == "pack")

                    modify_ok = bool(
                        win._page_mode == "modify"
                        and _card_shown("restore") and _card_shown("state") and _card_shown("reapply")
                        and not _card_shown("manual_sep") and not _card_shown("manual_note")
                        and win.lbl_deploy_state.winfo_manager() == "pack"
                        and "自编译" in win.lbl_deploy_state.cget("text")
                        and "v3.3.0" in win.lbl_deploy_state.cget("text")
                        and "修改" in win.lbl_page_mode.cget("text")
                    )
                    prefill_ok = bool(
                        win.ro_audio.get() is True and win.ro_sm.get() is False
                        and win.ro_rebar.get() is False and win.ro_dpplus.get() is True
                        and win.ro_gsp.get() is False
                    )
                    win._apply_deploy_state(fake_install)
                    win.update_idletasks()
                    install_ok = bool(
                        win._page_mode == "install"
                        and _card_shown("oneshot") and _card_shown("manual_sep") and _card_shown("manual_note")
                        and not _card_shown("restore") and not _card_shown("state")
                        and win.btn_one_click.winfo_manager() == "pack"
                        and "安装" in win.lbl_page_mode.cget("text")
                    )
                    win._do_switch_page_mode()
                    win.update_idletasks()
                    switched = bool(win._page_mode == "modify" and _card_shown("restore")
                                    and not _card_shown("manual_sep"))
                    win._do_switch_page_mode()
                    win.update_idletasks()
                    back = bool(win._page_mode == "install" and _card_shown("manual_sep")
                                and not _card_shown("restore"))
                    # 状态卡：旧版 EFI（非 v3.3.0）→ 黄色字只显示异常状态（无按钮、无解决办法）
                    fake_old = dict(
                        fake_installed, efi_kind="legacy", audio_cfg="missing", sm_cfg="enabled",
                        efi_label="旧版 v3.2.1 FULL EFI", nolog_capable=False,
                    )
                    win._apply_deploy_state(fake_old)
                    win.update_idletasks()
                    old_txt = win.lbl_state_upgrade_hint.cget("text")
                    old_ok = bool(
                        win.box_state_upgrade.winfo_manager() == "pack"
                        and "不是 v3.3.0" in old_txt
                        and not any(w in old_txt for w in ("按钮", "点下面", "升级到", "即可", "重启后生效"))
                        and not hasattr(win, "btn_state_upgrade")
                        and win.ro_audio.get() is False and win.ro_sm.get() is True
                    )
                    # 新版 EFI 但 nolog_capable=False → 黄色字只显示异常状态（无按钮、无解决办法）
                    win._apply_deploy_state(dict(fake_installed, nolog_capable=False))
                    win.update_idletasks()
                    off_txt = win.lbl_state_upgrade_hint.cget("text")
                    audio_off_ok = bool(
                        win.box_state_upgrade.winfo_manager() == "pack"
                        and "不支持 NOLOG.CFG" in off_txt
                        and not any(w in off_txt for w in ("按钮", "点下面", "启用音频输出", "即可", "重启后生效"))
                    )
                    # 新版 EFI + 全部正常 → 提示框隐藏
                    win._apply_deploy_state(fake_installed)
                    win.update_idletasks()
                    audio_on_ok = bool(win.box_state_upgrade.winfo_manager() == "")
                    mode_ok = bool(modify_ok and install_ok and switched and back
                                   and old_ok and audio_off_ok and audio_on_ok and prefill_ok)
                    mode_detail = (
                        f"modify={modify_ok} install={install_ok} switch={switched} back={back} "
                        f"old_hint={old_ok} audio_off={audio_off_ok} audio_on={audio_on_ok} prefill={prefill_ok}"
                    )
                except Exception as exc:
                    mode_detail = f"{type(exc).__name__}: {exc}"

                author_links = getattr(win, "author_link_labels", {}) or {}

                def _author_link_text(key: str) -> str:
                    try:
                        lbl = author_links.get(key)
                        return lbl.cget("text") if lbl is not None else ""
                    except Exception:
                        return ""

                author_ok = bool(
                    hasattr(win, "tab_author")
                    and win.nb.index("end") == 3
                    and "Sbaoor-fly" in _author_link_text("author")
                    and "40HX_Display_unlock" in _author_link_text("project")
                    and "cmp40hx-display-unlock" in _author_link_text("cat3399")
                    and "cmpunlocker" in _author_link_text("cyridd")
                )
                title_ok = bool(win.title().startswith("小小怪40HX一键解锁工具 v"))
                all_ok = bool(
                    title_ok
                    and persist_ok
                    and gen3_ok
                    and devid_ok
                    and nolog_ok
                    and theme_ok
                    and risk_text_ok
                    and popup_ok
                    and oneclick_ok
                    and bundled_buttons_ok
                    and bundled_installer_ok
                    and new_opts_ok
                    and layout_ok
                    and mode_ok
                    and verify_ok
                    and author_ok
                )
                lines = [
                    "GUI_OK" if all_ok else "GUI_FAIL one-click/Gen3/DEVID/retry/theme/popup/bundled/opts/layout check failed",
                    f"title={win.title()}",
                    f"title_ok={title_ok}",
                    f"tabs={win.nb.index('end')}",
                    f"env_items={len(win.env_items)}",
                    f"geometry={win.winfo_width()}x{win.winfo_height()}",
                    f"admin={win.env_cache.get('admin')}",
                    f"os={win.env_cache.get('os')}",
                    f"icon_loaded={getattr(win, '_icon_loaded', False)}",
                    f"persist_unlock={win.persist_unlock.get()}",
                    f"force_j5={win.force_j5.get()}",
                    f"oneclick_button={btn.cget('text')}",
                    f"gen3_in_oneclick={win.gen3_in_oneclick.get()}",
                    f"apply_power_plan={win.apply_power_plan.get()}",
                    f"gen3_button={win.btn_gen3_apply.cget('text')}",
                    f"rebar_default={win.enable_rebar.get()}",
                    f"devid_swap={win.devid_swap.get()}",
                    f"devid_hint={win.lbl_devid.cget('text')[:140]}",
                    f"retry_button={win.btn_nolog_disable.cget('text')} nolog_ok={nolog_ok}",
                    f"theme=color BG={app_mod.BG} NAVY={app_mod.NAVY} ACCENT={app_mod.ACCENT}",
                    f"risk_text_ok={risk_text_ok}",
                    f"popup_ok={popup_ok}" + (f" ({popup_err})" if popup_err else ""),
                    f"oneclick_visible={oneclick_ok} btn_x={bx0}-{bx1} win_x={wx0}-{wx1}",
                    f"prepare_tab_present={hasattr(win, 'tab_prepare')}",
                    f"installer_label={inst_lbl}",
                    f"bundled_installer_ok={bundled_installer_ok}",
                    f"stripe_fix={win.stripe_fix.get()} resume_after_reboot={win.resume_after_reboot.get()} "
                    f"driver_route={win.driver_route.get()}",
                    f"sm_unlock={win.sm_unlock.get()} clean_driver={win.clean_driver.get()}",
                    f"clear_all_button={win.btn_clear_all.cget('text') if hasattr(win, 'btn_clear_all') else 'missing'}",
                    f"uninstall_driver_button={win.btn_uninstall_driver.cget('text') if hasattr(win, 'btn_uninstall_driver') else 'missing'} "
                    f"same_parent_as_clear_all={bool(hasattr(win, 'btn_uninstall_driver') and win.btn_uninstall_driver.winfo_parent() == win.btn_clear_all.winfo_parent())}",
                    f"tab1={win.nb.tab(0, 'text').strip()}",
                    f"export_verify_button={win.btn_export_verify.cget('text') if hasattr(win, 'btn_export_verify') else 'missing'}",
                    f"driver_hint={win.lbl_driver.cget('text')[:120] if hasattr(win, 'lbl_driver') else 'missing'}",
                    f"new_opts_ok={new_opts_ok} verify_ok={verify_ok} layout_ok={layout_ok}",
                    f"mode_ok={mode_ok} {mode_detail} page_mode={win._page_mode}",
                    f"author_tab={author_ok} author_link={_author_link_text('author')}",
                    f"project_link={_author_link_text('project')}",
                    f"upstream_links=cat3399:{_author_link_text('cat3399')} cyridd:{_author_link_text('cyridd')}",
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
    """命令行模式：调用官方 patch_vbios.py 生成 V19/V17/V16 镜像（界面已移除 VBIOS 准备步骤，仅命令行保留）。"""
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
    """只读检测 v3.2.1 Gen3 / 电源保护 / 模式环境与 ESP 策略文件，写入报告。"""
    import core

    lines: list[str] = []
    rc = 1
    try:
        rep = core.gen3_report(include_esp=True, log=lambda m, lvl="info": lines.append(f"[{lvl}] {m}"))
        lines.append("GEN3_REPORT: " + ("OK" if rep["ok"] else "ISSUES"))
        lines.append(f"issues_count  : {len(rep['issues'])}")
        for issue in rep["issues"]:
            lines.append(f"  - {issue}")
        for note in rep.get("notes") or []:
            lines.append(f"  * note: {note}")
        links = rep.get("links") or []
        if links:
            lines.append("candidate_links (RMPcieLinkSpeed per CMP display class key, expect 5 / 0x5):")
            for c in links:
                lines.append(
                    f"  - key {c['index']} dev_{c.get('dev')}: {c.get('rm_link')!r} "
                    f"({'OK' if c.get('ok') else 'expect 5 / 0x5'})"
                )
        else:
            lines.append("candidate_links: (none - no CMP 40HX display class key)")
        scheme = rep.get("scheme")
        lines.append(
            f"power_scheme  : {scheme} ({core.POWER_SCHEME_NAMES.get(str(scheme).lower(), '非高性能/未知')})"
        )
        pw = rep.get("power") or {}
        lines.append(
            f"power_state   : active={pw.get('active_name')!r} standby_ac={pw.get('standby_ac')} "
            f"standby_dc={pw.get('standby_dc')} aspm={pw.get('aspm_ac')}/{pw.get('aspm_dc')} "
            f"hiberboot={pw.get('hiberboot')} hibernate={pw.get('hibernate')} "
            "(expect standby 0/0, aspm 0/0, hiberboot 0, hibernate 0)"
        )
        t = rep.get("task") or {}
        lines.append(
            f"gen3_task     : exists={t.get('exists')} state={t.get('state')!r} "
            f"execute={t.get('execute')!r} args={t.get('arguments')!r}"
        )
        lines.append(f"gen3_task_mode: {rep.get('task_mode')} (official / retry / missing / broken)")
        lines.append(f"guard_mode    : {rep.get('guard_mode')} (installed / missing / broken / unknown)")
        lines.append(
            f"policy        : rebar_cfg={rep.get('rebar_cfg')} devid_cfg={rep.get('devid_cfg')} "
            f"display_cfg={rep.get('display_cfg')} (v3.2.1 无 GEN3.CFG)"
        )
        esp = rep.get("esp")
        if esp:
            lines.append(
                f"esp_raw       : rebar={esp.get('rebar_cfg', {}).get('state')} "
                f"devid={esp.get('devid_cfg', {}).get('state')} "
                f"display={esp.get('display_cfg', {}).get('state')} "
                f"legacy_gen3_cfg={esp.get('legacy_gen3_cfg', {}).get('exists')}"
            )
        else:
            lines.append("esp_policy    : not checked (非管理员或读取失败)")
        rc = 0
    except Exception as exc:
        lines.append(f"GEN3_REPORT: ERROR -> {type(exc).__name__}: {exc}")
    _write_report(lines, out_path)
    return rc


def run_dry_run(route: str = "B", out_path: str | None = None) -> int:
    """命令行预演（只读）：输出检查项、将执行的官方命令与计划，不修改系统。"""
    import core

    lines: list[str] = []

    def _log(msg: str, level: str = "info") -> None:
        lines.append(f"[{level}] {msg}")

    try:
        res = core.dry_run(log=_log, opts={"route": route})
        head = f"DRY_RUN: {'OK' if res.get('status') != 'fail' else 'ISSUES'} (route={res['route']}, status={res['status']}, wrote={res['wrote']})"
        lines.append(head)
        lines.append("---- 检查项 ----")
        for it in res["items"]:
            lines.append(f"  [{it['level']}] {it['title']}：{it['detail']}")
        lines.append("---- 将执行的命令 ----")
        for c in res["commands"]:
            lines.append("  $ " + c)
        lines.append("---- 计划 ----")
        for s in res["plan"]:
            lines.append("  - " + s)
        summary = [head]
        _write_report(summary + [""] + lines, out_path)
        return 0 if res["status"] != "fail" else 2
    except Exception as exc:
        _write_report([f"DRY_RUN: ERROR -> {type(exc).__name__}: {exc}"], out_path)
        return 1


def run_resume(out_path: str | None = None) -> int:
    """命令行续跑入口（由登录任务 40HX OneClick Resume 调用，也可手动运行）。"""
    import core

    lines: list[str] = []
    ok_flag = None

    def _log(msg: str, level: str = "info") -> None:
        lines.append(f"[{level}] {msg}")
        try:
            core.install_log_append(msg, level)
        except Exception:
            pass

    try:
        res = core.oneclick_resume(log=_log)
        ok = bool(res.get("ok", True))
        ok_flag = (None if res.get("reboot") else ok) if isinstance(res, dict) else ok
        head = f"RESUME: {'OK' if ok else 'FAILED'} skipped={res.get('skipped')} message={res.get('message') or ''}"
        _write_report([head, ""] + lines, out_path)
        return 0 if ok else 1
    except Exception as exc:
        ok_flag = False
        _write_report([f"RESUME: ERROR -> {type(exc).__name__}: {exc}", ""] + lines, out_path)
        # 兜底：第二次重启安装驱动阶段若出现未捕获异常，也弹窗提醒用户失败（不让进度窗默默消失）。
        try:
            st = core.state_load()
            if (isinstance(st, dict) and str(st.get("route") or "").upper() == "A"
                    and str(st.get("stage") or "") == "driver"):
                core.popup_resume_failure(
                    f"续跑出现未处理异常：{type(exc).__name__}: {exc}",
                    "请重新运行“一键安装 / 修复”；若仍失败请查看桌面安装日志，"
                    "或用 DDU 清理 NVIDIA 驱动后重装。",
                    title="显卡驱动自动安装失败",
                )
        except Exception:
            pass
        return 1
    finally:
        try:
            core.finish_install_log(ok_flag, note="登录后自动续跑")
        except Exception:
            pass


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


def startup_integrity_gate() -> bool:
    """GUI 启动前检查内嵌组件是否完整；被隔离/解压残缺时弹窗提示关闭杀毒软件。

    单文件 exe 启动时由引导器把内嵌 assets 解压到 %TEMP%\\_MEI*；若杀毒软件
    （如 Defender 误报 Wacatac.B!ml）在解压后隔离/删除 40HXInstaller.exe，这里
    会检测到缺失并给出指引。仅用于双击 GUI 启动（命令行自检 / dry-run / resume
    不走此门），可通过环境变量 CMP40HX_INTEGRITY_NO_DIALOG=1 禁止弹窗
    （自动化测试用），只打印报告并返回 False。
    """
    import core

    rep = core.startup_integrity_report()
    log_path: Path | None = None
    try:
        log_dir = core.WORK_DIR / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "startup-integrity.log"
        log_path.write_text(core.startup_integrity_log_text(rep), encoding="utf-8")
    except Exception:
        log_path = None
    if rep.get("ok"):
        return True

    exe_dir = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent.parent
    )
    lines = [
        "启动失败：工具关键组件缺失或不完整，无法继续。",
        "",
        "常见原因：",
        "  • 杀毒软件（例如 Windows Defender）把上游官方组件 40HXInstaller.exe",
        "    误报为 Trojan:Script/Wacatac.B!ml 并隔离/删除；",
        "  • 单文件 exe 启动时会把内嵌资产解压到 %TEMP%\\_MEI* 临时目录，",
        "    杀毒软件扫描/清理该目录后会缺文件（或解压被拦截）。",
        "",
        "缺失或异常的文件：",
    ]
    for it in rep.get("bad", [])[:8]:
        detail = f"（{it['detail']}）" if it.get("detail") else ""
        lines.append(f"  • {it['rel']}{detail}")
    lines += [
        "",
        "处理办法：",
        "  1. 先暂时关闭杀毒软件（或把下面目录加入白名单 / 排除项）：",
        f"     - 本工具目录：{exe_dir}",
        r"     - C:\ProgramData\40HXUnlock",
        r"     - C:\ProgramData\CMP40HX-Unlock",
        "  2. 若刚被杀毒软件拦截过，从“保护历史记录”还原被隔离的文件，然后重新运行本工具。",
        "  3. 仍失败时重新下载 release 的 CMP40HX_DisplayUnlock_Tool.exe（核对 SHA256SUMS.txt）。",
        "  4. 若文件已被隔离：打开 Windows 安全中心 → 病毒和威胁防护 → 保护历史记录，",
        "     找到 Trojan:Script/Wacatac.B!ml 相关条目，选择“还原”或“允许在设备上运行”。",
        "  5. 也可向微软提交误报：https://www.microsoft.com/en-us/wdsi/filesubmission",
        "",
        "关闭杀毒软件或加好排除后，重新运行本工具。",
    ]
    body = "\n".join(lines)
    if log_path:
        body += f"\n\n（详细记录：{log_path}）"
    try:
        if os.environ.get("CMP40HX_INTEGRITY_NO_DIALOG") == "1":
            try:
                print(body)
            except Exception:
                pass
        else:
            ctypes.windll.user32.MessageBoxW(0, body, "小小怪40HX一键解锁工具 · 启动失败", 0x10)
    except Exception:
        pass
    return False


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
    if argv and argv[0] == "--dry-run":
        rest = argv[1:]
        route = "B"
        out = None
        i = 0
        while i < len(rest):
            a = rest[i]
            if a == "--route" and i + 1 < len(rest):
                route = rest[i + 1].upper()
                i += 2
                continue
            if a.upper() in ("A", "B"):
                route = a.upper()
            elif a.lower().endswith(".json") or a.lower().endswith(".txt"):
                out = a
            i += 1
        return run_dry_run(route, out)
    if argv and argv[0] == "--resume":
        return run_resume(argv[1] if len(argv) > 1 else None)
    if argv and argv[0] == "--gui-selftest":
        hold = float(argv[1]) if len(argv) > 1 else 1.5
        out = argv[2] if len(argv) > 2 else None
        tab = int(argv[3]) if len(argv) > 3 else 0
        return run_gui_selftest(hold, out, tab)
    if not startup_integrity_gate():
        return 2
    import app as app_mod

    _maybe_elevate()
    ok, handle = _instance_mutex_handle()
    if not ok:
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                "小小怪40HX一键解锁工具已在运行。\n"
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
