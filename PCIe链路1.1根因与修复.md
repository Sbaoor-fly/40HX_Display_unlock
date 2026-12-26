# PCIe 链路停在 1.1（Gen1）的根因诊断与修复方案

> **后续复核（2026-12-25 15:35，见文末“补记”）**：下文是 13:xx 的**历史诊断**。
> 当时旧版安装器兼容问题已经修复；最新实测只读 RM 探针（与 `-gen3-status` 同一读取路径）返回
> `cur=Gen3 x16 max=Gen3 x16`，CUDA H2D 11.32～11.56 GB/s、D2H 9.40～9.70 GB/s，实际链路已是 Gen3。
> 目前剩下的工具缺陷是 **`linkspeed_guard_install.ps1` 的 `$Action`/`$action` 同名冲突**，
> 只导致 `40HX RMPcieLinkSpeed Guard` 注册失败，不是 Gen3 重训失败。详见文末补记。

- 诊断时间：2026-12-25（只读取证；修复动作需管理员权限执行）
- 机器：Windows 11 Build 26200 x64 / UEFI / ASUS CMP 40HX（TU106，EFI 已切 DEVID → `1F07`，系统显示为 NVIDIA GeForce RTX 2070）
- 驱动：NVIDIA 官方 621.47（32.0.16.2147），GSP 关闭（`RmDisableGspLoad=1` / `EnableGpuFirmware=0`）

## 结论（一句话）

**EFI 与 Gen3 能力解锁本身正常（`max=Gen3`、`genInfo cap=Gen3`、`speedChangesDisabled=false`），但系统里部署的 `C:\ProgramData\CMP40HX-Unlock\Agent\40HXInstaller.exe` 是旧版（SHA256 `7c1d00e0…`，只认 `10DE:1F0B`），而显卡 DEVID 已经切到 `1F07`：旧安装器执行 `-gen3` 时找不到 40HX（`No NVIDIA CMP 40HX found via nvlddmkm RM escapes`），从不调用 `SET_PCIE_SPEED` 重训链路；同时“40HX PCIe Gen3 Bring-up”登录任务也没有注册，重启后没有任何程序去开 Gen3，所以链路一直停在 Gen1（GPU-Z 显示 1.1）。**

`RMPcieLinkSpeed=5` 只让驱动保留 Gen3 能力，它不是“自动切 Gen3”的开关；每次开机需要由安装器通过 RM 发 `NV2080_CTRL_CMD_BUS_SET_PCIE_SPEED`（`0x20801805`）。该调用还需要管理员权限（非管理员返回 `0x1B NV_ERR_INSUFFICIENT_PERMISSIONS`）。

## 取证记录

| 项目 | 实测结果 |
|---|---|
| 显卡 PCI ID | 仅 1 张独显 `10DE:1F07`（驱动识别名 NVIDIA GeForce RTX 2070），另有 Intel UHD P630 核显 |
| EFI Gen3 解锁状态（`40HXInstaller.exe -gen3-status`） | `cur=Gen1 x16 max=Gen3 x16 BAR1=8192 MiB (genInfo cap=Gen3 cur=Gen1 gpu=Gen1 speedChangesDisabled=false)` |
| GPU-Z / `nvidia-smi` | Gen1 x16（`nvidia-smi` 的 `pcie.link.gen.gpumax` 也显示 1，仅作参考；以 `-gen3-status` 与带宽为准） |
| CUDA 带宽实测（P8 空闲与 P0 100% 负载均测） | H2D 3.30 GB/s、D2H 3.31 GB/s ≈ Gen1 x16（Gen2 ≈ 6.7，Gen3 ≈ 12–13 GB/s） |
| 注册表显示类键 `0004` | `MatchingDeviceId=pci\ven_10de&dev_1f07`，`RMPcieLinkSpeed=5`（已写入且有效），`EnableGpuFirmware=0`，`RmDisableGspLoad=1`，`DevicesConnected=256` |
| 已部署安装器 | `C:\ProgramData\CMP40HX-Unlock\Agent\40HXInstaller.exe` 7,595,520 B，文件版本 3.0.0.0，SHA256 `7c1d00e040a3ac7a549aeac75ea3316fd245de26c4e514a93b2bee032453960c`，只有 `-gen3-enable` / `GEN3.CFG`，**没有** `-devid-swap` / `DEVID.CFG` |
| 旧安装器源码证据 | `_src/cmpunlocker-00051c8/windows/tools/40hxcore/rm_windows.go:383` 只匹配 `0x1F0B10DE` |
| 上次重训结果 | `C:\ProgramData\40HXUnlock\gen3_status.txt`（12:52）：`FAILED: No NVIDIA CMP 40HX found via nvlddmkm RM escapes` |
| 计划任务 | `40HX PCIe Gen3 Bring-up` 未注册；`40HX RMPcieLinkSpeed Guard` 未安装；无任何 40HX/CMP/Gen3 任务 |
| 其他环境 | 电源计划“高性能”，快速启动关闭（`HiberbootEnabled=0`），PCIe ASPM 交流/直流=0 |
| 手动实测 | 自编探针（Go，调用 40hxcore）非管理员执行 `TrainPcieGen3` → `SET_PCIE_SPEED(2) -> status=0x1b`（权限不足，符合预期） |
| 参考包 v3.1.5 安装器 | `40hx解锁整合(2070,DP,官驱)测试版v2\40HXInstaller.exe` 7,675,392 B，SHA256 `78e9b034…`，支持 `-devid-swap` / `DEVID.CFG`，能识别 1F07/1F06 并重训 |

