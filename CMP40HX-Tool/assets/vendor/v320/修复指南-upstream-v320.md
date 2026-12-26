# 40HX 解锁整合包 · 修复指南（v3.2.0 一键版）

> 用于出问题时：一键校验红字/黄字、黑屏、Gen3 / 显示 / 驱动异常、开不了机。  
> 正常安装请看《使用说明.md》，无需阅读本文。  
> 本包基于上游 **CMP40HX-Windows-v3.2.0**：旧版 `GEN3.CFG` 已无效（FULL EFI 始终执行 Fuse）；显示解锁改为官方 `DISPLAY.CFG` + `CMP40HXDisplayBackupV1` 备份。

## 0. 快速定位

| 现象                                                | 跳转到                            |
| ------------------------------------------------- | ------------------------------ |
| 一键校验有红色失败项或黄色提醒                                   | [1. 常见故障修复](#1-常见故障修复)         |
| 重启后黑屏 / 主屏不亮                                      | 1.1                            |
| 提示“40HX Unlock 不是第一启动项”                           | 1.2                            |
| Gen3 没生效 / `FAILED 0x56` / `nvlddmkm not running` | 1.3                            |
| 方案 A 提示“未能获取 NVIDIA 官方驱动安装包”                      | 1.4                            |
| 方案 A 驱动安装失败 / 回滚后显卡没驱动                            | 1.5                            |
| Secure Boot / Legacy / BitLocker / 包不完整报错         | 1.6                            |
| 睡眠/待机后解锁失效                                        | 1.7                            |
| 卸载或回滚后感觉不干净                                       | 1.8                            |
| 34 SM 的卡显示 RTX 2060 SUPER                         | 1.9                            |
| 为什么不能锁 P 状态 / 删 `DisableDynamicPstate`            | 1.10                           |
| 提示“整合包目录已不在”或固定运行目录不完整                            | 1.11                           |
| 显示解锁失败 / `-display-enable` 报错 / 显示注册表不一致          | 1.12                           |
| 从旧版整合包（v3.1.5-v2）升级注意                             | 1.13                           |
| 开机蓝屏 `0xc000000f` / 找不到 `\EFI\40HX\40HXUNLK.EFI`  | [2. 引导损坏应急修复](#2-引导损坏应急修复)     |
| 不用一键版，想纯手动安装/切换                                   | [3. 纯手动安装与切换路线](#3-纯手动安装与切换路线) |
| 固件看不到启动项 / 需要 U 盘引导兜底                             | [4. 应急 U 盘](#4-应急-u-盘)         |
| 日志、报告位置与 v3.2.0 日志字段                              | [5. 日志与报告位置](#5-日志与报告位置)       |

> 通用原则：**先看 `一键校验.cmd` 的“建议”列**；多数问题重跑 `一键安装.cmd` 即可自动修复。  
> 重跑前一键安装前，建议先重启一次，排除“系统有待重启更新/驱动占用”的干扰。

---

## 1. 常见故障修复

### 1.1 重启后黑屏 / 主屏不亮

1. **方案 B**，或**方案 A 装好驱动后的第二次重启**：把主屏 **DP 线插到 40HX 的 J1 口**（不是 DVI/HDMI 口），断电重新插紧后重启一次；屏幕应亮起并回到 2560x1440@144。
2. **方案 A 第一次重启后**：40HX 暂时没有匹配驱动（DEVID 已切成 1F07/1F06），不输出画面；**显示器应先接主板/核显视频口或副屏**；登录后续跑任务会自动静默安装官方驱动，再调用官方 `-display-enable-swap` 写入 `DISPLAY.CFG` 并自动重启一次。
3. 若进入了 Windows，但校验说“本次开机没有经过 40HX Unlock”或“缺少 FUSE_DISPLAY_V2 READY”：说明没走解锁启动项，或 `DISPLAY.CFG` 未生效。重跑 `一键安装.cmd` 把 `40HX Unlock` 置顶、重写 `DISPLAY.CFG`，再**完全关机**后开机。
4. 若 BIOS 里根本没有 `40HX Unlock`：重跑 `一键安装.cmd`，仍没有则按第 4 节用 U 盘应急引导。

### 1.2 校验提示“40HX Unlock 不是第一启动项”

1. 最简单：重跑 `一键安装.cmd`，会自动把它设为第一启动项。
2. 纯手动：管理员命令行执行（`{GUID}` 换成校验结果显示的 GUID）：  
   `bcdedit /set {fwbootmgr} displayorder {GUID} /addfirst`
3. 改完重启，登录 60 秒后再运行 `一键校验.cmd`。

### 1.3 PCIe Gen3 没到 / 状态 `FAILED 0x56` / `nvlddmkm not running`

1. 登录系统后先等 1–2 分钟：已注册的登录任务每约 5 秒重试一次，到 Gen3 即停，最长 20 分钟。
2. 等完再运行 `一键校验.cmd`。仍失败则管理员命令行手动补一次：  
   `C:\ProgramData\40HXUnlock\install\bin\40HXInstaller.exe -gen3`
3. 也可运行 `tools\manual\gen3-retry.cmd`（双击，UAC 点是）确认登录任务带自动重试（窗口会显示 OK；`tools\manual\gen3-retry.cmd -Restore` 可还原官方单次动作）。
4. 若一直是 `0x56`：多为驱动版本不匹配，换 NVIDIA 官方 **621.40 / 621.47**（方案 A），或对应支持 1F0B 的魔改驱动（方案 B）。
5. 查看状态：`C:\ProgramData\40HXUnlock\gen3_status.txt`。
6. 注意：v3.2.0 的 Gen3 由 `RMPcieLinkSpeed=0x5` + 登录任务驱动，**不再使用 `GEN3.CFG`**（FULL EFI 始终执行 Fuse）；`cur=Gen3` 在个别机器可能误报；最硬的判定是测 GPU↔主机拷贝带宽（clpeak / CUDA-Z 等）：H2D ≈12–13 GB/s 为真 Gen3，≈6–7 为 Gen2，≈2.5–3.2 为 Gen1。空闲时 `pcie.link.gen.current=1` 可能只是节能降速，负载下会回到 Gen3。

### 1.4 方案 A 提示“未能获取 NVIDIA 官方驱动安装包”

任选一种后重跑 `一键安装.cmd`：

1. 浏览器下载官方 621.40：  
   `https://us.download.nvidia.com/Windows/621.40/621.40-desktop-win10-win11-64bit-international-dch-whql.exe`
2. 把下载好的 `.exe` 放进整合包的 **`data\drivers\`** 文件夹（或 `C:\ProgramData\40HXUnlock\driver\`）。
3. 或改用方案 B（保留现有魔改驱动，不需要官方驱动）。
4. 若不想自动下载，可加参数 `-NoDownload`，只使用本地已有的驱动安装包。

### 1.5 方案 A 驱动安装失败 / 自动回滚后显卡没驱动

1. 第 1 次安装不带 `-clean`（保留其它 NVIDIA 显卡驱动）；失败且本机没有其它 NVIDIA 显示卡时，第 2 次重试才追加 `-clean`。
2. 仍失败多因旧魔改驱动残留或系统待重启：先重启一次，再重跑 `一键安装.cmd`（仍选方案 A）。
3. 仍不行：用 DDU 清理 NVIDIA 驱动后重启，再重跑 `一键安装.cmd`；或改用方案 B（先装 RainCandy 等魔改驱动）。
4. **自动回滚不含显卡驱动**：若回滚后设备无可用驱动，方案 A 重跑会自动安装官方驱动；方案 B 需手动装回魔改驱动。
5. 装驱动前关闭杀毒的“驱动拦截/自我保护”，保持联网，不要用睡眠/待机。
6. 安装器报错日志：`%TEMP%\40HX_installer.log` 或 `C:\Windows\SystemTemp\40HX_installer.log`。

### 1.6 Secure Boot / Legacy / BitLocker / 包不完整报错

- **Secure Boot 开启**：进 BIOS 关闭 Secure Boot；或把已签名的 `40HXUNLK.signed.efi` 放到 **`bin\`**（跟 `40HXInstaller.exe` 同目录；旧位置整合包根目录也兼容，运行副本会自动放到 `install\bin\`）。
- **Legacy/CSM**：进 BIOS 改为 UEFI 启动；MBR 磁盘可用 `mbr2gpt` 转 GPT。
- **ESP 挂载失败 / 开了 BitLocker**：先在管理员命令行执行 `manage-bde -protectors -disable C:` 并重启，装完后再 `manage-bde -protectors -enable C:`。
- **提示整合包核心文件哈希不符 / 缺少脚本**：重新完整解压 ZIP（不要在压缩包里直接运行），确认杀毒软件没有隔离文件；可运行 `tools\verify_source.ps1` 检查清单。
- **只是改过说明文档（`使用说明.md` / `修复指南.md`）就提示清单不一致**：本版已把 `.md`/`.txt` 说明文档从“硬失败”降为“提醒”——脚本、工具、二进制、EFI、V19 仍严格校验，文档被本地编辑/重排时安装会给出黄色提醒并继续，校验的“整合包完整性清单”项变为 `warn`。如需完全一致，可从新包复制说明文档或用新包 `SHA256SUMS.txt` 重新生成（`tools\verify_source.ps1` 本人仍是严格模式）。
- **提示找不到 UEFI 或无法写入 ESP**：确认系统是 UEFI 启动、ESP 未被只读挂载、杀软未拦截；排查后重跑 `一键安装.cmd`。

### 1.7 睡眠/待机后解锁失效

- 不能使用睡眠/待机（S3）：待机会给显卡断电，易失性解锁（+2 SM、DEVID、Gen3、显示）全部丢失。
- 一键安装已把睡眠设为“从不”、关闭休眠/快速启动；若仍睡了，**重启一次**即恢复（注册表键仍在，不用重写）。
- 若重启后仍异常，手动检查电源选项或运行 `powercfg /change standby-timeout-ac 0`，再重启。

### 1.8 卸载/回滚后感觉不干净

1. 先重启一次，再重新运行 `一键卸载.cmd`（提示残留多为文件被占用）。
2. 一键卸载会先调用官方 `40HXUninstaller.exe -y`（按 `CMP40HXDisplayBackupV1` 还原显示注册表，清理 `DISPLAY.CFG`/`DEVID.CFG`/`REBAR.CFG`/日志/EFI/任务/启动项），再核验补齐旧版残留与一键版目录。
3. 仍提示 ESP 残留：以管理员身份挂载 ESP（`mountvol S: /s`）检查 `S:\EFI\40HX`，或参考第 2 节在恢复环境里删除。
4. 想撤销卸载：用 `一键回滚.cmd` 回到卸载前快照（若卸载时加了 `-KeepBackup`；否则跑 `一键安装.cmd` 重装）。
5. 卸载后 `40HX Unlock` 启动项/任务仍存在：重跑 `一键卸载.cmd`，或在管理员命令行 `bcdedit /enum firmware` 找到后 `bcdedit /delete {GUID} /f`。
6. 共享的 WinRing0 / ThrottleStop 服务与文件按上游 v3.2.0 策略保留不删；要更换/移除 NVIDIA 驱动请用 DDU 或设备管理器，一键卸载不负责驱动。

### 1.9 34 SM 的卡显示 RTX 2060 SUPER 正常吗？

正常。这张卡硬件上 2 个 TPC 已熔断，`sms=34`，DEVID 自动映射为 1F06（RTX 2060 SUPER 规格）；显示解锁、Gen3、官方驱动均可用。EFI 日志中 `FUSE_SHADOWS ... tpc_unlk=0 sms=34` 不是解锁失败。

### 1.10 为什么不能用 `DisableDynamicPstate=1` 这类静态 P 状态锁？

它在驱动加载时即锁死 P 状态，登录后的 Gen3 重试每次都会得到 `SET_PCIE_SPEED ... status=0x56`，链路停在 Gen1。  
本包安装/校验/卸载都已把它当作冲突键清除；若你手动改过注册表，重跑 `一键安装.cmd` 即可清掉。

### 1.11 提示“整合包目录已不在”或固定运行目录不完整

1. 安装完成后删除/移动整合包是允许的，只影响以后手动双击校验/卸载。
2. 若校验提示 `C:\ProgramData\40HXUnlock\install` 缺失或哈希不符：重新解压完整整合包，双击 `一键安装.cmd` 重建运行副本（不会重新下载驱动，除非方案 A 需要）。
3. 不要手动删改固定运行目录里的文件；其权限已收紧为 SYSTEM/Administrators 可写。

### 1.12 显示解锁失败 / `-display-enable` 报错 / 显示注册表不一致

v3.2.0 显示解锁由官方安装器负责（一键安装会自动调用），写入 `CMP40HXDisplayBackupV1` 备份 + 16 显示键 + `vbios`(V19) + `DISPLAY.CFG`。常见报错与处理：

1. **“请先运行 -display-disable，再切换设备 ID / 请先用 -display-disable 还原之前的设置”**：已有官方显示配置未还原。管理员运行 `bin\40HXInstaller.exe -display-disable`，完全关机后再走 `40HX Unlock`，然后重跑 `一键安装.cmd`。
2. **“refusing to overwrite existing vbios / backup / RmDisableGsp…”**：设备键上有旧版整合包（v3.1.5）自写的无备份显示键，或残留冲突键。直接重跑新版 `一键安装.cmd` 会自动清理旧残留后重新启用；手动路线可先运行 `tools\manual\apply-display-registry.cmd`（也是先复位再调用官方命令）。
3. **“NVIDIA 驱动未就绪 / install the NVIDIA driver for the active PCI ID first / nvlddmkm”**：当前设备 ID 没有绑定运行中的显示驱动。方案 B 装好 RainCandy 魔改驱动；方案 A 先在 1F07/1F06 上装好官方驱动，再重跑 `一键安装.cmd`（或 `apply-display-registry.cmd`）。
4. **“display requires the ASUS CMP 40HX with SUBSYS_88041043” / “no matching ASUS CMP 40HX driver instance (CC_0302)”**：显示解锁仅支持 ASUS CMP 40HX（SUBSYS 8804）；脚本不会也不能强写其它卡。
5. **“Update FULL EFI before enabling display” / “EFI at … differs from the selected image”**：ESP 上不是 v3.2.0 FULL EFI 或与安装器内嵌映像不一致。重跑 `一键安装.cmd` 重装 EFI；如用已签名 sidecar，确认它放在 `bin\40HXUNLK.signed.efi` 且是同一版本 FULL 镜像签名。
6. **校验提示 `DISPLAY.CFG` 内容不符 / 缺少 `CMP40HXDisplayBackupV1` / 16 显示键不一致**：运行 `一键安装.cmd` 修复（内部会 `-display-disable` 后重新启用）；修复后必须**完全关机再走 40HX Unlock**，让 EFI 读取 `DISPLAY.CFG`。
7. **EFI 日志：`FUSE_GATE=4`（而不是 7）或缺少 `FUSE_DISPLAY_V2 READY`**：说明本次开机没有启用 ASUS 显示配置（`DISPLAY.CFG` 缺失/写错/还是旧 EFI）。重跑一键安装并重启；日志应为 7 条 `FUSE_GATE` 且有 `FUSE_DISPLAY_V2 READY devid=… sms=… swap=…`。
8. **DP 口不亮但注册表/CFG 都通过**：把主屏 DP 线插到 40HX 的 **J1 口**（不是 DVI/HDMI），断电重插紧；`nvidia-smi --query-gpu=display_active` 为 `Enabled` 才说明显卡在驱动层面点亮了显示器。可运行 `python display\verify_display_state.py` 检查实际信号/EDID（需 64 位 Python 3.9+ 与真实显示器）；`bin\40HXInstaller.exe -display-status` 可免显示器检查 EFI/驱动/V19。
9. **想停用显示解锁**：管理员运行 `bin\40HXInstaller.exe -display-disable`（按官方备份还原并写 `DISPLAY.CFG=0`），完全关机后走 `40HX Unlock`。

### 1.13 从旧版整合包（v3.1.5-v2-r4 及更早）升级

1. 旧版使用“v3.1.5 合并 EFI + 自写 `vbios`/16 显示键 + `GEN3.CFG`”，没有官方 `CMP40HXDisplayBackupV1` 备份与 `DISPLAY.CFG`。
2. 直接完整解压新版并双击 `一键安装.cmd`：脚本会先用官方 `-display-disable` 处理已有受管备份，再清理“无备份的旧版显示值/冲突键”，重写 `DEVID.CFG`，调用官方 `-display-enable(-swap)` 写入新配置，并删除旧 `GEN3.CFG`。
3. 完成后按提示重启（显示配置在开机 EFI 阶段生效）；校验应为 `v3.2.0`、7 条 `FUSE_GATE`、`FUSE_DISPLAY_V2 READY`。
4. 不要手动保留旧版 `GEN3.CFG` 或旧 `apply-display-registry.ps1`：新版脚本已改为调用官方命令。

### 1.14 144Hz/120Hz 操作时局部白色条纹 / 闪一下

**现象**：1440p@144Hz（或 120Hz）空闲正常，移动鼠标、滚动窗口时出现一条到半屏的局部白色条纹/噪点；240Hz+ 黑屏或纯白属另一问题（DSC / 高像素时钟，不在本修复范围）。

**根因**：V19 VBIOS 的 P-State 表里 `PS[0]`（空闲）显存 405 MHz、`PS[3]`（轻载）显存 5001 MHz，而 `PS[6]`（P0 重载）显存 7001 MHz；有操作时 GPU 在 P3↔P0 之间切换，显存 PLL 反复 5000↔7000 变频，正在扫帧的显示引擎瞬间取到错误数据 → 白条纹。静态 P 状态锁（`DisableDynamicPstate=1` / 控制面板“最高性能优先”）虽能压住闪屏，但会阻止 Gen3 重训（`SET_PCIE_SPEED 0x56`），不采用。

**修复**：本整合包在官方 `-display-enable` / `-display-enable-swap` 写入原版 V19 后，自动把注册表 `vbios` 中 `PS[0]/PS[3]` 的显存时钟统一改为 7001 MHz（12 字节 + 重算 ROM[3] 校验和，结果哈希 `3f943584…`）。P 状态仍可随负载切换（Gen3 重训正常），但显存时钟恒定，白条纹随之消失。

**处理**：

1. 直接重跑 `一键安装.cmd`（无需卸载驱动）；完成后 `一键校验.cmd` 应显示「V19 vbios 显存恒频修复版 …（P 状态切换不再触发显存跳频白条纹）」。
2. 若校验提示「V19 vbios 原版未打显存恒频修复」：说明系统里还是原版 V19，重跑 `一键安装.cmd` 即可自动补写（无需换驱动，也不会影响 Gen3）。
3. 验证：`40HXCheck.exe -json` 仍应为 `unlock_ok / gen3_reached`；`nvidia-smi --query-gpu=pstate,clocks.mem` 任意时刻显存均为 7000–7001 MHz，P 状态可正常在 P3/P0 间变化。
4. 如需回退到原版 V19：管理员执行 `40HXInstaller.exe -display-disable` 后再重新 `-display-enable(-swap)`（脚本会再次自动打补丁），或用 `一键回滚.cmd` 还原旧快照。
5. 若重跑 `一键安装.cmd` 在“复位旧显示策略”处失败并提示“官方 -display-disable 退出码 1 / 官方备份残留: 0000”：这是旧版补丁没有先还原 vbios 就调用官方还原（官方日志：`vbios changed since installation, preserving the image and backup`）。更新到本版后脚本会先把补丁版 vbios 还原成原版 V19 再调用 `-display-disable`，不会再出现；临时可手动执行 `40HXInstaller.exe -display-disable` 前先把 `vbios` 换回原版（或直接重跑本版一键安装）。


### 1.15 电源计划 / CPU 调校被改写（最小处理器状态、EPP、睿频、最大频率、异类线程调度）

**现象**：解锁（或运行过带“优化”的解锁工具）后，自己调校好的电源方案（例如最小处理器状态 100%、EPP 0、睿频 100%、处理器最大频率 5200 MHz）变成了接近“平衡”的默认值（最小处理器状态 5%、EPP 33、睿频 60、最大频率 5000 MHz 等），CPU 在游戏里长期只有 4.4 GHz 左右、1%Low 明显变差。

**先分清谁写的**（本包 r1 的核对结论）：

- 本整合包脚本**不写** `SUB_PROCESSOR` 下的任何值（最小/最大处理器状态、EPP、睿频模式、最大频率、异类线程调度策略等），代码里没有任何 `powercfg /set*valueindex` 写处理器子组，也没有写注册表 `PowerSettings`。
- 本包与上游安装器真正会碰的只有这几项：
  1. 上游 `40HXInstaller.exe` 会把**活动方案切到“高性能”**（`8c5e7fda-…`），并给当时的活动方案关掉 PCIe ASPM（`SUB_PCIEXPRESS ASPM=0`）；
  2. 本包第 8 步把活动方案睡眠设为“从不”、关快速启动、关休眠（避免待机丢易失解锁）。
- 整套处理器参数被重置成“平衡”风格的值，通常来自第三方“一键优化/加速”（安全软件、游戏加速器、Process Lasso 之类写电源配置）或 AMD 芯片组 Provisioning 包（AMD Provisioning Packages 设备 / AMD PPKG 重新安装时会改电源方案），也有工具用自带预设覆盖活动方案。上游安装器切到“高性能”本身不会改你原方案里的数值。

**r1 已加的保护**（`scripts\40hx-ui.ps1`、`scripts\40hx-backup-core.ps1`、`scripts\oneclick-install.ps1`）：

- 安装前记录原活动方案的 GUID/名称，并把该方案导出成 `power-scheme-<GUID>.pow` 与 `power-scheme.txt`（`powercfg /q` 全文），存进本次备份目录（`C:\ProgramData\40HXUnlock\oneclick\backup\<时间>\`）。
- 第 8 步若发现活动方案已被上游切走，**先切回安装前的原方案**，再在原方案上设睡眠=从不、关 ASPM（原值已记录）。
- `一键回滚.cmd` 按快照里的**原方案 GUID**（不是“当前活动方案”）还原睡眠、ASPM 并切回原方案。
- `一键校验.cmd` 的“电源设置”项会显示当前活动方案名，方便一眼看出有没有被别的工具切走。

**自查（管理员命令行）**：

```
powercfg /getactivescheme
powercfg /q SCHEME_CURRENT SUB_PROCESSOR
powercfg /q SCHEME_CURRENT SUB_PCIEXPRESS
reg query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\kernel\KGroups\00"
```

**恢复**：

1. 若只是活动方案被切走：`powercfg /list` 找到自己的方案 GUID，`powercfg /setactive <GUID>` 切回即可（参数没丢）。
2. 若方案参数已被改写：用备份里的 `.pow` 重新导入 —— `powercfg /import "C:\ProgramData\40HXUnlock\oneclick\backup\<时间>\power-scheme-<GUID>.pow"`（导入会生成一个新 GUID 的方案），再 `powercfg /setactive <新GUID>`。
3. 异类线程调度策略（双 CCD X3D 机型）：`powercfg /setacvalueindex SCHEME_CURRENT SUB_PROCESSOR 93b8b6dc-0698-4d1c-9ee4-0644e900c85d 3`，再 `powercfg /setactive SCHEME_CURRENT`（按需设置）。
4. 改好后 `powercfg /export D:\my-plan.pow <GUID>` 留一份，每次跑过“优化”类工具后再对照 `powercfg /q` 复核。

---

## 2. 引导损坏应急修复

> **仅在“装了解锁后开机引导出错”时使用**——正常使用请不要碰。  
> 适用范围：开机蓝屏报错 `0xc000000f` / `0xc000007b` / `0xc0000098`，提示找不到 `\EFI\40HX\40HXUNLK.EFI`，或卡在 40HX 解锁画面无法进系统。

### 2.1 原因与修复思路

解锁工具会往 **EFI 系统分区（ESP）** 写入解锁固件并注册一个固件启动项。极少数情况下（固件文件不完整、主板时序、人为中断），引导链会断在：

`开机 → 主板按 NVRAM 启动项去找 \EFI\40HX\40HXUNLK.EFI → 文件缺失/损坏 → Windows 引导管理器报 0xc000000f`

**核心原则：这不是系统坏了，是“引导入口”被卡住了。**  
修复 = ① 删掉卡住的 40HX 启动项与残留文件 → ② 恢复/重建 Windows 自己的 BCD 引导数据库。

你需要准备一个 **Windows 安装 U 盘**（官方媒体创建工具制作即可）；Ubuntu 等 Linux U 盘只能删文件，修不了 BCD。

### 2.2 首选：Windows 安装 U 盘

**Step 1 启动到恢复环境**

1. 插入 Windows 安装 U 盘，开机从它启动（选 `UEFI:` 开头的那一项）。
2. 看到安装界面后，点左下角 **修复计算机** → **疑难解答** → **高级选项** → **命令提示符**。

**Step 2 挂载 EFI 分区**

在命令提示符依次执行：

```bat
diskpart
list disk
select disk 0
list volume
```

找到类型为“系统”（ESP，FAT32，一般 100~500MB）的卷，记下卷号（例如 2），再执行：

```bat
select volume 2
assign letter=Z:
exit
```

> 上面 `2` 换成你实际看到的卷号；`select disk 0` 的 0 也请先用 `list disk` 确认是系统盘。

**Step 3 删除 40HX 解锁残留（关键）**

```bat
Z:
dir \EFI
```

看到 `\EFI\40HX` 目录就删掉：

```bat
rmdir /s /q Z:\EFI\40HX
```

顺手清理根目录和回退引导残留（有就删，没有跳过）：

```bat
del Z:\40hx_log.txt
del Z:\40hx_vbios.bin
del Z:\EFI\Boot\bootx64.efi.40hx.bak
```

**Step 4 重建 Windows BCD 引导数据库（最关键）**

```bat
cd /d Z:\EFI\Microsoft\Boot
ren BCD BCD.old
bootrec /rebuildbcd
```

按提示输入 `Y` 把扫描到的 Windows 加入引导。完成后可再执行（保险）：

```bat
bootrec /fixmbr
bootrec /fixboot
```

若 `bootrec /rebuildbcd` 扫不到系统，改用（`Z:` 换成你的 ESP 盘符）：

```bat
bcdboot C:\Windows /s Z: /f UEFI
```

**Step 5 收尾**

```bat
exit
```

重启并拔掉 U 盘，此时应能直接进入 Windows。

**Step 6 进系统后的最后清理**

1. 以管理员身份运行 `一键卸载.cmd`（优先调用官方 `40HXUninstaller.exe -y` 并补齐残留清理），删除剩余的计划任务、固件启动项、ESP 残留与显示配置。
2. 用 EasyUEFI 或 BIOS 启动菜单确认：`Windows Boot Manager` 在第一位，没有 `40HX Unlock` 残留项。

### 2.3 备选：Ubuntu / Linux U 盘（只能删文件，修不了 BCD）

> 仅在没有任何 Windows 安装 U 盘时应急；删完文件后仍需用 Windows 安装 U 盘重建 BCD。

1. Ubuntu U 盘启动时，**务必选 `UEFI:` 开头的项**（否则看不到 EFI 变量）。
2. 打开终端：

```bash
sudo lsblk -f
sudo mkdir -p /mnt/efi
sudo mount /dev/nvme0n1p2 /mnt/efi

sudo rm -rf /mnt/efi/EFI/40HX
sudo rm -f  /mnt/efi/40hx_log.txt /mnt/efi/40hx_vbios.bin
sudo rm -f  /mnt/efi/EFI/Boot/bootx64.efi.40hx.bak

sudo find /mnt/efi -iname "*40hx*" -o -iname "*unlk*"
```

> `/dev/nvme0n1p2` 换成你的 EFI 分区（一般几百 MB 的 FAT32）。

1. 删除 NVRAM 里的 40HX 启动项：

```bash
sudo efibootmgr -v
sudo efibootmgr -b 0001 -B
```

> `0001` 换成 `40HX Unlock` 对应的 `BootXXXX` 编号。

1. `sudo umount /mnt/efi`，重启。仍不能进系统 → 回到 2.2 用 Windows U 盘重建 BCD。

### 2.4 兜底：BIOS 层面

进 BIOS（开机狂按 Del / F2）：

1. 在 Boot 菜单找到启动项列表，把 `40HX Unlock` 设为 **Disabled** 或删除。
2. 确认 `Windows Boot Manager` 是第一启动项。
3. 若启动项一直删不掉，尝试 **CMOS 清零**（拔主板纽扣电池 30 秒，或 BIOS 里 Load Optimized Defaults）——会清空 NVRAM 启动项。

### 2.5 修复成功标志与预防

- 开机直接进 Windows，无中间菜单/蓝屏；BIOS 启动菜单里没有 `40HX Unlock`；事件日志不再报找不到 `\EFI\40HX\40HXUNLK.EFI`。
- 预防：别在解锁固件工作时断电/强制重启；升级系统/驱动前可先 `一键卸载.cmd`，完成后重装；有条件定期备份 ESP（很小，几百 KB）。

---

## 3. 纯手动安装与切换路线

> 一键版用户通常不需要本节。仅在不想用一键脚本、或需要手动切换驱动方案时参考。  
> 以下操作均需**管理员身份**（右键 → 以管理员身份运行 / 管理员命令行）。

### 3.0 手动入口与前提

| 路径                                                   | 用途                                                                                                |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| `bin\40HXInstaller.exe`                              | 官方 v3.2.0 安装器（`-y` 部署 EFI/启动项/ReBAR.CFG=0/RMPcieLinkSpeed/任务；GUI 也可）                              |
| `bin\40HXUninstaller.exe`                            | 官方卸载器（`-y` 静默不弹框；会按官方备份还原显示设置）                                                                    |
| `bin\40HXCheck.exe`                                  | 官方状态检查器（算力 / PCIe / ReBAR）                                                                        |
| `tools\manual\enable-2070-mode.cmd`                  | 开启 DEVID 切换（自动先 `-display-disable`，再 `-devid-swap`；36 SM→1F07 RTX 2070；34 SM→1F06 RTX 2060 SUPER） |
| `tools\manual\disable-2070-mode.cmd`                 | 关闭 DEVID 切换（同样先还原显示设置，再 `-nodevid-swap` 回原生 1F0B）                                                 |
| `tools\manual\apply-display-registry.cmd`            | 启用官方显示配置（按当前设备自动选 `-display-enable` 或 `-display-enable-swap`）                                     |
| `tools\manual\gen3-retry.cmd`                        | 给 Gen3 登录任务装自动重试（`-Restore` 还原官方动作）                                                               |
| `data\files\40HXUNLK.EFI`                            | 解锁 EFI（v3.2.0 FULL，安装器已内置同一份）                                                                     |
| `data\v19\cmp40hx_v19.bin`                           | V19 软件覆盖（仅 ASUS 8804 板，G161-0100；与 `display\patch_vbios.py` 输出一致）                                 |
| `display\patch_vbios.py` / `verify_display_state.py` | 上游显示工具：从原始 VBIOS 生成 V19 / 实际显示信号诊断（需 64 位 Python 3.9+）                                            |
| `scripts\`                                           | 上面 `.cmd` 实际调用的 PowerShell 脚本                                                                     |

手动路线前提：

- BIOS：Above 4G Decoding 开、Secure Boot 关、CSM 关、Fast Boot 关；UEFI + GPT。
- 解锁前 40HX 没有任何显示输出：安装全程用核显（主板视频口）或副屏操作。
- 主屏 DP 线在最后重启之后再插到 40HX 的 J1 口（提前插也行，最后一步后才会亮）。
- 显示解锁只适用于 ASUS CMP 40HX（SUBSYS 8804，G161-0100）；其它厂商 40HX 不要强写 V19。DEVID 切换后的 1F07/1F06 官方检查还要求硬件 ID 为 3D 控制器（`CC_0302`），本卡满足。
- 把整合包解压到固定目录再运行；官方 Gen3 登录任务指向运行该安装器的 exe 路径，装完不要删除或移动该目录（一键版则是运行副本与整合包解耦）。
- 不要用睡眠/待机（S3）：待机给显卡断电会丢失解锁；万一睡了，重启一次即恢复；也可 `powercfg /change standby-timeout-ac 0` 关闭睡眠。
- 看 `\EFI\40HX\LOGS\L*.LOG`：`FUSE_SHADOWS ... tpc_unlk=1 sms=36` 为 +2 SM 成功；`tpc_unlk=0 sms=34` 为硬件 2 个 TPC 已熔断，DEVID 自动映射 1F06（RTX 2060 SUPER），不是解锁失败。v3.2.0 日志正常解锁为 4 条 `FUSE_GATE`；启用官方显示配置后为 7 条并出现 `FUSE_DISPLAY_V2 READY`。

### 3.1 路线 A：NVIDIA 官方驱动（推荐）

按顺序做，不要跳步。

1. 管理员运行 `bin\40HXInstaller.exe -y -lang zh`（静默：部署 v3.2.0 FULL EFI 双路径 + 注册 `40HX Unlock` + 写 `REBAR.CFG=0`/`norebar` + `RMPcieLinkSpeed=0x5` + 登录任务；无 40HX 驱动键时最后一段可能返回非 0，属正常，后续步骤会补写）。  
   日志出现 `verify OK`、`Reused boot entry`/`Registered boot entry` 即 EFI/启动项完成。
2. 双击 `tools\manual\enable-2070-mode.cmd`：脚本先自动还原显示设置，再调用官方 `-devid-swap`，看到 `DEVID.CFG 已生效：CMP40HX_DEVID_SWAP_V1=1`。
3. **完全关机**（不是重启）后再开机，启动时选 `40HX Unlock`（或在 BIOS 里把它设为第一启动项）。
4. 进系统后设备管理器里 40HX 显示为“3D 视频控制器”（36 SM 卡为 1F07；34 SM 卡为 1F06），属正常；此时屏幕走核显。
5. 用 DDU 卸掉旧驱动，安装 NVIDIA 官方驱动（621.40 / 621.47，1F07 装 RTX 2070，1F06 装 RTX 2060 SUPER，同一份安装包都含）。  
   装好后设备管理器显示“NVIDIA GeForce RTX 2070”（34 SM 卡显示 RTX 2060 SUPER）。
6. 管理员运行 `bin\40HXInstaller.exe -gen3-enable -silent`（或 GUI 只选“Windows PCIe Gen3 配置”）：  
   日志出现 `[Gen3] NVIDIA registry RMPcieLinkSpeed=0x5: write/readback verified` 与 `SYSTEM 任务已注册` 即完成。
7. 双击 `tools\manual\apply-display-registry.cmd`：脚本会复位旧策略并调用官方 `-display-enable-swap <V19>`，看到 `OK: 官方 -display-enable-swap 已启用…`（写入 V19 + 16 显示键 + `CMP40HXDisplayBackupV1` 备份 + `DISPLAY.CFG`）。
8. **完全关机**后通过 `40HX Unlock` 启动；登录后等 15–30 秒，把主屏 DP 线插到 40HX 的 J1 口，屏幕应亮起并回到 2560x1440@144。
9. 验证：
   - `bin\40HXInstaller.exe -gen3-status` 应显示 `cur=Gen3 x16 max=Gen3 x16`；
   - `bin\40HXInstaller.exe -display-status` 应通过 EFI / 驱动 / V19 检查；
   - `nvidia-smi --query-gpu=display_active` 为 `Enabled`；
   - `python display\verify_display_state.py` 可看实际输出信号/EDID；
   - 最硬判定是测 GPU↔主机拷贝带宽（clpeak / CUDA-Z 等）：H2D ≈12–13 GB/s = 真 Gen3，≈6–7 = Gen2，≈2.5–3.2 = Gen1。
   - `cur=Gen3` 与任务管理器/设备属性里的速度读数在个别机器会误报，以上述带宽为准；空闲时降速读数低迷不代表失败，开负载再看。

若仍是 Gen1：

- 查看 `C:\ProgramData\40HXUnlock\gen3_status.txt`。
- `FAILED 0x56` 或 `FAILED: nvlddmkm not running`：属开机早期时机问题。管理员运行 `bin\40HXInstaller.exe -gen3` 手动补一次；或双击 `tools\manual\gen3-retry.cmd` 给登录任务装自动重试。一直 0x56 多为驱动版本问题，换 621.40 / 621.47。
- `RMPcieLinkSpeed is absent`：运行 `bin\40HXInstaller.exe -gen3-enable` 后**完全关机**重启。
- 本机实测禁用 GSP（`EnableGpuFirmware=0` / `RmDisableGspLoad=1`，官方显示配置会这样写）+ DP 点亮 + 真 Gen3 可同时成立；不要为了 Gen3 去开 GSP。


### 3.2 路线 B：魔改驱动（不用官方驱动）

1. 管理员运行 `bin\40HXInstaller.exe -y -lang zh`（部署 v3.2.0 FULL EFI、启动项、ReBAR.CFG=0、RMPcieLinkSpeed=0x5、登录任务）。
2. **不要运行** `enable-2070-mode.cmd`（若开过，双击 `tools\manual\disable-2070-mode.cmd` 关闭并还原显示设置）。
3. 安装 RainCandy 等魔改驱动（如 621.72 = 32.0.16.2172）。
4. 再以管理员身份运行 `bin\40HXInstaller.exe -gen3-enable -silent`，确认 `RMPcieLinkSpeed=0x5: write/readback verified` 和 `SYSTEM 任务已注册`。
5. 双击 `tools\manual\apply-display-registry.cmd`：当前为已绑定驱动的 1F0B，脚本调用官方 `-display-enable <V19>`，看到 `OK: 官方 -display-enable 已启用…`。
6. **完全关机**后通过 `40HX Unlock` 启动；登录后把主屏 DP 线插到 40HX 的 J1 口，屏幕应亮起。
7. 验证同 3.1 第 9 步。

### 3.3 手动卸载与方案切换

- **手动卸载**：管理员运行 `bin\40HXUninstaller.exe -y`（不弹框；会按官方备份还原显示设置并清理 EFI/任务/启动项/日志/项目专用旧驱动），或直接双击 `一键卸载.cmd`（额外清理旧版残留与一键版目录）。
- **关闭/重新开启 Gen3**：`bin\40HXInstaller.exe -gen3-disable` 只清除 Windows 的 `RMPcieLinkSpeed=0x5`（仅安装器管理的 0x5）与登录任务；`-gen3-enable` 恢复两者。**FULL EFI 仍会在每次开机执行 Fuse（算力/RT/Gen3 能力由 EFI 阶段启用）**。
- **还原显示设置**：`bin\40HXInstaller.exe -display-disable`（按 `CMP40HXDisplayBackupV1` 还原并写 `DISPLAY.CFG=0`），完全关机后走 `40HX Unlock`。切换 DEVID 前必须先还原显示（`enable/disable-2070-mode.cmd` 已自动处理）。
- **从官方驱动切回魔改驱动**：
  1. 双击 `tools\manual\disable-2070-mode.cmd`（自动先 `-display-disable` 还原显示设置，再写 `DEVID.CFG=0`）。
  2. **完全关机**后开机走 `40HX Unlock`（设备回到 1F0B）。
  3. 用 DDU 卸载 NVIDIA 驱动，安装 RainCandy 等魔改驱动。
  4. 双击 `tools\manual\apply-display-registry.cmd`（当前 1F0B → 官方 `-display-enable` 重写显示配置）。
  5. **完全关机**后走 `40HX Unlock`。
- **实验性 ReBAR**：`bin\40HXInstaller.exe -rebar` 开启（8 GB BAR1），`-norebar` 关闭（默认；`-y`/一键安装会写 `REBAR.CFG=0` + `norebar`）。开启/关闭均需完全关机并按提示走 `40HX Unlock` 验证。

---


## 4. 应急 U 盘

适用：固件里看不到 `40HX Unlock` 启动项、启动项被 BIOS 忽略、或想在不动硬盘引导的情况下手动从 U 盘引导解锁。

制作与使用：

1. 准备一个空 FAT32 U 盘，插到电脑上。
2. 双击整合包里的 **`tools\make_usb_efi.bat`**（v3.2.0，读取 `data\files\40HXUNLK.EFI`），按窗口提示选择 U 盘并确认；脚本只写 U 盘，不改本机硬盘引导项（会把 U 盘原 `bootx64.efi` 备份为 `.40hx.bak`）。
3. 关机后插着 U 盘开机，按启动菜单键（华硕/技嘉 F8、微星 F11、联想 F12 等），选择名称以 **`UEFI:`** 开头的 U 盘项。
4. 出现 40HX 解锁文字约 10–30 秒表示注入成功；若没自动进 Windows，重启并选择硬盘的 Windows 启动项（或 `40HX Unlock`）。
5. 登录后运行 `bin\40HXCheck.exe`（管理员）或 `一键校验.cmd` 验证。
6. 注意：主板开了 Secure Boot 时未签名 EFI 不会执行，需先在 BIOS 关闭 Secure Boot。
7. 用完执行 `tools\make_usb_efi.bat /restore` 可把 U 盘还原原样。

> 若 U 盘引导后仍无法进入系统，或系统已经蓝屏 `0xc000000f`，请直接按第 2 节处理。

---

## 5. 日志与报告位置

| 内容 | 路径 |
|---|---|
| 一键安装/校验/卸载/回滚/续跑日志 | `C:\ProgramData\40HXUnlock\oneclick\logs\` |
| 最近一次完整校验报告 | `C:\ProgramData\40HXUnlock\oneclick\last-verify.txt` |
| 最近一次安装/校验结果报告 | `C:\ProgramData\40HXUnlock\oneclick\last-report.txt`、桌面 `40HX安装结果.txt` |
| 最近一次安装失败原因 | `C:\ProgramData\40HXUnlock\oneclick\last-failure.txt` |
| 自动快照（永久保留首次基线 + 最近 5 份其他快照） | `C:\ProgramData\40HXUnlock\oneclick\backup\<时间>\` |
| 固定运行副本（安装后实际执行的文件） | `C:\ProgramData\40HXUnlock\install\` |
| Gen3 状态文件 | `C:\ProgramData\40HXUnlock\gen3_status.txt` |
| 官方安装器日志 | `%TEMP%\40HX_installer.log`、`C:\Windows\SystemTemp\40HX_installer.log` |
| 官方卸载器日志 | `%TEMP%\40HX_uninstaller.log` |
| 官方检查器/安装器本地日志 | `%LOCALAPPDATA%\40HXUnlock\logs\` |
| EFI 运行日志（v3.2.0） | `ESP:\EFI\40HX\LOGS\L0000001.LOG` 起编号 |

**v3.2.0 EFI 日志关键字段**（`Get-Content` 直接看，行可能较长）：

- `LOG_FORMAT version=2 image_version=3.2.0`、`CMPUNLOCKER-FUSE: FULL=true`
- `FUSE_SHADOWS ... tpc_unlk=1 sms=36 devid_swap=true/false devid=1f0b/1f07/1f06 ... wdata=0`
- `FUSE_GATE ...`：标准解锁 4 条（DEBUGCTRL_PLM / FLOORSWEEP_PLM / XVE_B_PLM / XP3G_PLM0）；启用 ASUS 显示配置后 7 条（另含 PMGR_E5C4 / E2B0 / E2B4）
- `CMPUNLOCKER-FUSE: RESULT Ok(()) ... gpu_tls=true port_tls=true`
- `FUSE_DISPLAY_V2 READY devid=1F07 sms=36 swap=true`（或 `devid=1F0B ... swap=false`）——仅显示配置实际运行时出现
- `CMPUNLOCKER_END_V3 kind=S ...`
- 不再有 `GEN3_GATE` / `GEN3.CFG`；若日志仍是旧格式或 `image_version` 非 3.2.0，说明 ESP 上还是旧 EFI，重跑一键安装。

> 需要向他人求助时，请提供：`last-verify.txt`（或 `last-failure.txt`）、对应时间的 `oneclick\logs\` 日志、以及 `%LOCALAPPDATA%\40HXUnlock\logs\diagnose.txt`（如有）和最新 `L*.LOG`。**日志可能包含设备路径与序列信息，公开前请自行删改。**

---

## 6. 修复后还是不行

1. 先**断电重启一次**（彻底关机 10 秒以上再开机），排除驱动占用与待重启更新。
2. 把整个整合包**重新完整解压到新目录**，核对 `SHA256SUMS.txt`（`tools\verify_source.ps1` 应显示 `Verified … package files.`）。
3. 再双击新的 `一键安装.cmd`，按《使用说明.md》完整走一遍；仍失败则记录红字错误与 `last-failure.txt`。
4. 若已无法进入 Windows：直接按第 2 节“引导损坏应急修复”操作。
