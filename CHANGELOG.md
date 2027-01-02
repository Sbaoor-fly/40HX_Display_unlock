# 更新日志（Changelog）

小小怪40HX一键解锁工具（主工具 `CMP40HX_DisplayUnlock_Tool.exe` + 一键还原 `CMP40HX_Reset_All.exe`）的版本变更记录。
只保留对使用者有用的信息，最新版本在前。

## v1.7.0（2027-01-02）

**适配上游 v3.3.0：官方 FULL EFI 内置音频 / NOLOG、RTX 2070 软件 VBIOS 自动 PCIe 调速、40HXCheck 基准测试**
- 内置组件整体升级到上游 **v3.3.0**（`CMP40HX-Windows-v3.3.0.zip`）：`40HXInstaller.exe` / `40HXCheck.exe` /
  `40HXUninstaller.exe`、官方 v3.3.0 FULL EFI（547,840 B）、V19、显示工具；旧版 v3.2.1 / v3.2.0 资源目录已移除。
- **音频输出改为官方 FULL EFI 内置**：不再需要单独的“自编译音频版 EFI”，音频由 `\EFI\40HX\AUDIO.CFG` 控制
  （官方与自编译 SM 版 EFI 均内置）；「音频输出」卡片的启用 / 关闭 / 只升级 EFI 改为写 `AUDIO.CFG`，
  “只升级 EFI”把旧版 v3.2.1 及更早 EFI 升级为 v3.3.0 FULL（按现有 `SM.CFG` 选官方 / 自编译 SM 版）+ `AUDIO.CFG=1`，保留 `NOLOG.CFG` 等其它配置。
- **SM 解锁切换保留并重建**：基于上游 v3.3.0 源码重新打 `SM.CFG` 切换补丁（`cmpunlocker-v3.2.1-sm-toggle.patch`）编译
  `40HXUNLK-v3.3.0-sm.efi`（含官方音频 / NOLOG，SM.CFG 按需使用）；取消勾选“开启 SM 解锁”会部署它。
- **Gen3 方案改为跟随上游**：v3.3.0 移除了 `-gen3-enable` / `-gen2-enable` / `-task`，不再注册 “40HX PCIe Gen3 Bring-up” 登录任务、
  不再写 `RMPcieLinkSpeed=0x5`：
  - 一键流程改用 `-gen3-disable` 清理旧任务 / 0x5（保留自定义值），自动续跑不再等待 Gen3 任务；状态卡 / 环境检测把旧任务与 0x5 标为“可清理”；
  - “常用调优”移除旧自动重试 / 任务还原入口，改为 **应用调优设置**（电源保护 + REBAR/DEVID 策略 + 清理旧 PCIe）、
    **清理旧 PCIe 设置** 与 **EFI 日志（NOLOG.CFG）** 开关；维护区保留 **手动 Gen3 / 仅 Gen2 请求 / 清除 PCIe 暂停**。
- **新增 RTX 2070 软件 VBIOS 配置**（“注册表覆盖”卡片）：勾选“RTX 2070 软件 VBIOS”并选择自备的原版 `222744.rom`
  （328,192 B Option ROM 或 1,047,040 B 整卡备份），由官方 `-display-enable-gsp` / `-display-enable-nogsp` 写入：
  由 VBIOS 按功耗状态设置 PCIe 速度（P8 Gen1 ↔ P5 Gen2 ↔ P3 Gen3），并提供 J1 DP++ / J5 HDMI-A 输出；
  与 J1 DP++ 互斥、不适用显存恒频补丁；GSP 由界面“V19 启用 GSP”决定（勾选=保留 GSP）。
- **新增 NOLOG.CFG 开关**（“常用调优”）：**关闭 EFI 日志** 写 `CMP40HX_NOLOG_V1=1`（禁用 EFI 写 ESP 日志，适合休眠 / 快速启动），
  **恢复 EFI 日志** 写 `=0`（默认）；界面显示当前状态。
- **新增 PCIe 基准测试**（“实用工具”）：调用 `40HXCheck.exe -json -benchmark`，显示上行 / 下行带宽（GB/s）、完整性校验、
  负载前后 PCIe 代数 / 宽度、SM / RT 核心数、INT8（DP4A）/ FP16（WMMA）算力与 ReBAR BAR1 大小。
- 部署状态卡片：旧版 EFI（v3.2.1 及更早 / 未知）显示“不是 v3.3.0 版本”提示，不支持 NOLOG 的 EFI 显示对应提示；
  状态摘要新增 `NOLOG.CFG` 状态行；`verify_all` / `dry_run` / 计划命令全部改为 v3.3.0 语义（含 `-gen3-disable`、内置音频说明、`nolog_cfg` 项）。
- 内部：`core.py` 新增 `parse_nolog_cfg` / `nolog_cfg_state` / `set_nolog_cfg` / `run_check_benchmark` / `cleanup_legacy_pcie`、
  `ESP_NOLOG_CFG` / `NOLOG_CFG_*` / `EFI_NOLOG_MARKER` / `RTX2070_ROM_SIZE` / `RTX2070_DUMP_SIZE` 等；
  `validate_efi_file` 新增 `official_v330` / `nolog_capable` / `nolog_cfg_reader` / `nolog_policy`；
  `apply_gen3_environment` / `restore_gen3_settings` / `gen3_report` 改为 v3.3.0 语义；`REAPPLY_FEATURES` 的 manual 条目新增 `rtx2070`；
  自检新增 `t_v330_features` 并按 v3.3.0 更新既有断言与界面自检（RTX 2070 / PCIe 基准 / NOLOG 控件）。

## v1.6.8（2027-01-02）