排除项：不是 EFI 没解锁（Gen3 能力与 fuse 清除都正常）、不是 `RMPcieLinkSpeed` 没写（=5）、不是电源/ASPM/快速启动问题、不是驱动没装或链路被降速（P0 满载仍 3.3 GB/s）。

## 修复步骤（需要管理员权限）

1. **替换安装器**：用参考包 v3.1.5 的 `40HXInstaller.exe` 覆盖
   `C:\ProgramData\CMP40HX-Unlock\Agent\40HXInstaller.exe`
   （可先在 ⑥ 页“官方 40HXInstaller.exe”处选择参考包里的 v3.1.5 exe，让工具做 SHA256 校验并复制；或直接以管理员复制）。
2. **注册登录任务**：用 v1.3.6 工具 ⑥ 页重新“应用 Gen3 与电源优化”（会自动注册 SYSTEM 登录任务 `40HX PCIe Gen3 Bring-up`，登录 +15 秒执行 `Agent\40HXInstaller.exe -gen3 -silent`，并安装 `40HX RMPcieLinkSpeed Guard` 守护）；或运行
   `powershell -ExecutionPolicy Bypass -File assets\vendor\register_gen3_task.ps1`
   （工具已内置拦截：当前是 1F07/1F06 且安装器不支持 DEVID 时会拒绝注册并红字提示）。
3. **立即重训一次**：以管理员身份执行
   `C:\ProgramData\CMP40HX-Unlock\Agent\40HXInstaller.exe -gen3`
   （可选 `-log <文件>` 看输出；成功后 `gen3_status.txt` 应为 `SUCCESS:`）。
4. **验证**：`40HXInstaller.exe -gen3-status` 应显示 `cur=Gen3 … max=Gen3`；CUDA H2D 应升到约 12–13 GB/s；之后重启验证登录任务能自动把链路拉回 Gen3（若仍偶发失败，点“安装 Gen3 自动重试”）。
5. 若希望最小改动：只做第 1、3 步也能在本次把链路拉到 Gen3，但不注册登录任务则下次重启仍会回到 Gen1。

## 工具侧已做的改进（v1.3.6）

- `core.detect_installer_kind()` 新增 `legacy` 类型及 `devid_aware` 等字段；新增 `installer_devid_problem()` 与 `deployed_installer_info()`、`read_gen3_status()`。
- `register_gen3_task()` 在“当前显卡 1F07/1F06 + 安装器不支持 DEVID”时直接拒绝注册；在 1F0B 上仅警告。
- `gen3_report()` / `--gen3-report` 新增 `deployed_installer` 与 `gen3_status`，本次实测报告 5 条问题（任务未注册、非管理员未查 ESP、守护未安装、安装器旧版不兼容、上次重训 FAILED）。
- ⑥ 页安装器校验对不兼容情况红字提示，v3.1.0 / legacy 橙色提示。
- 自检 13 项全部 PASS；打包 exe `--selftest` PASS、`--gui-selftest` tab 0/1/2 均 `GUI_OK`；`release/CMP40HX_DisplayUnlock_Tool.exe`（11,967,215 B，SHA256 `5e202563f471fbae6a00b895dcdc736c399d448e50be90896cfc41747e7616d6`）。

