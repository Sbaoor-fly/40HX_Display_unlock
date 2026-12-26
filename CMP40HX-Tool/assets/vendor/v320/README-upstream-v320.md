# 40HX 解锁整合包 · 使用说明（v3.2.0 一键版）

> 适用：华硕 ASUS CMP 40HX（SUBSYS **8804** / G161-0100）、Windows 10 2004+ / Windows 11 64 位、UEFI + GPT。
> 本包由 **上游 CMP40HX-Windows-v3.2.0** 重新整合：官方 v3.2.0 FULL EFI 原生支持 算力 / RT / PCIe Gen3 / ASUS 显示解锁（V19）/ DEVID 切换。
> 一键安装自动完成：显示解锁（J1 DP）、+2 SM（34→36）、PCIe Gen3、DEVID 自动切换、驱动安装或保留、结果校验、失败自动回滚。
> 正常安装只看本文；**校验不通过、黑屏、驱动/Gen3/显示异常、开不了机 → 看《修复指南.md》**。

---

## 1. 整合包结构（不要改动目录结构）

```text
40HX-oneclick-v3.2.0-r1\
├─ 使用说明.md            本文件
├─ 修复指南.md            故障修复、引导损坏应急、纯手动路线
├─ 一键安装.cmd           ★ 正常安装、修复、升级都双击它
├─ 一键校验.cmd           只读检查当前安装状态
├─ 一键卸载.cmd           移除解锁（不卸载显卡驱动）
├─ 一键回滚.cmd           按快照还原
├─ bin\                   40HXInstaller.exe / 40HXUninstaller.exe / 40HXCheck.exe（上游 v3.2.0）
├─ data\                  files\40HXUNLK.EFI（v3.2.0 513024 B）、v19\cmp40hx_v19.bin、drivers\（可放官方驱动包）
├─ display\               上游 v3.2.0 显示工具：patch_vbios.py（由原始 VBIOS 生成 V19）、verify_display_state.py、LICENSE
├─ scripts\               一键版 PowerShell 脚本（由 cmd 自动调用，不用手动点）
├─ tools\                 manual\ 手动高级入口、U 盘应急引导、verify_source.ps1
└─ SHA256SUMS.txt         整合包文件哈希清单
```