**新增“功能重设（不重装驱动）”：旧版本部署可一键升到“开 J1 DP++ / 有声版 / SM / ReBAR”，无需重装驱动**
- 修改界面“当前部署状态”下方新增 **功能重设（不重装驱动）** 卡片：勾选目标功能（音频输出 / J1 DP++ / V19 GSP /
  开启 SM 解锁 / ReBAR），点 **▶ 应用重设（不重装驱动）**，工具把目标与当前部署比较，只改有差异的项：
  - 解锁 EFI：音频开 → 自编译音频版 FULL EFI + `AUDIO.CFG=1`（`SM.CFG` 按“开启 SM 解锁”）；音频关 → 官方 FULL EFI（SM 开）
    或自编译 SM 版（SM 关）+ `AUDIO.CFG=0`；
  - 显示配置（仅当 J1 DP++ / GSP 目标与当前不同时）：先 `-display-disable` 复位，再用内置安装器
    `-display-enable-dpplus[-gsp]` / `-display-enable[-swap]` 写 V19 / DP++ 镜像 + 16 显示键 + 备份 + `DISPLAY.CFG`（含显存恒频补丁）；
  - `REBAR.CFG`：按勾选写 1 / 0。
  - **不会做**：安装 / 重装 / 卸载驱动、改 DEVID、改电源计划 / 计划任务 / 启动项顺序；重启后生效。
- 重设复选框按当前部署状态自动预填（音频 / SM / ReBAR / DP++ / GSP）；无差异时提示“无需重设”。
- “当前部署状态”卡片新增一行显示配置摘要：`J1 DP++=开/关 · GSP=开/关 · 显存恒频=开/关（设备、Class 键）`。
- **功能重设改为“功能注册表”驱动**：`core.REAPPLY_FEATURES` 逐项声明可重设功能（key / 标签 / 提示 / 执行通道
  `efi · policy · display` / 读当前值的 `read` / EFI 类型映射 / 策略文件 / 确认框影响说明），`plan_reapply()`、
  `reapply_features()` 与界面复选框、预填、确认框文案、自检清单全部按注册表自动生成；
  以后新增可重设功能只需在 `REAPPLY_FEATURES` 加一条。`channel="manual"` 的条目（DEVID 切换 / 启动项 / Gen3·电源·计划任务 /
  驱动安装卸载）不出复选框，卡片底部灰色只读提示“不在重设范围（需用对应卡片）”。
- 界面调整：“当前部署状态”卡片的黄色字只陈述异常状态（旧版 EFI 不含音频步骤 / 自编译音频版但 `AUDIO.CFG` 未启用），
  不写解决办法，并移除状态卡里的“升级到有声版（只升级 EFI）/ 启用音频输出”按钮（操作仍用下方“音频输出”卡片或“功能重设”）；
  残留部署 / 无法读取 ESP 的提示同样只描述状态。安装界面与修改界面里“实用工具”都紧跟在“一键执行”下面，是下面第一个卡片；
  修改界面里“还原与清理”卡片移到“当前部署状态”卡片正下方（紧跟在部署情况之后）。
- `core.py` 新增 `FeatureSpec`、`REAPPLY_FEATURES`、`reapply_modifiable_features()`、`reapply_manual_features()`、
  `reapply_feature_current()`、`plan_reapply()`（纯逻辑：目标 vs 当前 → 需改 EFI / REBAR / 显示配置；GSP 在 1F0B 下按关处理并提示）与
  `reapply_features()`；`deployment_state()` 增加 `dpplus / gsp / stripe_fix / display_dev / display_key`；
  `deployment_state_summary()` 增加显示配置行；`app.py` 新增 `_card_reapply` / `_do_reapply` / `_after_reapply` /
  `_prefill_reapply_targets`；自检 `t_deploy_mode` 增加 9 组 `plan_reapply` 断言与功能注册表完整性断言，
  界面自检增加重设卡、预填、`ro_vars` 与只读提示断言。

## v1.6.7（2027-01-01）

**第一页按“是否已安装解锁 EFI”自动显示两个界面：未安装 = 安装界面，已安装 = 修改界面**
- 启动 / 刷新环境时后台读取部署状态（`\EFI\40HX\40HXUNLK.EFI` 是否存在与类型、`AUDIO.CFG` / `SM.CFG` /
  `REBAR.CFG` / `DEVID.CFG`、固件启动项 “40HX Unlock” 是否注册及是否在 `BootOrder` 第 1 位）：
  - **未安装**（ESP 上没有 40HX 解锁 EFI，也没有启动项）→ **安装界面**：一键安装卡片放最前，下面是实用工具、手动安装步骤（注册表覆盖 / 部署与启动项 / 音频输出 / 常用调优）；不显示“还原与清理”；
  - **已安装** → **修改界面**：顶部“当前部署状态”卡片（EFI 类型 / SHA256 / 策略文件 / 启动项）+ 还原与清理（清除所有改动 / 回滚全部改动 / 卸载显卡驱动）+ 功能重设、音频输出、部署与启动项、注册表覆盖、常用调优 + 一键执行、实用工具；不显示“手动安装”分隔条；
  - 只装了一半（只有 EFI 或只有启动项）→ 仍显示修改界面，并在状态卡提示“残留部署（部署不完整）”；
  - 非管理员 / 挂载失败无法判断 → 默认安装界面，横幅提示以管理员身份运行后点“重新检测”。
- 第一页顶部新增模式横幅：显示“安装模式 / 修改模式”、当前 EFI 摘要，右侧 **重新检测** 与 **切换为修改界面 / 切换为安装界面 / 恢复自动界面**（手动切换只是换界面显示，不改任何设置）。
- 音频输出三按钮（启用 / 关闭 / 只升级 EFI）从“部署与启动项”卡片拆出为独立的 **音频输出（HDA 暴露）** 卡片；
  “清除所有改动 / 回滚全部改动 / 卸载显卡驱动”从一键卡片右侧拆出为“还原与清理”卡片。
