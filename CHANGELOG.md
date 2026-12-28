# 更新日志（Changelog）

CMP 40HX 显示输出解锁工具（主工具 `CMP40HX_DisplayUnlock_Tool.exe` + 一键还原 `CMP40HX_Reset_All.exe`）的版本变更记录。
只保留对使用者有用的信息，最新版本在前。

## v1.4.8（2026-12-28）

**同步上游 v3.2.1（CMP40HX-Windows-v3.2.1）全部组件与新功能**
- 内置组件升级为 v3.2.1 官方版本：`40HXInstaller.exe`（`ce027cf0…`，8,319,488 B）、
  `40HXCheck.exe`（`306d9a8f…`，4,231,168 B）、`40HXUninstaller.exe`（`07bfb33b…`，3,808,768 B）、
  官方 FULL EFI `40HXUNLK-v3.2.1-full.efi`（`627fa2c0…`）、V19 `cmp40hx_v19.bin`（`dfe7ed94…`，无变化）、
  `display/patch_vbios.py`、`verify_display_state.py`、新增 `generate_v19.py`。
- **内置 V19 生成**：安装器可直接接受原始 ROM（327,168 B）或整卡 dump 并生成对应 V19；
  同时支持 90.06.67.00.04 与 90.06.67.00.06 两个原厂 VBIOS 变体（新增 `V19_04_SHA256` 等常量）。
- **V19 启用 GSP**：`-display-enable-swap-gsp <rom|v19>`（仅 1F07 / 1F06）写入 `EnableGpuFirmware=1`
  并移除 `RmDisableGspLoad`；界面一键卡片新增“V19 启用 GSP（仅 1F07 / 1F06）”选项。
- **仅 Gen2（Gen2-only）**：新增 `-gen2-only`（单次请求，不改任务/注册表）与 `-gen2-enable`
  （登录任务改为 `-gen2-only -silent`，移除 `RMPcieLinkSpeed=0x5`）；界面一键卡片新增“仅 Gen2”选项，
  任务、守护、自动重试与校验均按目标 Gen2 / Gen3 自适应（校验器新增 `logon_target_gen`）。
- **PCIe 暂停与恢复**：安装器在 PCIe 请求失败（0x0f / 0x10 / 0x40 等）时暂停该卡请求并写入
  `HKLM\SOFTWARE\CMP40HX\PCIePaused`；工具新增 `pcie_pauses()` / `resume_pcie()`，校验与报告中列出
  暂停原因，维护区新增“清除 PCIe 暂停”（等价 `-pcie-resume <bdf>`，需先彻底断开显卡电源）。
- **诊断**：新增 `-gen3 -gen3-delay-ms <200..60000>`（不可与 `-silent` 同用）、`-gen3-status`；
  维护区新增“仅 Gen2 请求”“手动 Gen3”按钮。
- **原始 VBIOS（可选）**：界面可指定原始 ROM / 整卡 dump，工具调用 `patch_vbios.py` 生成对应 V19；
  留空使用内置原版 V19。
- **兼容**：仍识别旧版 v3.2.0 安装器 / EFI（提示升级但可继续使用）。

**关闭 +2 SM（保持 34 SM）+ 自编译 FULL EFI**
- 新增自编译 v3.2.1 FULL EFI `40HXUNLK-v3.2.1-sm.efi`（`ecefa104…`，513,536 B）：基于上游 v3.2.1 源码（MIT），
  只新增 `\EFI\40HX\SM.CFG` 运行时开关（`CMP40HX_SM_UNLOCK_V1=1` 开 / `=0` 关；加载参数 `--no-sm-unlock` 亦可关闭）。
  关闭时跳过 TPC +2 SM 解锁，保持 34 SM（2176 CUDA；DEVID 自动 → 1F06 RTX 2060 SUPER），
  显示 / DISPLAY.CFG / DEVID / Gen3 / ReBAR 逻辑与官方一致；附源码补丁 `cmpunlocker-v3.2.1-sm-toggle.patch`
  与 MIT 许可全文 `LICENSE-upstream-cmpunlocker.txt`（仅取消勾选时部署，官方 EFI 仍是默认）。
