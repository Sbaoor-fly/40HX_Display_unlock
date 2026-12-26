# 04 · Layer 3：Windows `nvlddmkm.sys` 逆向取证与官方 RM 注册表修复

在 Linux `nouveau`（Boot 37）证明了硬件 + UEFI 7-Gate + `V17` VBIOS + 6 元转接头 100% 正常出图之后，Windows 侧剩下的两个终极难题全部靠 **静态反汇编 `nvlddmkm.sys` (`32.0.16.1656`) + 实时 NVIDIA ETW (`{10de00f0-50fe-4d0e-a83d-bae3f58c94aa}`)** 彻底解开——并且**全部只需要使用 NVIDIA 驱动原生自带的官方 RM 注册表键，零二进制修改、零未签名驱动**。

所有注册表键均位于 CMP 40HX 对应的显示类路径下：  
`HKLM\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\000X`（务必核对 `MatchingDeviceId` 包含 `ven_10de&dev_1f0b`）。

---

## 一、Windows 黑屏的真正元凶：`0x0000e808` Padlink PLL 电源门控缺陷

### 症状
Boot 30–33 中，Windows 已经正常建立桌面、`D3DKMTGetScanLine` 实测 `HEAD0`/`VPLL0` 以 `48.363 kHz / 60.004 Hz` 持续推进扫描行，显示器指示灯甚至从红转蓝，但**始终无法稳定出图**；而同一套硬件和 `V17` VBIOS 在 Linux `nouveau`（Boot 37）下立刻点亮 `720p / 1080p@60Hz` 彩条！

### 静态反汇编实锤（`nvlddmkm.sys` vs Linux 黄金快照）
1. 在 `nvlddmkm.sys @ 0x006fe26a`（`dispStateLoad` 初始化阶段），驱动调用虚函数 `[pDisp + 0x5b8]` → **`0x007087b0`（`dispSetPadlinkPllPower_TU102`）**。
2. 该逻辑受注册表开关 **`RMDisableOptimalPowerForPadlinkPll`**（`[pDisp + 0x173a]`，默认 `0`）控制：
   - 当它为 `0` 时，驱动遍历所有初始未使用的 Padlink，并把 BAR0 **`0x0000e808`（`NV_PVTRIM_SYS_SPPLL0_CFG2`）** 中对应的位 `bit ((padlink - 10) & 31)` 置 **`1`（POWER DOWN 断电）**！
   - 对应位映射：`bit 22 = IFPA (J5)`、`bit 23 = IFPB`、`bit 24 = IFPC`、`bit 25 = IFPD (J1)`。
3. **致命缺陷**：穷举整个 `nvlddmkm.sys` 中对 `[pDisp + 0x5b8]` 的**全部 19 处调用点**后发现：
   - 只有 **DisplayPort**（`0x00325e1e`、`0x00346489`）和 **HDMI 2.1 FRL / Ada**（`0x006df793`、`0x00790bba`、`0x0079500a`）路径会在出图时把它重新上电（清零对应位）；
   - **整个驱动中没有任何 TMDS（DVI / HDMI 2.0）代码路径会重新给 `0x0000e808` 上电！**
   - 而在正常带 GOP 的游戏卡上，启动阶段 `IFPA` 已在使用或初始化状态不同；但在无 GOP 的矿卡上，`dispStateLoad` 把 `IFPA` 的 `0x0000e808` bit 22 一关，TMDS 输出就永远残废了。Linux `nouveau` 从未碰过 `0x0000e808`，所以 Linux 秒亮！

### 修复（Boot 38 首试即点亮！）
写入以下官方 RM 显示电源门控禁用键（核心为第一项）：
```text
RMDisableOptimalPowerForPadlinkPll   = 1 (DWORD)  // 禁止关闭 0x0000e808 Padlink PLL
RMDisableDispClkDisablement          = 1 (DWORD)  // 禁止关闭 DISPCLK
RmDispLowPowerFeatures               = 0 (DWORD)  // 关闭显示低功耗特性
RmDispInitLatencyDispclkOptimization = 0 (DWORD)  // 关闭初始 DISPCLK 压频优化
```
Boot 38 重启后，**一次点亮实体 Windows 桌面**，且连带之前卡在 `P0 / 44W` 的异常功耗也恢复为健康的 **`P8 / 21W`**！

---

## 二、Windows 读不到真实 EDID 的根因：`I2C3` 端口校验误杀

