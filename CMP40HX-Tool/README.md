# 小小怪40HX一键解锁工具（源码与构建说明）

面向 ASUS CMP 40HX（TU106，`10DE:1F0B`，`CG161P REV. 2.00`，J5 DVI-D + J1 原生 DisplayPort）的
图形化封装工具，把上游官方工具链与显示解锁方案串成一键流程，发布形态为**单文件 exe**（assets 内嵌，启动时自动解压释放到临时目录）。
当前工具版本 **`v1.7.0`**，基于上游官方 **v3.3.0** 组件：`40HXInstaller.exe` / `40HXCheck.exe` / `40HXUninstaller.exe`（官方 v3.3.0 二进制）、官方 FULL EFI `40HXUNLK-v3.3.0-full.efi`（内置 HDA 音频 + NOLOG.CFG）、`cmp40hx_v19.bin`、`display/patch_vbios.py`、`display/verify_display_state.py`；
SM 解锁切换用本地自编译 `40HXUNLK-v3.3.0-sm.efi`（基于上游 v3.3.0 源码，只新增 `SM.CFG` 运行开关，附源码补丁与 MIT 许可）。

**v1.7.0 新增（适配上游 v3.3.0）**
- **音频输出改为官方 FULL EFI 内置**：不再有独立“自编译音频版 EFI”，音频由 `\EFI\40HX\AUDIO.CFG`（`CMP40HX_AUDIO_V1=1/0`）控制，
  官方与自编译 SM 版 EFI 均支持；“启用 / 关闭音频输出”写 `AUDIO.CFG`，“只升级 EFI”把旧版（v3.2.1 及更早）升级为 v3.3.0 FULL（按现有 `SM.CFG` 选官方 / 自编译 SM 版）+ `AUDIO.CFG=1`，保留 `NOLOG.CFG` 等配置。
- **SM 解锁切换保留并重建**：基于上游 v3.3.0 源码重新打 `cmpunlocker-v3.2.1-sm-toggle.patch` 编译 `40HXUNLK-v3.3.0-sm.efi`
  （551,424 B，SHA256 `313db4d9…`，含官方音频 / NOLOG），只内置 `v330`（官方）与 `v330_sm`（自编译）两种 EFI。
- **Gen3 跟随上游新方案**：v3.3.0 移除 `-gen3-enable` / `-gen2-enable` / `-task`，不再注册 “40HX PCIe Gen3 Bring-up” 登录任务、不再写 `RMPcieLinkSpeed=0x5`：
  - 一键流程用 `-gen3-disable` 清理旧任务 / 0x5（保留自定义值）、不再等待 Gen3 任务；状态卡 / 环境检测把旧任务与 0x5 标为“可清理”；
  - “常用调优”改为 **应用调优设置**（电源保护 + REBAR/DEVID 策略 + 清理旧 PCIe）、**清理旧 PCIe 设置**（`-gen3-disable` + 兜底清旧任务 / 0x5）与
    **EFI 日志（NOLOG.CFG）** 开关（关闭 = `=1` 禁用 EFI 写 ESP 日志，适合休眠 / 快速启动；恢复 = `=0`）；移除旧自动重试 / 任务还原入口；
    维护区保留 **手动 Gen3 / 仅 Gen2 请求 / 清除 PCIe 暂停 / 只读检测 / 按备份还原**。
  - **新增 RTX 2070 软件 VBIOS 配置**（“注册表覆盖”）：勾选后选择自备原版 `222744.rom`（328,192 B Option ROM 或 1,047,040 B 整卡备份），
    调用官方 `-display-enable-gsp` / `-display-enable-nogsp` 写入：VBIOS 按功耗状态设置 PCIe 速度（P8 Gen1 ↔ P5 Gen2 ↔ P3 Gen3）并提供 J1 DP++ / J5 HDMI-A 输出；
    与 J1 DP++ 互斥、不适用显存恒频补丁；GSP 由“V19 启用 GSP”勾选决定。
- **新增 PCIe 基准测试**（“实用工具”）：`40HXCheck.exe -json -benchmark`，显示上行 / 下行带宽（GB/s）、完整性校验、负载前后 PCIe 代数 / 宽度、
  SM / RT 核心数、INT8（DP4A）/ FP16（WMMA）算力与 ReBAR BAR1 大小。
- 状态卡：旧版 EFI（v3.2.1 及更早 / 未知）提示“不是 v3.3.0 版本”，不支持 NOLOG 的 EFI 提示“不支持 NOLOG.CFG”；状态摘要新增 `NOLOG.CFG` 行；
  功能重设的 manual 条目新增 `rtx2070`。`core.py` 新增 `parse_nolog_cfg` / `nolog_cfg_state` / `set_nolog_cfg` / `run_check_benchmark` / `cleanup_legacy_pcie`，
  `validate_efi_file` 新增 `official_v330` / `nolog_capable` / `nolog_cfg_reader` / `nolog_policy`；`apply_gen3_environment` / `restore_gen3_settings` / `gen3_report` 改为 v3.3.0 语义；
  自检新增 `t_v330_features` 并更新 `t_assets` / `t_efi_validation` / `t_installer_kind` / `t_sm_toggle` / `t_audio_chain` / `t_upgrade_efi` / `t_deploy_mode` 与界面自检。
- 资源：删除旧 `assets/vendor/v320/`、`assets/vendor/v321/`（不再内置旧版本组件，单文件 exe 明显变小）；文档 `08-上游v3.3.0-修复指南.md` / `09-上游v3.3.0-说明.md` 更新。

**v1.6.8 新增（功能重设 · 不重装驱动）**
- 修改界面新增 **功能重设（不重装驱动）** 卡片（在“当前部署状态”下方）：勾选目标功能（解锁音频输出 / J1 DP++ / V19 GSP /
  开启 SM 解锁 / ReBAR）→ **▶ 应用重设（不重装驱动）**，自动与当前部署比较后只改有差异的项：
  - 解锁 EFI：音频开 → 自编译音频版 FULL EFI + `AUDIO.CFG=1`（SM.CFG 按勾选）；音频关 → 官方 FULL（SM 开）或自编译 SM 版（SM 关）+ `AUDIO.CFG=0`；
  - 显示配置（仅当 DP++ / GSP 与当前不同）：`-display-disable` 复位后 `-display-enable*` 写 V19 / DP++ 镜像 + 显示键 + 备份 + `DISPLAY.CFG`（含显存恒频）；
  - `REBAR.CFG` 写 1 / 0；不改驱动 / DEVID / 电源 / 任务 / 启动项顺序；重启后生效。
- 复选框按当前部署自动预填；无差异提示“无需重设”；状态卡新增“显示配置：J1 DP++ / GSP / 显存恒频（设备、Class 键）”一行。
- 功能重设改为“功能注册表”驱动：`core.REAPPLY_FEATURES` 逐项声明可重设功能（key / 标签 / 提示 / 通道 `efi · policy · display` /
  读当前值 / 策略文件 / 确认框说明），复选框、预填、差异判断、执行、确认框文案与自检全部按注册表自动生成；以后新增可重设功能只加一条。
  `channel="manual"` 条目（DEVID 切换 / 启动项 / Gen3·电源·任务 / 驱动安装卸载）只做灰色只读提示“不在重设范围（需用对应卡片）”。
- 状态卡黄色字只陈述异常状态（旧版 EFI 不含音频步骤 / 音频版但 `AUDIO.CFG` 未启用），不写解决办法、不放按钮；残留部署 / 无法读取 ESP 的提示也只描述状态。
  安装界面与修改界面里 **实用工具** 都紧跟在 **一键执行** 下面（下面第一个卡片）；修改界面里 **还原与清理** 移到“当前部署状态”正下方。
- `core.py` 新增 `FeatureSpec` / `REAPPLY_FEATURES` / `reapply_modifiable_features()` / `reapply_manual_features()` / `reapply_feature_current()` /
  `plan_reapply()` / `reapply_features()`；`deployment_state()` 增 `dpplus / gsp / stripe_fix / display_dev / display_key`；
  `app.py` 新增 `_card_reapply` / `_do_reapply` / `_after_reapply` / `_prefill_reapply_targets`、`ro_vars`；自检 `t_deploy_mode` 增 `plan_reapply` 与注册表断言、
  界面自检增重设卡 / 预填 / 只读提示断言。

**v1.6.7 新增（按是否已安装解锁 EFI，第一页自动显示“安装界面 / 修改界面”）**
- 后台读取部署状态（`\EFI\40HX\40HXUNLK.EFI` 及 `AUDIO.CFG / SM.CFG / REBAR.CFG / DEVID.CFG`、固件启动项 “40HX Unlock” 与 `BootOrder`）：
  **未安装 → 安装界面**（一键安装、实用工具、手动安装步骤）；**已安装 → 修改界面**（当前部署状态卡 + 还原与清理 + 功能重设 / 音频输出 / 部署与启动项 / 注册表覆盖 / 常用调优 + 一键执行、实用工具）；
  残留部署（只有 EFI 或只有启动项）只提示“部署不完整”；无法读取（非管理员）默认安装界面并提示。
- 顶部模式横幅：显示当前模式与 EFI 摘要，右侧 **重新检测** / **切换为修改界面 / 切换为安装界面 / 恢复自动界面**（只换显示，不改设置）。
- 卡片调整：音频三按钮独立成 **音频输出（HDA 暴露）** 卡片；“清除所有改动 / 回滚全部改动 / 卸载显卡驱动”独立成 **还原与清理** 卡片（仅修改界面显示）。
- 状态卡黄色提示只陈述异常状态（旧版 EFI 不含音频步骤；音频版 EFI 但 `AUDIO.CFG` 未启用），不写解决办法、不放按钮；均已就绪则隐藏。
- `core.py` 新增 `classify_deployment()` / `deployment_mode()` / `deployment_state()` / `deployment_state_summary()`；
  `app.py` 拆分第一页卡片（`PAGE_LAYOUT_INSTALL` / `PAGE_LAYOUT_MODIFY` / `_apply_page_mode()` / `_apply_deploy_state()` / `_refresh_deploy_state()`）；
  自检新增 `t_deploy_mode` 与界面自检的两种模式断言（切换后卡片可见性、手动切换、恢复自动）。

**v1.6.6 新增（只升级 EFI：旧版本一键升到有声版）**
- “部署与启动项”卡片音频行新增按钮 **只升级 EFI**：识别 ESP 上当前 EFI（官方 v3.2.1 / 自编译 SM 版 / 音频版 / 旧版），
  只替换 `\EFI\40HX\40HXUNLK.EFI`（以及当前属于 40HX 的 `\EFI\Boot\bootx64.efi`）为自编译音频版 FULL EFI 并写
  `AUDIO.CFG=1`；不改启动项 / `BootOrder`、`REBAR.CFG`、`SM.CFG`、`DEVID.CFG`、显示配置与注册表，不运行官方安装器；
  已是音频版且 `AUDIO.CFG=1` 时提示“已是最新”；`bootx64.efi` 为 Windows 启动器或不存在时保持不动。
- `core.py` 新增 `esp_efi_state()` / `_esp_efi_state_at()` / `_upgrade_esp_efi_at()` / `upgrade_efi_only()`；
  音频状态行检测到旧版 EFI 时提示“可点‘只升级 EFI’升级到有声版”；自检新增 `t_upgrade_efi` 与界面断言。