## 补记：2026-12-25 15:35 复核（v1.3.8）

- 历史结论中的“旧版安装器 / 任务未注册”已被后续操作解决：13:31:47 与 13:44:08 的日志
  `OK: registered '40HX PCIe Gen3 Bring-up' -> C:\ProgramData\CMP40HX-Unlock\Agent\40HXInstaller.exe -gen3 -silent`
  表明 Gen3 登录任务已注册；13:33:52 系统启动，13:34:36
  `C:\ProgramData\40HXUnlock\gen3_status.txt` 写入 `SUCCESS: 1/1 CMP 40HX GPU(s) trained to PCIe Gen3 (8.0 GT/s)`。
- 本次只读 RM 探针 `gen3tool.exe status`：`cur=Gen3 x16 max=Gen3 x16 BAR1=8192 MiB
  (genInfo cap=Gen3 cur=Gen3 gpu=Gen1 speedChangesDisabled=false)`。
  CUDA 带宽：空闲 `H2D 11.32 GB/s / D2H 9.40 GB/s`；25 秒满载期间 GPU 100%、P0、功耗 42 W，
  `H2D 11.56 GB/s / D2H 9.70 GB/s`。已超过 Gen2 x16 理论上限（8 GB/s），确认当前确为 Gen3 x16；
  此前 Gen1 时同一脚本只有 `3.30 / 3.31 GB/s`。
- `nvidia-smi --query-gpu=pcie.link.gen.current,pcie.link.gen.gpumax,...` 现在仍报
  `current=1, gpumax=1`（与 RM 和实测带宽相反），在本机 DEVID 切换 / 非 GSP 环境下不能据此判断
  “解锁失败”。应以 RM 的 `-gen3-status`/`cur=Gen3` 加 CUDA 带宽为准。
- 新发现的工具缺陷：13:31:52、13:44:11 两次应用时 `linkspeed_guard_install.ps1:21` 都报
  `无法验证此变量，因为值 MSFT_TaskExecAction 不是变量 Action 的有效值`，
  因而 `40HX RMPcieLinkSpeed Guard` 未安装。原因是脚本的
  `param([ValidateSet('Install','Remove')][string]$Action)` 与第 21 行
  `$action = New-ScheduledTaskAction ...` 在 PowerShell 中同名（大小写不敏感），
  给带 ValidateSet 约束的参数字变量赋 CIM 对象失败。它与 Gen3 登录任务注册是两条路径。
- v1.3.8 已将局部变量改为 `$taskAction`，并在 `--selftest` 增加参数/局部变量同名防回归；
  该修复需要重新运行工具（覆盖 Agent 文件不必要，脚本是内置于 exe 的）。
- v1.3.8 验证：源码与重新打包的 exe `--selftest` 均为 14 项 PASS；打包 exe 的 `--gui-selftest`
  tab 0/1/2 均为 `GUI_OK`；5 个计划任务 PowerShell 脚本 AST 解析通过；修正后的
  `linkspeed_guard_install.ps1` 在 `Register-ScheduledTask` 被 mock 的测试中成功生成并回读
  `powershell.exe … linkspeed_guard_run.ps1` 动作（未创建真实任务）；非管理员直接实跑则在
  `Register-ScheduledTask` 处得到预期的“拒绝访问”，不再出现 `MSFT_TaskExecAction` /
  `变量 Action` 报错，说明已通过变量赋值阶段。新包：
  `CMP40HX-Tool/release/CMP40HX_DisplayUnlock_Tool.exe`，14,933,665 字节，SHA256
  `a64c62b02a43307ea975cdfe0252b664ef1b6d4bb1522cc9e240d782e8d8e531`。
- 待用户在**管理员权限**的新版工具里点一次“应用 Gen3 与电源优化”，确认
  `40HX RMPcieLinkSpeed Guard` 注册成功并可查看 `C:\ProgramData\CMP40HX-Unlock\logs\linkspeed_guard.log`。