- 操作完成（一键执行 / 启用或关闭音频 / 只升级 EFI 等）后自动重新检测：装好后界面自动从安装界面切到修改界面。
- “当前部署状态”卡片在检测到**旧版 EFI（不含音频步骤）**时显示黄色提示（只陈述异常状态，不写解决办法、不放按钮）；
  检测到“已是音频版 EFI 但 AUDIO.CFG 未启用”时同样显示黄色提示；已是音频版且已启用则隐藏提示。
- 实现：`core.py` 新增 `classify_deployment()` / `deployment_mode()` / `deployment_state()` / `deployment_state_summary()`；
  `app.py` 拆分第一页卡片（`PAGE_LAYOUT_INSTALL` / `PAGE_LAYOUT_MODIFY`、`_apply_page_mode()`、`_apply_deploy_state()`、
  `_refresh_deploy_state()`、`_build_page_banner()`）；自检新增第 33 项 `t_deploy_mode` 与界面自检的两种模式断言。

## v1.6.6（2027-01-01）

**新增“只升级 EFI”：旧版部署一键升到有声版（只换 EFI 文件 + AUDIO.CFG=1，其它设置不动）**
- “部署与启动项”卡片音频行新增按钮 **只升级 EFI**：自动识别 ESP 上当前 EFI（官方 v3.2.1 / 自编译 SM 版 /
  自编译音频版 / 旧版或未知），只把 `\EFI\40HX\40HXUNLK.EFI`（以及当前属于 40HX EFI 的 `\EFI\Boot\bootx64.efi`）
  替换为内置自编译音频版 FULL EFI（有声版），并写 `\EFI\40HX\AUDIO.CFG=1`；不动启动项 / `BootOrder`、
  `REBAR.CFG`、`SM.CFG`、`DEVID.CFG`、显示配置与注册表，不运行官方安装器、不重装驱动。
- `\EFI\Boot\bootx64.efi` 若是 Windows 启动器（非 40HX EFI）或不存在则保持原样；已是音频版且 `AUDIO.CFG=1`
  时提示“已是最新”不重复写入；ESP 上没有 `40HXUNLK.EFI` 时提示先部署。音频状态行检测到旧版 EFI 时提示可“只升级 EFI”。
- 实现：`core.py` 新增 `esp_efi_state()` / `_esp_efi_state_at()` / `_upgrade_esp_efi_at()` / `upgrade_efi_only()`
  （暂存 + 回读 SHA256 + 原子替换）；`app.py` 新增按钮、确认框与完成提示；自检新增 `t_upgrade_efi` 与界面断言。

## v1.6.5（2027-01-01）

**同步上游 PR #75：音频解锁实现与上游最终版对齐（音频直接编入默认 FULL，AUDIO.CFG 控制）**
- 上游 PR：https://github.com/Cyridd/cmpunlocker/pull/75（移植自 https://github.com/Qi-2007/TuringUnlock）。
  音频步骤不再作为单独的 `cmp40-unlock-audio` 入口，而是直接编入默认 FULL EFI（由 `\EFI\40HX\AUDIO.CFG` 控制，
  默认关闭，`--no-audio` 可覆盖）；`hda.rs` 精简为合并版专用（去掉独立链入口）。本工具的自编译音频版 EFI
  继续保留 `SM.CFG` 运行时切换（SM 解锁可切换 + 音频输出合并）。
- 重新编译 `assets/vendor/v321/efi/40HXUNLK-v3.2.1-audio.efi`（540,160 B，SHA256 `39ae5df6…`），
  `core.py` 的 `BUNDLED_EFIS["v321_audio"]` 哈希同步更新；`t_audio_chain` 自检继续通过。
- 源码补丁改为 `assets/vendor/cmpunlocker-v3.2.1-audio-pr75.patch`（对应上游 PR #75 的 efi-rust 改动；
  旧的 `cmpunlocker-v3.2.1-audio-merge.patch` 已移除）。

## v1.6.4（2026-12-31）

**新增「实用工具」区：OpenCL 注册表修复 + 显卡功耗上限 220W（移植自社区 11 代补丁包，均为平台无关小工具）**
- OpenCL 注册表修复（同社区 `fix_opencl.bat` 思路）：在 `C:\Windows\System32\DriverStore\FileRepository`
  里找最新的 `nvopencl64.dll`（及同目录 `nvopencl32.dll`，按修改时间取最新、只遍历 `nv*` 驱动目录），
  写 `HKLM\SOFTWARE\Khronos\OpenCL\Vendors` → `"<dll 完整路径>"=0`（32 位写 `WOW6432Node`），
  写后回读复核；只改这两条注册表值、不改文件，重启后 OpenCL 程序（GPU 计算 / 渲染）即可识别 NVIDIA 显卡。
- 显卡功耗上限（同社区 `220W功耗-开启/关闭` 思路）：用 `nvidia-smi -i <GPU> -pl <瓦数>` 设置/恢复，
  “功耗上限设为 220W”会立刻设置（默认 184W，最大 220W，越界拒绝）并注册开机任务
  `40HX Power Limit 220W`（开机 +20 秒由 SYSTEM 重新设置一次，因为功耗上限重启后会恢复默认）；
  “恢复默认功耗”按 `nvidia-smi` 的 `power.default_limit` 逐张恢复并移除该开机任务；
  “刷新功耗状态”显示每张卡当前 / 默认 / 最大值与开机任务状态。只改驱动层设置，不改 VBIOS / 熔丝。