- 一键卡片新增“开启 SM 解锁（+2 SM：34 → 36 SM）”，默认勾选；取消勾选即切换为 34 SM：
  自动部署自编译 EFI + 写 `SM.CFG=0`，所有官方安装器调用自动追加 `-efi <固定运行目录 EFI>`，
  Gen3 常驻重试脚本同样自动带 `-efi`（兼容官方 / 自编译两种 EFI）；`oneclick_plan` / 预演 / 校验同步适配，
  校验新增 `SM.CFG` 状态和 EFI 日志 `CMPUNLOCKER-SM: POLICY` 检查（期望 34 SM 却出现 36 SM 会报错）；
  “回滚全部改动”与失败自动回滚会把 `SM.CFG` 恢复为 1（开启）。
- 选择“关闭 SM 解锁”时确认弹窗与预演会提示：使用自编译非官方 EFI，Secure Boot 开启时未签名固件可能不加载。

**吸收第三方工具（40HX 一键解锁 V3）的两项优点**
- **装驱动前清理旧 NVIDIA 驱动残留**：方案 A 安装官方驱动前，若电脑只有一张 NVIDIA 显示适配器，
  先用 `pnputil /enum-drivers` 找出 NVIDIA 显示驱动包并 `pnputil /delete-driver <oemNN.inf> /uninstall /force`；
  多张 NVIDIA 显卡自动跳过（不误删）；一键卡片新增“装驱动前清理旧 NVIDIA 驱动残留”默认勾选，
  预演 / 计划 / 续跑同步显示与执行。
- **Gen3 自动重试改为常驻**：任务触发器改为 开机 +45 秒 / 登录 +15 秒 / 唤醒 / 每 3 分钟重复
  （`MultipleInstances=IgnoreNew`，执行时限 2 小时）；每轮先快速重试 20 分钟（约每 5 秒调用一次安装器），
  没成功就退出本轮交给下一次触发，一直重试不放弃；成功之后仍每 3 分钟复查，Gen3 回退会自动重新应用。
  “还原任务动作”会恢复单一 登录 +15 秒 触发器。

**自动重启 / 自动安装驱动时置顶提示“请不要关闭电脑”**
- 一键执行、续跑（`--resume`）、一次性试跑、恢复原生 1F0B 等在自动重启前，以及静默安装 NVIDIA 官方驱动期间，
  会弹出置顶窗口提示 **“请不要关闭电脑”**（含“请勿断电、请勿强制结束进程”说明；驱动安装期间提示随安装完成
  自动关闭；重启提示在重启倒计时结束后自动关闭）。
- 文档新增 `08-上游v3.2.1-修复指南.md`、`09-上游v3.2.1-说明.md`（替换 v3.2.0 版本文档）。

**界面：移除“预演”按钮，新增“清除所有改动”（集成 40HX Reset All）**
- 一键卡片右侧移除“预演（只读，不写入）”按钮；新增“清除所有改动”按钮（`btn_clear_all`），
  调用 `CMP40HX-Tool/src/reset_all.py` 的 `run_reset()` —— 与独立 `CMP40HX-Reset-All.py` /
  `CMP40HX_Reset_All.exe` 共用同一份实现（原独立脚本逻辑迁入 `src/reset_all.py`，根目录脚本改为薄封装；
  该模块会自动打进主工具 exe 与独立还原 exe）。