### 追加：v1.3.9 修复新 exe 的“无法创建临时文件夹”

- v1.3.8 的 PowerShell 修复正确，但重新打包后的
  `release\CMP40HX_DisplayUnlock_Tool.exe` 被本机 DSH 工作区继承的
  **Low Mandatory Level** 标记，导致非管理员双击时 PyInstaller 单文件引导器
  在进入 Python 的 `_maybe_elevate()` 之前就失败。英文 console 诊断包的原始报错：
  `[PYI-2224:ERROR] Could not create temporary directory!`；用户看到的对应中文为
  “无法创建临时文件夹”。这不是 PowerShell 守护脚本、GPU 或 Gen3 的问题。
- 证据：DSH 工作区目录及其子文件/目录带
  `Mandatory Label\Low Mandatory Level:(OI)(CI)(NW)`，而 `%TEMP%` 是正常的
  Medium 标签；PyInstaller 需要先在 `%TEMP%` 创建 `_MEIxxxx` 再运行 Python。
  用相同 exe 的副本测试：继承 Low 标签 → 默认 `%TEMP%` 启动失败（rc=-1）；
  仅对该副本 `icacls /setintegritylevel Medium` → 同一默认 `%TEMP%` 启动并
  `SELFTEST RESULT: PASS`；放到工作区外（自然继承 Medium）的副本也直接 PASS。
  把子进程的 TEMP 指向工作区内 Low 标签临时目录也能启动，进一步隔离出是
  完整性标签/临时目录写入权限，而非打包内容损坏。
- v1.3.9 的 `build.py` 新增 `restore_medium_integrity()`：打包/复制完成后对
  `dist` 与 `release` 的最终 exe 执行 `icacls <exe> /setintegritylevel Medium`。
  只校正交付 exe 的完整性标签，不改工作区 ACL，不修改系统目录或计划任务。
- 最终验证（默认 `%TEMP%`，非管理员）：打包 exe `--selftest` rc=0、14 项 PASS；
  `--gui-selftest` tab 0/1/2 均 `GUI_OK`；icacls 回读 release/dist exe 均为
  `Mandatory Label\Medium Mandatory Level`。最终 v1.3.9 产品：
  `CMP40HX-Tool/release/CMP40HX_DisplayUnlock_Tool.exe`，14,934,680 字节，
  SHA256 `bd65aef5f23d1092c260986feff0ee1fb509f9db4f5b3ed27a1c2c26e281f0cc`。
  请使用这个 v1.3.9 文件；v1.3.8 的 a64c… 成品已被取代。

### 追加二：v1.3.10 修复 `一键还原所有设定.cmd` 的注册表回滚失败

- 16:09 用户以管理员运行 v1.3.9 版还原脚本，日志在
  `reset-backups\reset-20261225-160905\reset-all.log`：备份、Gen3/电源/ESP、BootNext、
  解锁 Boot 项、`\EFI\40HX-DIAG`/`\EFI\40HX`、`40HX PCIe Gen3 Bring-up` 任务均已成功清理；
  只有第一步 `core.rollback_registry()` 调 `rollback_registry_overrides.ps1` 退出码 1：
  `No display class key matching CMP 40HX (VEN_10DE&DEV_1F0B / 1F06 / 1F07) found`。
  脚本按设计保留了 `%LOCALAPPDATA%\CMP40HX-Unlock`（含 `last-apply.json` 与写前 `.reg`）
  及两个 ProgramData 目录，当前为“部分还原、未删除恢复数据”，不能直接把它当成功；
  在修复前不要重启/重新应用，写前备份仍在。
- 根因：RTX 2070 模式下当前显示类键 `0004` 只有
  `MatchingDeviceId=pci\ven_10de&dev_1f07`、`DriverDesc=NVIDIA GeForce RTX 2070`，
  `PNPDeviceID` 为空；厂商回滚脚本只按 `SUBSYS_88041043` / `CMP 40HX` 的 strong 描述匹配，
  漏掉当前键而直接 throw，导致既没删实验值也没执行随后写前 `.reg` 的 `reg import`。
  `core` 自己的检测知道 0004 是 live CMP（`Enum\PCI` 的 `SUBSYS_88041043` + `Driver` 指针），
  但厂商回滚脚本没有使用这个 live 判据。回滚日志内实际查询显示 `RMPcieLinkSpeed=5` 仍在，
  `EnableGpuFirmware=0` 等实验值仍在。