### 症状
Boot 39 清理并重新插拔接口后，UEFI 日志（`L0000049.LOG`）通过 `I2C3` **完美读出 128 字节 `M27P20` 真实硬件 EDID（`sum8 = 0x00`）**；但进入 Windows 后去掉 `DevicesConnected = 0x100`，`NVAPI` 却返回 `conn = 0x0`，连手动调 `NvAPI_I2CRead(0x100, 0xA0)` 也立刻返回 `-1`。

### ETW + 反汇编实锤
1. 抓取 2 秒实时 NVIDIA RM ETW（`boot39_i2c_probe2.etl`）：
   - `NvAPI_I2CRead` 依次调用 `NV0073_CTRL_CMD_SPECIFIC_GET_I2C_PORTID (0x00730250)` → `GET_TYPE (0x00730211)` → **`NV402C_CTRL_CMD_I2C_GET_PORT_INFO (0x402c0102)`**；
   - **仅耗时 `8~15 μs` 就直接退出，根本没有调用真正的 `NV402C_CTRL_CMD_I2C_INDEXED (0x402c0101)`！**（正常 100 kHz I2C 读 16 字节至少需要 >1,800 μs）。
2. 反汇编 `0x004a0650` / `0x004a06c0` / `0x00332320`（`i2cPortIsValid`）与 `0x003337e6`（`i2cValidatePorts`）：
   - 驱动启动校验 I2C 端口后，把 `pI2c->portInfo[3]`（`[pI2c + 0x1120 + 3*4]`）的 bit 4（`VALID`）清成了 `0`，导致后续一切 DDC/EDID 读操作在入口就被直接拦截；
   - 在 `0x00333800`，驱动先读注册表 **`RMI2cValidatedPortMask`**（`[pI2c + 0x1160]`）：若非零，则按位直接把对应端口置为 `VALID (|= 0x10)`；
   - 在 `0x003324ed`，若设置了 **`RMI2cRevalidateDdcPortWAR = 1`**（`[pI2c + 0x30a]`），在 DDC 端口被标记无效时还会自动触发运行时重校验并写回掩码。

### 修复（零重启热生效，直冲 4K@60Hz！）
彻底**删除**之前的 `DevicesConnected = 256` 强制连接权宜之计，添加：
```text
RMI2cValidatedPortMask    = 0x000003FF (DWORD)  // 放行物理 I2C 端口 0..9（含 I2C3）
RMI2cRevalidateDdcPortWAR = 1          (DWORD)  // 允许运行时 DDC 端口重校验
```
执行 `pnputil /restart-device` 热重启 40HX 驱动后，**立即达成**：
- **`NvAPI_I2CRead(0x100)` = `0`**，**`EDID(0x100)` = `0`（完整 256 字节真实 EDID）**；
- Windows QDC 识别为 **`name = "M27P20"`、`fromEdid = 1`、`forced = 0`、`edidValid = 1`**；
- 直接原生输出 **`3840×2160 @ 60.000Hz`（`594.000 MHz`）**，解锁全部 27 档原生分辨率（含 **`2560×1440 @ 120Hz`**、**`1920×1080 @ 120Hz`**）！

---

## 三、完整生效的官方 RM 注册表键清单（含每项原理）

