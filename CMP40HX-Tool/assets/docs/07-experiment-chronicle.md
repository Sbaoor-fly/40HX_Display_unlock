# 07 · Boot 1–41 完整实验编年史、错误假设与硬件/软件雷区

本记录按真实时间顺序还原从零起步到 **`J5` HDMI 2.0b `4K@60Hz` 稳定通关** 与 **`J1` 原生 DisplayPort 1.4a 双系统点亮（高刷 WIP）** 的完整排障历程——包括走过的弯路、推翻过的错误结论（含一次关键的自我修正），以及用真实硬件挂死/蓝屏换来的安全禁区。

---

## 一、阶段一：破冰硅片与解除 Code 43 / Xid 62（Boot 5–13）

| Boot | 核心动作 | 关键结果与里程碑 |
|---|---|---|
| **Boot 5** | `DISP-PROBE-V6.EFI`（4-Gate：`FLOORSWEEP_PLM` + 清显示熔丝影子 + `PMC_ENABLE.PDISP` 脉冲） | **历史性突破 #1**：`0x610000` 从 `0xBADF1301` 复活为 **`0xC5700400` (`NVC570_DISPLAY`)**，4 HEAD + 4 SOR + 8 Window 全部完好！Windows 无 Code 43。 |
| **Boot 6–7** | 首次注入补丁 VBIOS（`V7`/`V8`），打开 `OBJDISP` | 驱动启动 20s 后报 Code 43（`StartAdapter_DdiStartDeviceFailed`）；确认 4 个 SOR 能力均为 `0x0B004B00` 且 `DispPLL` 可锁。 |
| **Boot 8** | `V8` + `RmDisableDisplay=1` + 只读 GPIO 诊断 | ① 通过 `NvAPI_GPU_GetVbiosImage` **100% 实锤 Windows 驱动原封不动运行注册表 `vbios` 覆盖镜像**；② 实测 `GPIO[17]` 在插 DP 线时为 `0x0000`（`J1` 物理 HPD 确认在 `IFP_D`）。 |
| **Boot 9** | 误加 `RmDisableGsp=1` | **踩雷 #1**：立刻触发 **`BSOD 0x3B (0xC0000005)`**（`nvlddmkm+0x5784d7` `pGsp=NULL` 空指针解引用）。**永久拉黑 `RmDisableGsp=1`！** |
| **Boot 10** | 改用 `RmDisableGspLoad=1`（绝不用 `RmDisableGsp`） | **0 蓝屏！** 20s 超时消失，改为 1s 报 `STATUS_INSUFFICIENT_RESOURCES`，直接指向矿卡 `27 MHz` 锁死时钟表。 |
| **Boot 11** | `V11` 修复 `HUBCLK`/`DISPCLK` + `RMDisableDispNotifyCfgCmd=1` + `RMEnableIMP=0` + `RmDisableDisplayMux=17` | **历史性突破 #2**：**首次 `OBJDISP` 活态 0 Code 43 启动！** Windows 成功枚举 `\\.\DISPLAY5..8` 与 5 个显示目标；发现 PMU 报 Xid 62（因 `PROG[0]`/`PROG[1]` 存在重复 `810 MHz`）。 |
| **Boot 12** | `V12`（对齐 RTX 2070 无重复时钟曲线）+ `DISP-PROBE-V9` | **0 Code 43、0 蓝屏**；定位出 `AUX0..6` HPD 映射到 `GPIO_INPUT_CNTL_1..7`（`0xD740..D758`）。 |
| **Boot 13** | 编程 `GPIO_INPUT_CNTL_4 = 0x111`（`GPIO[17] INV=1`） | **`AUX3` 首次翻转 `HPD_STATUS = 0x10000000`（PLUGGED）**；同时确认无 `RmDisableGspLoad=1` 时 GSP-Lite 必超时 22s 报 Code 43。 |

---

## 二、阶段二：`J1` 原生 DP 初轮穷举排查（Boot 14–27）

