本目录中的脚本与二进制来自以下开源仓库/上游发行包（MIT License 或原作者条款）。
v1.4.0 起工具同步上游官方工具链；v1.4.8 起同步上游 v3.2.1（目录 v321/）。
旧的自编译 EFI 与旧 PowerShell 覆盖脚本已移除。

===============================================================================
1) 上游官方 v3.2.1 组件（v1.4.8 内置，目录 v321/）
===============================================================================
来源：上游 CMP40HX-Windows-v3.2.1（官方 40HXInstaller / 40HXCheck / 40HXUninstaller 与
      官方 v3.2.1 FULL EFI、V19 VBIOS、显示工具）；版权归原作者所有。
      发布包 SHA256SUMS.txt 已核对通过；display/*.py 在发布包中为 CRLF，LF 化后与 tag 一致。

  v321/40HXInstaller.exe
    8,319,488 字节
    SHA256 ce027cf04153b1026930a8f3a6b84af4845220919a1d4210e725c2cb2904bdf9
    官方 v3.2.1 安装器：-y -silent -lang zh（部署 FULL EFI 到 \EFI\40HX\40HXUNLK.EFI 与
    \EFI\Boot\bootx64.efi，原文件备份 bootx64.efi.40hx.bak，注册启动项 “40HX Unlock”）；
    -gen3-enable / -gen3 / -gen3-delay-ms <200..60000> / -gen3-status / -gen2-only / -gen2-enable；
    -rebar；-devid-swap / -nodevid-swap；
    -display-enable / -display-enable-swap <V19> / -display-enable-swap-gsp <rom|v19> /
    -display-disable / -display-status；
    -pcie-resume <dddd:bb:ss.0>（清除 PCIe 暂停）。
    内置 V19 生成：接受 327,168 B 原厂 ROM、1,047,040 B 整卡 dump 或已生成 V19；
    支持 90.06.67.00.06（→ V19 dfe7ed94…）与 90.06.67.00.04（→ V19 b295b4ac…）两个变体。
  v321/40HXCheck.exe
    4,231,168 字节
    SHA256 306d9a8f6768bbc648c6ae5c28320d1d0c75cf479540f3eaa69e4e5c127c9c85
    只读状态检查器（工具在 verify_all 中按需调用 -json；新增 pcie.logon_target_gen 字段）。
  v321/40HXUninstaller.exe
    3,808,768 字节
    SHA256 07bfb33b5a81620f20a8d4fe8abaed97368d3f2281d5f2e09688ed913c679d61
    官方卸载器（-y -silent）：移除部署的 EFI、启动项并恢复 bootx64.efi 备份。
  v321/efi/40HXUNLK-v3.2.1-full.efi
    513,024 字节
    SHA256 627fa2c011786562064f837a6f47c98db3143bb5ac4ae01295cd14e1f849f648
    上游官方 v3.2.1 FULL EFI（算力 / RT / PCIe Gen3 / ASUS 显示解锁 / DEVID 切换）；
    默认（勾选“开启 SM 解锁”，SM.CFG=1）使用。
  v321/efi/40HXUNLK-v3.2.1-sm.efi
    513,536 字节
    SHA256 ecefa104d1509dbb85dd3ad965694da5fd12c80e91d4c476a278b507ed7d8b0a
    本地自编译 v3.2.1 FULL EFI（非上游官方发布）：基于上游 v3.2.1 源码（MIT，Copyright (c) 2026 Cyridd），
    仅新增运行时 SM 解锁开关：ESP \EFI\40HX\SM.CFG（CMP40HX_SM_UNLOCK_V1=1 开 / =0 关；
    加载参数 --no-sm-unlock / --sm-unlock 优先）。关闭时跳过 TPC +2 SM 解锁循环，保持 34 SM
    （DEVID 自动 → 1F06 RTX 2060 SUPER），显示 / DISPLAY.CFG / DEVID / Gen3 / ReBAR 逻辑与官方一致；
    开启时行为与官方 36 SM 一致。代码补丁：cmpunlocker-v3.2.1-sm-toggle.patch；
    许可全文：LICENSE-upstream-cmpunlocker.txt。仅在取消勾选“开启 SM 解锁”时由工具部署。
  v321/v19/cmp40hx_v19.bin
    327,168 字节
    SHA256 dfe7ed94af32ba160c79ca43cbbfd66d9cb77dbb5741d1772b27299b0f838e84
    上游 V19 原版 VBIOS 镜像（J5 HDMI 2.0b + J1 原生 DP 1.4a，与 v3.2.0 相同）；
    由官方 -display-enable 写入，工具可再就地打“高刷显存恒频补丁”（12 字节 + ROM[3] 校验和，
    打完后 SHA256 3f9435842bc75e8aaa243b75a7258d61c7b392f77d865c9c9bddd2842aa83a7a；
    幂等、可逆；仅 90.06.67.00.06 变体支持，0.04 变体不支持恒频补丁）。
  v321/display/patch_vbios.py
    16,538 字节
    SHA256 09fd05014dca31e35c30306200c9158d1e93530b79c3c342e907657ae2291eb0
    上游显示工具：由原始 VBIOS 生成 V19（v19/v17/v16 档位）。
  v321/display/generate_v19.py
    1,504 字节
    SHA256 01f3ba35e66049f21d026dfac8b9f473b03e97fab99d467611f7f8138767450a
    上游 V19 生成入口（v3.2.1 新增；调用 patch_vbios.py）。
  v321/display/verify_display_state.py
    14,891 字节
    SHA256 5f9204f099f008639ef698bd2df4fb7740c47de95907a0b5af2a93e96cd5d611
    上游显示状态验证脚本（只读）。
  v321/display/LICENSE
    1,081 字节
    SHA256 9e7b10fb087c38523a5985f7715ea6f15944c364f16a58d9d2b96cb26a16e25a
    上游显示工具许可文本。
  v321/README-upstream-v3.2.1.md
    44,046 字节
    SHA256 42517b2af9f007b586002440d6afd770c33b9e0ca58f0479bd2ea19131a19f91
    上游 v3.2.1 使用说明（windows/README.md）。
  v321/README-package-v3.2.1.md
    11,051 字节
    SHA256 5f228208064c752456f160dcf1e512b8d0071fbcd30636faa0d376132e416c06
    上游发布包 README。
  v321/FORK_CHANGES-upstream-v3.2.1.md
    9,298 字节
    SHA256 c64e130b9028f0270e03b4822cdfc0f475331102cbe880ecb6f8a2b8bb7075b5
    上游 fork 变更说明（v3.2.1 相对前版的新增功能）。
  v321/EFI_RECOVERY-upstream-v3.2.1.md
    3,843 字节
    SHA256 f13a60feaf1bdc61b05872e28815fa2efaa925145dd644984e1436bc78ab6b26
    上游 EFI 恢复说明。

  --- 旧版 v3.2.0（目录 v320/，保留兼容）---
  v320/40HXInstaller.exe   8,244,736 B  SHA256 333d8259caf204b75ada3459468eeb107f8e7082cbec4b2626d03e4030122707
  v320/40HXCheck.exe       4,067,328 B  SHA256 c36291f5b21e721b63058f23d8427afc0dcd0aa557e0f8b3528d57a6f640b62d
  v320/40HXUninstaller.exe 3,788,288 B  SHA256 50c8dc3f847e57b470105a7ea04bd057d81d6711bed7fcd8c290c31def173e76
  v320/efi/40HXUNLK-v3.2.0-full.efi  513,024 B  SHA256 f2fb02a6e8f8683e5709b4c92725b58cfda77d0dbf41825b89f59fe0c2e31c2f
  v320/v19/cmp40hx_v19.bin           327,168 B  SHA256 dfe7ed94af32ba160c79ca43cbbfd66d9cb77dbb5741d1772b27299b0f838e84
  v320/display/patch_vbios.py        15,911 B   SHA256 08fbdcd6d41a84c68caff2ae55969987596fbdcafa34603f94b6755a598283f8
  v320/display/verify_display_state.py 15,429 B SHA256 963ca0a14bdbf662e07162eab54fc3cbae3122f14230c29bb587940be5627daf
  v320/display/LICENSE               1,102 B    SHA256 574d5e4120de24bd5c1ad08354152072955500c7ca1ecbef163b821de18624dd
  v320/README-upstream-v320.md       21,726 B   SHA256 38ac70a3b688c668589e888a68bfa0037a1fc6f352809190c54cd468a86c87ea
  v320/修复指南-upstream-v320.md      38,932 B   SHA256 b07c1f7387347269db16380cd450c1fb1490a33d28eed06eba155e429f92540f
  （v1.4.8 起运行时优先使用 v321/，v320/ 仅在自检中要求存在以保持向后兼容。）

  说明：v1.4.0 起不再内置旧的 40HXInstaller-v3.1.5.exe、旧 efi/ 目录（三个自编译 EFI）以及
  旧的 patch_vbios.py / verify_display_state.py 顶层副本；全部改由 v321/（及 v320/）提供。

===============================================================================
2) 上游 PoC 脚本与补丁（沿用自 v1.3.x）
===============================================================================
来源：https://github.com/cat3399/cmp40hx-display-unlock （MIT）
      同步提交 4312b98（2026-12-24，V19 / J1 原生 DP 1.4a 与高刷 WIP）
      许可证全文：LICENSE-upstream-cat3399.txt
      上游项目：https://github.com/Cyridd/cmpunlocker （MIT；v3.0.0 / v3.1.0 源码）

  uefi_boot_helper.py（本地增强）：
    - --cancel-next 在 BootNext 不存在时不报错；
    - 新增 --remove-daily：从 BootOrder 移除并删除 40HX 解锁启动项；
    - --install-daily 不再写 BootNext（只写 BootOrder[0] 并回读），避免部分主板重置；
    - v1.4.0 起工具的一键流程改用官方 40HXInstaller 注册 “40HX Unlock” 启动项，
      uefi_boot_helper.py 仅保留给旧启动项清理/兼容路径使用。
  cmpunlocker-v3.0.0-pdisp-7gate.patch / cmpunlocker-v3.1.0-0001..0003 /
  cmpunlocker-v3.1.5-display-swapfix.patch：
    源码构建参考补丁（v1.4.0 起不用于部署，仅保留供“从源码构建 EFI”高级入口与对照阅读）。
  cmpunlocker-v3.2.1-sm-toggle.patch（v1.4.8 新增）：
    相对上游 tag v3.2.1（windows/efi-rust）的源码补丁（5 个文件：core/src/fuse.rs、core/tests/fuse.rs、
    app/src/policy.rs、app/src/fuse.rs、app/src/unlock.rs），实现 SM.CFG 运行时开关与单元测试；
    用于构建 v321/efi/40HXUNLK-v3.2.1-sm.efi（Rust 1.100.1，目标 x86_64-unknown-uefi，
    cargo build --locked --offline --release --target x86_64-unknown-uefi -p cmp40-efi
    --bin cmp40-unlock-full --features unlock，PYTHON 指向 Python 3）。
  LICENSE-upstream-cmpunlocker.txt：上游 CMPUnlocker 的 MIT 许可全文（Copyright (c) 2026 Cyridd）。

===============================================================================
3) 本地脚本（PowerShell，位于本目录）
===============================================================================
  register_resume_task.ps1（v1.4.0 新增）：
    注册/移除登录任务 “40HX OneClick Resume”（AtLogOn + 25 秒延迟，调用当前程序
    --resume）；局部变量使用 $taskAction，避免与 Action 参数同名冲突。
  register_gen3_task.ps1（v1.4.8 支持 -TargetGen 2|3）：
    以 PowerShell 直接注册/重写 SYSTEM 登录任务 “40HX PCIe Gen3 Bring-up”
    （AtLogOn + 15 秒，动作 “40HXInstaller.exe -gen3 -silent” 或 “-gen2-only -silent”）。
  gen3_retry_run.ps1 / gen3_retry_install.ps1（v1.4.8：-TargetGen 2|3 + 常驻重试 + 自动带 -efi）：
    每轮先快速重试 -FastMinutes 分钟（默认 20，约每 5 秒调用 -gen3 -silent；Gen2 目标为
    -gen2-only -silent），成功即停本轮；没成功则退出本轮，由计划任务每 3 分钟再次触发，
    永不放弃（成功之后仍每 3 分钟复查，Gen3 回退会自动重新应用）。
    install 脚本把任务触发器改为 开机 +45 秒 / 登录 +15 秒 / 唤醒 / 每 3 分钟重复，账户仍为 SYSTEM；
    run 脚本调用安装器时若固定运行目录存在 data\files\40HXUNLK.EFI 则自动追加 -efi，
    使官方 EFI 与自编译 SM 可切换 EFI 均能通过官方安装器的镜像一致性校验。
    Gen3 目标每轮先写回缺失/被重置的 RMPcieLinkSpeed=5，Gen2 目标跳过；
    日志 C:\ProgramData\CMP40HX-Unlock\logs\gen3_retry.log。
  linkspeed_guard_run.ps1 / linkspeed_guard_install.ps1：
    RMPcieLinkSpeed 登录守护（AtLogOn + 5 秒，SYSTEM）；v1.4.8 起检测到任务为 -gen2-only
    模式时自动跳过（日志 “gen2-only mode: skip RMPcieLinkSpeed=0x5 guard”）。

===============================================================================
4) 文档（assets/docs/）
===============================================================================
  01–07：同步自上游 docs/ 的说明与取证文档（原样，仅作阅读参考）；
  08-上游v3.2.1-修复指南.md、09-上游v3.2.1-说明.md：上游 v3.2.1 说明与修复指南（v1.4.8）。

除上述上游官方组件外，本工具不包含任何 NVIDIA / ASUS 专有驱动文件；
VBIOS/驱动二进制不随仓库分发，请使用自己显卡导出的文件与 NVIDIA 官方驱动安装包。