| 注册表键名 | 类型 | 值 | 作用与逆向依据 |
|---|---|---:|---|
| `vbios` | `REG_BINARY` | `V19`（或 `V17`，327,168 B） | 纯软件 VBIOS 覆盖，零 SPI 刷写（`V19` 同时支持 `J5` HDMI 2.0b 与 `J1` 原生 DP 1.4a） |
| `AdapterType` | `DWORD` | `1` | WDDM 显示适配器模式（**必须为 1**；`2`=TCC 计算卡，`0`=非法） |
| `EnableMsHybrid` | `DWORD` | `0` | 关闭矿卡/笔记本驱动默认的 MsHybrid 核显中转模式（在 `PAGE_DD` 中控制 28 处显示分支） |
| `EnableGpuFirmware` | `DWORD` | `0` | 禁用完整 GSP-RM 固件接管 |
| `RmDisableGspLoad` | `DWORD` | `1` | 跳过 CMP 40HX 会超时 22s 报 Code 43 的 GSP-Lite/DPU ACR 加载（**安全无蓝屏！切勿误用 `RmDisableGsp=1`！**） |
| `RMDisableDispNotifyCfgCmd` | `DWORD` | `1` | 与 `RmDisableGspLoad=1` 配套：`0x00948c00` 检查 GSP-Lite 句柄，未设此键会报 `NV_ERR_NOT_READY (0x6D)` → Code 43 |
| `RMEnableIMP` | `DWORD` | `0` | 跳过依赖 GSP/DPU 通信的 IMP 仲裁调用（Boot 19 与 Boot 40 两次实测：即使保留 `RMDisableDispNotifyCfgCmd=1`，设为 `1` 仍必然触发 Code 43） |
| `RmDisableDisplayMux` | `DWORD` | `17` (`0x11`) | 禁用 DisplayMux 切换逻辑（Boot 19 实测必需） |
| `RmDpuHdcpOffload` / `RmDisableHdcp22` / `RMHdcpOffload` | `DWORD` | `0` / `1` / `0` | 关闭依赖 DPU/GSP 的 HDCP 2.2 卸载，避免初始化卡顿 |
| **`RMDisableOptimalPowerForPadlinkPll`** | **`DWORD`** | **`1`** | **核心出图键**：修复 `0x0000e808` TMDS Padlink PLL 断电黑屏缺陷 |
| `RMDisableDispClkDisablement` / `RmDispLowPowerFeatures` / `RmDispInitLatencyDispclkOptimization` | `DWORD` | `1` / `0` / `0` | 配合稳定 DISPCLK 与显示低功耗状态 |
| **`RMI2cValidatedPortMask`** | **`DWORD`** | **`0x3FF` (`1023`)** | **核心 EDID 键**：修复 `I2C3` 端口有效性被清零导致无法读取 EDID |
| **`RMI2cRevalidateDdcPortWAR`** | **`DWORD`** | **`1`** | **核心 EDID 键**：开启 DDC 端口运行时重校验 |

> **致命避坑提醒：`RmDisableGsp = 1` 必蓝屏！**  
> Boot 9 实测：设置 `RmDisableGsp = 1` 会让驱动不分配 `pGsp` 对象（`NULL`），在 `nvlddmkm+0x5784d7`（`gspEmemTransfer`）立刻触发空指针解引用蓝屏 **`BSOD 0x3B (0xC0000005)`**。正确做法是只用 **`RmDisableGspLoad = 1`**！

---

## 四、附带发现：为什么 `SOR` 分配到了 `SOR2` 而 Linux 用的是 `SOR0`？

在静态分析 `nvlddmkm.sys` 时还顺带解开了一个困扰多轮的现象（[Boot 31 ETW](07-experiment-chronicle.md)）：
- Linux `nouveau` 将 `J5`（Pad Macro 0 / `IFPA`）分配给了 **`SOR0`**；
- Windows `nvlddmkm.sys` 却动态分配了 **`SOR2`**（通过 `NV0073_CTRL_CMD_DFP_ASSIGN_SOR`）。
- 原因在于 `dispGetFreeSorMask (0x00709210)` 会调用 `[pGpu+0x2110]+0x520 (0x00968480)` 读取 BAR0 **`0x0008a15c`**（HDA 音频 SOR 能力掩码），将空闲 SOR 拆分为优先桶与次选桶，从而把带音频能力的 `SOR2` 优先分配给了 HDMI 目标。由于 `BIT 'U'` IED 脚本使用 `0x4061c00c` 相对 OR 索引寻址，且图灵 `XBAR` 可把任意 SOR 交叉路由至 `IFPA`，`SOR2 → XBAR → IFPA` 完全正常。

---

## 五、当前待排查（WIP）：原生 DP 超高刷新率（`4K@120Hz / 144Hz`）驱动边界

在 Boot 40–41 打通 `J1` 原生 DisplayPort 后，上述同一套官方 RM 注册表 + `V19` VBIOS 已经在 Windows 下直接点亮了原生 DP 桌面，其中 **非压缩模式**（`4K@60Hz / 594 MHz` 与 `4K@95Hz / 858.25 MHz`）ETW 连续监测均实现 `0` 次 HPD 掉线。

但当分辨率切到需要 **DSC 压缩（ETW 观察到 `NV0073` `0x0073137a` 调用）** 且像素时钟超过 `1080 MHz` 标称 `DISPCLK` 的 **`4K@120Hz (1188 MHz)` / `4K@144Hz (1273.5 MHz)`** 时，目前会出现周期性 HPD 掉线/回退 60Hz 或切模式偶现白屏。关于 `0x0073137a`（DSC/FEC 控制）、`RMEnableIMP=0` 下的 `DISPCLK` 上限，以及物理 `Pin 17` 接触余量的深入排查记录，详见 [06-displayport-j1-forensics.md](06-displayport-j1-forensics.md#四当前待排查的关键问题wip为何暂不视为-4k144-完全通关)。