| Boot | 核心动作 | 关键结果与里程碑 |
|---|---|---|
| **Boot 14–16** | `EnableMsHybrid=0`；修复 PMU Xid 62；核对实物照片与代码 Bug | **0 Xid 62！** 推翻了早期“缺耦合电容”的误判，确认 `J1`/`J5` 贴片零件齐全；同时修正 `AUTO_DPCD_READ` 与 `HYBRID_PADCTL` 掩码两处诊断 Bug。 |
| **Boot 17–19** | 扩展至 **7-Gate**（新增 `0xE5C4`、`0xE2B0`、`0xE2B4`），完整对齐 RTX 2070 DEVINIT（`0xE5C8=1`、`0xE2E0/E2E4=FFFFFFFF`） | `AUX3` 控制器/1MHz 时钟/FSM/IRQ 全部证明活着，但 DPCD 仍 `2100 μs TIMEOUT`；Boot 19 零重启实验确认 `RMDisableDispNotifyCfgCmd`/`RMEnableIMP`/`RmDisableDisplayMux` 为必需键。 |
| **Boot 20–22** | `PTIMER` 精度标定、64 组 `HYBRID_PADCTL` 穷举、完整 GOP PDISP 镜像对齐 | `AUX3` TX 1MHz 时序精确吻合规范，捕获 `648 ms` HPD 脉冲，但所有 50+ 唤醒与协议组合均 `TIMEOUT (non_to=0)`。 |
| **Boot 23** | 尝试在开 PLM 下写 `0xE1B8` / `0xE288` / `0x132A00` | **踩雷 #2**：立刻卡死 GPU PRI 环（`0xBADF1020`），需彻底断电冷启恢复。**永久拉黑写这三个地址！** |
| **Boot 24–25** | 抓取 Windows 实时 ETW，发现 `V12` 的 DP++ 条目误判 `J1` → 制作纯 DP `V13` 复测 | **关键收获**：`V13` 彻底消除了 DP++ 误判（事后证明这为 Boot 40 直接点亮原生 DP 铺平了道路），同时完成 TU106 全部 569 熔丝审计；但当时因 Pin 15 氧化未发现，官方驱动与 UEFI 仍均报 `0x10000100` 超时。 |
| **Boot 26–27** | `50 ms` 强制下拉 RC 回弹测试 + **物理拔掉 DP 线空口 A/B 对照** | 证明 `AUX3` 硅片 TX/RX 全活，并观测到空口 `I2C6_OVR = 0x27`。**（当时曾误将 `0x27` 推断为阻断原生 DP 的板级硬件故障，先转向测试 `J5`；该推断后在 Boot 40 被万用表与实测推翻修正！）** |

---

## 三、阶段三：转向 `J5`（DVI-D）、Linux 对照破案与 Windows 4K@60Hz 通关（Boot 28–39）