**v1.6.5 变更（音频解锁实现同步上游 PR #75）**
- 音频实现与上游 PR [Cyridd/cmpunlocker#75](https://github.com/Cyridd/cmpunlocker/pull/75)（移植自
  [Qi-2007/TuringUnlock](https://github.com/Qi-2007/TuringUnlock)）对齐：音频步骤直接编入默认 FULL EFI（`AUDIO.CFG` 控制，
  默认关闭，`--no-audio` 覆盖），`hda.rs` 精简为合并版专用；本工具音频版 EFI 继续保留 `SM.CFG` 运行时切换。
- 重新编译内置音频版 EFI `assets/vendor/v321/efi/40HXUNLK-v3.2.1-audio.efi`（540,160 B，SHA256 `39ae5df6…`），
  `BUNDLED_EFIS["v321_audio"]` 哈希已同步；源码补丁改为 `cmpunlocker-v3.2.1-audio-pr75.patch`。

**v1.6.4 新增（实用工具：OpenCL 注册表修复 + 显卡功耗上限 220W）**
- 移植自社区 11 代补丁包的两个平台无关小工具，放在第 1 页新增的“实用工具”卡片：
  - **OpenCL 注册表修复**（同 `fix_opencl.bat`）：在 `DriverStore\FileRepository` 找最新 `nvopencl64.dll`（及同目录 `nvopencl32.dll`），
    写 `HKLM\SOFTWARE\Khronos\OpenCL\Vendors` → `"<完整路径>"=0`（32 位写 `WOW6432Node`），回读复核；只改两条注册表值，重启后生效；
  - **功耗上限 220W**（同 `220W功耗-开启/关闭`）：`nvidia-smi -i <GPU> -pl 220`（默认 184W，最大 220W，越界拒绝）并注册开机任务
    `40HX Power Limit 220W`（开机 +20 秒由 SYSTEM 重设；功耗上限重启后会恢复默认）；“恢复默认功耗”按 `power.default_limit` 恢复并移除该任务；
    “刷新功耗状态”显示每张卡当前 / 默认 / 最大值与开机任务状态；不改 VBIOS / 熔丝。
- 实现：`core.py` 新增 OpenCL / 功耗上限函数；`assets/vendor/power_limit_install.ps1` / `power_limit_run.ps1`（纯 ASCII；
  任务动作变量用 `$taskAction`，避免与 `[ValidateSet]` 参数 `$Action` 大小写冲突）；`app.py` “实用工具”卡片；
  `reset_all.py` 的 `TASK_NAMES` 加入 `40HX Power Limit 220W`（清除所有改动会删掉该任务）；自检新增第 31 项 `t_utils` 与 GUI 断言。

**v1.6.3 修复（「清除所有改动」后仍残留 RMPcieLinkSpeed=0x5）**
- 根因：`40HX PCIe Gen3 Bring-up` 计划任务带 TimeTrigger（每 3 分钟），重置过程中在删任务前被再次触发，
  新拉起的 `gen3_retry_run.ps1` 每 ~6 秒把 `RMPcieLinkSpeed=5` 写回候选键（`40HX OneClick Resume` 的 `--resume` 实例也在跑）——
  任务删除不会结束已在运行的子进程，所以先清掉的 0x5 又被写回。
- 修复：`reset_all.py` 顺序调整为先删计划任务（`remove_tool_tasks` 提前到“开始还原”第一步）→ 再做注册表 / Gen3 / ESP 清理；
  新增 `_kill_writer_processes()`（结束后台脚本 `gen3_retry_run.ps1` / `linkspeed_guard_run.ps1` 等与其它 `--resume` 实例），
  `stop_running` 与重置收尾各调用一次；收尾在 `verify_after()` 之前再执行一次 `cleanup_leftover_display_registry()` + `remove_extra_boot_entries(final=True)`。
  自检增补对应源码顺序 / 函数断言。

**v1.6.2 修复（「清除所有改动」/ 一键还原后仍残留 Boot0000）**
- 根因：官方安装器用 `bcdedit` 创建的 “40HX Unlock” 在 Windows BCD 里留有固件对象；旧逻辑只删 NVRAM 的 `Boot####`，
  后续 `bcdedit /enum firmware` 会把 BCD 对象重新同步回 NVRAM，表现为先报“已移除 … Boot0000”、复核又出现 Boot0000。
- 修复：`reset_all.py` 新增 `_firmware_40hx_blocks` / `remove_40hx_bcd_objects`，先用 `bcdedit /delete {guid} /f` 删除
  BCD 中的 40HX 固件对象（不动 Windows Boot Manager），再删 NVRAM `Boot####` 并重写 `BootOrder / BootNext`；
  最多 3 轮确认不复活，收尾、校验前再跑一次 `remove_extra_boot_entries(final=True)`；自检补充 BCD 解析与模拟 NVRAM 断言。

**v1.6.1 变更（音频输出合并进自编译音频版 FULL EFI，按选择刷入不同 EFI）**
- 新增内置自编译固件 `assets/vendor/v321/efi/40HXUNLK-v3.2.1-audio.efi`（540,160 B，SHA256 `7aa70bb0…`）：
  在 v3.2.1 自编译 FULL（`SM.CFG` 可切换）基础上合并音频步骤，由 `\EFI\40HX\AUDIO.CFG`（`CMP40HX_AUDIO_V1=1/0`）开关：
  每次开机在解锁 EFI 内 复核 7 项门槛 → 写一次 `BAR0+0x8A15C=0x4000000F`（易失）→ 完成算力 / 显示 / DEVID 解锁 →
  若 `10DE:10F9` 可见则把父级根端口非预取窗口向下扩 1 MiB、给 fn1 BAR0 分配地址并开内存解码 + 总线主控 → 启动 Windows；
  结果追加 `\EFI\40HX\HDAEXP.TXT`（`EXPOSED_AND_ASSIGNED` 等，校验页据此判断）。
- 按用户选择的功能刷入不同 EFI（`efi_meta_for_mode(sm_unlock, audio_unlock)` / `efi_kind_for_mode`）：
  勾音频 → 自编译音频版 FULL EFI + `AUDIO.CFG=1`（`SM.CFG` 按“开启 SM 解锁”写 1 / 0）；不勾音频：开 SM → 官方
  v3.2.1 FULL EFI（`SM.CFG=1`）；关 SM → 自编译 SM 可切换 FULL EFI（`SM.CFG=0`）；非音频模式一律写 `AUDIO.CFG=0`。
- 删除旧版独立音频链（`40HX HDA → 40HXHDA.EFI`）：`ensure_audio_boot_first` / `deploy_audio_efi` 移除；`deploy_efi`、
  一键流程、“启用 / 关闭音频输出”、自动回滚、“回滚全部改动”会清理旧版 `40HX HDA` 启动项并恢复 `40HX Unlock` 第一；
  `parse_audio_log_result` / `audio_boot_state`（旧启动项检测）/ `remove_audio_boot_entries` / `AUDIO_CFG_*` / `parse_audio_cfg` /
  `_audio_deploy_state` / `audio_output_status`（读 `AUDIO.CFG` + 已部署 EFI 是否音频版）保留。
- “启用音频输出 / 关闭音频输出”改为按当前 SM 选择重新刷入对应 EFI（启用 → 音频版 + `AUDIO.CFG=1`；关闭 → 官方 / 自编译 SM 版 + `AUDIO.CFG=0`）。
- `validate_efi_file` 新增音频标记（`audio_capable` / `audio_cfg_reader` / `audio_policy`）；`runtime_efi_info` 新增 `custom_audio` 模式，
  `_run_official` 对 `custom_audio` 同样自动追加 `-efi`；`startup_integrity_report` 增加音频版 EFI 校验。
- `verify_all`：新增 `cfg_audio`（音频输出策略，结果分组 `efi`）——启用时要求部署自编译音频版 EFI、`AUDIO.CFG=1`、无旧版
  `40HX HDA`；未启用时要求 `AUDIO.CFG!=1` 且无旧版启动项；`SM.CFG` 对音频版 EFI 接受 0 / 1；`audio_result` 仍判本次开机
  `HDAEXP.TXT` 为 `EXPOSED_AND_ASSIGNED`；`dry_run` 增加 `audio_cfg` 项且 `efi` / `boot_entry` / `sm_unlock` 文案按音频版更新。
- 自检：`t_assets` 增加 `40HXUNLK-v3.2.1-audio.efi`；`t_sm_toggle` 增加音频版模式 / 签名断言；`t_audio_chain` 改为新模型
  （旧启动项清理 / `AUDIO_CFG` 解析 / 音频版 EFI 标记与模式 / `HDAEXP` 解析 / 计划 / 命令 / 预演 / 校验 / 界面断言）。

**v1.6.0 变更（音频输出：HDA 暴露链 “40HX HDA”，实验性，默认不勾）**
- 实机确认隐藏音频设备 `10DE:10F9` 可被 Windows 枚举并出声后，把已验证的 v2 音频链 EFI
  `assets/vendor/v321/efi/40HXHDA.EFI`（103,936 B，SHA256 `74841d61…b2505`）接入工具：
  每次开机 `40HX HDA` 启动项 → 7 项门槛复核 → 写一次 `BAR0+0x8A15C=0x4000000F`（易失）→ `40HXUNLK.EFI --return-to-bootloader`
  解锁 → 若 `10DE:10F9` 可见则把根端口非预取窗口向下扩 1 MiB、给 fn1 BAR0 分配地址并打开内存/总线主控 → 启动 Windows。
  不改 VBIOS / 熔丝，重启 / 断电自动恢复；原 `40HX Unlock` 启动项保留在其后作为回退。
- `core.py`：新增 `ESP_AUDIO_EFI` / `AUDIO_BOOT_DESC` / `AUDIO_LOG_ESP` / `EXPECTED_AUDIO_SHA256` / `AUDIO_EFI_SIZE`；
  `audio_boot_state()` / `ensure_audio_boot_first()` / `remove_audio_boot_entries()` / `deploy_audio_efi()` /
  `enable_audio_output()` / `disable_audio_output()` / `parse_audio_log_result()` / `audio_output_status()`
  （经 `uefi_boot_helper` 读写 BootOrder，写入逐项回读校验；`enable/disable_audio_output` 同步状态文件 `audio_unlock`）。
  `ONE_CLICK_DEFAULTS["audio_unlock"]=False`；`deploy_efi()` 部署后在音频链原本置顶时自动恢复置顶；`arm_oneshot()` 在音频链
  生效时保持其第一；`verify_all(..., audio_unlock=None)`：启用音频时校验 `40HX HDA` 第一 + `40HXHDA.EFI` 哈希，重启后新增
  `audio_result` 项（要求本次开机 `HDAEXP.TXT` 最新结果为 `EXPOSED_AND_ASSIGNED`；预检时 skip）；结果分组 `efi` 加入
  `audio_result`；`_oneclick_inner` / `_resume_driver` / `_resume_final` / `plan` / `plan_commands` / `dry_run` / `_auto_rollback` /
  `rollback_all` 均按 `audio_unlock` 处理；`boot_status` / `dry_run` 显示音频启动项状态。
- `app.py`：新增 `self.audio_unlock` 复选框（一键卡片，“J1 DP++” 下方，默认不勾）、“部署与启动项”卡片
  **“启用音频输出” / “关闭音频输出”** 按钮与 `lbl_audio` 状态行、`_do_enable_audio` / `_do_disable_audio` /
  `_after_enable_audio` / `_after_disable_audio` / `_refresh_audio_hint`；一键确认弹窗增加音频风险提示；
  一键 / 确认 / 清除成功回调同步更新标签、复选框与配置。
- 自检：新增第 30 项 `t_audio_chain`；`t_v321_features` 增加 `audio_unlock=False` 默认断言；`--gui-selftest` 增加
  `audio_unlock` / `btn_enable_audio` / `btn_disable_audio` / `lbl_audio` 断言。
- 文档：`使用说明.txt`、`音频解锁-只读探测说明.md` 第八节、`assets/vendor/README-来源.txt`、仓库 `README.md`、`CHANGELOG.md` 同步。

**v1.5.0 变更（J1 DP++ 被动 DP→HDMI 转接线支持：上游 7d56b33 自编译安装器 + 界面选项 + 恒频/校验适配）**
- 界面“V19 启用 GSP”下方新增复选框 **“J1 DP++（被动 DP→HDMI 转接线）”**（`display_dpplus`，默认不勾）：
  只适用于 J1（DP 口）接无源（被动式）DP→HDMI 转接线/转接头；原生 DP 显示器、有源转换器或 J5 不要勾；
  可与 GSP 同勾（仅方案 A 的 2070 / 2060S 模式，调用 `-display-enable-dpplus-gsp`）；方案 B（1F0B）调用 `-display-enable-dpplus`。
- 内置组件升级为上游 7d56b33 自编译（上游尚未为新提交打 tag / 发 Release）：
  `40HXInstaller.exe` `af22461e…`（8,924,160 B，新增 `-display-enable-dpplus` / `-display-enable-dpplus-gsp`）、
  `40HXCheck.exe` `b5160fb2…`（4,844,032 B）、`40HXUninstaller.exe` `cae96d12…`（4,359,680 B）；
  `patch_vbios.py` `f4f15936…`（18,544 B，`--profile dpplus`）、`generate_v19.py` `f3af2e44…`（2,254 B）、
  `display/LICENSE` `9d899e02…`（1,132 B，新增 DP++ MIT 声明）；EFI / V19 原版不变。
- `core.py`：新增常量 `EXPECTED_V19_DPPLUS_SHA256`（`8664544f…`）、`V19_04_DPPLUS_SHA256`（`46842511…`）、
  `EXPECTED_V19_DPPLUS_STRIPE_SHA256`（`45b1069f…`，DP++ + 恒频）；`display_action_for(dev, gsp, dpplus)` 选择 8 种参数组合；
  `vbios_state()` 增加 `dpplus`；`stripe_fix_bytes()` / `stripe_undo_bytes()` 支持 0.06 DP++ 镜像；
  `resolve_v19_for_write(..., dpplus=True)` 接受已生成的 DP++ 镜像；`display_enable(..., dpplus)` 写入后校验 DP++ 生效；
  `detect_installer_kind()` 增加 `has_dpplus`；`ONE_CLICK_DEFAULTS["display_dpplus"] = False`；状态保存 `display_dpplus`，
  `_oneclick_inner` / `_resume_driver` 按勾选调用对应参数；`verify_all` 接受 DP++ 镜像并显示对应文案（结果分组 `display_dpplus`），
  显示键检查按实际 GSP 状态（`_display_gsp_active`）判断；`_validate_vbios` 识别 DP++ 镜像。
- `app.py`：`self.display_dpplus` 复选框 / 配置读写 / 一键选项 / 确认弹窗警告（含上游 1F06 与 0.04 ROM 仍待验证提示）；
  手动“写入官方显示配置”也传 `dpplus`。
- 自检：新增 `t_dpplus`（第 29 项）；`t_installer_kind` / `--gui-selftest` 增加 DP++ 断言；更新全部文档。

**v1.5.0 补充（清除所有改动完整化 + 第二次重启安装驱动失败弹窗）**
- “清除所有改动”按钮与独立 `CMP40HX_Reset_All.exe` 继续共用 `reset_all.py` 同一套完整实现；本次补全此前易残留项：
  备份并删除 `HKLM\SOFTWARE\40HXUnlock` / `WOW6432Node` / `HKCU\Software\40HXUnlock` / `HKLM\SOFTWARE\CMP40HX`
  （含 `PCIePaused`）；`-display-disable` 后兜底清除残留 V19/DP++ `vbios`、显示实验值、`RMPcieLinkSpeed=0x5`、
  `RmForceEnableGen2`、冲突键；新增旧驱动 `40hx_bridge/40hx_early/40hx_early-d`；UEFI 启动项扫描扩展到全部
  `Boot0000`–`Boot00FF`；清理 ESP 根目录 `40hx_log.txt`、`\EFI\Boot` 其它 40HX 文件；数据目录删除 3 次重试；
  重置后复核新增策略键 / 注册表残留 / Run 启动项 / 全部 Boot 槽位 / ESP 残留，不干净则报未完成；界面同步结束
  `40HXCheck` / `40HXUninstaller` 进程。
- 第二次重启续跑安装 NVIDIA 官方驱动阶段失败时，新增红色 **“显卡驱动自动安装失败” 弹窗**（`popup_resume_failure`）：
  显示失败原因、处理建议与桌面安装日志路径；`_resume_driver` 全部失败分支与未捕获异常均先关进度窗再弹失败窗，
  `--resume` 顶层异常也有兜底弹窗。

**v1.4.10 变更（删除安装驱动弹窗多余说明文案）**
- 删除“步骤 2 / 4 · 正在自动安装 NVIDIA 官方显卡驱动”置顶提示弹窗中误写入的
  “进度条会一直流动，代表仍在安装中（不显示百分比，避免长时间停在同一个数字）。”一句；
  保留安装耗时 / 屏幕闪烁提醒与“请勿关机、勿重启、勿断电，也不要强制结束本程序。”

**v1.4.9 变更（改名小小怪40HX一键解锁工具 + 下载前查询官方最新版驱动 + 一键运行页 + 卸载显卡驱动 + 动画步骤弹窗 / 安装结果弹窗 / 桌面安装日志）**
- 改名：`core.APP_NAME` = **小小怪40HX一键解锁工具**（窗口标题、顶栏标题、作者 / 风险弹窗文案同步；exe 文件名不变）。
- **下载前查询 NVIDIA 官方最新版驱动链接**：`core.py` 新增 `NVIDIA_DRIVER_LOOKUP_ENDPOINTS` / `NVIDIA_DRIVER_LOOKUP_PRODUCTS`
  （psid=107 GeForce RTX 20 Series；pfid=880 RTX 2070 / 902 RTX 2060 SUPER）/ `NVIDIA_DRIVER_LOOKUP_OS`（135 Win11 / 57 Win10）/
  `MIN_DRIVER_VERSION=(621, 40)` / `driver_version_tuple()` / `is_supported_driver_filename()` / `_driver_mirror_variants()` /
  `_lookup_latest_driver_uncached()` / `nvidia_latest_driver()` / `driver_download_mirrors()`：
  下载前先请求 `AjaxDriverService.php?func=DriverManualLookup` 取最新 WHQL DCH 版本与 `DownloadURL`，自动展开
  `us.download.nvidia.com` / `international.download.nvidia.com` / `cn.download.nvidia.cn` 三个镜像并追加内置 621.40 / 621.47 备用镜像；
  查询结果缓存 6 小时（失败缓存 10 分钟），`CMP40HX_DRIVER_LOOKUP_DISABLE=1` 可禁用联网查询、`CMP40HX_DRIVER_LOOKUP_URL` 可替换接口（自检用）。
  `download_driver_package(..., log=None)` 新增 `lookup` / `lookup_done` 进度事件；复用与 `find_driver_package()` 判断改为
  `is_supported_driver_filename()`（Win10/11 64bit DCH WHQL 且 ≥ 621.40，忽略 621.40 以下旧驱动）。
  `app.py` 下载窗口新增“正在查询 NVIDIA 官方最新驱动链接…”→“已找到官方最新版：版本 · 发布日期”提示，确认弹窗文案同步。
- `src/app.py`：标签页“1 · 写入并试跑”改名“1 · 一键运行”（页内提示文案同步）；一键卡片右侧“回滚全部改动”下方新增
  **“卸载显卡驱动”**（`btn_uninstall_driver` / `_do_uninstall_driver` / `_after_uninstall_driver`，与“清除所有改动”同一列）：
  确认弹窗列出 5 项清理范围与风险，后台调用 `core.uninstall_nvidia_driver()`，完成后提示摘要与备份位置并询问是否立即重启（5 秒）。
  `App.log()` 同步调用 `core.install_log_append()` 把本次安装日志写入桌面文件。
- `src/core.py`：新增 `NVIDIA_UNINSTALL_SERVICES`、`parse_pnputil_drivers()`（兼容中英文 pnputil 输出）、
  `_all_nvidia_driver_packages()`、`_nvidia_display_class_keys()`、`uninstall_nvidia_driver()`（移植第三方整合包
  “显卡驱动卸载（加强版）”）：① `sc stop` 停止 NVDisplay.ContainerLocalSystem / NvContainerLocalSystem /
  NvTelemetryContainer / nvlddmkm；② `pnputil /enum-drivers` 枚举全部 NVIDIA 驱动包（显示 / 音频 / 虚拟等）；
  ③ 逐个 `pnputil /delete-driver <oemNN.inf> /uninstall /force`；④ 复检残留并再删一轮；⑤ 导出 `.reg` 备份后
  `reg delete` 删除 NVIDIA 显示类键残留（只按 NVIDIA / ven_10de / 40HX 专属值判定，不误删 Intel 核显类键）；
  ⑥ 清理残留 nvlddmkm 服务、NVIDIA 安装缓存（`NVIDIA Corporation\Downloader`、`Installer2`、`C://NVIDIA`），
  最后 `pnputil /scan-devices`。返回 `{ok, summary, removed, left, class_removed, backup_dir, ...}`。
- `_NoticePopup` / `popup_notice()` 重做：浅色卡片风 + 顶部色条 + 图标徽章；`set_app_user_model_id()` 配合
  `iconbitmap(assets/icon.ico)` 让标题栏左上角与任务栏都显示工具图标；新增 `progress` 时显示**流动光带**
  动画进度条（不再显示百分比数字），`step`（当前步骤）显示在进度条上方，`text` 为说明文字；`set_progress(percent, text, title, step)`
  线程安全更新；`items` 列表用于结果清单弹窗（每项 title / level / detail → 成功 / 提醒 / 未通过 / 跳过）；
  `set_close_after(seconds)` 延时关闭、`daemon=False`（非守护线程，`--resume` 进程在弹窗关闭/重启前保持存活）。
  弹窗线程结束前在自身线程 `gc.collect()` 回收 Tk 引用环，避免主线程 GC 触发 `Tcl_AsyncDelete` 崩溃。
- 重启提示：`app._after_one_click` 第一次重启改为 `core.shutdown_restart(15)`（用户刚确认过重启，不再弹提示框）；
  `_resume_driver` 第二阶段从开始就显示动画进度弹窗（标题“请不要关闭电脑”，`step="步骤 1 / 4 · …"` 起）：4 步
  （① 检查新设备 → ② 安装 NVIDIA 官方显卡驱动 → ③ 写入显示解锁并预检 → ④ 第 2 次重启）；第 2 次重启时
  `set_progress(100, text=restart_txt, step=restart_step)` 让进度条填满并保留 18 秒（可查看或 `shutdown /a` 取消）。
- **安装结果弹窗**：`result_report_rows()` 把 `verify_all` 条目按部分汇总（解锁固件与启动项 / 显卡与官方驱动 /
  显示解锁配置 / 算力解锁 / PCIe 链路与任务 / 电源保护设置 / 内置文件与运行目录 / 其他检查），
  `popup_result_report()` 在 `_resume_final` 校验完成后于桌面弹出清单窗口（`daemon=False`，5 分钟后自动关闭），
  逐项显示 成功 / 提醒 / 未通过 / 跳过 及未通过原因。
- **桌面安装日志**：`user_desktop_dir()` / `desktop_install_log_path()` / `begin_install_log()` / `set_install_log()` /
  `install_log_append()` / `finish_install_log()`：每次一键安装在桌面生成 `40HX安装日志-YYYYMMDD-HHMMSS.log`，
  初始阶段与重启后续跑共用同一文件（状态文件记录 `state["install_log"]`），`run_resume()` 的日志回调同样写入桌面日志；
  桌面不可写时退回 `%LOCALAPPDATA%\CMP40HX-Unlock\logs\`。
- 自检：新增 `t_driver_lookup` 与第 27 项 `t_driver_uninstall_progress`（中英文 pnputil 解析、卸载入口与常量、动画步骤弹窗、结果清单汇总、
  桌面日志写入、第一次重启无提示、第二次重启动画步骤、按钮位置与标签页断言，共 28 项）；`--gui-selftest` 增加标题 `title_ok`、
  `tab1=1 · 一键运行` / `uninstall_driver_button=卸载显卡驱动` / `same_parent_as_clear_all=True`。
- 文档：`使用说明.txt`、`README.md`、`CHANGELOG.md`、`一键还原使用说明.md`、`assets/docs/08-上游v3.2.1-修复指南.md` 同步。

**v1.4.8 变更（同步上游 v3.2.1：Gen2-only / V19 启用 GSP / PCIe 暂停清除 / 原始 VBIOS + “请不要关闭电脑”弹窗
+ SM 34/36 切换 + 驱动残留清理 + Gen3 常驻重试）**
- 上游 v3.2.1 组件（`assets/vendor/v321/`）：
  - `40HXInstaller.exe` `ce027cf0…`（8,319,488 B）、`40HXCheck.exe` `306d9a8f…`（4,231,168 B）、
    `40HXUninstaller.exe` `07bfb33b…`（3,808,768 B）、`efi/40HXUNLK-v3.2.1-full.efi` `627fa2c0…`、
    `v19/cmp40hx_v19.bin` `dfe7ed94…`、`display/patch_vbios.py` `09fd0501…`、
    `verify_display_state.py` `5f9204f0…`、新增 `display/generate_v19.py` `01f3ba35…`；
    另附上游 `README-upstream-v3.2.1.md` / `README-package-v3.2.1.md` / `FORK_CHANGES-upstream-v3.2.1.md` /
    `EFI_RECOVERY-upstream-v3.2.1.md`。`v320/` 保留作兼容（自检仍校验其存在）。
  - `core.py` 新增常量 `STOCK_04_SHA256`、`EXPECTED_STOCK_SHA256S`、`V19_04_SHA256`、`EXPECTED_V19_SHA256S`、
    `V19_BY_STOCK_SHA256`、`PCIE_PAUSED_KEY`、`PCIE_SLOT_RE`；`detect_installer_kind()` 新增
    `has_gen2 / has_gsp / has_pcie_resume / gen2_aware / gsp_aware`，v3.2.1 需同时具备
    `-gen2-only`、`-display-enable-swap-gsp`、`-pcie-resume` 才判定，否则归为 `v3.2.0`（仍兼容使用，界面提示旧版）。
  - `validate_efi_file()` 区分 v3.2.1（`image_v321`）与 v3.2.0（`image_v320`）；`vbios_state()` 识别
    90.06.67.00.04 变体（`variant` / `stripe_capable`），0.04 不支持恒频补丁（`stripe_fix_bytes` 抛
    `ValueError`，`apply_stripe_fix` 跳过并提示）；`display_profile_for(gsp)`、`display_key_checks(..., gsp)`、
    `resolve_v19_for_write(v19_path, dump_path, log)`（原始 ROM / 整卡 dump → 生成对应 V19）、
    `display_enable(..., gsp, dump_path)`、`apply_registry(..., gsp)`。
  - **Gen2-only**：`_clear_linkspeed_keys()`、`gen3_task_mode()` 接受 `-gen2-only`、`gen3_task_target()`
    解析 `-TargetGen N` / `-gen2-only` / `-gen3`、`register_gen3_task(..., target)`、
    `install_gen3_retry(log, target)`、`restore_gen3_retry`、`apply_gen3_environment(..., pcie_mode="gen3")`；
    `_gen3_target_met(gs, target)`、`_current_boot_unlocked()`、`_wait_gen3_reached(..., target)` 按目标判定；
    `read_gen3_status()` / `_gen3_status_fresh()` 返回 `reached_gen`；`gen3_report` 新增
    `pcie_mode` / `task_target` / `pcie_pauses`（Gen2 模式不再报缺失 `RMPcieLinkSpeed=0x5`，残留则报 issue）；
    `verify_all` 按目标 Gen2/Gen3 校验，新增 `checks["logon_target_gen"]` / `checks["pcie_pauses"]` / `pcie_pause` 项。
  - **PCIe 暂停**：`pcie_pauses()` 枚举 `HKLM\SOFTWARE\CMP40HX\PCIePaused`（值名 = BDF，数据 = RFC3339 + 原因），
    `resume_pcie(bdf)` 校验 BDF 后 `DeleteValue` + `FlushKey` + 回读校验；报告与校验列出暂停原因。
  - **一键选项**：`ONE_CLICK_DEFAULTS` / `_norm_opts` 新增 `pcie_mode`（`gen3`/`gen2`）、`display_gsp`、
    `vbios_dump`；`oneclick_plan_commands` / `oneclick_plan` / `_oneclick_inner` / `oneclick_resume` /
    `_resume_final` / `_resume_driver` 全链路适配（Gen2 用 `-gen2-enable` + 清 linkspeed + 不装守护；
    GSP 用 `-display-enable-swap-gsp`；dump 生成 V19）；`dry_run` 新增 `pcie_target` / `pcie_pause` / `vbios_dump` 项。
  - **弹窗**：新增 `_NoticePopup`（独立 daemon 线程 + tkinter 置顶窗口，可自动关闭；tkinter 不可用时回退
    `MessageBoxTimeoutW` / `MessageBoxW` with TOPMOST|SETFOREGROUND|SYSTEM_FOREGROUND）、`popup_notice()`；
    `shutdown_restart(delay_seconds=5, notice=None, notice_title="请不要关闭电脑")` 在发出重启后弹出倒计时提示；
    一键续跑/驱动安装期间弹出“请不要关闭电脑”，驱动安装完成后自动关闭。
- PowerShell：`register_gen3_task.ps1` / `gen3_retry_install.ps1` / `gen3_retry_run.ps1` 新增
  `[ValidateSet(2, 3)][int]$TargetGen = 3`（Gen2 目标动作 `-gen2-only -silent`、跳过 `Sync-CmpLinkSpeed`、
  `Test-Gen3Success` 按目标判定）；`linkspeed_guard_run.ps1` 检测到 `-gen2-only` 任务时跳过守护。
- `src/app.py`：一键卡片新增“仅 Gen2（Gen2-only）”“V19 启用 GSP（仅 1F07 / 1F06）”复选框；“常用调优”区新增
  “原始 VBIOS（可选）”行（`_pick_vbios_dump` / `_clear_vbios_dump` / `_refresh_vbios_dump_hint`）；
  维护区新增“仅 Gen2 请求”（`_do_pcie_request(2)`）“手动 Gen3”（`_do_pcie_request(3)`）“清除 PCIe 暂停”
  （`_do_pcie_resume`）按钮；`_do_apply` / `_do_gen3_apply` / `_after_gen3_report` / `_after_one_click` /
  `_do_oneshot` / `_do_recover_native` 等按 Gen2 / GSP 区分文案与参数；所有自动重启前调用
  `shutdown_restart(..., notice="…请不要关闭电脑…")`。
- `src/main.py`：`t_assets` 增加 `display/generate_v19.py`；`t_efi_validation` 增加 v3.2.0 兼容分支；
  `t_installer_kind` 增加 v3.2.0 fake 与 v3.2.1 新参数断言；新增第 24 项 `t_v321_features`（V19 0.04/0.06、
  GSP profile、Gen2 计划、PCIe 暂停、`_gen3_target_met`、弹窗与“请不要关闭电脑”文案断言）；
  `--gui-selftest` 增加新控件/选项检查。
- 界面按钮：移除“预演（只读，不写入）”按钮（`btn_dry_run` / `_do_dry_run` / `_after_dry_run`），新增
  “清除所有改动”按钮（`btn_clear_all` / `_do_clear_all`）：调用 `src/reset_all.py` 的 `run_reset()`，与独立
  `CMP40HX-Reset-All.py` / `CMP40HX_Reset_All.exe` 共用同一实现（原脚本逻辑迁入 `src/reset_all.py`，根目录脚本
  改为薄封装）。界面调用传 `include_self=False`（不结束界面自身进程）、先关闭界面日志句柄并禁止清除成功后写回
  `config.json`（避免刚删掉的数据目录又被创建），备份输出到 exe 旁 `reset-backups\`；新增第 26 项 `t_clear_all`。
- 文档：新增 `assets/docs/08-上游v3.2.1-修复指南.md`、`09-上游v3.2.1-说明.md`（替换 v3.2.0 版本）；
  `使用说明.txt`、`README.md`、`CHANGELOG.md`、`assets/vendor/README-来源.txt` 同步。
- 选项说明通俗化：一键卡片与设置项（高刷闪屏修复 / 重启后自动续跑 / 仅 Gen2 / V19 启用 GSP /
  2070·2060S 模式 / ReBAR / 切换高性能电源计划 / 原始 VBIOS / 驱动路线）的说明改为直白口语
  （默认要不要勾、什么情况才勾、勾了会怎样），技术术语只保留在括号里；按钮悬浮提示、启动模式
  选择弹窗与注意事项条同步改写；“V19 启用 GSP”勾选项标签改为“仅 2070 / 2060S 模式”。
- **关闭 +2 SM（保持 34 SM）+ 自编译 FULL EFI**：
  - 新增 `assets/vendor/v321/efi/40HXUNLK-v3.2.1-sm.efi`（513,536 B，`ecefa104…`）：基于上游 v3.2.1 源码（MIT）
    只新增 `\EFI\40HX\SM.CFG` 运行时开关（`CMP40HX_SM_UNLOCK_V1=1/0`；加载参数 `--no-sm-unlock` 亦可关闭）；
    关闭时跳过 TPC +2 SM 解锁循环，保持 34 SM，DEVID 自动 → 0x1F06（RTX 2060 SUPER，`matching_swap` 与
    `AsusDisplay2060S` 显示配置匹配），其余逻辑与官方一致。源码补丁 `assets/vendor/cmpunlocker-v3.2.1-sm-toggle.patch`
    （core/src/fuse.rs、core/tests/fuse.rs、app/src/policy.rs、app/src/fuse.rs、app/src/unlock.rs），
    许可 `assets/vendor/LICENSE-upstream-cmpunlocker.txt`；Rust 1.100.1 单元测试 20 项全部通过（含新增
    `fuse_sm_unlock_toggle_keeps_34sm_and_pairs_with_2060s_display`）。
  - `core.py`：`ESP_SM_CFG` / `SM_CFG_ENABLE` / `SM_CFG_DISABLE`、`BUNDLED_EFIS["v321_sm"]`（size+sha 校验）、
    `efi_meta_for_mode()` / `efi_kind_for_mode()` / `runtime_efi_info()` / `runtime_sm_unlock_mode()` /
    `current_efi_mode()` / `parse_sm_cfg()` / `write_sm_policy()`；`validate_efi_file()` 新增
    `sm_cfg_reader` / `sm_unlock_policy` / `custom_build` / `sm_toggle_capable` 与自编译 variant；
    `install_runtime_copy(..., sm_unlock)` 按模式复制官方或自编译 EFI；`_run_official()` 在运行副本为
    自编译 EFI 时自动追加 `-efi <固定运行目录 EFI>`；`deploy_efi(..., sm_unlock)` 按模式部署并写 `SM.CFG`；
    `verify_all()` 新增 `cfg_sm` 项、按部署 EFI 判断期望 SM 数并校验日志 `CMPUNLOCKER-SM: POLICY ... requested=`；
    `_latest_efi_log()` 新增 `sm_policy_req`；`rollback_all()` / `_auto_rollback()` 把 `SM.CFG` 恢复为 1；
    `dry_run()` 新增 `sm_unlock` / `clean_driver` / `sm_cfg` 项并比较所选模式 EFI；`ONE_CLICK_DEFAULTS` /
    `_norm_opts()` / `oneclick_plan(_commands)()` / `_oneclick_inner()` / `_resume_driver()` 全链路适配。
  - `app.py`：一键卡片新增“开启 SM 解锁（+2 SM：34 → 36 SM）”（默认勾选）与“装驱动前清理旧 NVIDIA 驱动残留”
    （默认勾选）复选框并写入 `config.json`；三处手动部署（`_do_deploy_only` / `_do_oneshot` / `_do_install_daily`）
    传 `sm_unlock`；确认弹窗/警告/状态提示（`_sm_mode_text` / `_sm_mode_warn`）、计划与续跑文案同步。
- **吸收第三方工具（40HX 一键解锁 V3）的两项优点**：
  - 驱动残留清理：`clean_nvidia_driver_residue()` + `_nvidia_display_adapters()` / `_nvidia_driver_packages()`：
    仅单张 NVIDIA 显示适配器时解析 `pnputil /enum-drivers`，逐个 `pnputil /delete-driver <oemNN.inf> /uninstall /force`；
    多 N 卡/异常自动跳过不阻断；方案 A 静默装驱动前（首次与续跑）在 `clean_driver` 勾选时执行。
  - Gen3 常驻重试：`gen3_retry_install.ps1` 把任务触发器改为 AtStartup +45s / AtLogOn +15s / 唤醒
    （Power-Troubleshooter EventID 1，失败跳过）/ 每 3 分钟重复（`MultipleInstances=IgnoreNew`，
    `ExecutionTimeLimit` 2 小时），Restore 恢复单一 AtLogOn +15s；`gen3_retry_run.ps1` 新增 `-FastMinutes`
    （默认 20，每轮快速重试后退出交给下一次触发），并在调用安装器时自动追加 `-efi <install\data\files\40HXUNLK.EFI>`
    （官方与自编译 EFI 均能通过 `verifyInstalledFuse` 镜像一致性校验）。

**v1.4.7 变更（启动模式选择 + NVIDIA 官方驱动自动下载 + 顶栏按钮精简）**
- `src/app.py`：
  - 顶栏删除“↑ 回到顶部”与“关于作者”快捷按钮（`btn_top` / `btn_header_author` 一并移除）；顶栏只留标题、
    设备徽标与“风险说明”（`btn_risk`）。“3 · 关于作者”标签页仍在。
  - 启动流程（风险弹窗关闭后）：若没有可用的官方驱动包，先弹“选择运行模式”窗口
    （`_startup_mode_dialog`）：**2070 / 2060S 模式（方案 A）** 或 **保持原生 1F0B（方案 B）**；
    选方案 A 后用 `messagebox.askyesno` 询问是否**自动下载 NVIDIA 官方驱动**，选“是”打开下载窗口
    （`_start_driver_download` / `_poll_driver_download` / `_update_download_view`）：
    `ttk.Progressbar` + “已下载 xx / xx MB（xx%） · 速度 xx MB/s · 剩余 xx”实时刷新，支持“取消下载”
    （`_cancel_driver_download` 设置 `threading.Event`，后台线程清理 `.part`）。
  - `_remind_driver_if_missing` / `_driver_missing_message` / `_refresh_driver_hint` 文案同步为
    “启动时可自动下载，也可手动放入”。
- `src/core.py`（`APP_VERSION` → `1.4.7`）：
  - 新增 `OFFICIAL_DRIVER_MIRRORS` / `driver_download_mirrors()`：621.40 与 621.47 的美国站 / 国际站 / 国内镜像，
    按序自动切换；
  - 新增 `user_downloads_dir()`（`SHGetKnownFolderPath(FOLDERID_Downloads)` 解析系统“下载”文件夹，
    可用环境变量 `CMP40HX_DOWNLOADS_DIR` 覆盖）、`driver_download_dir()`（直接返回系统“下载”文件夹）、
    `format_speed()`、`format_eta()`、`DriverDownloadCancelled`；下载完成后 `driver_exe` 自动填入路径；
    `find_driver_package()` 会扫描“下载”文件夹，但只认 `621.4x` 官方驱动（避免误认其它版本）；
  - 新增 `download_driver_package(progress, cancel_event, urls, dest_dir, min_bytes)`：256 KB 分块流式下载到 `.part`，
    约 1 秒滑动窗口测速（再做 0.6/0.4 平滑），每 0.2 秒回调 `{phase, url, file, downloaded, total, speed, percent, eta}`；
    完成后校验大小与 `MZ` 头再 `os.replace` 落盘；目标目录已有完整包则直接复用；取消或失败自动清理 `.part`。
- `src/main.py`：`--selftest` 新增第 22 项 `t_driver_download`（本地 HTTP 服务模拟 1 MB 驱动包：校验镜像列表、
  进度/速度回调、完成事件、复用、取消抛 `DriverDownloadCancelled` 并清理 `.part`、全部镜像失败报
  `RuntimeError`）与第 23 项 `t_driver_download_dir`（下载目录为系统“下载”文件夹；Downloads 只认 `621.4x`、
  忽略其它版本；复用逻辑）；`t_default_choices` 增加 `btn_top`/`btn_header_author` 不存在、`_startup_mode_dialog`、
  `_start_driver_download` 存在断言；`--gui-selftest` 的 `layout_ok` 改为断言顶栏无这两个按钮且 `btn_risk` 正常。

**v1.4.6 变更（恢复单文件 exe + 界面精简 + 使用说明精简为快速版 + 独立 CHANGELOG）**
- 发布形态：恢复单文件 `CMP40HX_DisplayUnlock_Tool.exe`（约 18 MB，`--add-data assets;assets` 内嵌全部组件，
  启动时由 PyInstaller 引导器解压到 `%TEMP%\_MEI*`，退出自动清理）；撤销 v1.4.5 的外置 `assets/` 与发布 zip；
  Release 直接提供 exe，下载即可运行。
- `src/core.py`：`resource_path()` 冻结后一律读 `sys._MEIPASS`（不再读取 exe 同级 `assets/`）；
  `startup_integrity_report()` 文档改为“解压后被杀软隔离 / 临时目录被清”场景；`APP_VERSION` 升至 `1.4.6`。
- `src/main.py`：`startup_integrity_gate()` 文案改为单文件场景（关闭杀软 / 加排除 / 从保护历史记录还原 /
  重新下载核对 SHA256）；`--selftest` 改名并重写 `t_resource_path_embedded`（验证只读 `_MEIPASS`、不回退 exe 同级）。
- `build.py`：恢复 `--add-data {ASSETS};assets`，移除外置 assets 复制与 zip 生成；`release.yml` 恢复发布 exe
  并在收集资产前断言 exe 存在且 ≥ 15 MB（确认资源已内嵌）。
- `src/app.py`：
  - 顶栏删除标题下的副标题行（“纯软件方案 · 不刷 SPI · 不烧熔丝 · 不改驱动文件 · 官方 v3.2.0 FULL EFI + 高刷恒频修复”）；
  - 删除顶部整条“⚠ 硬门槛：ASUS CMP 40HX · 以管理员身份运行 · UEFI 启动（关闭 Secure Boot）”警告条
    （`_build_warning()` 与 `_build_ui()` 中的调用一并移除），顶栏高度 88 → 58；
  - “风险说明”按钮从警告条右侧移到顶部标题栏右侧（`self.btn_risk`，位于“关于作者”与设备徽标之间）；
  - “↑ 回到顶部”按钮从标题栏右侧移到左侧（`self.btn_top`，标题右边）；
  - 第一页“一键安装 / 修复”卡片与 ④ 注册表卡片之间新增“手 动 安 装”分隔标题与浅黄提示条
    （`self.lbl_manual_sep`）：“⚠ 无特殊情况不需要手动安装：一键执行已包含下面全部步骤；仅在排查 / 修复时再分步手动操作。”
- `src/core.py`：`APP_VERSION` 升至 `1.4.6`。
- `src/main.py`：
  - `--selftest` 的 `default choices` 新增源码断言：不再含 `纯软件方案` / `硬门槛` / `_build_warning`，
    且含 `无特殊情况不需要手动安装`；
  - `--gui-selftest` 新增 `layout_ok`（`btn_top` / `btn_risk` / `lbl_manual_sep` 文本检查）并纳入 `GUI_OK`。
- 文档：
  - `assets/使用说明.txt` 只保留一页“快速流程”（原【10】）+ 注意事项 + 更多信息入口，删除其余章节；
  - 新增仓库根 `CHANGELOG.md`（v1.4.6 → v1.4.0 与 v1.3.x 要点），`build.py` / `release.yml`
    将其复制到 `release/` 与 Release 资产；
  - `README.md` 同步更新。

**v1.4.5 变更（assets 外置 + Defender 误报 / 启动失败兜底；单文件方案已于 v1.4.6 恢复，此处留作记录）**
- 背景：上游官方 `40HXInstaller.exe`（SHA256 `333d8259…`）被 Windows Defender 的 ML 启发式误报为
  `Trojan:Script/Wacatac.B!ml`；此前 PyInstaller onefile 每次启动都会把它解压到 `%TEMP%\_MEI*`，
  Defender 每次都会拦截 / 隔离，导致杀软开启时启动报错或运行中组件缺失。
- `build.py`：不再 `--add-data assets;assets`；`assets/` 外置到 exe 同级目录，并生成
  `release/CMP40HX_DisplayUnlock_Tool.zip`（zip 根目录 `CMP40HX_DisplayUnlock_Tool/`，含 exe、`assets/`、使用说明）。
  主 exe 约 10.6 MB（原约 19.6 MB 含资产），启动不再向 `%TEMP%` 解包上游组件。
- `src/core.py`：
  - `resource_path()` 冻结后优先 exe 同级的外部 `assets/`（以 `assets` 顶层目录是否存在为准），
    外部 assets 存在但单文件缺失时不回退内嵌；外部 assets 不存在才回退 `_MEIPASS`（兼容旧单文件包）。
  - 新增 `startup_integrity_report()` / `startup_integrity_log_text()`：只读校验 5 个带 SHA256 的组件
    （`40HXInstaller.exe`、`40HXCheck.exe`、`40HXUninstaller.exe`、官方 FULL EFI、V19 镜像）与
    `verify_display_state.py`，缺失 / 大小不符 / 哈希不符都会列出；报告写入
    `%LOCALAPPDATA%\CMP40HX-Unlock\logs\startup-integrity.log`。
- `src/main.py`：
  - 新增 `startup_integrity_gate()`：普通 GUI 启动前先做完整性检查；失败时弹出错误框（标题
    “小小怪40HX一键解锁工具 · 启动失败”），列出缺失组件与日志路径，并给出兜底指引：
    关闭杀毒软件 / 将程序目录、`C:\ProgramData\40HXUnlock`、`C:\ProgramData\CMP40HX-Unlock` 加入排除；
    重新解压完整 zip（必须保留同级 `assets`）；从 Defender“保护历史记录”还原 / 允许；向微软提交误报；
    确认后进程以退出码 2 退出。环境变量 `CMP40HX_INTEGRITY_NO_DIALOG=1` 可禁用弹窗（自动化测试用）。
  - CLI 模式（`--selftest` / `--dry-run` / `--resume` 等）不经过该门；`--selftest` 新增 2 项
    （共 21 项）：`startup integrity (external assets)`、`resource_path external-first`。
- `.github/workflows/release.yml`：Release 主资产由 `CMP40HX_DisplayUnlock_Tool.exe` 改为
  `CMP40HX_DisplayUnlock_Tool.zip`，并在收集资产前断言 `release/assets/vendor/v320/40HXInstaller.exe`
  与 zip 存在；`SHA256SUMS.txt` 随之记录 zip 哈希。
- 工具版本升至 **v1.4.5**。

**v1.4.4 变更（默认 2070 / 2060S 模式 + 驱动缺失弹窗提醒）**
- `src/app.py`：
  - 默认勾选“2070 / 2060S 模式”（新增 `DEFAULT_DEVID_SWAP = True`），驱动路线默认改为方案 A（`DEFAULT_DRIVER_ROUTE = "A"`）；
  - 新增 `_remind_driver_if_missing()`：当前为 2070 / 2060S 模式且未找到 NVIDIA 官方驱动安装包（621.40 / 621.47）时弹窗提醒，
    告知默认驱动目录 `C:\ProgramData\40HXUnlock\driver\`（或程序目录 `drivers\`）与手动放置说明；
    启动时在风险弹窗关闭后提醒一次，切换勾选 2070 模式 / 选择方案 A / 点击一键执行时若仍缺失也会提醒；
  - 单次启动只弹一次启动提醒；已有 1F07 / 1F06 官方驱动接管时不再误报；
  - `CFG_VERSION` 升至 4：旧版（`cfg_version < 4`）配置迁移到新默认（方案 A + DEVID 开），之后按用户手动保存值。
- 工具版本升至 **v1.4.4**。

**v1.4.3 变更（界面精简：移除“1 · 准备 EFI / VBIOS”页）**
- `src/app.py`：
  - 删除第 1 页“1 · 准备 EFI / VBIOS”整页（原 ① 原始 VBIOS、② 生成补丁 VBIOS、③ UEFI 解锁程序及源码构建入口）；
  - 界面改为 3 个标签页：**1 · 一键运行 / 2 · 验证与文档 / 3 · 关于作者**；
  - 一键流程、部署与回滚固定使用内置官方 v3.2.0 FULL EFI 与内置原版 V19，无需界面选择 EFI 或准备 VBIOS；
  - 清理 `efi_path` / `efi_builtin` / `src_dir` 等界面状态与 `config.json` 写入（旧配置中的这些键自动忽略）；
  - `_refresh_devid_hint()` 固定提示“EFI：内置官方 v3.2.0 FULL（支持 DEVID）”。
- 命令行能力保留：`--check-vbios` / `--patch-vbios` 仍可手动校验 VBIOS 或生成 V19/V17/V16 补丁镜像（界面不再提供入口）。
- `src/main.py`：`--gui-selftest` 同步改为 3 页断言（无 `tab_prepare`、无 `btn_bundled_allinone`、`nb.index("end") == 3`）。
- 工具版本升至 **v1.4.3**。

**v1.4.2 变更（Reset-All 彻底清理第三方 / 旧版残留）**
- `CMP40HX-Reset-All.py`：
  - 无 `last-apply.json` 时不再跳过注册表：统一调用 `core.recover_native_mode()`，走官方
    `-display-disable`（undo 恒频补丁 + 清理旧版/无备份显示实验值与 `CMP40HXDisplayBackupV1`）
    + `-nodevid-swap`；失败时直接写 ESP `DEVID.CFG=0 / REBAR.CFG=0 / DISPLAY.CFG=0` 兜底；
  - 备份阶段新增 ESP 原始内容快照（`\EFI\40HX`、`\EFI\40HX-DIAG`、`bootx64*`）；
  - ESP 清理改为“先备份、后清空整目录”：`\EFI\40HX` 与 `\EFI\40HX-DIAG` 全部删除；
    `\EFI` 下其它含 `40HX/CMP40HX` 的目录与散落文件（`.efi/.cfg/.bak/.bin/.old`）一并备份清理；
  - `bootx64.efi` 若仍是解锁 EFI：先查 `bootx64*` 备份还原，无备份时用 `bootmgfw.efi` 重建；
    清理残留的 `.40hx.bak` / `unlock` 备份；
  - 计划任务匹配放宽为名称含 `40HX/CMP40HX/RMPcieLinkSpeed`，或动作指向
    `40HXUnlock/40HXInstaller/40HXUninstaller/40HXCheck/linkspeed_guard/gen3_retry/register_resume_task`；
  - Run/RunOnce、固件启动项（UEFI BootOrder/BootXXXX）按 `40HX/CMP40HX` 宽匹配（仍保护 Windows Boot Manager
    与 `\EFI\Microsoft\`）；
  - 新增清理 `%LOCALAPPDATA%\40HXUnlock`、`%TEMP%`/`Windows\Temp` 下 `40HX*.log|txt|tmp`；
  - 新增备份并移除旧版驱动服务（`ImagePath` 指向 `ThrottleStop.sys` / `WinRing0x64.sys` /
    `WinRing0ARM64.sys`）与对应驱动文件，服务注册表导出到 `reset-backups\...\drivers\`；
  - 重置后校验覆盖上述所有目录 / 任务 / 驱动 / ESP 残留；`--dry-run` 会先只读扫描并列出当前残留；
  - `--keep-unlock` 保持原语义：跳过官方显示/DEVID 复位与 EFI/BootOrder 清理，仅清其它设置。
- 工具版本升至 **v1.4.2**。

**v1.4.1 修复（三级校验误报“没有 EFI 日志”）**
- `verify_all()` 的 `efi_log` 项此前在退出 `_esp_mounted` 上下文（临时挂载已卸载）后才调用
  `_latest_efi_log(esp_letter)`，读不到 `\EFI\40HX\LOGS\L*.LOG`，误报
  “ESP 上没有 EFI 日志（可能本次没有经过 40HX Unlock 启动）”；现改为在 ESP 挂载期间读取
  （`efi_log_info`）。ESP 上确实有 `L0000001.LOG` / `L0000002.LOG`，解析结果正常时该项为通过，
  实测 A 方案校验由 18 通过 / 0 提醒 / 1 未通过 恢复为 19 通过 / 0 / 0。

**v1.4.0 主要变更**
- **EFI 全部改用上游官方 v3.2.0 FULL 原版**：`assets/vendor/v320/efi/40HXUNLK-v3.2.0-full.efi`
  （513,024 B，SHA256 `f2fb02a6…`），部署为 `\EFI\40HX\40HXUNLK.EFI` 与 `\EFI\Boot\bootx64.efi`
  （原文件备份 `bootx64.efi.40hx.bak`）；自编译的 v3.1.5 / v3.1.0 / v3.0.0 EFI 全部移除，不再用于部署。
- **官方显示栈**：`40HXInstaller.exe` v3.2.0（8,244,736 B，SHA256 `333d8259…`）提供
  `-display-enable` / `-display-enable-swap <V19>` / `-display-disable` / `-display-status`；
  工具通过官方安装器写入 V19 vbios、16 个显示 RM 键、`CMP40HXDisplayBackupV1` 备份与
  `DISPLAY.CFG`，不再调用旧的 PowerShell 注册表覆盖脚本（`apply/rollback_registry_overrides.ps1` 已移除）。
- **高刷显存恒频补丁**：对 V19 原版镜像（327,168 B，SHA256 `dfe7ed94…`）就地修改 12 字节
  （`PS[0]@0x2BB70`、`PS[3]@0x2BC33` → `59 1B 59 5B D6 06`，显存 7001）并重算
  `ROM[3]@0x4E1FF`；结果 SHA256 `3f9435842bc75e8aaa243b75a7258d61c7b392f77d865c9c9bddd2842aa83a7a`；
  幂等、可逆（Undo 逐字节还原原版）、篡改拒绝。一键卡片默认勾选“高刷闪屏修复（显存恒频）”。
- **电源保护**：安装前快照（`.pow` + `/q` + 睡眠 / ASPM / HiberbootEnabled / HibernateEnabled），
  随后切回安装前电源方案、ASPM=0、睡眠“从不”、`powercfg /h off`、关闭快速启动；回滚可还原。
- **三级校验**：`verify_all()` 返回 `status = pass | warn | fail`、逐项 `items{id,title,level,detail,fix}`、
  `counts`，默认写 `C:\ProgramData\40HXUnlock\oneclick\last-verify.json`，界面提供“导出 JSON”。
- **一键安装 / 修复 + 续跑 + 回滚**：全局互斥锁 `Global\40HXUnlockOneClick`、状态机
  `state.json`（`C:\ProgramData\40HXUnlock\oneclick\`）、登录任务 `40HX OneClick Resume`
  （AtLogOn + 25 秒，`--resume`）、`shutdown /r /t 15`、失败自动回滚（`rollback_all`）；
  CLI 新增 `--dry-run [B|A] [out]`（只读预演）与 `--resume [out]`。
- **两条驱动路线**：方案 A 为默认（2070 / 2060S 模式）：切 1F07（RTX 2070）/ 1F06（RTX 2060 SUPER），
  使用 NVIDIA 官方 621.40 / 621.47 驱动（静默 `setup.exe -s -noreboot`，必要时 `-s -clean -noreboot`）；
  方案 B 保留现有魔改驱动（1F0B）。**启动时若未找到驱动包**，会先弹窗让你选择运行模式（2070 / 2060S 模式 或
  原生 1F0B）；选 2070 / 2060S 模式后可选择**自动下载 NVIDIA 官方驱动**（实时显示下载速度 / 进度 / 剩余时间），
  也可手动放入系统“下载”文件夹、`C:\ProgramData\40HXUnlock\driver\` 或程序目录的 `drivers\`。
- 移除旧 `GEN3.CFG`（残留会被清理）；`config.json` 升至 `cfg_version: 4`（默认 2070 模式 / 方案 A，
  旧配置自动迁移；旧配置中的 `efi_builtin`（`v315` / `allinone` / `full`）迁移到 `v320`）。

**历史版本（v1.3.x）要点：**
v3.1.0 源码自动打 0001/0002/0003 补丁并构建**默认静默**的显示解锁 EFI、Windows 侧 PCIe Gen3 / 电源优化
（`RMPcieLinkSpeed=0x5`、`GEN3.CFG`/`REBAR.CFG`、关闭快速启动、高性能电源、关闭 PCIe ASPM）与备份还原；
v1.3.0 进一步合并 v3.1.5 版 EFI 能力（7-Gate + TPC +2 SM + DEVID 切换）、2070 / 2060 SUPER 模式、
1F0B/1F07/1F06 注册表自适应、Gen3 登录任务直写与自动重试、**启动风险提示弹窗**；
v1.3.1 恢复经典浅色扁平配色（蓝灰底 + 白色卡片 + 蓝色主按钮）；v1.3.2 精简启动弹窗底部提示段；
v1.3.3 新增 **v3.1.5 全功能静默版 EFI**（J5+J1 显示 + J5 交权 + TPC +2 SM + DEVID 2070/2060S + 静默）
并修复“一键执行”按钮被挤出窗口的问题；v1.3.4 内置 EFI 只保留本工具自己构建的三个（全功能 /
v3.1.0 静默 / v3.0.0 旧版，与 release 三个 .efi 相同），移除第三方整合包原版 EFI，并改为平实的注意事项表述；
v1.3.5 针对“`RMPcieLinkSpeed=0x5` 重启后失效”：写入全部匹配的 CMP 候选键（1F0B/1F07/1F06）、
安装 `40HX RMPcieLinkSpeed Guard` 登录守护任务（每次登录 5 秒后写回被重置的 0x5）、
Gen3 自动重试每轮先写回 0x5、`--gen3-report` 逐键检查与守护状态；
v1.3.6 识别“旧版官方安装器（只认 1F0B，切到 1F07/1F06 后 `-gen3` 报 No NVIDIA CMP 40HX found）”
并拦截不兼容的 Gen3 任务注册，只读报告新增已部署安装器与 `gen3_status.txt` 结果；
v1.3.7 直接内置官方 `40HXInstaller.exe` v3.1.5（SHA256 `78e9b034…`，支持 DEVID 切换），
安装器栏留空即自动部署并注册 Gen3 登录任务，开箱修复 Gen1 掉速；
v1.3.8 修复 `linkspeed_guard_install.ps1` 中 `$action` 局部变量与 `param()` 的
`[ValidateSet(...)][string]$Action` 同名冲突（PowerShell 不区分大小写），
该冲突会让“RMPcieLinkSpeed 登录守护”在赋值计划任务动作时直接抛
`MSFT_TaskExecAction 不是变量 Action 的有效值`，现已改用 `$taskAction`；
v1.3.9 修复本机 DSH 工作区给新打包 exe 继承 Low Mandatory Level 后，
非管理员双击时 PyInstaller 引导器在进入 Python 提权代码前无法在 `%TEMP%`
创建 `_MEI` 临时目录、报“无法创建临时文件夹”的问题：`build.py` 打完后对
dist/release 的最终 exe 执行 `icacls /setintegritylevel Medium`（仅校正成品标签，
不改工作区权限），并验证默认 `%TEMP%` 下非管理员 `--selftest` 可以正常启动。
v1.3.10 修复 `rollback_registry_overrides.ps1` 在 RTX 2070 模式下找不到目标导致回滚失败：
DEVID 切换后显示类键可能没有 `PNPDeviceID`/SUBSYS 字段，旧回滚只认描述/子系统会直接 throw；
现按 `Enum\PCI` 的实机 SUBSYS+Driver 反查实际绑定的显示类键（等同 `core._live_cmp_device_map`），
并用真实备份导入恢复；一键还原脚本也改为 Python 直接按 `last-apply.json` 精确回滚。
v1.3.11 把 `allinone` EFI 和“强制连接 J5”（`DevicesConnected=0x100`）改为**默认选择**：
首次启动（无 `config.json`）自动选中内置 v3.1.5 全功能静默版 EFI 并勾选强制连接 J5；
用户之前明确保存的 `force_j5=false`、`v310/v300` 或自定义 EFI 仍优先，不会被覆盖。
v1.3.15 把 Gen3 与“高性能电源计划”拆开：`DEFAULT_GEN3_IN_ONECLICK = True`（一键执行重新默认勾选
“同时应用 Gen3 优化”：写 RMPcieLinkSpeed=0x5 / GEN3.CFG / 关快速启动与 ASPM / Gen3 登录任务与守护），
新增独立复选框 `apply_power_plan`（`DEFAULT_POWER_PLAN = False`，默认不勾选，只控制是否切换高性能电源计划）；
`apply_gen3_environment(apply_power_plan=False)` 不改也不校验电源计划；⑥ 页新增“仅切换高性能电源计划”按钮与
`core.apply_power_plan_high_perf()`；`config.json` 增加 `cfg_version: 2`，旧配置（v1.3.14 及更早的
`gen3_in_oneclick:false`）首次读取时自动迁移为新默认（Gen3 勾选、电源计划不勾选），v2 配置后的显式选择仍保留。
v1.3.16 界面布局与交互重构（仅 `src/app.py`，保持控件名/主题常量/自检断言兼容）：
  - 顶部警告条精简为单行硬门槛（芯片型号 / 管理员 / UEFI 与 Secure Boot）+“风险说明”按钮，长风险说明只留在启动弹窗；
  - “环境检测”默认折叠为摘要条（管理员 / 固件 / 设备 / 异常计数 + 异常按钮“展开异常 N 项 ▾”+“重新检测”），
    异常项高亮边框；展开后显示 12 项网格；
  - 底部“运行日志”改为 `ttk.Panedwindow` 可拖拽分隔条，并新增“收起/展开”切换（记忆上次高度）；
  - 卡片标题只保留短标签，长解释移入折叠“详情”与 Tooltip；危险操作确认弹窗统一为“摘要 + 影响项列表”（`_confirm_impacts`）；
  - Tab 1 补丁 VBIOS 输出路径改为可编辑 `Entry`（浏览按钮 / 非法字符 / 目录 / 后缀 / 与原始 VBIOS 重名校验 / 自动保存），
    内置三个 EFI 快捷按钮增加选中态高亮，并同步显示版本 / DEVID 支持 / SHA256 校验状态；
  - Tab 2 第 ⑥ 块拆分为“⑥ 常用调优”（安装器、Gen3、电源计划、ReBAR、DEVID、恢复原生 1F0B）与
    可折叠“任务与维护”（自动重试安装 / 还原、只读检测、按备份还原）；旧“⑥ 页”编号文案同步修正；
  - Tab 3 显示验证新增结构化摘要格（设备 / 分辨率 / 刷新率 / 扫描行），下方保留完整输出；
  - 移除写死的 `wraplength`，改用 `<Configure>` 按容器宽度动态换行；统一按钮 hover/disabled/active 颜色令牌；
    按 Tab 记忆各自滚动位置，新增“↑ 回到顶部”按钮。
v1.3.17 新增“4 · 关于作者”页（`src/app.py` + `src/main.py` 自检）：
  - 作者卡片：sbaoor 的 GitHub 主页（`https://github.com/Sbaoor-fly`）、项目仓库、Releases 下载与 Issues 反馈按钮；
  - 项目链接：仓库 `Sbaoor-fly/40HX_Display_unlock`、Releases、Issues、Actions 流水线均为可点击链接（悬停加下划线），
    并附本地文档入口（使用说明 / 实验编年史 / 解锁原理）；
  - 引用项目与开源致谢：`cat3399/cmp40hx-display-unlock`（MIT）、`Cyridd/cmpunlocker`（MIT）链接与说明，
    上游许可文本按钮、官方 `40HXInstaller.exe` / EFI 镜像版权说明与社区整合包参考；
  - 声明与免责 + “去 GitHub 点 Star”按钮；顶部标题栏新增“关于作者”快捷按钮；
    `--gui-selftest` 增加作者页断言（`author_tab`、链接文本）。
v1.3.14 取消“同时应用 Gen3 与电源优化”的一键默认勾选：`DEFAULT_GEN3_IN_ONECLICK = False`，
新配置一键执行默认不再改高性能电源 / 快速启动 / PCIe ASPM / `GEN3.CFG`（也不顺带写 DEVID）；
需要时在卡片上手动勾选，或到 ⑥ 单独点“应用 Gen3 与电源优化”；旧配置显式 `gen3_in_oneclick:true` 仍保留。
v1.3.13 取消“强制连接 J5”的默认勾选：`DEFAULT_FORCE_J5 = False`，新配置默认不写
`DevicesConnected=0x100`（该值只对 J5 降级出图有用，会干扰 J1 原生 DP / 2070 模式输出）；
界面复选框文案改为“默认不勾选”，仅在 J5 DDC/EDID 读不到且 conn=0 无信号时手动勾选。
旧配置里显式保存的 `force_j5:true` 仍尊重用户原值。
v1.3.12 修复“开启 2070 / 2060 SUPER 模式（DEVID 切换）后不认卡”：
  - 根因：本机原厂驱动 `oem11.inf` 只声明 `PCI\VEN_10DE&DEV_1F0B`，不含 `1F07/1F06`；
    开启 DEVID 模式后 EFI 把设备改成 1F07，Windows 升级成“3D 视频控制器（错误 28）”，
    nvlddmkm 不启动，nvidia-smi / Gen3 任务全失败（Gen3 状态 FAILED: nvlddmkm not running）；
  - 环境检测新增 SetupAPI 设备节点状态（在位/已启动/问题码）与 NVIDIA 驱动 INF 扫描
    （`C:\Windows\INF\oem*.inf` / `nv*.inf` 是否声明 `DEV_1F07` / `DEV_1F06`）；
    出现“1F07/1F06 在位但未接管”时，界面芯片与摘要红字提示，并记录日志；
  - 开启 DEVID 的 4 个入口（一键执行 / 应用 Gen3 与电源优化 / 只开启 DEVID 模式 / 勾选确认）
    增加驱动预检：当前驱动不支持 1F07/1F06 时弹窗明确警告后果并要求确认（默认“否”）；
  - ⑥ 页新增“一键恢复原生 1F0B（关 DEVID + ReBAR）”按钮（`core.recover_native_mode()`）：
    只写 ESP 策略 `GEN3.CFG=1 / REBAR.CFG=0 / DEVID.CFG=0`，不写注册表、不依赖 nvlddmkm，
    重启后即恢复原生 1F0B 让原驱动重新接管；同时取消界面勾选并保存配置；
  - 自检新增 installed driver DEVID support probe 与环境检测新字段断言。

## 目录结构

```
CMP40HX-Tool/
├─ build.py                    一键重新打包（PyInstaller onefile → release/，内嵌 assets）
├─ build_reset.py              打包独立一键还原 exe（CMP40HX_Reset_All.exe）
├─ release/                    构建产物（不入库）
│   ├─ CMP40HX_DisplayUnlock_Tool.exe   主程序（单文件，内嵌 assets，约 18 MB）
│   ├─ 使用说明.txt             快速版使用说明（随 Release 发布）
│   └─ CHANGELOG.md            版本更新日志（来自仓库根 CHANGELOG.md）
├─ src/
│   ├─ main.py                 入口：GUI / --selftest / --gui-selftest / --gen3-report /
│   │                          --dry-run / --resume / --check-vbios / --patch-vbios
│   ├─ core.py                 非界面逻辑：v3.3.0 官方工具链调用、官方显示栈（V19 / DP++ / RTX 2070 软件 VBIOS）、恒频补丁、
│   │                          三级校验、一键流程 + 续跑 + 自动回滚、驱动包发现、环境检测
│   │                          （1F0B/1F07/1F06）、VBIOS 补丁（V19/V17/V16）、PCIe 暂停 / Gen2-only / 弹窗
│   ├─ app.py                  Tkinter 界面（浅色扁平主题 + 启动风险弹窗 + 3 个标签页 + “清除所有改动”按钮）
│   └─ reset_all.py            “清除所有改动”/ 一键还原共享实现（主界面按钮与独立 CMP40HX-Reset-All.py 共用）
└─ assets/
    ├─ 使用说明.txt             快速版使用说明（一页快速流程，随 exe 一起发布）
    ├─ icon.ico / icon.png      软件图标
    ├─ vendor/
    │   ├─ v330/                上游官方 v3.3.0 组件（来源与哈希见 README-来源.txt）
    │   │   ├─ 40HXInstaller.exe / 40HXCheck.exe / 40HXUninstaller.exe（官方 v3.3.0）
    │   │   ├─ efi/40HXUNLK-v3.3.0-full.efi（官方 FULL EFI，内置 HDA 音频 + NOLOG；默认部署）
    │   │   ├─ efi/40HXUNLK-v3.3.0-sm.efi（自编译 FULL EFI，SM 解锁可切换；仅关闭 SM 解锁时部署）
    │   │   ├─ v19/cmp40hx_v19.bin（V19 原版，SHA256 dfe7ed94…）
    │   │   ├─ display/patch_vbios.py · verify_display_state.py · LICENSE
    │   │   └─ README-upstream-v3.3.0.md · README-package-v3.3.0.md · HDA_AUDIO-* · FORK_CHANGES-* · EFI_RECOVERY-* · SHA256SUMS-*
    │   ├─ register_resume_task.ps1（40HX OneClick Resume 登录任务）
    │   ├─ register_gen3_task.ps1 / gen3_retry_*.ps1 / linkspeed_guard_*.ps1（旧版 Gen3 任务脚本，保留用于清理兼容）
    │   ├─ uefi_boot_helper.py
    │   ├─ cmpunlocker-*.patch   （源码构建参考补丁；cmpunlocker-v3.2.1-sm-toggle.patch 用于自编译 v3.3.0 SM 开关 EFI）
    │   ├─ README-来源.txt / LICENSE-upstream-cat3399.txt / LICENSE-upstream-cmpunlocker.txt
    └─ docs/                   上游 01–07 + v3.3.0 说明与修复指南（08/09）
```

## 界面功能

> 顶部标题栏（深色）：左侧为标题，右侧为设备徽标与“风险说明”（`btn_risk`）；“↑ 回到顶部”“关于作者”快捷按钮已于 v1.4.7 删除；
> 3 个标签页：**1 · 一键运行 / 2 · 验证与文档 / 3 · 关于作者**；
> 状态栏显示 `v1.6.8 · 上游 cat3399/cmp40hx-display-unlock + Cyridd/cmpunlocker (MIT) · 官方 v3.2.1 FULL EFI`。

1. **启动风险弹窗（每次启动）**：提示操作风险（注册表 / ESP / UEFI 启动项 / 电源与 PCIe 设置；
   需备份 ESP、准备核显/远程桌面/恢复 U 盘、关闭 Secure Boot）与接口点不亮原因（氧化锈死、积灰、
   接触不良、线材/转接头、EDID、睡眠 S3 等），点“我已知晓，继续”进入。
   - **启动模式选择（v1.4.7）**：风险弹窗关闭后，若没有可用的官方驱动包，弹出“选择本次运行模式”窗口
     （`_startup_mode_dialog`）：`2070 / 2060S 模式（方案 A）` / `保持原生 1F0B（方案 B）` / `稍后再说`。
     选方案 A 且仍无驱动包时，`messagebox.askyesno` 询问是否自动下载 NVIDIA 官方最新驱动（约 1.0 GB；下载前先查询官网最新版链接）；
     选“是”弹出下载窗口（`_start_driver_download`）：先显示“正在查询 NVIDIA 官方最新驱动链接…”→“已找到官方最新版：621.47 · 发布日期”，
     再显示进度条 + “已下载 xx / xx MB（xx%） · 速度 xx MB/s · 剩余 xx”，支持随时“取消下载”（清理 `.part`）；下载完成自动识别驱动包并写入日志。
2. **浅色扁平界面 + 环境检测（只读）**：管理员 / 固件 / Secure Boot / 设备 `1F0B` `1F07` `1F06`
   在位与驱动绑定 / 显示类键 / 电源与 ASPM / Gen3 登录任务等；`--gui-selftest` 校验控件与默认值。
3. **1 · 一键运行**：
   - 顶部为自动“一键安装 / 修复”卡片；其下以“手 动 安 装”分隔标题 + 浅黄提示条（`lbl_manual_sep`：
     “无特殊情况不需要手动安装”）与手动操作区（注册表覆盖 / 部署与启动项 / 常用调优）隔开；
     手动区卡片标题不再带 ④⑤⑥ 编号（v1.4.8）。
   - **▶ 一键安装 / 修复（社区整合 v3.2.0 流程 · 推荐）**卡片：
     - 勾选 **“高刷闪屏修复（显存恒频）”**（`stripe_fix`，默认开）、**“重启后自动续跑”**
       （`resume_after_reboot`，默认开）；新增可选 **“仅 Gen2（Gen2-only）”**（`pcie_gen2`，默认关）
       与 **“V19 启用 GSP（仅 1F07 / 1F06）”**（`display_gsp`，默认关）；
     - **2070 / 2060S 模式**（`devid_swap`）默认勾选；单选 **驱动路线**（`driver_route`）：**方案 A · 切官方驱动（2070 / 2060S）**（默认） /
       **方案 B · 保留现有魔改驱动（1F0B）**；方案 A 可填驱动安装包路径（“选择…”→`_pick_driver`），
       `lbl_driver` 实时提示：找到时“方案 A 驱动包已就绪：…”，找不到时黄色提示
       “方案 A 需要 NVIDIA 官方驱动安装包（Win10/11 64bit DCH WHQL，621.40 及以上）：启动时会询问是否自动下载，也可手动放入。”+ 路径；
     - 右侧按钮（从上到下）：`▶ 一键执行（含永久解锁）`、`清除所有改动`（`btn_clear_all`，调用 `reset_all.run_reset()`
       执行完整重置，等同独立 `CMP40HX_Reset_All.exe`；确认弹窗列出清除范围，完成后提示备份位置并需手动重启）、
       `回滚全部改动`、`卸载显卡驱动`（`btn_uninstall_driver`，v1.4.9 从手动区移到这里）；
     - 启动（风险弹窗关闭后）、勾选 2070 模式、选方案 A、一键执行时若缺驱动包都会弹窗提醒；确认弹窗列出 `oneclick_plan()` 全部步骤；
       完成后按 `needs_reboot` 询问是否 `shutdown /r /t 15` 重启（`state.resume_task_registered` 时由
       `40HX OneClick Resume` 自动续跑）；第一次重启不弹提示（用户刚在确认弹窗里确认重启）；重启后自动续跑/驱动安装与
       第 2 次重启用“请不要关闭电脑”动画步骤弹窗（v1.4.9 起；流动进度条 + 当前步骤，不显示百分比数字）。
   - 一键流程（`core.oneclick_run`，返回 `ok/route/needs_reboot/stage/deferred/installer/state/result/display_enabled`）：
     固定运行目录 `C:\ProgramData\40HXUnlock\install`（复制后本工具可移动/删除）→ 电源快照 →
     `40HXInstaller.exe -y -silent -lang zh` 部署官方 FULL EFI 并注册置顶 `40HX Unlock` →
     Gen3 目标：`-gen3-enable` + 写全部候选键 `RMPcieLinkSpeed=0x5` + Gen3 登录任务/自动重试/守护；
     Gen2 目标：`-gen2-enable` + 清 `RMPcieLinkSpeed` 键 + 登录任务/自动重试（`-gen2-only`，不装守护）→
     `-display-disable` 复位 → 方案 B `-nodevid-swap` + `-display-enable <V19>`（可选 `-display-enable-swap-gsp`）；
     方案 A `-devid-swap`，显示解锁延后到首次重启装好官方驱动后由续跑执行 `-display-enable-swap`
     （可选 `-display-enable-swap-gsp`）→ 恒频补丁（勾选时）→
     `REBAR.CFG=0`（清理旧 `GEN3.CFG`）→ 电源保护 → `40HX OneClick Resume` 任务 →
     重启前 `verify_all(pre_reboot=True)`；任一步失败自动 `rollback_all()`。
     v1.4.9 起第二阶段续跑（`_resume_driver`）自驱动安装开始即弹出动画步骤弹窗 **“请不要关闭电脑”**
     （进度条上方显示 4 步当前步骤，流动光带不显示数字；第 2 次重启时填满并保留 18 秒自动关闭）；
     `_resume_final` 校验完成后弹出 **安装结果弹窗** 逐项显示各部分是否修改成功，并在桌面保留
     `40HX安装日志-日期-时间.log`。
   - **预演（只读，命令行保留）**：界面不再提供预演按钮；命令行 `--dry-run` 与 `core.dry_run()` 仍保留：
     输出检查项（ok/warn/fail/skip）、将执行命令与计划，`wrote=False`；不写注册表 / ESP / 电源 / 任务，
     非管理员也可运行；等价于 `--dry-run B`。
   - **清除所有改动（等同 40HX Reset All）**：`reset_all.run_reset()` 先备份当前工具数据、显示类注册表、
     任务与 ESP 快照到 `reset-backups\reset-YYYYMMDD-HHMMSS\`，再还原显示配置 / Gen3 / 电源 / 快速启动 /
     ASPM / ESP 策略，清除 BootNext 与全部 40HX 启动项、还原 `bootx64.efi`、删除 ESP 上的 `\EFI\40HX` 等
     文件与 40HX 计划任务、旧驱动服务/文件、Run 启动项与工具数据目录；完成后写入 `reset-result.json` 并只读校验残留。
     失败时保留活动数据目录与完整备份、恢复界面日志；成功时关闭的界面日志不会被重新创建，关闭程序也不会写回 `config.json`。
   - **注册表覆盖（官方显示配置 -display-enable）**：说明 16 个 RM 键、`CMP40HXDisplayBackupV1`
     备份、冲突键清理与恒频补丁；写入由官方 `-display-enable`（可选 `-display-enable-swap-gsp`）完成，
     取消勾选恒频则写后 `undo_stripe_fix()`；可在“原始 VBIOS（可选）”指定原始 ROM / 整卡 dump
     （`vbios_dump`，`_refresh_vbios_dump_hint` 显示识别结果：V19 / 原厂 ROM 变体 / 未知）。
   - **部署与启动项（官方 v3.2.1 FULL EFI）**：部署到 `\EFI\40HX\40HXUNLK.EFI` 与
     `\EFI\Boot\bootx64.efi`（备份 `.40hx.bak`）；仍提供仅部署、一次性试跑、设为日常、取消、查看启动项。
   - **常用调优 / 任务与维护**：内置安装器 v3.2.1（`bundled_installer_path()`，可自定义覆盖）、
     应用/还原 Gen3 与电源（可选仅 Gen2）、仅切高性能电源计划、ReBAR、DEVID 开关、恢复原生 1F0B
     （`-nodevid-swap` + `DEVID.CFG=0`）、Gen3 自动重试安装/还原（按任务目标 Gen2/Gen3）、只读检测
     （`gen3_report`）、按备份还原；维护区新增 **“仅 Gen2 请求”**（`-gen2-only -silent`）、
     **“手动 Gen3”**（`-gen3 -silent`）、**“清除 PCIe 暂停”**（列出 `pcie_pauses()` 后逐个 `resume_pcie(bdf)`，
     等价 `-pcie-resume`，需先彻底断开显卡电源）。
   - **回滚全部改动**（`rollback_all`）：`-display-disable`（含 Undo 恒频补丁）→ `-nodevid-swap` →
     `40HXUninstaller.exe -y -silent`（或删除已部署 EFI 并恢复 `bootx64.efi.40hx.bak`）→
     还原电源快照 → 清理自建任务与 `REBAR.CFG` / `DEVID.CFG` / `DISPLAY.CFG` 残留（返回 `ok/notes/errors`）。
4. **2 · 验证与文档**：
   - **显示状态验证 · 三级校验**：先 `verify_all(route=None)`（只读）再 `verify_display_state.py`；
     条目覆盖 `pkg_core`（内置文件哈希）/ `runtime_copy` / `esp` / `efi_deployed` / `efi_backup` /
     `cfg_devid` / `cfg_rebar` / `cfg_display` / `boot_entry` / `task_gen3` / `efi_log` / `device_live` /
     `compute` / `pcie` / `display` / `registry_link` / `display_registry` / `rebar` / `power` /
     `pending_reboot` / `pcie_pauses` / `pcie_pause`；标签按 `status` 显示“✔ 校验通过 / ▲ 有提醒项 / ✘ 校验未通过”与计数；
     默认保存 `last-verify.json`，点“导出 JSON”（`btn_export_verify`）另存任意路径（`verify_save_json`）；
   - 文档卡片：`使用说明.txt`、上游 `01–07`、`08-上游v3.3.0-修复指南.md`、`09-上游v3.3.0-说明.md`。
5. **3 · 关于作者**：作者 sbaoor 的 GitHub / 项目仓库 / Releases / Issues / Actions 链接，引用项目
   致谢（cat3399、Cyridd、官方 v3.2.1 组件与社区整合包），展望与免责声明。

## 杀毒软件误报（Defender）

内置 `40HXInstaller.exe`（上游 7d56b33 自编译，SHA256 `af22461eeab115ee0182f4ae9c3efc43cc849b63d8f71e5b0c3322c0d4d468cc`；旧官方 v3.2.1 为 `ce027cf04153b1026930a8f3a6b84af4845220919a1d4210e725c2cb2904bdf9`）
可能被 Windows Defender 的机器学习启发式误报为 `Trojan:Script/Wacatac.B!ml` 并隔离，表现为：
- 单文件 exe 启动时把内嵌组件解压到 `%TEMP%\_MEI*\assets\vendor\v321\40HXInstaller.exe`，被拦截 / 隔离；
  杀软开启时可能启动报错，或运行中提示组件缺失。
- 启动前完整性检查（`startup_integrity_gate`）会校验 5 个组件 + `verify_display_state.py`，
  被隔离 / 解压残缺时弹窗“启动失败”并列出缺失文件与处理步骤，不再直接静默报错。
- 说明：v1.4.5 曾短暂改为外置 `assets/` + zip 分发，v1.4.6 起按用户要求恢复单文件 exe。

处理方式：
1. 暂时关闭杀毒软件，或把以下目录加入 Defender 排除项：程序所在目录、`C:\ProgramData\40HXUnlock`、
   `C:\ProgramData\CMP40HX-Unlock`（管理员命令行：`Add-MpPreference -ExclusionPath "<目录>"`）；
2. 若已被隔离：Windows 安全中心 → 病毒和威胁防护 → 保护历史记录 → 还原 / 允许在设备上运行，然后重新运行 exe；
3. 仍失败时重新下载 release 的单文件 exe 并核对 `SHA256SUMS.txt`；
4. 向微软提交误报：<https://www.microsoft.com/en-us/wdsi/filesubmission>（附文件与 SHA256），
   并建议同时反馈上游 `Cyridd/cmpunlocker`。
本工具不会修改 / 加壳上游二进制（会破坏 SHA256 校验），也不修改杀毒软件设置。

## 构建

要求：Windows x64，Python 3.10+（带 tkinter，建议 3.14），已安装 PyInstaller。

```bat
python build.py
```

等价命令（`--add-data` 把 assets 内嵌进单文件 exe，启动时自动解压到临时目录）：

```bat
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name CMP40HX_DisplayUnlock_Tool ^
  --icon "<绝对路径>\assets\icon.ico" ^
  --add-data "<绝对路径>\assets;assets" ^
  --hidden-import ctypes.wintypes ^
  --distpath dist --workpath build\work --specpath build ^
  src\main.py
```

`--hidden-import ctypes.wintypes` 必须保留（vendor 脚本是运行时动态导入的）。

`build.py` 完成后会：复制 exe 到 `release/`（设为 Medium 完整性级别）→ 复制 `使用说明.txt` 与
`CHANGELOG.md`（同时清理旧版遗留的 `release/assets/` 与旧 zip）。**单个 exe 即可运行**，
分发时不需要附带任何其他文件。

### 独立还原 exe（CMP40HX_Reset_All.exe）

在工具目录执行：

```bat
python build_reset.py
```

会把工作区根目录的 `CMP40HX-Reset-All.py`、`core` 与整个 `assets`（含 `assets/vendor` 脚本）
打成独立 console exe `CMP40HX_Reset_All.exe` 放到工作区根目录；不需要目标机另装 Python。
普通双击由 exe 自身用 `ShellExecuteW(..., "runas", ...)` 请求管理员权限，结束停在
“按回车键退出”；`--dry-run` / `--help` 不提权，`--no-pause` 可不等待。
冻结时 `ROOT=exe 所在目录`，备份在其旁 `reset-backups\`；`core.resource_path` 从
`_MEIPASS/assets` 读内嵌 vendor。构建脚本同样会对产物执行
`icacls <exe> /setintegritylevel Medium`，避免本机 DSH 工作区 Low 标签导致 PyInstaller
启动时无法在 `%TEMP%` 解包。验证：`CMP40HX_Reset_All.exe --dry-run` 返回 0 且
`打包资源: vendor assets OK; uefi_boot_helper import OK`。

## 自检

```bat
python src\main.py --selftest                       :: 核心逻辑（非破坏性）
python src\main.py --gui-selftest 2 gui.txt 0       :: 构建界面并停留 2 秒，写 gui.txt
release\CMP40HX_DisplayUnlock_Tool.exe --selftest st.txt       :: 打包后自检
release\CMP40HX_DisplayUnlock_Tool.exe --gui-selftest 3 st.txt :: 打包后界面自检
```

`--gui-selftest <秒> <输出文件> [标签页索引0-3]`。

自检项（共 30 项，v1.5.0 新增 `t_dpplus`，v1.6.0 新增 `t_audio_chain`）：`t_assets`（v321 共 22 个资产 + 旧 efis/旧安装器/旧脚本不存在断言）、
`t_efi_validation`（v3.2.1 FULL 官方特征、兼容 v3.2.0、拒绝 ZERO/ARM64/非 EFI）、`t_installer_kind`
（v3.2.1 新参数 / v3.2.0 / v3.1.5 / v3.1.0 / legacy 识别与内置安装器哈希）、`t_stripe_fix`（恒频补丁
SHA `3f943584…`、幂等、Undo 逐字节还原、篡改拒绝）、`t_dry_run_plan`（B/A 计划与命令、`_norm_opts`、
`wrote=False`）、`t_verify_schema`（三级校验 schema / items / lines / counts）、`t_default_choices`
（默认 v321 / 恒频 / 续跑 / 2070 模式方案 A；顶栏无 `btn_top` / `btn_header_author`）、`t_startup_integrity`
（内嵌 6 组件 + 验证脚本 ok）、`t_resource_path_embedded`（冻结后只读 `_MEIPASS`，exe 同级旧 `assets/`
不被读取，缺失文件也不回退外部）、`t_driver_lookup`（官方最新驱动接口解析：选 621.47、忽略非官方域名、us/intl/cn 镜像、
失败回退内置镜像、环境变量禁用开关）、`t_driver_download`（本地 HTTP 模拟驱动包：镜像列表 / 进度与速度回调 /
复用 / 取消清理 `.part` / 全失败报错）、`t_driver_download_dir`（下载目录为系统“下载”文件夹；Downloads
只认 ≥621.40 的 DCH WHQL 官方包、忽略其它版本；复用逻辑）、`t_v321_features`（V19 0.04 变体映射、GSP profile、Gen2-only
计划与命令、`PCIE_SLOT_RE` / `pcie_pauses` / `resume_pcie`、`_gen3_target_met`、`popup_notice` /
`_NoticePopup` 与“请不要关闭电脑”文案、app 新选项与按钮）、`t_sm_toggle`（自编译 SM EFI 校验与标记、
`SM.CFG` 解析、34/36 SM 计划与 dry-run 项、驱动残留清理、Gen3 常驻重试脚本与 `-efi` 注入、app 选项接线）、
`t_clear_all`（`reset_all` 模块函数 / `run_reset` 参数 / `TASK_NAMES`、界面无预演按钮且 `btn_clear_all` 与
`_do_clear_all` / `_suppress_cfg_save` / `include_self=False` 接线、根目录脚本与 `reset_all` 共用实现）、
`t_driver_uninstall_progress`（中英文 `pnputil /enum-drivers` 解析与 NVIDIA 驱动包筛选、`uninstall_nvidia_driver`
入口与 NVIDIA 服务常量、`_NoticePopup` 动画步骤/文本/延时关闭、结果清单 `result_report_rows` / `popup_result_report`、
桌面安装日志写入与结束、第一次重启无提示框、第二次重启动画步骤弹窗、标签页“一键运行”、
`btn_uninstall_driver` 移到右侧并与 `btn_clear_all` 同列）、`t_dpplus`（J1 DP++：`DPPLUS_BY_V19` 生成 0.06 DP++ 镜像
`8664544f…`、恒频版 `45b1069f…` 与撤销、8 种 `display_action_for` 组合、方案 A/B/GSP 计划与命令、自定义 DP++ 镜像门槛、
内置安装器 `has_dpplus`、结果分组 `display_dpplus` 与界面断言）、`t_audio_chain`（v1.6.1 音频合并 EFI：旧版 `40HX HDA` 启动项清理、`AUDIO.CFG` 解析、音频版 EFI 标记 / 模式解析、`HDAEXP.TXT` 新旧结果解析、选项 / 计划 / 命令 / 预演 / 结果分组 `audio_result` / `cfg_audio`、`verify_all(audio_unlock=True)` 预检跳过项、源码与界面断言）。

只读检查 / 命令行打补丁（同样支持 NVGI(IFR) 整卡转储自动提取）：

```bat
CMP40HX_DisplayUnlock_Tool.exe --check-vbios "D:\path\TU106(40hx).rom" check.txt
CMP40HX_DisplayUnlock_Tool.exe --patch-vbios "D:\path\TU106(40hx).rom" "D:\path\out_V19.bin" patch.txt
CMP40HX_DisplayUnlock_Tool.exe --patch-vbios "D:\path\TU106(40hx).rom" "D:\path\out_V17.bin" patch.txt --profile v17
```

`--profile v19|v17|v16` 默认 `v19`；`--pure-dvid` 等价 `--profile v16`（兼容旧脚本）。

只读检测 Windows 侧 PCIe Gen3 / 电源 / 模式环境（含 ESP 策略文件）：

```bat
CMP40HX_DisplayUnlock_Tool.exe --gen3-report gen3.txt
```

一键流程预演（只读，不写任何文件 / 注册表 / ESP / 任务）：

```bat
CMP40HX_DisplayUnlock_Tool.exe --dry-run B dry-b.txt
CMP40HX_DisplayUnlock_Tool.exe --dry-run A dry-a.txt
:: 输出检查项（ok / warn / fail / skip）、将执行的命令与计划，结果中 wrote=False
```

续跑（一般由 `40HX OneClick Resume` 登录任务调用，也可手动执行）：

```bat
CMP40HX_DisplayUnlock_Tool.exe --resume resume.txt
```

## 与上游 v3.2.1 / 社区整合包 40HX-oneclick-v3.2.0-v3 的关系

- **上游官方 v3.2.1 工具链**：`40HXInstaller.exe`（`-y -silent -lang zh` 部署 FULL EFI 并注册
  `40HX Unlock`；`-gen3-enable` / `-gen3` / `-gen3-delay-ms` / `-gen3-status` / `-gen2-only` / `-gen2-enable`；
  `-devid-swap` / `-nodevid-swap`；`-display-enable` / `-display-enable-swap <V19>` /
  `-display-enable-swap-gsp <rom|v19>` / `-display-disable` / `-display-status`；`-rebar`；
  `-pcie-resume <bdf>`）、`40HXCheck.exe -json`（含 `pcie.logon_target_gen`）、`40HXUninstaller.exe -y -silent`，
  以及官方 FULL EFI `40HXUNLK-v3.2.1-full.efi`（513,024 B，`627fa2c0…`）、V19 原版 VBIOS（327,168 B，`dfe7ed94…`）、
  `patch_vbios.py`、`generate_v19.py`、`verify_display_state.py`，全部内置于 `assets/vendor/v321/`；
  `assets/vendor/v320/` 保留旧版组件作兼容。来源与哈希见 `assets/vendor/README-来源.txt`。
- **与整合包 `40HX-oneclick-v3.2.0-v3` 的关系**：吸收其流程编排（A/B 驱动路线、重启后自动续跑、
  电源保护、失败自动回滚、三级校验、全局互斥锁）与高刷恒频补丁（V19 12 字节 + ROM[3] 校验和，
  `3f943584…`）；不包含整合包中的 NVIDIA / ASUS 专有驱动二进制，驱动安装包需用户自行提供。
- **相对 v1.3.x 的取舍**：移除自编译 EFI（v3.1.5 / v3.1.0 / v3.0.0）、PowerShell 注册表覆盖脚本
  （`apply/rollback_registry_overrides.ps1`）、旧 `40HXInstaller-v3.1.5.exe`、旧顶层
  `patch_vbios.py` / `verify_display_state.py` 副本；对应能力改由官方 v3.2.0 安装器与
  `assets/vendor/v320/display/` 提供。旧 `GEN3.CFG` 废弃，部署/回滚时会清理残留。
- **保留的本地脚本**：`uefi_boot_helper.py`（启动项兼容/清理）、`register_gen3_task.ps1` /
  `gen3_retry_*.ps1` / `linkspeed_guard_*.ps1`、`register_resume_task.ps1`（v1.4.0 新增）。

## 重要说明

- 本工具**不包含**任何 NVIDIA / ASUS 专有驱动文件；内置的官方 v3.2.1 组件（安装器 / 检查器 / 卸载器 /
  FULL EFI / V19 镜像 / 显示工具）版权归原作者所有，仅用于一键流程。来源清单与 SHA256 见
  `assets/vendor/README-来源.txt`。
- **驱动自动下载**：方案 A 需要 NVIDIA 官方驱动安装包（Win10/11 64bit DCH WHQL，621.40 及以上）。启动时可选自动下载
  （v1.4.7 起；v1.4.9 起**先查 NVIDIA 官网最新版链接**，再按 美国站 / 国际站 / 国内镜像 尝试，自动校验大小与 `MZ` 头），
  下载保存到**系统“下载”文件夹**；
  也可手动放到系统“下载”文件夹、`C:\ProgramData\40HXUnlock\driver\`（或程序目录的 `drivers\`），再点“选择…”或直接执行。
- 部署目标：`\EFI\40HX\40HXUNLK.EFI` 与 `\EFI\Boot\bootx64.efi`（原文件备份
  `bootx64.efi.40hx.bak`），UEFI 启动项名称 `40HX Unlock`；旧版自建 EFI 启动项
  （`40HX Display Unlock Test`）会在安装 / 回滚时清理。
- 数据目录：`C:\ProgramData\40HXUnlock\`（`install\` 固定运行目录、`driver\` 驱动包、
  `oneclick\` 的 `state.json` / `result.txt` / `last-verify.json`）；
  用户备份与日志在 `%LOCALAPPDATA%\CMP40HX-Unlock\`（`logs\`、`backups\`、`config.json`）；
  ESP 策略文件为 `\EFI\40HX\DISPLAY.CFG` / `REBAR.CFG` / `DEVID.CFG`（官方写入/读取）。
- 自检覆盖：`t_assets`、`t_efi_validation`、`t_installer_kind`、`t_stripe_fix`、`t_dry_run_plan`、
  `t_verify_schema`、`t_default_choices`、`t_v321_features`、`t_sm_toggle`、`t_clear_all` 与 GUI 自检
  （新选项、清除所有改动按钮、导出 JSON 按钮、默认 v321）；
  真实写入流程（管理员 / ESP / 重启 / 驱动安装）仍需在实机验证。
- 真机实测记录（2026-12-24，v1.3.x）：7-Gate 自编译 EFI 解锁成功；J5 DDC/EDID 读不到时需强制连接
  J5 才出图（1024×768 匿名屏），v1.3.13 起默认不勾选。v1.4.0 改用官方 FULL EFI + `-display-enable`
  后的出图与高刷结果待实机确认。
- 底层脚本版权与许可见 `assets/vendor/LICENSE-upstream-cat3399.txt` 与
  `assets/vendor/README-来源.txt`；风险与注意事项见 `assets/使用说明.txt`。

## 变更记录（历史版本）

- **v1.2.0（2026-12-25）对比 40HX-Silent-Boot-v3.1.0 吸收改进**：
  - 源码构建支持上游 v3.1.0：内置社区包 `0001` 资产暂存 / `0002` silent-console / `0003`
    新版 7-Gate+J5 交权三补丁，识别已打补丁的源码（幂等）并生成临时脚本以
    `--features unlock,silent-console` 构建默认静默 EFI；v3.0.0 路径保持兼容；
  - 自编译 v3.1.0 静默显示 EFI 已随 `release/` 提供：469,504 字节，
    SHA256 `9001e272ed6527b245bb00f7ab9f6eab06a060c3265d4b2333080e11b2ee784f`，含
    `CMPUNLOCKER-GEN3/REBAR: POLICY file=` 探测标记与 J5 交权常量；
  - 新增 ⑥ PCIe Gen3 与电源优化卡片：`RMPcieLinkSpeed=0x5`、`HiberbootEnabled=0`、高性能电源、
    PCIe ASPM 交流/直流=0、ESP `\EFI\40HX\GEN3.CFG=1` / `REBAR.CFG=0/1`，全部回读校验；
    首次修改前保存 `backups\gen3-env-*.json` 并支持还原（“回滚全部改动”亦调用）；
    可选指定官方 `40HXInstaller.exe` → 复制到 `C:\ProgramData\CMP40HX-Unlock\Agent` 并
    `-task -y` 注册/修复 SYSTEM 登录任务 `40HX PCIe Gen3 Bring-up`（回读指向与参数）；
  - 一键执行默认追加 Gen3/电源步骤（卡片复选框可取消）；Gen3 失败只在弹窗/标签/日志中单独
    说明，不把显示解锁判为失败；
  - 环境检测扩为 12 格（新增 RMPcieLinkSpeed / 电源计划 / PCIe ASPM / Gen3 登录任务，后者后台
    查询 PowerShell Get-ScheduledTask 不卡界面）；EFI 校验新增 PE32+/x86-64/Subsystem=10 与策略
    读取标记检测，并新增单实例互斥量与 `--gen3-report` 只读报告命令；
  - 自检新增 GEN3/REBAR/ASPM/计划任务解析、PE 校验与 Gen3 只读报告冒烟项；GUI 自检输出新增
    `gen3_in_oneclick` / `gen3_button` / `rebar_default` 并纳入 `GUI_OK` 条件。
- **v1.1.2（2026-12-25）一键执行加入“永久解锁”**：
  - `⚡ 一键执行（含永久解锁）` 第④步默认调用 `--install-daily` 写 `BootOrder`（解锁项置第一，
    每次开机自动解锁），不再写一次性 `BootNext`，解决“一键执行后重启一次就不亮”的默认路径；
  - 一键卡片新增“永久解锁（设为日常自动解锁）”复选框（默认勾选，写入 `config.json` 的
    `persist_unlock`；旧配置无此键时按默认开启）；取消勾选则退回一次性 `BootNext` 并保留
    原来的黑屏警告；
  - 确认框、完成弹窗、日志/标签、`使用说明.txt`（步骤 4/5/7、按钮速查、Q9/Q13、一页版流程）
    与 `README.md` 同步；GUI 自检新增 `persist_unlock` / `oneclick_button` 输出并校验。
- **v1.1.1（2026-12-25）“重启一次后不亮”排查与修复**：
  1) 根因一（最常见）：解锁是**易失性**的，`一键执行` 只写一次性 `BootNext`，只对紧接着的
     那一次重启有效；出图后若未点“设为日常自动解锁”就再次重启，固件不再运行解锁 EFI，
     画面必然再次变黑。已在一次性重启弹窗、使用说明步骤 5/7/Q13 中加红字警告，并将按钮
     改为“设为日常自动解锁（必须，防重启黑屏）”。
  2) 根因二（工具缺陷）：旧版 `--install-daily` 在把解锁项放到 `BootOrder` 第一位后**还写了
     一次性 `BootNext`**。上游 Boot 40 已记录部分主板固件会在 `BootNext` 链式启动后把
     `Windows Boot Manager` 重置回 `BootOrder` 第一 → 装了日常项仍会出现第二次重启黑屏。
     现 `--install-daily` 只写 `BootOrder`（并清掉指向本槽位的残留 `BootNext`、回读校验），
     不再触发该重置；若主板仍重置，按 Q13/步骤 7 进 BIOS Setup 将 “40HX Display Unlock
     Test” 设为 Boot Option #1。
  3) 排查路径（Q13）：核对是否做过日常解锁 → 看 `BootOrder` 第一项 → 看 ESP
     `\EFI\40HX\LOGS\L*.LOG` 是否有本次开机新日志与 `UNLOCKED`/`RESULT Ok(())` → 排除
     Secure Boot 被开回、快速启动、4K@120/144 WIP 模式。
- 上游 2026-12-24 更新（`4312b98`）：`V19` 补齐矿卡被阉割的 DP `BIT 'd'` 后，J1 原生 DP 1.4a
  在作者卡上已点亮（Windows 4K60 / 4K95Hz；Linux nouveau 4×HBR3 彩条）；4K120/144Hz 仍需
  DSC 且超过 1080 MHz DISPCLK，上游标注 WIP。矿卡 J1 的关键前提是清理座子 Pin 15(AUX+)/
  Pin 17(AUX-) 氧化。本机（当前这张卡）尚未实测 J1 DP，建议清理氧化后用 V19 验证。
- **v1.3.11（2026-12-25）默认选 allinone EFI + 默认勾选强制连接 J5**：
  - `app.DEFAULT_EFI_BUILTIN = "allinone"`、`app.DEFAULT_FORCE_J5 = True`；
    App 初始化在读取 `config.json` 前先装入 allinone 内置 EFI（SHA256 校验通过）并勾选 J5；
  - 没有 `config.json` / 旧配置没记录这两项 → 用新默认值；配置里显式保存的
    `force_j5:false` 或其它 EFI 选择仍优先；
  - ④ 页复选框说明、README / 使用说明同步改为“默认勾选”；J1 原生 DP 路线仍提示手动取消勾选；
  - `--selftest` 新增 `default choices (allinone EFI + force J5)`（共 15 项）；
    `--gui-selftest` 报告新增 `force_j5` / `efi_builtin`，用全新 `LOCALAPPDATA` 验证默认选中；
    重新打包并保留 Medium 完整性标签。
- **v1.3.10（2026-12-25）修复注册表回滚在 RTX 2070 模式下找不到目标**：
  - 真机现象：`一键还原所有设定.cmd` 在 `rollback_registry_overrides.ps1` 退出码 1，
    日志 `No display class key matching CMP 40HX ... found`；此时显示类键
    `0004` 已变为 `MatchingDeviceId=pci\ven_10de&dev_1f07`、`DriverDesc=NVIDIA GeForce RTX 2070`，
    且 `PNPDeviceID` 为空。厂商回滚脚本只按 `SUBSYS_88041043` / `CMP 40HX` 识别，漏掉当前键，
    因而没有删除任何实验值就 throw，连带跳过随后的写前备份 `reg import`。
  - `rollback_registry_overrides.ps1` 新增实机索引发现：枚举
    `HKLM\SYSTEM\CurrentControlSet\Enum\PCI` 的 `VEN_10DE&DEV_1F0B/1F07/1F06`（非 1F0B 需
    `SUBSYS_88041043`），沿实例的 `Driver` 指针解析 `{4d36e968-...}\0004` 显示类键并加入回滚目标；
    与 `core._live_cmp_device_map` 的 live 判据一致，不误伤真正的 RTX 2070。
  - `CMP40HX-Reset-All.py` 的注册表回滚改为 Python 直接按 `last-apply.json` 的
    `indices`/`.reg` 批次删除 22 个实验值、设 `AdapterType=1/EnableMsHybrid=1` 基线并 `reg import`
    写前备份，不再依赖厂商 PowerShell 的 strict 匹配；失败日志保留、数据目录不删，可原样重跑。
  - v1.3.10 源码自检与打包 exe `--selftest` 14 项 PASS；回滚 PowerScript AST 0 错误；
    具体重置后状态以用户管理员实跑的 `reset-result.json` 为准。
- **v1.3.9（2026-12-25）修复新打包 exe 非管理员启动时报“无法创建临时文件夹”**：
  - 根因不在 v1.3.8 的 PowerShell 修复：本机 DSH 把桌面工作区标记为 Low Mandatory Level；
    v1.3.8 重新打包生成的 `release\CMP40HX_DisplayUnlock_Tool.exe` 继承了 Low 标签。
    低完整性进程的 PyInstaller 单文件引导器不能在 Medium 的 `%TEMP%` 创建 `_MEI*`
    解压目录，直接退出（`Could not create temporary directory!`），根本进不到 Python 的
    `_maybe_elevate()`；
  - `build.py` 新增 `restore_medium_integrity()`：在复制到 release 后对 dist/release 的
    交付 exe 执行 `icacls <exe> /setintegritylevel Medium`。只校正成品文件标签，不修改
    工作区 ACL，不修改系统服务或计划任务；
  - 实测：同一 workspace 内 exe 设置 Medium 后，非管理员在默认 `%TEMP%` 下
    `--selftest` 从 `rc=-1 / Could not create temporary directory!` 变为 `rc=0 / SELFTEST RESULT: PASS`；
    控制组位于工作区外（继承正常 Medium 标签）的副本直接通过；
  - 验证记录见 [复核报告](../PCIe链路1.1根因与修复.md) 文末；v1.3.9 打包 exe 的
    SHA256 以交付时实际值为准（详见报告）。
- **v1.3.8（2026-12-25）修复 RMPcieLinkSpeed 登录守护注册失败**：
  - 真机日志：13:31 / 13:44 两次“应用 Gen3 与电源优化”均显示 `Gen3/电源优化已应用并回读通过`，
    但随后 `linkspeed_guard_install.ps1:21` 报 `无法验证此变量，因为值 MSFT_TaskExecAction 不是变量 Action 的有效值`，
    `40HX RMPcieLinkSpeed Guard` 未注册；
  - 根因：脚本同时声明了 `[ValidateSet('Install','Remove')][string]$Action` 和使用
    `$action = New-ScheduledTaskAction ...`。PowerShell 变量名不区分大小写，给带 ValidateSet
    约束的参数字变量赋 CIM 对象必然失败，还没执行到 `Register-ScheduledTask`；
  - 修复：局部变量改为 `$taskAction`，传给 `Register-ScheduledTask -Action $taskAction`；
  - 自检新增 `PowerShell task-action variable scope`，静态拦截计划任务脚本中参数与局部变量同名，
    并重新打包。Gen3 登录任务本身由 `register_gen3_task.ps1` 注册，13:33 重启后已在 13:34:36
    显示 `SUCCESS: 1/1 CMP 40HX GPU(s) trained to PCIe Gen3 (8.0 GT/s)`；守护只负责在登录后
    把被重置的 `RMPcieLinkSpeed=5` 写回，注册失败不等于 Gen3 重训失败。
- **v1.3.7（2026-12-25）内置官方 40HXInstaller.exe v3.1.5，开箱自动注册 Gen3 登录任务**：
  - 新增 `assets/vendor/40HXInstaller-v3.1.5.exe`（7,675,392 B，SHA256
    `78e9b034c134d99f434c4f802e3ff82f6e76d6a451a4985995ce90ac52fe6295`，`-gen3-enable/-devid-swap/DEVID.CFG`，
    可识别 1F0B/1F07/1F06），随 PyInstaller `--add-data assets;assets` 打包进 exe；
  - `core.BUNDLED_INSTALLERS` + `bundled_installer_path()`（校验大小/SHA256/版本/`devid_aware`）+
    `bundled_installer_info()`；`register_gen3_task(installer_exe=None)`、`apply_gen3_environment()`
    与 `_deploy_agent_installer(None)` 在未指定时自动使用内置 v3.1.5 安装器，`install_gen3_retry()`
    在固定组件缺失时先部署内置版；
  - `gen3_report()` 新增 `bundled_installer` 字段；已部署安装器缺失或不兼容时在 issue 中提示
    “工具已内置 v3.1.5，重新应用即可覆盖”；`--gen3-report` 输出 `bundled_inst` 行；
  - `app.py`：⑥ 页安装器栏改为“留空 = 内置 v3.1.5”，默认绿色显示内置版大小/SHA256/版本；
    确认框与日志显示“内置 v3.1.5（SHA256 校验通过）”；旧配置里已不存在的安装器路径启动时忽略；
  - 自检 `t_assets`（19 个 vendor 文件 + 内置安装器哈希）、`t_installer_kind`（内置 v3.1.5 大小/SHA256/
    `devid_aware`）、`t_gen3_report_smoke`（`bundled_installer`）与 GUI 自检 `bundled_installer_ok`
    全部通过；`使用说明.txt`/README 同步至 v1.3.7。
- **v1.3.6（2026-12-25）拦截不兼容的旧版 Gen3 安装器 + 只读报告新增部署安装器/重训结果**：
  - 根因（2026-12-25 真机排查）：显卡 EFI 已切到 `1F07`（RTX 2070 模式，官方驱动 621.47，
    Gen3 能力 `max=Gen3 / genInfo cap=Gen3 / speedChangesDisabled=false`），但
    `C:\ProgramData\CMP40HX-Unlock\Agent\40HXInstaller.exe` 是旧版（7,595,520 B，文件版本 3.0.0.0，
    SHA256 `7c1d00e040a3ac7a549aeac75ea3316fd245de26c4e514a93b2bee032453960c`，只有 `-gen3-enable`
    无 `-devid-swap`），其源码只匹配 `10DE:1F0B`，对 1F07 报
    `No NVIDIA CMP 40HX found via nvlddmkm RM escapes`，从未调用 `SET_PCIE_SPEED`；
    且 `40HX PCIe Gen3 Bring-up` 登录任务未注册，重启后无任何重训 → 链路停在 Gen1
    （CUDA H2D/D2H 3.3 GB/s）。`RMPcieLinkSpeed=5` 只保留能力，不能自行开 Gen3；
    非管理员调用 RM 返回 `0x1B`（INSUFFICIENT_PERMISSIONS），修复须管理员身份。
  - `detect_installer_kind()` 新增 `has_gen3_enable / has_devid_swap / devid_cfg / devid_aware` 字段与
    `legacy` 类型（有 `-gen3-enable` 但无 `-devid-swap`）；`INSTALLER_LEGACY_NOTE` 说明；
  - 新增 `installer_devid_problem(kind, live_dev)`：当前显卡为 `1f07/1f06` 且安装器不 `devid_aware`
    （v3.1.0 / legacy / unknown）时返回不兼容原因；`register_gen3_task()` 对该情况直接抛错拒绝注册，
    在 1F0B 上遇到非 DEVID 安装器仅警告（即使 `DEVID.CFG=enabled` 也会在报告里列为问题）；
  - 新增 `deployed_installer_info()`（任务实际指向的 exe 或 `Agent\40HXInstaller.exe`，含路径）与
    `read_gen3_status()`（解析 `C:\ProgramData\40HXUnlock\gen3_status.txt`：success/failed/empty/other）；
    `gen3_report()` 增加 `deployed_installer` / `gen3_status` 字段，安装器不兼容或上次重训失败均列为
    issue（“No NVIDIA CMP 40HX found” 附旧版安装器提示）；
  - `src/main.py --gen3-report` 输出 `installer : …` 与 `gen3_status : …` 行；自检 `t_installer_kind`
    增加 v3.1.5 / v3.1.0 / legacy 兼容性断言，`t_gen3_report_smoke` 校验新字段（共 13 项 PASS）；
  - `src/app.py` ⑥ 页安装器校验：对当前 `1f07/1f06` 显示红色“与当前 dev 不兼容（只认 1F0B，需换 v3.1.5）”，
    v3.1.0 / legacy 以橙色提示；
  - `使用说明.txt` Q14 增加 `gen3_status.txt FAILED + No NVIDIA CMP 40HX found` 的排查与修复说明。
- **v1.3.5（2026-12-25）修复 `RMPcieLinkSpeed=0x5` 重启后失效**：
  - 多键写入：`_sync_linkspeed_keys()` 对 `cmp_display_keys` 中全部 `cmp=True` 的键（1F0B / 1F07 / 1F06，
    非 1F0B 需带 `SUBSYS_88041043` / `CMP 40HX`）写入 `RMPcieLinkSpeed=5` 并逐键回读；
    `apply_gen3_environment` 回读校验改为检查全部候选键；`gen3_report` 逐键列出
    `candidate_links` 并报告缺失/非 5 的键；
  - 备份/还原：`gen3-env-*.json` 新增 `all_links`（全部候选键原值/是否存在）；
    `restore_gen3_settings` 优先按 `all_links` 还原全部键（兼容旧备份的 `key_index`）；
  - 登录守护：新增 `linkspeed_guard_run.ps1`（SYSTEM 登录后扫描匹配 CMP 显示类键，把缺失/
    被重置的 `RMPcieLinkSpeed` 写回 5，日志 `C:\ProgramData\CMP40HX-Unlock\logs\linkspeed_guard.log`）
    与 `linkspeed_guard_install.ps1`（注册/移除计划任务 `40HX RMPcieLinkSpeed Guard`，AtLogOn+5s）；
    `core.install_linkspeed_guard()` / `remove_linkspeed_guard()` / `linkspeed_guard_mode()`；
    `apply_gen3_environment(guard=True)` 默认安装/更新守护；还原/回滚时移除守护；守护失败只警告
    不阻断主流程（返回值含 `guard` / `guard_error` / `links`）；
  - `gen3_retry_run.ps1` 每轮先执行 `Sync-CmpLinkSpeed` 写回 `RMPcieLinkSpeed=5` 再做 `-gen3 -silent`；
  - `gen3_report` 增加 `candidate_links` / `guard` / `guard_mode`，未安装守护列为问题；
    `--gen3-report` 输出逐键 `candidate_links` 与 `linkspeed_guard` 状态；
  - 自检：`t_assets` 增加两个守护脚本；`t_cfg_and_power_parsers` 断言 `linkspeed_guard_mode`；
    `t_gen3_report_smoke` 校验新字段。UI ⑥ 卡片说明、确认框、完成标签/弹窗与还原文案同步更新。
- **v1.3.4（2026-12-25）内置 EFI 改为自有三个 + 警示措辞平实化**：
  - `BUNDLED_EFIS` 只保留 `allinone`（v3.1.5 全功能静默版，`7b33f339…`）、`v310`（v3.1.0 静默版，
    `9001e272…`）与 `v300`（v3.0.0 + 7-Gate 旧版，`769e5665…`），与 `release/` 三个 `.efi` 一一对应；
    删除第三方整合包原版 `40HXUNLK-v3.1.5-2070-display.efi`（`147bcb03…`），`v315` 键移除；
    `validate_efi_file()` 的 variant 区分为 v3.1.5 全功能静默版 / v3.1.0 静默版 / v3.0.0 旧版；
    旧配置中的 `efi_builtin="v315"` 自动迁移到 `allinone`；
  - ③ 页按钮改为：内置 v3.1.5 全功能版 / 内置 v3.1.0 静默版 / 内置 v3.0.0 旧版（7-Gate）；
    界面与文档中的警示用语改为普通注意事项，验证页按钮改为“07 实验编年史”；
  - 自检改为断言第三方原版 EFI 不再内置，并校验三个自有内置 EFI 哈希与标记；
    GUI 自检新增 `btn_bundled_v300` 检查。
- **v1.3.3（2026-12-25）全功能静默 EFI + 修复一键执行按钮不可见**：
  - 一键执行按钮消失的原因：一键卡片中左侧说明框先 `pack(side=left, expand=True)`，把右侧按钮列挤到
    窗口外（`btn rootx=1406 > 窗口宽 1060`）；改为先 `pack` 右侧按钮列再 `pack` 左侧说明，按钮回到窗口内
    （实测按钮 x=852–1042，窗口 34–1094）；GUI 自检新增 `oneclick_visible` 几何校验并纳入 `GUI_OK`；
  - 新建“全部都能用”EFI：基于上游 Cyridd/cmpunlocker v3.1.5 源码（codeload 下载 `v3.1.5` tar.gz）+
    整合包 7-Gate 合并版 `core/src/gen3.rs`；在 `app/src/gen3.rs` 的 `retain_trace` 后加入 v3.1.0 0003
    的 J5 GPIO/AUX0/I2C3 交权 4 写；`console.rs` 设 `DISABLED=true` 静默并用 `#[used]` 保留
    GEN3/REBAR/DEVID 三个策略标记；`cargo build --locked --offline --release --target
    x86_64-unknown-uefi -p cmp40-efi --bin cmp40-unlock-full --features unlock` 构建；
    产物 477,184 B，SHA256 `7b33f33992cd7671bd578275375cfc810e845e35eb6e9f3087114e7f8ea2e8c9`，
    存 `assets/vendor/efi/40HXUNLK-v3.1.5-allinone-silent-display.efi` 并另附
    `release/cmp40-unlock-full-v3.1.5-allinone-silent-display.efi`；
  - `BUNDLED_EFIS` 新增 `allinone`（默认 `bundled_efi_path()` 类型），`validate_efi_file()` 新增
    `silent` / `allinone` 识别，variant 为“v3.1.5 全功能静默版”；UI ③ 页新增
    `btn_bundled_allinone`（推荐按钮），当时还保留了第三方原版整合 / v3.1.0 静默版按钮
    （v1.3.4 已把第三方原版移除，改为 v3.1.0 静默版 / v3.0.0 旧版两个按钮）；
  - 自检新增全功能 EFI 资产/哈希/标记与 `silent`、`allinone` 断言，GUI 自检新增
    `oneclick_visible` 与 `allinone_button` 检查。
- **v1.3.2（2026-12-25）启动弹窗精简**：
  - `STARTUP_RISK_SECTIONS` 删除第三段（安全提示段），启动弹窗仅保留「操作有风险」与「接口点不亮，
    原因有很多」两段（完整注意事项保留在 `使用说明.txt` 第 7 节与 ⑥ 页底部浅黄提示条）；
  - GUI 自检 `risk_text_ok` 同步校验弹窗不含该段；
  - 版本号升至 `1.3.2`，`使用说明.txt` / `README.md` 同步。
- **v1.3.1（2026-12-25）恢复经典浅色扁平配色**：
  - `src/app.py` 配色改回浅色扁平主题：`BG=#eef2f7`、`CARD=#ffffff`、`TEXT=#0f172a`、
    `ACCENT=#1d4ed8`、`NAVY=#0f172a`；恢复深蓝灰页眉、蓝色主按钮、浅蓝一键卡片、浅黄安全提示条、
    黑底彩色日志；状态点改回绿/橙/红/灰语义色；启动风险弹窗保留，头部/小标题改为浅色主题配色；
  - `core.APP_VERSION` 升至 `1.3.1`；GUI 自检 `theme_ok` 改为校验浅色配色并输出 `theme=color`；
  - 后续构建/产物不再同步到桌面副本（按用户要求）；
  - `使用说明.txt` / `README.md` 同步更新配色与版本说明。
- **v1.3.0（2026-12-25）合并整合包能力 + 启动风险弹窗（界面配色已在 v1.3.1 恢复浅色）**：
  - 界面：`src/app.py` 加入启动风险弹窗（v1.3.0 初版曾改为黑白灰阶，v1.3.1 已恢复浅色扁平配色）；
  - 启动风险弹窗：`App(startup_popup=True)` 默认每次启动弹出 `_show_startup_risk()` 模态窗口
    （`STARTUP_RISK_SECTIONS`），说明操作风险、备份/恢复要求，并列出接口氧化锈死、不干净、
    接触不良、线材/转接头、EDID、睡眠 S3/易失性等点不亮原因；
    `--gui-selftest` 使用 `App(startup_popup=False)` 并在 finish 中验证弹窗可创建/关闭；
  - EFI：`assets/vendor/efi/` 自 v1.3.0 起开始内置可选 EFI（v1.3.4 起只保留本工具自己构建的三个，
    见上方 v1.3.4 条目），SHA256 写死在 `core.BUNDLED_EFIS`，③ 页提供“内置”按钮一键填入；
  - DEVID：`core.parse_devid_cfg` / `set_devid_swap` / `write_esp_policy_files(devid_swap=...)`，
    UI 新增 `devid_swap` 复选框、只开启/关闭按钮、状态提示、Gen3/一键执行传参及回读显示；
  - Gen3 任务：`register_gen3_task` 改为 PowerShell 直写 + 安装器 CLI 回退 + 强制重写三段式，
    新增版本识别 `detect_installer_kind()`、`install_gen3_retry()` / `restore_gen3_retry()`、
    `gen3_task_mode()` 与 ⑥ 页“安装 Gen3 自动重试 / 还原 Gen3 任务动作”按钮；
  - 自检：新增 vendor 文件（3 个 ps1、swapfix 补丁、2 个内置 EFI）检查、bundled EFI 标记校验、
    DEVID/任务模式解析、安装器版本识别测试；GUI 自检输出与 `GUI_OK` 条件加入 `devid_swap`、
    `devid_hint`、`retry_button`、`theme=monochrome`、`risk_text_ok`、`popup_ok`。