- 点击后先弹出确认弹窗，列出六类清除项（显示配置 / 解锁 EFI 与启动项 / Gen3·电源 / 计划任务 /
  旧驱动残留 / 工具数据目录，默认按钮为“否”）；确认后在后台执行完整重置：先把当前状态完整备份到
  `reset-backups\reset-YYYYMMDD-HHMMSS\`，再逐项还原并做只读残留校验，过程实时输出到界面日志框。
- 在界面进程内执行时：跳过结束本工具自身进程（`include_self=False`），先关闭界面日志句柄并禁止清除成功后
  写回 `config.json`（避免刚清掉的数据目录被重新创建）；失败时保留活动数据目录、恢复文件日志并提示失败项；
  成功后弹窗告知备份 / 日志路径，请关闭本工具并手动重启。
- 命令行 `--dry-run` 与 `core.dry_run()` 继续保留作只读检查 / 自检用途，界面不再提供预演入口。
- 文档同步（`使用说明.txt`、两份 `README.md`、`一键还原使用说明.md`）；`--selftest` 新增第 26 项
  `t_clear_all`（共 26 项）；`--gui-selftest` 断言 `btn_clear_all` 存在且 `btn_dry_run` 已移除。

**选项说明改为通俗中文**
- 一键卡片与设置项（高刷闪屏修复 / 重启后自动续跑 / 仅 Gen2 / V19 启用 GSP / 开启 SM 解锁 /
  装驱动前清理旧 NVIDIA 驱动残留 / 2070·2060S 模式 /
  ReBAR / 切换高性能电源计划 / 原始 VBIOS / 驱动路线）的说明全部改写为直白口语：写明“默认要不要勾、
  什么情况下才勾、勾了会怎样”，术语只保留在括号里；按钮悬浮提示、启动模式选择弹窗、
  注意事项条同步改写。

## v1.4.7（2026-12-27）

**启动模式选择 + 官方驱动自动下载（实时速度）**
- 未找到 NVIDIA 官方驱动包时，启动（风险弹窗关闭后）会弹窗选择运行模式：
  **2070 / 2060S 模式（方案 A）** 或 **保持原生 1F0B（方案 B）**（也可“稍后再说”保持当前设置）。
- 选择 2070 / 2060S 模式后会询问是否**自动下载 NVIDIA 官方驱动**（621.40，约 1.0 GB / 988 MB；
  依次尝试官方美国站 / 国际站 / 国内镜像，621.47 备用）；下载窗口实时显示已下载量、百分比、
  **下载速度（MB/s）**与剩余时间，支持随时取消（自动清理 `.part` 临时文件）；下载完成自动识别驱动包。
- 修正：只要本地找不到官方驱动安装包就一定弹窗（不再因“系统已由官方驱动接管 1F07 / 1F06”而跳过，
  接管状态改为在弹窗里提示），避免“打开工具没有弹出下载提示”。
- 修正自动下载全部镜像 `HTTP 403 Forbidden`：NVIDIA CDN 要求带浏览器式 `Referer` 请求头，已补上
  `Referer: https://www.nvidia.com/` 与 `Accept-Language`（实测可正常下载，621.40 约 1.04 GB）；
  下载失败时提示可改用浏览器手动下载并给出官方地址与保存目录。
- 自动下载位置改为**系统默认“下载”文件夹**（`C:\Users\<用户名>\Downloads`）；下载完成后自动填入
  “驱动包”路径并识别；手动放进“下载”文件夹的 621.4x 官方驱动也会被自动发现（其它版本驱动不会被误认）。
- 第一页“驱动路线”单选改为**方案 A 在前、方案 B 在后**（弹窗按钮同样是 A → B → 稍后再说）。
- 顶栏删除“↑ 回到顶部”与“关于作者”快捷按钮（“3 · 关于作者”标签页保留）。

## v1.4.6（2026-12-27）