| Boot | 核心动作 | 关键结果与里程碑 |
|---|---|---|
| **Boot 28–29** | `V14` 新增 `J5` DVI-D 定义 + 接上 6 元无源 DVI→HDMI 转接头；全扫 10 路物理 I2C | `GPIO[14]` (`J5` HPD) 立刻通畅（`0x4000 → 0x0000`）；当时 `I2C3` 读不到 EDID（事后证实系接触/氧化），通过反汇编找到官方键 `DevicesConnected = 0x100`。 |
| **Boot 30** | `V14` + `DevicesConnected = 0x100` | **历史性突破 #3（首次实体信号！）**：`conn=0x100, active=0x100`，显示器 LED **首次从红变蓝！** 顺藤摸瓜查出矿卡 ROM 的 `BIT 'U'` TMDS `SOR_PLL0/2/4` 与 `IED[0]` 被大面积阉割。 |
| **Boot 31–33** | `V15`（修复 56B TMDS `SOR_PLL`）→ `V16`（纯单链路 DVI）→ `V17`（单链路 HDMI-A）+ `D3DKMTGetScanLine` + `DISP-PROBE-V26` 上电 `SOR2` 跑模拟校准 | ① `D3DKMTGetScanLine` 实锤 `HEAD0`/`VPLL0` 以 `48.363 kHz / 60.004 Hz` 持续扫描；② **`SOR2 → IFPA → R533` 16 阶模拟终端校准完美翻转（`mask=0xFFC0, bs_adj=5`）**；但 Windows 下仍黑屏！ |
| **Boot 34** | 尝试 UEFI 写 `0x610800` (`FE_DEBUG_CTL`) 直接出彩条（`V27`） | **踩雷 #3**：`0x610800` 直接卡死 `PDISP_FE`（`0xBADF1002`）。放弃自写 GOP Core 通道，转入开源 Linux `nouveau` 对照！ |
| **Boot 35–37** | 部署 4GB Arch Linux Live + `nouveau (NvGspRm=0, NvBios=v17)` | **历史性突破 #4（首次清晰亮屏！）**：Boot 37 用同一套硬件、`V17` 与 6 元转接头，**直接点亮 720p / 1080p@60Hz 彩色画面！** 100% 证明黑屏纯属 Windows 驱动问题。 |
| **Boot 38** | 静态对比 `nvlddmkm.sys` 与 Linux Boot 37 BAR0 → 揪出 `0x0000e808` → 设置 **`RMDisableOptimalPowerForPadlinkPll = 1`** | **历史性突破 #5（Windows 首次实体出图！）**：首试一次点亮 Windows 桌面，功耗回落至健康 **`P8 / 21W`**，0 报错！ |
| **Boot 39** | 彻底清理并重插 `J1`/`J5` + `DISP-PROBE-V24` → `I2C3` 在 UEFI 读出完整 `M27P20` EDID → ETW 抓出 Windows `I2C3` 15 μs 拦截 → 去掉 `DevicesConnected`，设置 **`RMI2cValidatedPortMask = 0x3FF`** + **`RMI2cRevalidateDdcPortWAR = 1`** | **历史性突破 #6（`J5` 完美通关！）**：热重启驱动瞬间实现 **零强制连接、真·即插即用识别 `M27P20`（完整 256B EDID）、原生 `3840×2160 @ 60Hz (594.000 MHz)` 与 `2560×1440 @ 120Hz`**；配置 `Boot0005` 日常自动解锁！ |

---

## 四、阶段四：万用表翻案 `J1` 原生 DisplayPort、`V19` 修复与双口点亮（Boot 40–41，高刷 WIP）

| Boot | 核心动作 | 关键结果与里程碑 |
|---|---|---|
| **Boot 40** | 万用表逐脚测量 `J1` 揪出 **Pin 15（`AUX+`）深度氧化**并彻底擦通 → 对比 `BIT 'd'` 构建 **`V19`**（补齐 96B DP `SOR_PLL0/4`、`PADCTL TX_PU`、`DP_INFO LEVELS`）→ 在线验证 `RMEnableIMP=1` | **历史性突破 #7（`J1` 原生 DP 翻案与 HBR3 锁通！）**：<br/>① UEFI `L0000051.LOG` 首读 **`AUX3 post=10000004 dpcd=81c41412/c1010001`**，同时 `i2c6_idle` 仍为 `27`，**彻底修正早期对 `0x27` 的硬件损坏误判**；<br/>② Windows 原生识别 `M27P20`（`conn=0x400`，解锁 `4K@144/120/95/60Hz`）；<br/>③ 升级 `V19` 后 ETW 实锤 **`4 × 8.10 Gbps` (HBR3) 物理链路锁定（`DPCD 77 77 01`）**；<br/>④ 复证 `RMEnableIMP=1`（即使保留 `RMDisableDispNotifyCfgCmd=1`）仍会触发 Code 43；<br/>⑤ 发现部分主板固件会在 `BootNext` 链式启动后重置 Windows 修改的 `BootOrder`。 |
| **Boot 41** | Linux `nouveau` + **`V19`** 二次对照实测 `J1` DP-1 → 自动重启回 Windows 分档实测 `4K @ 60/95/120/144 Hz` | **历史性突破 #8（`J1` 原生 DP 双系统点亮！）**：<br/>① Linux `nouveau` 一次训练通过 **`4 × 8.10 Gbps` HBR3（`DPCD 77 77 81`）并点亮 `1080p@60Hz` 动态彩条**；<br/>② Windows 原生 DP 成功点亮桌面：**`4K@60Hz (594 MHz)` 与 `4K@95Hz (858.25 MHz)` 均为 `0` 次 HPD 掉线**；<br/>③ 🚧 **遗留 WIP 问题**：进入需要 DSC（`0x0073137a`）且超 `1080 MHz` 标称 `DISPCLK` 的 `4K@120Hz` / `4K@144Hz` 时仍会触发 HPD 掉线/回退 60Hz 或切模式偶现白屏，正持续排查中。 |