- 实现：`core.py` 新增 `find_opencl_dlls` / `opencl_status` / `opencl_status_text` / `repair_opencl`、
  `power_limit_status` / `power_limit_text` / `set_power_limit` / `restore_power_limit` /
  `install_power_limit_task` / `remove_power_limit_task`；新增 `assets/vendor/power_limit_install.ps1` 与
  `power_limit_run.ps1`（开机任务注册/运行，日志 `C:\ProgramData\CMP40HX-Unlock\logs\power_limit.log`）；
  两个脚本保持纯 ASCII（Windows PowerShell 5.1 会把无 BOM UTF-8 当 ANSI 读，中文注释会吞掉换行），
  任务动作局部变量用 `$taskAction`（变量名不区分大小写，不能赋给 `$action`，否则与 `[ValidateSet]` 参数 `$Action` 冲突）；
  `app.py` 第 1 页新增“实用工具”卡片（按钮 + 状态行，状态在后台线程读取）；
  `reset_all.py` 的 `TASK_NAMES` 加入 `40HX Power Limit 220W`（“清除所有改动”会删掉该开机任务）。
- 自检：新增第 31 项 `t_utils`（OpenCL 找最新 dll / 写两条注册表 / 无 dll 报错；功耗上限设置、越界拒绝、恢复默认、开机任务）；
  GUI 自检增加新按钮 / 状态行断言。

## v1.6.3（2026-12-31）

**修复：「清除所有改动」/ 一键还原后仍提示 `Class 键 0001 仍残留 RMPcieLinkSpeed=0x5`**
- 根因：`40HX PCIe Gen3 Bring-up` 计划任务带每 3 分钟的 TimeTrigger，且动作是常驻循环脚本
  `gen3_retry_run.ps1`（每 ~6 秒把 `RMPcieLinkSpeed=5` 写回 CMP 显示类候选键）。旧流程先清注册表、
  后删任务：重置进行中 3 分钟定时点再次触发任务，拉起了新的 `gen3_retry_run.ps1`（任务删除不会结束
  已在运行的子进程），把刚清掉的 0x5 又写回去了；`40HX OneClick Resume` 的 `--resume` 实例当时也仍在运行。
- 修复（`reset_all.py`）：
  - 把 `remove_tool_tasks()` 提前为“开始还原”的第一步（先删任务，再清注册表 / Gen3 / ESP / 启动项）；
  - 新增 `_kill_writer_processes()`：结束后台 `gen3_retry_run.ps1` / `linkspeed_guard_run.ps1` / 续跑任务注册等
    PowerShell 脚本，以及其它 `--resume` 续跑实例（不结束当前进程自身）；`stop_running()` 与收尾各调用一次；
  - 收尾在 `verify_after()` 之前，再执行一次 `cleanup_leftover_display_registry()`（清任何漏网的 0x5 等）
    与 `remove_extra_boot_entries(final=True)`（复查 BCD / Boot####）；
  - 自检 `t_clear_all` 增加新函数 / 调用顺序 / 收尾二次清理断言。
- 只影响清除 / 还原流程，不影响解锁、显示、音频功能。

## v1.6.2（2026-12-31）

**修复：「清除所有改动」/ 一键还原后仍提示 `UEFI 启动项仍存在 40HX 条目：Boot0000`**
- 根因：官方安装器用 `bcdedit` 创建的 “40HX Unlock” 启动项在 Windows BCD 里留有固件对象；旧逻辑只直接删 NVRAM 的 `Boot####`，
  随后 `remove_legacy_efi_entries` 调 `bcdedit /enum firmware` 时，BCD 把对象重新同步回 NVRAM，复核便又看到 Boot0000
  （日志表现为先“已移除其它 40HX Boot 项：Boot0000, Boot0003, Boot0004”，几秒后校验又报残留）。
- 修复（`reset_all.py`）：
  - 新增 `_firmware_40hx_blocks` / `remove_40hx_bcd_objects`：清理前先用 `bcdedit /delete {guid} /f` 删除 BCD 中 40HX 固件对象
    （跳过 Windows Boot Manager / `\EFI\Microsoft\` 与 `bootmgfw.efi`，不动其它启动项）；
  - `remove_extra_boot_entries()` 改为先删 BCD 对象 → 再删 NVRAM `Boot####` 并重写 `BootOrder / BootNext` → 最多 3 轮确认不“复活”，
    仍有残留则明确报错；
  - 重置收尾、`verify_after()` 之前再执行一次 `remove_extra_boot_entries(final=True)` 最终复查；
  - 自检 `t_clear_all` 增加 BCD 输出解析与模拟 NVRAM（含 BootOrder 重写）断言。
- 只影响清除 / 还原流程，不影响解锁、显示、音频功能。日志里那次残留的 `Boot0000` 不在 `BootOrder` 内、指向已删除的
  `\EFI\40HX\40HXUNLK.EFI`，不影响开机；用 v1.6.2 再点一次“清除所有改动”即可清掉。

## v1.6.1（2026-12-31）

**变更：音频输出合并进自编译音频版 FULL EFI（按选择刷入不同 EFI；不再需要独立 “40HX HDA” 启动项）**
- 新增内置自编译固件 `assets/vendor/v321/efi/40HXUNLK-v3.2.1-audio.efi`（540,160 B，SHA256 `7aa70bb0…`）：
  在 v3.2.1 自编译 FULL（SM.CFG 可切换）基础上合并音频步骤，由 `\EFI\40HX\AUDIO.CFG`（`CMP40HX_AUDIO_V1=1 / 0`）开关：
  每次开机在解锁 EFI 内：复核 7 项门槛 → 写一次 `BAR0+0x8A15C=0x4000000F`（易失）→ 完成算力 / 显示 / DEVID 解锁 →
  若 `10DE:10F9` 可见则把父级根端口非预取窗口向下扩 1 MiB、给 fn1 BAR0 分配地址并开内存解码 + 总线主控 → 启动 Windows；
  结果仍追加到 `\EFI\40HX\HDAEXP.TXT`（`EXPOSED_AND_ASSIGNED` 等，校验页据此判断）。不改 VBIOS / 熔丝，重启 / 断电恢复。
  源码补丁：`assets/vendor/cmpunlocker-v3.2.1-audio-merge.patch`（叠在 probe / hda 补丁之上）。