- 普通用户只需要双击根目录的 **`一键安装.cmd`**；其它 cmd 按需使用。
- 不要只复制整合包里的某几个文件，也不要把脚本单独移出目录。
- Secure Boot 开启时使用已签名 sidecar：放到 **`bin\40HXUNLK.signed.efi`**（跟着 `bin\40HXInstaller.exe` 同目录；也兼容旧位置根目录，一键安装会自动整理到运行副本 `install\bin\`）。

---

## 2. 安装前检查（逐项确认）

1. **完整解压**：把整个 ZIP 解压到任意普通目录（桌面、下载都行），**不要在压缩包里直接双击**。
2. **显卡与接线**：确认显卡是 ASUS CMP 40HX（8804 / G161-0100）。安装和首次重启期间，屏幕接 **主板/核显视频口或副屏**；
   主屏的 DP 线在最后一步再插到 **40HX 的 J1 口**（不是 DVI/HDMI 口）。
3. **BIOS 设置**：`Above 4G Decoding = Enabled`、`CSM/Legacy = Disabled`、`Fast Boot = Disabled`、`Secure Boot = Disabled`。
   如果要保持 Secure Boot 开启，把已签名的 `40HXUNLK.signed.efi` 放到 `bin\`，否则一键安装会提示并停止。
4. **系统与磁盘**：64 位 Windows 10 2004（Build 19041）及以上；UEFI 启动；系统盘 GPT。
   若开了 **BitLocker**，先在管理员命令行执行 `manage-bde -protectors -disable C:` 并重启，装完再 `manage-bde -protectors -enable C:`。
5. **权限**：使用管理员账户；双击后 UAC 弹窗点 **“是”**。
6. **驱动准备（仅方案 A 需要）**：可把 NVIDIA 官方 621.40 / 621.47 安装包（`...-win10-win11-64bit-international-dch-whql.exe`）
   放进 **`data\drivers\`**；不放也可以，一键安装会自动下载 621.40（约 1 GB）。
7. **空间与电源**：C 盘预留 3 GB 以上（方案 A 要放驱动包）；安装后**不要用睡眠/待机/休眠**（脚本会自动把睡眠设为“从不”、关闭休眠与快速启动）。若你用的是自己调校过的电源方案，脚本会先记录并导出该方案（`.pow` 进备份目录），结束后切回它，不会把你留在上游切换的“高性能”方案上；详见 `修复指南.md` 1.15。
8. **从旧版整合包升级（v3.1.5-v2-r4 及更早）**：直接解压本新版整合包并双击 `一键安装.cmd` 即可。
   脚本会先调用官方 `-display-disable` 并清理旧版“自写显示键”无备份残留，再写入 v3.2.0 官方配置（`DISPLAY.CFG` + `CMP40HXDisplayBackupV1` 备份 + 16 显示键 + V19），并删除旧版 `GEN3.CFG`。完成后需重启一次。

---

## 3. 安装步骤（照着做）

### 第 1 步：启动一键安装

1. 在资源管理器打开解压后的整合包目录。
2. 双击 **`一键安装.cmd`**，UAC 弹窗点 **“是”**（也可以右键 → 以管理员身份运行）。
3. 弹出蓝色标题窗口，依次显示 `[1/9] 环境检测与方案选择` 和检测结果。
   看到 `[OK] 检测到 40HX：…` 即说明显卡已识别；脚本会自动检查整合包哈希、UEFI、ESP、Secure Boot、电源、旧版残留。

> 这一步若出现红字 `[失败]`：系统**尚未被修改**，按红字提示处理即可（常见原因：非管理员、整合包没解压完整、BIOS 没关 CSM/Secure Boot、ESP 无法挂载）。

### 第 2 步：选择方案

屏幕会给出“推荐方案 A”或“推荐方案 B”，按提示选择：

| 你的输入 | 含义 |
|---|---|
| **直接按回车** | 使用推荐方案（多数用户选这个） |
| 输入 `A` 回车 | 强制用方案 A：NVIDIA 官方驱动（36 SM→RTX 2070 / 1F07；34 SM→RTX 2060 SUPER / 1F06） |
| 输入 `B` 回车 | 强制用方案 B：保留现有驱动（要求当前是原生 1F0B 且已绑定驱动，如 RainCandy 621.72） |
| 输入 `Q` 回车 | 退出，不修改系统 |

| | 方案 B（保留现有驱动） | 方案 A（NVIDIA 官方驱动） |
|---|---|---|
| 适合谁 | 当前 1F0B 已装好魔改驱动（推荐） | 当前已是 1F07/1F06；或 1F0B 还没装驱动；或想换官方驱动 |
| 要下载 | 不需要 | 本地无安装包时自动下载官方 621.40（约 1 GB） |
| 重启次数 | **1 次** | 从 1F0B 切换：**2 次**；已是官方驱动：0–1 次 |
| 设备名 | 由魔改驱动决定 | RTX 2070（36 SM）/ RTX 2060 SUPER（34 SM） |

> 当前 1F0B **没有绑定任何显示驱动**时只能选 A；当前已是 1F07/1F06 时也只能选 A。

### 第 3 步：确认开始

1. 若选了方案 A 且当前是 1F0B，脚本会再次警告：**首次重启后 40HX 的 DP 口暂时无画面**。
   请先确认显示器接在主板/核显口或副屏，然后输入 `Y` 回车（默认就是 Y）。
2. 看到 `确认开始安装/修复？[Y/n]`：**直接按回车**开始；输入 `n` 回车则取消，不修改系统。

### 第 4 步：等待 9 个步骤自动完成

脚本自动以 `[1/9]` ～ `[9/9]` 依次执行，期间**不需要按键或手动配置**：

| 步骤 | 自动做什么 | 正常会看到 |
|---|---|---|
| 1/9 | 环境检测、选择方案 | `[OK] 检测到 40HX`、`整合包完整` |
| 2/9 | 准备依赖（方案 A 查找/下载官方驱动；B 跳过） | `官方驱动安装包已就绪` 或 `方案 B 无需下载任何依赖` |
| 3/9 | 创建安装前快照 | `已备份到：C:\ProgramData\40HXUnlock\oneclick\backup\…` |
| 4/9 | 复制运行文件到固定目录 | `运行副本就绪：C:\ProgramData\40HXUnlock\install` |
| 5/9 | 调用官方 `-y`：部署 v3.2.0 FULL EFI 双路径、注册 `40HX Unlock`、写入 `REBAR.CFG=0`/`norebar` | `v3.2.0 FULL EFI 已部署…`、`固件启动项已注册` |
| 6/9 | 写入 `RMPcieLinkSpeed=0x5`、注册 Gen3 自动重试任务 | `RMPcieLinkSpeed=0x5 已写入并回读…`、`自动重试任务已注册` |
| 7/9 | 复位旧显示策略 → 官方 `-devid-swap`/`-nodevid-swap` 写 `DEVID.CFG` → 官方 `-display-enable`/`-display-enable-swap` 写 V19 + 16 显示键 + `CMP40HXDisplayBackupV1` 备份 + `DISPLAY.CFG` | `DEVID.CFG=1/0`、`官方 -display-enable… 已启用…并回读一致` |
| 8/9 | 电源安全设置（先记录并导出原活动电源方案，切回原方案后再设睡眠从不/关 ASPM）、清理旧残留（含旧 `GEN3.CFG`）、启动项置顶 | `电源已设为…`、`40HX Unlock 已是第一固件启动项` |
| 9/9 | 重启前预检、安排重启 | `重启前预检通过`、`已安排登录后自动续跑/校验` |

> **v3.2.0 重要变化**：EFI 不再读取 `GEN3.CFG`（FULL EFI 每次开机都执行 Fuse 阶段，算力/RT/Gen3 始终启用）；Gen3 只由 `RMPcieLinkSpeed=0x5` + 登录任务驱动。
> 方案 A 若当前尚未切到 1F07/1F06，第 7 步只写 `DEVID.CFG=1`，显示解锁会提示“将在重启装好驱动后自动写入”，属正常；重启后由续跑任务调用官方 `-display-enable-swap` 自动补完。
> **任何一步出现红字 `[失败]`**：脚本会自动回滚本次改动（不含显卡驱动），窗口内会打印原因与备份目录；按《修复指南.md》处理。

### 第 5 步：重启，并等待登录后自动续跑

1. 预检通过后，屏幕出现 20 秒重启倒计时：`即将自动重启…（按 N 取消自动重启，按回车立即重启）`。
   **直接等它自动重启即可**；也可以按回车立即重启。若按了 N，请稍后自行手动重启一次。
2. 重启时电脑会自动走 **`40HX Unlock`** 启动项解锁（已设为第一启动项），无需手动选菜单；
   若主板仍弹启动菜单，选择 `40HX Unlock` 回车。
3. 进到 Windows 登录界面并登录后，请等待 15–60 秒，不要重复操作：
   - **方案 B**：登录 15 秒后 Gen3 任务把链路切到 Gen3；约 25 秒后自动弹出 `40HX OneClick Resume` 窗口，跑完完整校验。
     通过时显示绿色大字 **`40HX 一键安装完成，校验通过！`**，窗口倒计时后自动关闭。全程 1 次重启。
   - **方案 A（从 1F0B 切换）**：首次重启后设备显示为“3D 视频控制器”，40HX 的 DP 口无输出，屏幕应接主板/核显口或副屏。
     续跑任务会自动静默安装官方驱动（约 1–3 分钟），写入 `RMPcieLinkSpeed=0x5` 并重建 Gen3 自动重试任务，
     然后调用官方 `-display-enable-swap` 写入 V19 + 16 显示键 + 恢复备份 + `DISPLAY.CFG`，再自动倒计时 25 秒重启一次；登录后自动做最终校验。
   - **方案 A（当前已是 1F07/1F06 且官方驱动就绪）**：第 7 步会直接调用官方 `-display-enable-swap`，重启一次后校验。
4. 若最后重启后主屏仍不亮：把主屏 DP 线插到 **40HX 的 J1 口**（不是 DVI/HDMI），断电插紧后重启一次。
5. 若没看到续跑窗口、误关窗口或错过了：不用慌，直接双击 **`一键校验.cmd`** 手动完成校验即可。

### 第 6 步：确认结果

- 绿色 **`校验通过：安装完整，全部功能就绪`** → 安装成功，可以正常使用。
- **`校验通过（有提醒项）`（黄色）**：核心功能已可用，按上方“建议”处理提醒项即可（黄不等于失败）。
  常见提醒：`nvidia-smi display_active=Disabled` 表示主屏没插在 40HX 的 J1 口（把线插过去再重启）。
- **`校验未通过`（红色）**：按上方“建议”处理，或看《修复指南.md》；多数情况重跑 `一键安装.cmd` 即可自动修复。
- 报告位置：`C:\ProgramData\40HXUnlock\oneclick\last-report.txt` 与桌面 `40HX安装结果.txt`；
  完整校验报告：`...\oneclick\last-verify.txt`；日志目录：`...\oneclick\logs\`。

---

## 4. 安装完成后

- **解锁是易失性的**：每次开机由 EFI 重新解锁，`40HX Unlock` 已是第一启动项，保持不动即可。
- **不要用睡眠/待机（S3）或休眠**：待机给显卡断电会丢失解锁（已自动把睡眠设为“从不”、关闭休眠/快速启动）；万一睡了，**重启一次**即恢复。
- **整合包可以删除或移动**：运行副本和登录任务都在 `C:\ProgramData\40HXUnlock\install`，不依赖整合包位置。
  但建议保留整合包，以后双击里面的校验/卸载/回滚脚本更方便。
- **34 SM 的卡**显示为 RTX 2060 SUPER 属正常（硬件上 2 个 TPC 已熔断，`sms=34`），显示、Gen3、官方驱动都正常可用。
- **显示解锁（官方 v3.2.0 实验性功能）**：
  - 写入的是 `DISPLAY.CFG` + `CMP40HXDisplayBackupV1` 恢复备份 + 16 个 RM 显示键 + `vbios`（V19 软件覆盖，327168 B），**从不刷写 SPI/VBIOS**。
  - 只适用于 ASUS CMP 40HX（SUBSYS 8804，G161-0100）。换卡或其它厂商 40HX 切勿强写。
  - 启用时官方会关闭 GSP（`EnableGpuFirmware=0` / `RmDisableGspLoad=1`）。要暂停/还原显示输出，管理员运行 `bin\40HXInstaller.exe -display-disable` 后**完全关机**再从 `40HX Unlock` 启动；`tools\manual\disable-2070-mode.cmd` 也会自动先做这一步。
  - 免显示器自检：`bin\40HXInstaller.exe -display-status`（检查 EFI/驱动/V19/日志）；更细的 DP/EDID 诊断可运行 `python display\verify_display_state.py --headless`（需 64 位 Python 3.9+）。
- **实验性 ReBAR**：本包默认关闭（`REBAR.CFG=0`、启动项 `norebar`）；需要时自行运行 `bin\40HXInstaller.exe -rebar`（8 GB BAR1）并完全关机重启验证，注意其风险。

---

## 5. 常用操作（照着做）

### 5.1 一键校验（只读，不修改系统）

1. 距上次重启登录后**至少等 60 秒**（让 Gen3 任务完成）。
2. 双击 **`一键校验.cmd`**，UAC 点“是”。
3. 等进度条/文字走完，看最后结论：
   - 绿色：全部通过；
   - 黄色：核心通过、有提醒（按“建议”处理）；
   - 红色：存在失败项（按“建议”处理，或看《修复指南.md》）。
4. 结果保存在 `C:\ProgramData\40HXUnlock\oneclick\last-verify.txt`，日志在同级 `logs\verify-*.log`。
5. 可选：`一键校验.cmd -Route A` / `-Route B` 按指定方案校验；`-PreReboot` 只做重启前预检；`-Json` 输出 JSON。

### 5.2 一键卸载（不卸载 NVIDIA 显卡驱动）

1. 关掉正在运行的校验/安装窗口和占用文件的应用。
2. 双击 **`一键卸载.cmd`**，UAC 点“是”。
3. 屏幕列出“即将卸载的项目”，出现确认提示时输入 `Y` 回车（默认 N 为取消）。
4. 自动执行 4 步：卸载前快照 → 调用官方 `40HXUninstaller.exe -y`（按 `CMP40HXDisplayBackupV1` 还原显示注册表，移除任务/启动项/ESP EFI/CFG/日志/项目专用旧驱动）→ 脚本核验并补齐（旧版无备份显示残留、`RMPcieLinkSpeed=5`、旧任务、运行副本与驱动缓存）→ 结果核验。
5. 完成后**重启一次**。
6. 若提示“文件被占用/仍有残留”：重启后再双击 `一键卸载.cmd` 跑一次。
7. 卸载不会动 NVIDIA 驱动，电源设置保持现状；卸载成功后默认会清理本次卸载快照。若想保留快照以便撤销卸载，可在管理员命令行执行 `一键卸载.cmd -Yes -KeepBackup`。
8. 共享的 WinRing0 / ThrottleStop 服务与文件按上游 v3.2.0 策略**保留不删**（本包本身不安装它们）。

### 5.3 一键回滚（按快照还原）

1. 双击 **`一键回滚.cmd`**，按提示确认，等待还原完成。
2. 还原内容：ESP 解锁 EFI/CFG 与 `bootx64.efi`、注册表受管值（含官方显示备份 `CMP40HXDisplayBackupV1`、16 显示键、`RMPcieLinkSpeed` 等）、计划任务、启动顺序、电源设置、运行副本；**不还原显卡驱动**。
3. 完成后**重启一次**，再运行 `一键校验.cmd` 确认。
4. 查看全部快照（含永不自动删除的首次基线）：`一键回滚.cmd -List`。
5. 指定快照：`一键回滚.cmd -BackupDir "C:\ProgramData\40HXUnlock\oneclick\backup\<目录名>"`。

### 5.4 修复、升级或重新安装

1. 下载/保存完整整合包并完整解压。
2. 直接双击 **`一键安装.cmd`** 重跑：脚本会复位已有显示策略（官方 `-display-disable` 按备份还原 + 清理旧残留）、重建固定运行副本与登录任务、重写 `DEVID.CFG`、重新启用官方显示配置，并在无需重启时直接做完整校验。
3. 由于显示配置由 EFI 在开机时按 `DISPLAY.CFG` 生效，重跑安装若重新启用了显示解锁会提示重启一次。
4. 若想 A/B 互换方案：重新运行 `一键安装.cmd` 并选择目标方案（脚本会自动先 `-display-disable`，不会卡在“请先还原显示设置”）；若被提示无法直接切换，按《修复指南.md》的“纯手动切换”步骤处理。

---

## 6. 命令行参数（可选，管理员命令行）

```text
一键安装.cmd -DryRun            只做环境检测与方案预演：不写日志、不写 ESP、不改系统
一键安装.cmd -Mode A|B          强制指定方案
一键安装.cmd -Yes               跳过交互确认（交互终端仍有重启倒计时）
一键安装.cmd -AutoReboot        需要重启时自动重启（配合 -Yes 可无人值守）
一键安装.cmd -NoReboot          不自动重启（稍后手动重启，登录后自动续跑）
一键安装.cmd -NoDownload        方案 A 不自动下载驱动（只查 data\drivers\ 与 C:\ProgramData\40HXUnlock\driver\）
一键校验.cmd -Route A|B         按指定方案校验
一键校验.cmd -PreReboot         只做重启前预检
一键校验.cmd -Json              输出机器可读 JSON
一键回滚.cmd -List              列出全部快照
一键卸载.cmd -Yes [-KeepBackup] 跳过确认卸载；-KeepBackup 保留快照/日志
```

所有脚本支持 `-NoPause`（不等待回车，便于自动化）。

官方 exe 常用命令（高级排查，管理员）：
```text
bin\40HXInstaller.exe -status             解锁 / PCIe / CUDA 算力状态
bin\40HXInstaller.exe -gen3-status        只读 PCIe 链路状态
bin\40HXInstaller.exe -gen3               手动触发 Gen3 重训
bin\40HXInstaller.exe -gen3-enable / -gen3-disable   写入/清理 RMPcieLinkSpeed=0x5 + 登录任务
bin\40HXInstaller.exe -display-status     免显示器检查显示配置（EFI/驱动/V19/日志）
bin\40HXInstaller.exe -display-disable    还原显示设置（按官方备份）
bin\40HXInstaller.exe -rebar / -norebar   实验性 ReBAR 开/关（默认关）
```

---

## 7. 关键限制与安全提示（务必阅读）

- 本包对显卡 EFI / 注册表 / 驱动的修改属于**易失性硬件实验**；每次开机由 EFI 重新解锁，睡眠/待机（S3）会丢失状态（重启恢复）。
- 官方显示解锁（`DISPLAY.CFG` + `CMP40HXDisplayBackupV1` + 16 显示键 + V19）**仅适用于 ASUS CMP 40HX（SUBSYS 8804 / G161-0100）**；其它厂商 40HX 切勿强写 V19。切换后的 1F07/1F06 官方检查还要求设备为 3D 控制器（硬件 ID 含 `CC_0302`）——本卡满足，其它零售 2070/2060 SUPER 不受影响。
- V19 是**软件覆盖（注册表 vbios）**，包内 `display\patch_vbios.py` 仅用于从原始 VBIOS 重新生成同一份 V19（SHA256 `dfe7ed94…`）；**绝不要刷写到显卡 SPI**。
- **高刷闪屏修复（本整合包 r1 增补）**：官方写入原版 V19 后，脚本会自动给注册表 `vbios` 打 16 字节「显存恒频」补丁（`PS[0]/PS[3]` 显存 405/5001 → 7001，重算校验和，结果哈希 `3f943584…`），P 状态切换不再带动显存变频，**144/120Hz 操作时的局部白条纹已消除**，同时保留自适应 P 状态（Gen3 重训正常）。`data\v19\cmp40hx_v19.bin` 与 `display\patch_vbios.py` 仍为上游原版（`dfe7ed94…`），不改官方安装器输入；重跑一键安装会自动重打补丁。240Hz 及以上（HBR3+DSC、超过 1080 MHz 像素时钟边界）不在此修复范围，仍可能黑屏/纯白，建议 ≤144/120Hz 使用。
- 方案 A 安装官方驱动会替换现有 NVIDIA 驱动，且**不在自动回滚范围内**；自动回滚后若显卡无驱动，需手动重装或重跑一键安装。
- 请保留系统恢复手段：Windows 安装 U 盘，或按《修复指南.md》制作应急 U 盘（`tools\make_usb_efi.bat`）。
- 本包不含任何第三方内核驱动（无 WinRing0 / ThrottleStop），不修改 Defender 排除项，不提供锁频/锁 P 状态脚本。
- 随包的 3 个 exe、EFI 与脚本**没有数字签名**，完整性依赖 `SHA256SUMS.txt`（清单只能证明文件未变）；
  请只使用可信来源的整合包。可运行 `tools\verify_source.ps1` 或 `一键校验.cmd` 检查。

---

## 8. 相对旧整合包（v3.1.5-v2-r4）的上游对应修改

1. `bin\*.exe`、`data\files\40HXUNLK.EFI` 全部替换为上游 **CMP40HX-Windows-v3.2.0** 原版（EFI 513024 B，哈希 `f2fb02a6…`）；旧的 v3.1.5 “合并 EFI / 自写显示注册表”方案及 `tools\merged-source\` 已移除。
2. 新增上游 `display\`（`patch_vbios.py`、`verify_display_state.py`、`LICENSE`）；`data\v19\cmp40hx_v19.bin` 与上游 `patch_vbios.py` 生成的 V19 完全一致（`dfe7ed94…`）。
3. 显示解锁改为调用官方 `-display-enable`（1F0B）/ `-display-enable-swap`（1F07/1F06），写入官方 `CMP40HXDisplayBackupV1` 备份 + 16 显示键 + V19 + `DISPLAY.CFG`；旧版自写键会在安装时自动清理。
4. v3.2.0 FULL EFI 不再读取 `GEN3.CFG`（始终执行 Fuse）；安装/校验/卸载已去除 `GEN3.CFG` 逻辑，并清理旧版残留文件。
5. 一键卸载优先调用上游 `40HXUninstaller.exe -y`（可静默，按官方备份还原显示注册表并清理日志/EFI）；共享 WinRing0 / ThrottleStop 不再删除。
6. 校验适配 v3.2.0 日志：`FUSE_GATE`（标准 4 门 / 显示配置 7 门）、`CMPUNLOCKER-FUSE: RESULT Ok(())`、`FUSE_DISPLAY_V2 READY` 与 `image_version=3.2.0`；并校验 `DISPLAY.CFG` 精确内容与官方恢复备份。
7. 签名 sidecar 按官方语义放在 exe 同目录：`bin\40HXUNLK.signed.efi`（兼容根目录旧位置，运行副本自动放到 `install\bin\`）。
