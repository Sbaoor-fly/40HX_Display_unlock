本目录中的脚本与二进制来自以下开源仓库/上游发行包（MIT License 或原作者条款）。
v1.4.0 起工具同步上游官方 v3.2.0 工具链；旧的自编译 EFI 与旧 PowerShell 覆盖脚本已移除。

===============================================================================
1) 上游官方 v3.2.0 组件（v1.4.0 内置，目录 v320/）
===============================================================================
来源：上游 CMP40HX-Windows-v3.2.0（官方 40HXInstaller / 40HXCheck / 40HXUninstaller 与
      官方 v3.2.0 FULL EFI、V19 VBIOS、显示工具），参考社区整合包
      40HX-oneclick-v3.2.0-v3 的打包方式整理为 v320/ 子目录；版权归原作者所有。

  v320/40HXInstaller.exe
    8,244,736 字节
    SHA256 333d8259caf204b75ada3459468eeb107f8e7082cbec4b2626d03e4030122707
    官方 v3.2.0 安装器：-y -silent -lang zh（部署 FULL EFI 到 \EFI\40HX\40HXUNLK.EFI 与
    \EFI\Boot\bootx64.efi，原文件备份 bootx64.efi.40hx.bak，注册启动项 “40HX Unlock”）；
    -gen3-enable / -gen3 / -rebar；-devid-swap / -nodevid-swap；
    -display-enable / -display-enable-swap <V19> / -display-disable / -display-status。
  v320/40HXCheck.exe
    4,067,328 字节
    SHA256 c36291f5b21e721b63058f23d8427afc0dcd0aa557e0f8b3528d57a6f640b62d
    只读状态检查器（工具在 verify_all 中按需调用 -json）。
  v320/40HXUninstaller.exe
    3,788,288 字节
    SHA256 50c8dc3f847e57b470105a7ea04bd057d81d6711bed7fcd8c290c31def173e76
    官方卸载器（-y -silent）：移除部署的 EFI、启动项并恢复 bootx64.efi 备份。
  v320/efi/40HXUNLK-v3.2.0-full.efi
    513,024 字节
    SHA256 f2fb02a6e8f8683e5709b4c92725b58cfda77d0dbf41825b89f59fe0c2e31c2f
    上游官方 v3.2.0 FULL EFI（算力 / RT / PCIe Gen3 / ASUS 显示解锁 / DEVID 切换）；
    取代 v1.3.x 自编译的 v3.1.5 / v3.1.0 / v3.0.0 EFI，是 v1.4.0 唯一内置并用于部署的 EFI。
  v320/v19/cmp40hx_v19.bin
    327,168 字节
    SHA256 dfe7ed94af32ba160c79ca43cbbfd66d9cb77dbb5741d1772b27299b0f838e84
    上游 V19 原版 VBIOS 镜像（J5 HDMI 2.0b + J1 原生 DP 1.4a）；由官方 -display-enable 写入，
    工具可再就地打“高刷显存恒频补丁”（12 字节 + ROM[3] 校验和，打完后 SHA256
    3f9435842bc75e8aaa243b75a7258d61c7b392f77d865c9c9bddd2842aa83a7a；幂等、可逆）。
  v320/display/patch_vbios.py
    15,911 字节
    SHA256 08fbdcd6d41a84c68caff2ae55969987596fbdcafa34603f94b6755a598283f8
    上游显示工具：由原始 VBIOS 生成 V19（v19/v17/v16 档位）。
  v320/display/verify_display_state.py
    15,429 字节
    SHA256 963ca0a14bdbf662e07162eab54fc3cbae3122f14230c29bb587940be5627daf
    上游显示状态验证脚本（只读）。
  v320/display/LICENSE
    1,102 字节
    SHA256 574d5e4120de24bd5c1ad08354152072955500c7ca1ecbef163b821de18624dd
    上游显示工具许可文本。
  v320/README-upstream-v320.md
    21,726 字节
    SHA256 38ac70a3b688c668589e888a68bfa0037a1fc6f352809190c54cd468a86c87ea
    上游 v3.2.0 使用说明（整合包原版，仅作参考，与 assets/docs/09 同源）。
  v320/修复指南-upstream-v320.md
    38,932 字节
    SHA256 b07c1f7387347269db16380cd450c1fb1490a33d28eed06eba155e429f92540f
    上游 v3.2.0 修复指南（整合包原版，与 assets/docs/08 同源）。

  说明：v1.4.0 不再内置旧的 40HXInstaller-v3.1.5.exe、旧 efi/ 目录（三个自编译 EFI）以及
  旧的 patch_vbios.py / verify_display_state.py 顶层副本；全部改由 v320/ 提供。
  工具不会自动下载 NVIDIA 官方驱动（方案 A 需要 621.40 或 621.47），由用户手动放入
  C:\ProgramData\40HXUnlock\driver\ 或程序目录 drivers\。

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

===============================================================================
3) 本地脚本（PowerShell，位于本目录）
===============================================================================
  register_resume_task.ps1（v1.4.0 新增）：
    注册/移除登录任务 “40HX OneClick Resume”（AtLogOn + 25 秒延迟，调用当前程序
    --resume）；局部变量使用 $taskAction，避免与 Action 参数同名冲突。
  register_gen3_task.ps1：
    以 PowerShell 直接注册/重写 SYSTEM 登录任务 “40HX PCIe Gen3 Bring-up”
    （AtLogOn + 15 秒，动作 “40HXInstaller.exe -gen3 -silent”）。
  gen3_retry_run.ps1 / gen3_retry_install.ps1：
    “成功即停”重试包装：每 ~5 秒调用 -gen3 -silent，最多 20 分钟；每轮先写回缺失/被重置的
    RMPcieLinkSpeed=5；日志 C:\ProgramData\CMP40HX-Unlock\logs\gen3_retry.log。
  linkspeed_guard_run.ps1 / linkspeed_guard_install.ps1：
    RMPcieLinkSpeed 登录守护（AtLogOn + 5 秒，SYSTEM），日志
    C:\ProgramData\CMP40HX-Unlock\logs\linkspeed_guard.log。

===============================================================================
4) 文档（assets/docs/）
===============================================================================
  01–07：同步自上游 docs/ 的说明与取证文档（原样，仅作阅读参考）；
  08-上游v3.2.0-修复指南.md、09-上游v3.2.0-说明.md：上游 v3.2.0 整合包文档副本。

除上述上游官方 v3.2.0 组件外，本工具不包含任何 NVIDIA / ASUS 专有驱动文件；
VBIOS/驱动二进制不随仓库分发，请使用自己显卡导出的文件与 NVIDIA 官方驱动安装包。