- **按用户选择的功能刷入不同 EFI**（`efi_meta_for_mode(sm_unlock, audio_unlock)` / `efi_kind_for_mode`）：
  - 勾选“解锁音频输出” → 自编译音频版 FULL EFI + `AUDIO.CFG=1`（`SM.CFG` 仍按“开启 SM 解锁”写 1 / 0）；
  - 不勾音频 + 开 SM → 官方 v3.2.1 FULL EFI（`SM.CFG=1`）；不勾音频 + 关 SM → 自编译 SM 可切换 FULL EFI（`SM.CFG=0`）；
  - 非音频模式一律写 `AUDIO.CFG=0`（官方 EFI 忽略该文件）。
- 移除旧版独立音频链（`40HX HDA → 40HXHDA.EFI`）：`deploy_efi` / 一键流程 / “启用 / 关闭音频输出” / 一键自动回滚 /
  “回滚全部改动” 均会清理旧版 `40HX HDA` 启动项并恢复 `40HX Unlock` 第一（旧版升级后无残留）；
  `ensure_audio_boot_first` / `deploy_audio_efi` 已删除，仅保留旧启动项清理与日志解析；
  `audio_output_status()` 改为读取 ESP 的 `AUDIO.CFG` + 已部署 EFI 是否音频版 + 旧启动项。
- “启用音频输出 / 关闭音频输出”按钮改为按当前 SM 选择重新刷入对应 EFI（启用 → 音频版 + `AUDIO.CFG=1`；
  关闭 → 官方 / 自编译 SM 版 + `AUDIO.CFG=0`），无需单独启动项。
- `verify_all` 升级：新增 `cfg_audio`（音频输出策略）检查——启用时要求部署自编译音频版 EFI、`AUDIO.CFG=1`、无旧版
  `40HX HDA` 启动项；未启用时要求 `AUDIO.CFG!=1` 且无旧版启动项；`audio_result`（重启后）仍要求本次开机 `HDAEXP.TXT`
  为 `EXPOSED_AND_ASSIGNED`；`SM.CFG` 对音频版 EFI 接受 0 / 1 两种取值并显示实际状态。结果分组 `efi` 加入 `cfg_audio`。
- 自检：`t_sm_toggle` / `t_audio_chain` 按新模型更新（音频版 EFI 标记 / 模式解析、`AUDIO.CFG` 解析、旧启动项清理、
  计划 / 命令 / 预演 / 校验断言、不再存在 `ensure_audio_boot_first` / `deploy_audio_efi`）；`--gui-selftest` 通过。
- 文档：`README.md`、工具 `README.md`、`使用说明.txt`、`音频解锁-只读探测说明.md`（新增第九节）、`assets/vendor/README-来源.txt` 同步；
  `probe_hda.py` / `hda_expose.py` 与 `40HXHDA.EFI` / `40HXPROBE.EFI` 保留为研究工具。

## v1.6.0（2026-12-31）

**新增：音频输出（HDA 暴露链 “40HX HDA”，实验性，默认不勾）**
- 只读探测与暴露实验后，实机确认 40HX 的隐藏音频设备 `10DE:10F9`（class `040300`）在“写 0x8A15C → 解锁 → 资源分配”
  链路下可被 Windows 正常枚举并出声（`High Definition Audio 控制器` + `HDAUDIO\FUNC_01&VEN_10DE&DEV_0093` + 显示器音频端点）。
  本版把已在真机跑通的 v2 音频链 EFI（`assets/vendor/v321/efi/40HXHDA.EFI`，103,936 B，SHA256 `74841d61…b2505`）正式接入工具：
  - 界面一键卡片（“J1 DP++” 下方）新增复选框 **“解锁音频输出（HDA 暴露 · 实验性）”**（`audio_unlock`，默认不勾，随配置保存）；
  - “部署与启动项”卡片新增 **“启用音频输出” / “关闭音频输出”** 按钮与状态行（可单独开关，不必重跑一键流程）；
  - `core.py` 新增 `ensure_audio_boot_first()` / `remove_audio_boot_entries()` / `audio_boot_state()` / `deploy_audio_efi()` /
    `enable_audio_output()` / `disable_audio_output()` / `parse_audio_log_result()` / `audio_output_status()`：经 `uefi_boot_helper`
    注册固件启动项 `40HX HDA → \EFI\40HX\40HXHDA.EFI` 并放入 BootOrder 第一位（其余顺序不变，常驻不做一次性），
    原 `40HX Unlock` 启动项保留在其后作为回退。ESP 上的 `40HXHDA.EFI` 做暂存 + SHA256 回读校验，旧文件自动备份 `.bak-时间`。
  - 每次开机链路：复核 7 项前提 → 向 `BAR0+0x8A15C` 写一次 `0x4000000F`（易失）→ 以 `--return-to-bootloader` 调用
    `\EFI\40HX\40HXUNLK.EFI` 解锁（熔丝 / 显示 / DEVID 照常）→ 若 `10DE:10F9` 可见，把父级根端口非预取窗口向下扩 1 MiB、
    给 fn1 BAR0 分配地址并打开内存解码 + 总线主控 → 自己启动 `bootmgfw.efi`。全部改动易失（重启 / 断电恢复），不改 VBIOS / 熔丝。
  - 一键流程：勾选时步骤 6 部署音频链 EFI 并置顶 `40HX HDA`；未勾选时移除音频启动项并恢复 `40HX Unlock` 第一
    （旧版本升级后再次一键执行会按当前勾选取舍）；“部署并试跑 / 设为日常解锁 / 只部署 EFI” 在音频链生效时保持其第一；
    状态文件保存 `audio_unlock`，重启后续跑（`_resume_driver` / `_resume_final`）按原勾选校验并保持 / 恢复音频链；
    自动回滚与“回滚全部改动”会移除音频启动项；计划 / 命令 / 预演 / 确认弹窗同步提示。
  - `verify_all` 新增 `audio_unlock` 参数（`None` = 自动判断）：启用音频时校验 `40HX HDA` 为第一启动项 + `40HXHDA.EFI` 哈希一致；
    重启后新增 **“音频输出（HDA 暴露）”** 检查项（`audio_result`，结果分组 `efi`）：要求本次开机的 `\EFI\40HX\HDAEXP.TXT`
    最新结果为 `EXPOSED_AND_ASSIGNED`（且不早于本次开机）；重启前预检阶段跳过。
  - “清除所有改动” / 一键还原：既有 40HX 启动项扫描（按描述 / 路径）会一并删除 `40HX HDA`，ESP `\EFI\40HX` 整目录清理含
    `40HXHDA.EFI` 与 `HDAEXP.TXT`；界面清除成功回调同步复位 `audio_unlock` 复选框。