- 修复：
  1. `rollback_registry_overrides.ps1` 新增 `$liveIndices`：枚举
     `HKLM\SYSTEM\CurrentControlSet\Enum\PCI` 的 `VEN_10DE&DEV_1F0B/1F07/1F06`（非 1F0B 需
     `SUBSYS_88041043`），沿实例 `Driver` 指针解析 `{4d36e968-…}\0004` 显示类键；匹配时既认原
     strong 描述也认 live 索引，不误伤真正的 RTX 2070。PowerShell AST 解析 0 错误。
  2. `CMP40HX-Reset-All.py` 不再依赖 strict PowerShell：新增 `rollback_registry_direct()`，
     按 `last-apply.json` 的 `indices` + 写前 `.reg` 文件名 + 当前 core 识别的 CMP 键，
     用 Python `winreg` 直接删 22 个实验值、恢复 `AdapterType=1/EnableMsHybrid=1` 基线，
     再 `reg import` 原始 `.reg`（原 vbios/RMI2cValidatedPortMask 等）；
     成功后重命名 `last-apply.json`。失败时仍不删数据目录/备份，可原样重跑。
- 当前可执行修复：再次双击同目录 `一键还原所有设定.cmd`（建议用管理员）。第一次失败没有删除
  `last-apply.json` 和写前 `.reg`，重跑会生成新的 `reset-backups\reset-...`，自动完成剩余注册表回滚与
  数据清理；无需先复位备份。完成标志为出现 `reset-result.json` 且 `status=success`，然后再手动重启。
- v1.3.10 源码与重新打包 exe（默认 `%TEMP%`、非管理员、Medium 标签）`--selftest` 均 14 PASS；
  最终产品 `CMP40HX-Tool/release/CMP40HX_DisplayUnlock_Tool.exe`，14,934,934 字节，
  SHA256 `e305d5da5b1d106d64340d63865d9671b51048c178724a3ee5319e76abe4248e`。

### 追加三：v1.3.11 默认选择 allinone EFI + 强制连接 J5

- 用户确认真机目前需要勾选“强制连接 J5”（写 `DevicesConnected=0x100`）才能正常出图/开机。
  按上游/参考包核查：`-ForceConnectJ5` 来自 cat3399 的 `apply_registry_overrides.ps1`；
  参考整合包 v2 的 `apply-display-registry.ps1` **没有**这个开关并会无条件删除 `DevicesConnected`；
  Cyridd 官方 v3.1.5 源码/安装器也没有该设置。它是 J5(DVI-D/HDMI) DDC/EDID 读不到时的降级兜底，
  J1 原生 DP 路线应取消勾选。
- v1.3.11：`app.DEFAULT_EFI_BUILTIN="allinone"`、`app.DEFAULT_FORCE_J5=True`。
  无 config / 旧 config 没记录这两项时，默认选中内置
  `40HXUNLK-v3.1.5-allinone-silent-display.efi` 并勾选强制连接 J5；
  已保存的 `force_j5:false`、`v310/v300` 或自定义 EFI 仍尊重原选择。
- 验证：源码 `--selftest` 15 项 PASS；打包 exe `--selftest` 15 项 PASS、Medium 标签；
  全新临时 `LOCALAPPDATA` 下打包 exe `--gui-selftest` 输出 `GUI_OK`、`force_j5=True`、
  `efi_builtin=allinone`，efi_hint 指向 `40HXUNLK-v3.1.5-allinone-silent-display.efi`；
  另用临时 config 写 `force_j5:false` + `efi_builtin:"v310"` 验证恢复后仍为 False / v310。
- 最终 v1.3.11 产品 `CMP40HX-Tool/release/CMP40HX_DisplayUnlock_Tool.exe`，14,936,568 字节，
  SHA256 `7e588f5353b621ce23dd57e0fc80a1663d6796a3de0ee2f35ee76547bdf5c77b`。