---

## 五、曾被证伪或修正的弯路（供后来者省时间）

1. **Windows 注册表 `EDID_OVERRIDE`（写入 `DEFAULT_MONITOR` 下）**：在 WDDM `NOEDID` 状态下被 `dxgkrnl.sys` 完全忽略（96 条内核模式 `ModePruningReason` 全为 `7` 驱动推荐，无一条为 `4` EDID 覆盖）。
2. **`NvAPI_GPU_SetEDID`**：在消费级/矿卡 SKU 上被 `nvapi64.dll` 硬件级拒绝（`-104` Quadro 专属）。
3. **盲目怀疑双链路 DVI、HDMI Enable 位、同步极性或低分辨率不兼容**：经 Boot 31 稳定 15s 保持测试及 `V16`/`V17` 对比全被排除。
4. **认为 6 元无源 DVI→HDMI 转接头不连 DDC 或扛不住高频**：实测只是早期接触氧化；清理重插后不仅完整支持 DDC，还能稳跑 **594.000 MHz（4K@60Hz）**！
5. **早期把 `J1` 空口 `I2C6_OVR = 0x27` 误判为阻断原生 DP AUX 的板级硬件损坏**：Boot 40 实证 `0x27` 仅诱发 `V12` 的 DP++ 误判（已被 `V13/V17/V19` 绕过），并不影响原生 DP AUX；真正导致此前 20 多轮全超时的仅仅是 **`J1` 母座 Pin 15 氧化虚接**！二手矿卡排障，**万用表测物理通断永远比纯软件猜测更直接**。

---

## 六、已知硬件/软件雷区与操作注意事项

复现或二次研究时，请注意以下操作边界：

1. **不要触碰物理 OTP 熔丝**：`FUSE_WDATA (0x02100c)` 保持为 `0`，不要发 `FUSE_CTRL.CMD_WRITE`。
2. **不要轻易刷写物理 SPI VBIOS**：Windows 下使用官方 `vbios` 注册表 `REG_BINARY`（Linux 下用 `nouveau` `NvBios=`），可一键回滚且 0 变砖风险。
3. **不要修改原始生产引导备份**：在 UEFI ESP 中把实验 `.EFI` 放在独立目录（如 `\EFI\40HX-DIAG\`），测试期一律使用一次性 `BootNext`，确认 0 卡死后再配置日常 `BootOrder`。
4. **不要设置 `RmDisableGsp = 1`**：必蓝屏 `0x3B`（正确键为 `RmDisableGspLoad = 1`）。
5. **不要写入 `0x0000e1b8`、`0x0000e288`、`0x00132a00`（PRI 环挂死）与 `0x00610800`（`PDISP_FE` 挂死）**。
6. **关闭 Windows 快速启动（`HiberbootEnabled = 0`）**：确保每次关机/开机都走干净冷启动 + UEFI 7-Gate 解锁流程。
7. **主板 UEFI `BootOrder` 持久化注意**：部分主板固件在走完 Windows 写入的 `BootNext` 后会自动将 `Windows Boot Manager` 重置回 `BootOrder` 第一位；如需永久冷启自动解锁，应在测试稳定后直接进入主板 BIOS Setup 将日常解锁引导项设为 Boot Option #1。