- 自检：新增第 30 项 `t_audio_chain`（假 NVRAM 的启动项注册 / 幂等 / 移除后恢复 Unlock 第一、`HDAEXP.TXT` 解析、
  选项 / 计划 / 命令 / 预演 / 结果分组 / 内置 EFI 哈希、`verify_all` audio_result 跳过项、源码与界面断言）；
  `--gui-selftest` 增加 `audio_unlock` / 音频按钮断言；默认选项增加 `audio_unlock=False`。
- 文档：`README.md`、工具 `README.md`、`使用说明.txt`、`音频解锁-只读探测说明.md`（第八节：已合并进工具）、
  `assets/vendor/README-来源.txt` 同步；只读探测与独立实验脚本（`probe_hda.py` / `hda_expose.py`）保留为研究工具。

## v1.5.0（2026-12-30）

**新增：J1 DP++（被动式 DP→HDMI 转接线 / 转接头支持）**
- 界面“V19 启用 GSP”下方新增复选框 **“J1 DP++（被动 DP→HDMI 转接线）”**（默认不勾，随配置保存为 `display_dpplus`）：
  只适用于显示器接 J1（DP 口）且中间使用**无源（被动式）DP→HDMI 转接线/转接头**的场景；
  原生 DP 显示器、带芯片的有源 DP→HDMI 转换器或 J5（DVI/HDMI）口**不要勾选**。
  可与“V19 启用 GSP”同时勾选（同时勾选仅 2070 / 2060S 模式有效，调用 `-display-enable-dpplus-gsp`）；
  方案 B（原生 1F0B）也可使用 DP++（调用 `-display-enable-dpplus`，GSP 会被忽略）。
- **上游组件升级到 `7d56b33`**（`Add J1 DP++ and optional GSP support to the Windows installer`，2026-12-28，
  父提交 v3.2.1 `7fbf611`）：上游尚未为新功能打 tag / 发 Release，本工具按上游源码自行编译并内置：
  - `40HXInstaller.exe` 8,924,160 B，SHA256 `af22461eeab115ee0182f4ae9c3efc43cc849b63d8f71e5b0c3322c0d4d468cc`；
  - `40HXCheck.exe` 4,844,032 B，SHA256 `b5160fb25f5f93c669be82813f56dabc5e96721380dd0ff17fab21af3a436e42`；
  - `40HXUninstaller.exe` 4,359,680 B，SHA256 `cae96d12a12a2dcf5e6be9534501ca9556e2004fd55ffab4c02ec105a6c67d10`。
    （Go 1.27.5，`CGO_ENABLED=0`，`-trimpath -ldflags="-H=windowsgui -s -w"`；对应源码 commit `7d56b33`）
  - 同步新版 `display/patch_vbios.py`（18,544 B，`f4f15936…`，新增 `--profile dpplus`）、`display/generate_v19.py`
    （2,254 B，`f3af2e44…`）、`display/LICENSE`（1,132 B，`9d899e02…`，新增 caot60002/cmp40hx-dpplus 的 MIT 声明）与上游
    `README-upstream-v3.2.1.md` / `README-package-v3.2.1.md` / `FORK_CHANGES-upstream-v3.2.1.md`。
  - 该提交未修改 EFI：官方 FULL EFI（`627fa2c0…`）与自编译 SM 可切换 EFI（`ecefa104…`）保持不变；V19 原版镜像不变。
- 安装器新增参数：`-display-enable-dpplus <rom|v19>`（1F0B / 1F06 / 1F07，GSP 关）与
  `-display-enable-dpplus-gsp <rom|v19>`（仅 1F06 / 1F07 且 GSP 开）。`core.display_action_for()` 按 设备 × GSP × DP++ 选择参数；
  DP++ 镜像是标准 V19 改 8 个块（24 字节）：0.06 → `8664544f…`、0.04 → `46842511…`；仍为注册表 `vbios` 软件覆盖，不刷写显卡 VBIOS。
- **高刷显存恒频补丁**扩展支持 0.06 变体 DP++ 镜像（DP++ + 恒频 → `45b1069f…`，幂等、可逆）；0.04 变体仍不支持。
  `vbios_state()` 新增 `dpplus` 识别（DP++ 原版 / DP++ 恒频版）；`undo_stripe_fix()` 还原为 DP++ 原版；
  `display_enable()` 写入后回读校验 `vbios` 确实为 DP++ 镜像。
- 一键流程：保存 `display_dpplus` 到状态文件，重启后 `--resume` 续跑按原勾选调用正确参数；计划 / 命令 / 确认弹窗同步提示；
  取消勾选后重新一键即可切回标准 V19；回滚仍走官方 `-display-disable`（新版安装器兼容 V19 与 DP++ 镜像）。