**恢复单文件 exe**
- 主程序改回单文件 `CMP40HX_DisplayUnlock_Tool.exe`（约 18 MB，全部组件内嵌，启动时自动解压到
  临时目录 `%TEMP%\_MEI*`，退出后自动清理）：下载一个 exe 即可运行，不再需要同级 `assets\` 文件夹
  和发布 zip（撤销 v1.4.5 的外置资产方案）；Release 直接提供 exe。
- 启动前关键组件完整性校验（含杀毒软件误报隔离时的弹窗兜底）继续保留。

**界面精简**
- 删除顶栏标题下的副标题行（“纯软件方案 · 不刷 SPI ……”）与顶部“硬门槛”警告条。
- “风险说明”按钮移到顶部标题栏右侧（原在警告条右侧）；“↑ 回到顶部”按钮移到左侧。
- 第一页“一键安装 / 修复”卡片与下方分步操作之间新增“手动安装”分隔与提示：
  **无特殊情况不需要手动安装**，一键执行已包含全部步骤，仅排查 / 修复时再分步操作。

**文档**
- `CMP40HX-Tool/assets/使用说明.txt` 精简为一页“快速流程”（原第 10 部分）+ 注意事项 + 更多信息入口，
  删除过时章节（旧界面 / 旧脚本 / 旧 EFI 的说明）。
- 新增本 `CHANGELOG.md`，保留历史版本中有用的更新记录。

## v1.4.5（2026-12-27）· 已被 v1.4.6 单文件方案取代

**资产外置 + 启动完整性兜底（应对 Windows Defender 误报）**
- 上游官方 `40HXInstaller.exe`（SHA256 `333d8259…`）会被 Defender 误报为 `Trojan:Script/Wacatac.B!ml` 并隔离；
  v1.4.5 曾把 `assets/` 外置到 exe 同级目录、发布 zip（v1.4.6 起已恢复单文件 exe，此发布形态不再使用）。
- 启动前校验 5 个关键组件（`40HXInstaller.exe`、`40HXCheck.exe`、`40HXUninstaller.exe`、官方 FULL EFI、V19）
  与 `verify_display_state.py`；缺失 / 哈希不符时弹窗提示：关闭杀毒软件或加排除 → 还原被隔离文件
  （详细记录写入 `%LOCALAPPDATA%\CMP40HX-Unlock\logs\startup-integrity.log`）。
- 建议排除目录：程序目录、`C:\ProgramData\40HXUnlock`、`C:\ProgramData\CMP40HX-Unlock`。

## v1.4.4（2026-12-27）

**默认 2070 / 2060S 模式 + 驱动包缺失提醒**
- 默认勾选“2070 / 2060S 模式”与方案 A（切官方驱动 1F07 / 1F06）；旧配置自动迁移到新默认。
- 未放入 NVIDIA 官方 621.40 / 621.47 驱动安装包时，在启动（风险弹窗关闭后）、勾选 2070 模式、
  切换方案 A、点击一键执行时弹窗提醒；告知放入 `C:\ProgramData\40HXUnlock\driver\` 或程序目录 `drivers\`。
  已有 1F07 / 1F06 官方驱动接管时不误报；本工具不会自动下载驱动。

## v1.4.3（2026-12-27）

**界面精简为 3 页**
- 移除“1 · 准备 EFI / VBIOS”整页；标签页改为：**1 · 写入并试跑 / 2 · 验证与文档 / 3 · 关于作者**。
- 一键流程固定使用内置官方 v3.2.0 FULL EFI 与原版 V19，无需选择 EFI 或导出 VBIOS。
- VBIOS 校验与补丁仅保留命令行：`--check-vbios` / `--patch-vbios`。

## v1.4.2（2026-12-27）

**一键还原（`CMP40HX_Reset_All.exe`）彻底清理**
- 没有本工具写前备份时也会调用官方 `-display-disable` / `-nodevid-swap` 复位显示配置与 DEVID；
- ESP 先备份再清理 `\EFI\40HX`、`\EFI\40HX-DIAG` 整目录及 `\EFI` 下其它 40HX / CMP40HX 残留；
  `bootx64.efi` 优先从备份还原，无备份时用 `bootmgfw.efi` 重建；
- 计划任务 / Run 启动项 / 固件启动项按 `40HX`、`CMP40HX`、`RMPcieLinkSpeed` 宽匹配清理；
- 额外清理 `%LOCALAPPDATA%\40HXUnlock`、临时日志、旧版驱动服务（`ThrottleStop.sys` / `WinRing0x64.sys` 等）。

## v1.4.1（2026-12-27）

- 修复三级校验“EFI 运行日志”项误报（改为在 ESP 挂载期间读取日志）。

## v1.4.0（2026-12-26）

**同步上游官方 v3.2.0 工具链**
- EFI 改用上游官方 v3.2.0 FULL 原版（`40HXUNLK-v3.2.0-full.efi`），部署为 `\EFI\40HX\40HXUNLK.EFI`
  与 `\EFI\Boot\bootx64.efi`（原文件备份 `.40hx.bak`）；
- 显示解锁改由官方 `40HXInstaller.exe`（`-display-enable` / `-display-enable-swap <V19>` / `-display-disable`）
  写入 V19 vbios、16 个显示 RM 键、`CMP40HXDisplayBackupV1` 备份与 `DISPLAY.CFG`；
- **高刷闪屏修复（显存恒频）**：对 V19 原版镜像改 12 字节（PS[0] / PS[3] → 59 1B 59 5B D6 06，显存 7001）
  并重算 ROM[3] 校验和；幂等、可逆（逐字节还原原版）、篡改拒绝（默认勾选）；
- **电源保护**：安装前保存快照，随后切回安装前电源方案、ASPM=0、睡眠“从不”、关闭休眠与快速启动，可回滚；
- **一键安装 / 修复**：全局互斥锁、`state.json`、失败自动回滚、重启后自动续跑（`40HX OneClick Resume`）、
  只读“预演（不写入）”；
- **两条驱动路线**：方案 A 切官方驱动（2070 → 1F07 / 2060 SUPER → 1F06，NVIDIA 官方 621.40 / 621.47）；
  方案 B 保留现有魔改驱动（1F0B）；
- **三级校验** `verify_all()`（通过 / 提醒 / 未通过）+ 导出 JSON；
- `config.json` 升至 `cfg_version: 4`；旧版自编译 EFI 与 PowerShell 注册表覆盖脚本移除。

## v1.3.x 要点（历史摘要）

- **v1.3.17**：新增“关于作者”页（作者 GitHub / 项目仓库 / Releases / Issues / 致谢 / 免责声明）。
- **v1.3.16**：界面重构——环境检测折叠摘要、日志区可拖拽与收起、卡片说明折叠进“详情”、统一确认弹窗、
  按标签页记忆滚动位置、“回到顶部”按钮。
- **v1.3.15**：Gen3 优化与高性能电源计划拆开（电源计划默认不勾选）。
- **v1.3.13**：取消“强制连接 J5”默认勾选（会干扰 J1 原生 DP 输出）。
- **v1.3.12**：修复 2070 / 2060S 模式后不认卡（驱动 INF 只认 1F0B）；新增驱动预检与“一键恢复原生 1F0B”。
- **v1.3.10**：修复 RTX 2070 模式（1F07）下注册表回滚找不到显示类键。
- **v1.3.9**：修复重新打包的 exe 非管理员启动报“无法创建临时文件夹”（校正 exe 完整性级别为 Medium）。
- **v1.3.7**：内置官方 `40HXInstaller.exe`，开箱注册 Gen3 登录任务。
- **v1.3.5**：修复 `RMPcieLinkSpeed=0x5` 重启失效（写入全部候选键 + `40HX RMPcieLinkSpeed Guard` 登录守护）。
- **v1.3.0 – v1.3.3**：启动风险提示弹窗、2070 / 2060 SUPER 模式（DEVID 切换）、
  Gen3 登录任务与自动重试、浅色扁平界面。