- 校验 / 结果弹窗：`verify_all` 接受标准 V19 与 DP++ 镜像，显示“J1 DP++ 镜像（被动 DP→HDMI 转接线）”；
  结果弹窗“显示解锁配置”组新增 `display_dpplus` 项；显示键一致性检查改为按注册表实际 GSP 状态自动判断
  （顺带修复 GSP 开启时 `EnableGpuFirmware` 校验误报）；自定义 VBIOS 输入也识别已生成的 DP++ 镜像（仅勾选 DP++ 时允许）。
- 试验提示：确认弹窗注明仅适用于 J1 被动式 DP→HDMI 转接线/转接头；上游目前 1F07 约 12 小时稳定（开 GSP 也有成功报告），
  **1F06（2060S 模式）与 0.04 版 ROM 的物理输出仍待验证**。
- 自检：新增第 29 项 `t_dpplus`（DP++ 镜像生成与哈希、恒频补丁/撤销、8 种参数组合、计划与命令、自定义镜像门槛、
  内置安装器 `has_dpplus`、界面断言）；更新 `t_installer_kind`、`t_v321_features` 与 `--gui-selftest`（`display_dpplus`）。
- 文档：`README.md`、工具 `README.md`、`使用说明.txt`、`08-上游v3.2.1-修复指南.md`、`09-上游v3.2.1-说明.md`、
  `assets/vendor/README-来源.txt` 同步。

**修复 / 增强：“清除所有改动”与一键还原彻底清理 + 第二次重启驱动安装失败弹窗**
- “清除所有改动”与独立 `CMP40HX_Reset_All.exe` 共用 `reset_all.py` 完整实现（内置按钮传入 `include_self=False`
  只跳过结束界面自己；仍会结束 40HXInstaller / 40HXCheck / 40HXUninstaller 残留进程），并补充此前容易清不干净的项目：
  - 备份并删除策略注册表键 `HKLM\SOFTWARE\40HXUnlock`、`HKLM\SOFTWARE\WOW6432Node\40HXUnlock`、
    `HKCU\Software\40HXUnlock` 与 `HKLM\SOFTWARE\CMP40HX`（含官方 PCIe 暂停记录 `PCIePaused`）；
  - 官方 `-display-disable` 之后兜底清除残留的 V19 / DP++ `vbios`、显示实验值（新增 `DisableDynamicPstate`、
    `RmForceEnableGen2`）、`RMPcieLinkSpeed=0x5` 与冲突键（`RmDisableGsp` 等）；官方备份
    `CMP40HXDisplayBackupV1` 仍在时明确报未完成；
  - 旧版驱动服务 / 文件新增 `40hx_bridge` / `40hx_early` / `40hx_early-d`（`.sys`）；
  - UEFI 启动项从只扫 `Boot0000`–`Boot000F` 扩展为全部 `Boot0000`–`Boot00FF`，并清理 ESP 根目录
    `40hx_log.txt`、`\EFI\Boot` 内其它 40HX 文件、ESP 根目录 40HX 残留；
  - 数据目录删除加 3 次重试（被杀软 / 索引器短暂占用时自动结束辅助进程再删），避免留下半删目录；
  - 重置后复核新增策略键、显示类注册表残留、Run/RunOnce 启动项、UEFI 全部 Boot 槽位与 ESP 残留检查，
    仍不干净会明确报“清除未完成”而不是误报成功。
- **第二次重启续跑（自动装 NVIDIA 官方驱动阶段）失败时弹窗提醒**：新增 `popup_resume_failure`
  （红色错误弹窗，列出失败原因、处理建议与桌面安装日志路径，5 分钟自动关闭或手动关闭）；
  `_resume_driver` 内所有失败分支（DEVID 未生效、缺少驱动包、驱动静默安装失败、静默安装抛异常、
  显示配置复位 / 目标设备 / 预检失败、其它未捕获异常）都会先关闭进度弹窗再弹出失败提醒，
  `--resume` 顶层异常也有兜底弹窗；不再出现进度弹窗默默消失、用户不知道失败的情况。
- 自检同步：`t_clear_all` 增加策略键 / 显示兜底 / 旧驱动 / 16 槽以上 Boot 扫描断言；`t_driver_uninstall_progress`
  增加失败弹窗签名、图标、NO_POPUP 与源码断言。

## v1.4.10（2026-12-30）

**修复**
- 删除“正在安装 NVIDIA 官方显卡驱动”置顶提示弹窗里多余的一句说明文字
  （“进度条会一直流动，代表仍在安装中……”），弹窗只保留耗时 / 屏幕闪烁提醒与
  “请勿关机、勿重启、勿断电，也不要强制结束本程序。”

## v1.4.9（2026-12-28）

**改名为“小小怪40HX一键解锁工具”**
- 工具名称 / 窗口标题 / 顶栏标题 / 作者与风险弹窗文案统一改为 **小小怪40HX一键解锁工具**；
  exe 文件名保持 `CMP40HX_DisplayUnlock_Tool.exe`（旧版可直接覆盖升级）。

**下载驱动前先查询 NVIDIA 官方最新版链接**
- 自动下载 NVIDIA 驱动时，不再直接使用写死的 621.40 地址：先调用 NVIDIA 官网驱动查询接口
  （`AjaxDriverService.php?func=DriverManualLookup`，GeForce RTX 20 Series / RTX 2070 / RTX 2060 SUPER，
  Windows 11 / Windows 10 64-bit，DCH WHQL）拿到**当前最新版本号与官方下载地址**，再自动展开
  美国站 / 国际站 / 国内站三个镜像地址按顺序下载。
- 查询失败（离线、接口变动等）时自动回退到内置备用镜像（621.40 / 621.47），不影响下载；查询结果缓存 6 小时
  （失败缓存 10 分钟）。下载窗口会先显示“正在查询 NVIDIA 官方最新驱动链接…”，查到后显示版本与发布日期再开始下载。
- 本地驱动包识别放宽为“Win10/11 64bit DCH WHQL 且版本 ≥ 621.40”（此前只认 621.4x），官网以后发布 630.x 等
  版本也能自动下载、识别和复用；621.40 以下的旧驱动与“下载”文件夹里的其它 exe 仍会被忽略。

**“1 · 写入并试跑”页改名为“1 · 一键运行”**
- 标签页与界面内相关提示统一改名“一键运行”（流程本就没有单独的试跑步骤）。

**新增“卸载显卡驱动”按钮（移植第三方“显卡驱动卸载（加强版）”）**
- 一键卡片右侧“回滚全部改动”下方新增“卸载显卡驱动”按钮（与“清除所有改动”同一列）；点击弹出确认弹窗
  （列出清理范围与风险，默认“否”），完成后显示摘要与备份位置，并询问是否立即重启（5 秒）。
- 卸载流程与第三方整合包一致：① 停止 NVIDIA 服务（NVDisplay.ContainerLocalSystem / NvContainerLocalSystem /
  NvTelemetryContainer / nvlddmkm）；② `pnputil /enum-drivers` 枚举 DriverStore 里【全部】NVIDIA 驱动包
  （nv_dispi / nv_dispig / nvhda / nvppc / nvvad / nvpcf 等，兼容中英文输出）；③ 逐个
  `pnputil /delete-driver <oemNN.inf> /uninstall /force`；④ 复检残留并再删一轮；⑤ 删除 NVIDIA 显示类键残留
  （0001/0002/0003…：含旧的 RMPcieLinkSpeed=5、vbios、显示键、旧驱动记录；删除前先导出 `.reg` 备份到
  `%LOCALAPPDATA%\CMP40HX-Unlock\backups\driver-uninstall-时间\`，只删 NVIDIA / 40HX 相关键，不误删 Intel 核显类键）；
  ⑥ 清理残留 nvlddmkm 服务与 NVIDIA 安装缓存（`NVIDIA Corporation\Downloader`、`Installer2`、`C:\NVIDIA`），
  最后 `pnputil /scan-devices` 重新扫描。
- 卸载后设备为“3D 视频控制器 / 无驱动状态”（分辨率可能临时变化、屏幕可能黑一下）；EFI 解锁配置和启动项不受影响，
  请重启电脑后再点“一键执行”重新安装 NVIDIA 官方驱动并重写 2070 / DP / Gen3 全部解锁键。

**重启时的“请不要关闭电脑”提示调整（第一次不弹 / 第二次动画进度 + 结果弹窗）**
- 第一次重启（一键执行后在界面确认“是否现在重启”）：不再弹出“请不要关闭电脑”提示框（刚确认过重启，避免重复提醒），
  只发系统重启通知。
- 第二次重启（重启登录后自动续跑安装官方驱动 → 写显示解锁 → 再度重启）：从续跑开始弹出重新设计的置顶提示
  “请不要关闭电脑”——浅色卡片风，标题栏左上角与任务栏图标统一为工具自己的 `icon.ico`；进度条上方显示当前步骤
  （步骤 1/4 检查新设备 → 步骤 2/4 安装 NVIDIA 官方显卡驱动 → 步骤 3/4 写入显示解锁并预检 → 步骤 4/4 第 2 次重启）；
  进度条改为来回流动的高亮光带动画，**不再显示百分比数字**（驱动安装时间很长，避免数字长时间不动被误认为卡死）。
  第 2 次重启时进度条填满、弹窗保留 18 秒后自动关闭（也可点“我知道了”或管理员执行 `shutdown /a` 取消重启）。
- 弹窗改为非守护线程（`--resume` 后台进程会保持存活到重启 / 弹窗关闭，不会一退出就把提示窗带走）；修复了
  Tk 弹窗跨线程回收可能触发 `Tcl_AsyncDelete` 崩溃的问题。
- **第二次重启回到桌面后弹窗显示各部分是否修改成功**：最终校验完成时在桌面弹出结果清单窗口，按部分列出
  “解锁固件与启动项 / 显卡与官方驱动 / 显示解锁配置 / 算力解锁 / PCIe 链路与任务 / 电源保护设置 / 内置文件与运行目录 / 其他检查”
  分别是 成功 / 提醒 / 未通过 / 跳过；未通过或提醒的项会显示具体原因（5 分钟后自动关闭）。
- **单次安装日志写到桌面**：每次一键安装都会在桌面生成 `40HX安装日志-YYYYMMDD-HHMMSS.log`，初始阶段与重启后的
  登录续跑写入同一个文件（包含界面日志、官方安装器输出与校验结果），结束 / 失败都会写入结尾标记；桌面不可写时
  自动退回 `%LOCALAPPDATA%\CMP40HX-Unlock\logs\`。

**自检与文档**
- `--selftest` 新增 `t_driver_lookup`（官方最新驱动接口解析：选最新版、忽略非官方域名、us/intl/cn 镜像、
  失败回退内置镜像、环境变量禁用）与第 27 项 `t_driver_uninstall_progress`（含中英文 pnputil 解析、卸载驱动入口、
  动画步骤弹窗、结果清单汇总、桌面安装日志写入、按钮位置与标签页断言，共 28 项）；`--gui-selftest` 增加标题
  `小小怪40HX一键解锁工具` 断言、标签页“一键运行”与“卸载显卡驱动”按钮（与“清除所有改动”同列）断言。
- `使用说明.txt`、`README.md`、工具 `README.md`、`一键还原使用说明.md`、`docs/08-上游v3.2.1-修复指南.md` 同步更新。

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
