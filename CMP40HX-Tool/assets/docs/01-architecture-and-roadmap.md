# 01 · 总体架构与解锁路线图

## 一、实验目标硬件与软件基线

| 项目 | 规格 / 实测信息 |
|---|---|
| 显卡型号 | ASUS CMP 40HX（`CG161P REV. 2.00` PCB，同系列见于华硕 GTX 1660S / RTX 2060S EVO） |
| GPU 芯片 | `TU106-100-A1`（`NV_PMC_BOOT_0 = 0x166000a1`） |
| PCI ID | `PCI\VEN_10DE&DEV_1F0B&SUBSYS_88041043&REV_A1` |
| 物理视频接口 | `J5`（Dual-Link DVI-D，焊齐）；`J1`（DisplayPort，焊齐）；`J10`（HDMI，空焊） |
| 线材与显示器 | • `J5` → 6 元无源 `24+1` DVI-D 转 HDMI 转接头 → 标准 HDMI 线 → `M27P20` (`SKG2704`)<br/>• `J1` → 标准 DisplayPort 线 → `M27P20` (`SKG2704`, 支持 DP 1.4 HBR3 + DSC 4K@144Hz) |
| Windows 驱动 | NVIDIA WDDM 驱动（`nvlddmkm.sys` `32.0.16.1656` / `616.56`，未做任何二进制修改） |
| Linux 对照环境 | Arch Linux Live（内核 `7.3.6`，开源 `nouveau`，参数 `NvGspRm=0,runpm=0`） |

---

## 二、为什么原版矿卡无法出图？四层封锁全景

CMP 40HX 并非只有一个“开关”挡住显示输出，而是从芯片启动到操作系统桌面，存在**四道彼此独立、层层嵌套的封锁**：

| 层级 | 封锁机制 | 单独未解时的表现 | 本项目解法 |
|---|---|---|---|
| **Layer 1：芯片硅片与 DEVINIT** | ① `FUSE_OPT_DISPLAY_DISABLE*` / `DEFECTIVE` / `CTRL_OPT_DISPLAY` 置位；<br/>② `NV_PMC_ENABLE.PDISP`（Bit 30）关闭；<br/>③ 矿卡 DEVINIT 跳过 `DispPLL`、`UPHY` 校准及部分 PMGR 寄存器（`0xE5C8`、`0xE2E0/E2E4`）。 | BAR0 `0x610000`（`PDISP`）全读出 `0xBADF1301`，系统完全看不到显示控制器。 | **UEFI 启动前 7-Gate 易失性解锁**：清显示熔丝影子 + 脉冲复位 `PDISP` + 完整重放同芯 `TU106` RTX 2070 的 `DispPLL`、`66-write UPHY`、`SW_SYS_CAP` 与 `PMGR` / HPD GPIO 初始化（全易失性、零熔丝烧写，同时覆盖 `J5` 与 `J1`）。 |
| **Layer 2：矿卡 VBIOS** | ① `DCB` 表条目数为 `0`，`GPIO` 表无 HPD 定义；<br/>② `HUBCLK` / `DISPCLK` 被锁死在 `27 MHz`（导致 `OBJDISP` 初始化超时 Code 43 或 PMU Xid 62）；<br/>③ `BIT 'U'` TMDS 与 `BIT 'd'` DisplayPort 的 `SOR_PLL0/2/4`、`PADCTL TX_PU` 与驱动电平表均被阉割。 | 驱动加载直接 Code 43 / Xid 62，或接口能握手/有载波却无法锁相出图。 | **Windows `vbios` 注册表 `REG_BINARY` 纯软件覆盖（`V19`）**（Linux 用 `NvBios=`）：恢复 `DCB`/`Conn`/`GPIO`、修复 PMU 安全时钟表、还原 `TU106` TMDS（56B）与 DP（96B）模拟脚本，将 `J5` 声明为单链路 `HDMI-A`、`J1` 声明为纯原生 `DP`。 |
| **Layer 3：Windows `nvlddmkm.sys` 运行时逻辑** | ① `CMP 40HX` 无法正常启动 `GSP-Lite/DPU`（`RmDisableGspLoad=1` 与 `RMEnableIMP=0` 必备，否则 Code 43）；<br/>② 矿卡驱动默认 `EnableMsHybrid=1`（笔记本核显中转模式）；<br/>③ **`0x0000e808` Padlink PLL 门控缺陷**：TMDS 路径永不重新上电 `IFPA`；<br/>④ **`I2C3` 端口校验误杀**：跳过硬件 DDC 导致 `J5` 读不到 EDID。 | ①~②：无显示目标或 Code 43；<br/>③：`J5` 60Hz 扫描行正常跑但屏幕全黑；<br/>④：`J5` 只能靠强制连接跑 `NOEDID 1024×768`。 | 纯使用 **NVIDIA 官方已内建于 `nvlddmkm.sys` 的 RM 注册表键**：<br/>- `RMDisableOptimalPowerForPadlinkPll = 1` 解决 `J5` TMDS 黑屏；<br/>- `RMI2cValidatedPortMask = 0x3FF` + `RMI2cRevalidateDdcPortWAR = 1` 恢复 `J5` 真实 256B EDID；<br/>- 配套 `EnableMsHybrid=0`、`RmDisableGspLoad=1`、`RMEnableIMP=0` 等稳定键。 |
| **Layer 4：物理接口、接触状态与协议上限** | ① 矿卡长期未用导致 `J5`/`J1` 座子针脚深度氧化（尤其 `J1` Pin 15 `AUX+`）；<br/>② `J5` 若标成传统 DVI 会被软件限死在单链路 `165 MHz`；<br/>③ `J1` 原生 DP 在 `4K@120Hz/144Hz` 跨入 DSC 与 `>1080 MHz` 像素时钟边界。 | ① EDID 读取失败或 AUX 100% 超时；<br/>② `J5` 上不去 4K60；<br/>③ `J1` 超高刷模式掉线/回退（WIP）。 | ① 物理清洁并万用表实测连通性；<br/>② `J5` 以 `HDMI-A` 直通 **HDMI 2.0b（`594 MHz` / `4K@60Hz` / `2K@120Hz`）**（✅ 稳定）；<br/>③ `J1` 原生 DP 1.4a 已打通 **Linux `4×8.10 Gbps` HBR3 彩条** 及 **Windows `4K@60Hz / 4K@95Hz`**，**`4K@120Hz/144Hz` 高刷稳定性排查中（WIP）**。 |

---

## 三、核心方法论：我们如何把“玄学黑屏”一步步拆解成可证伪的问题？

整个研究共经历了 **41 次 Boot 实验**，最终能一击命中各层根因，靠的不是盲猜改参数，而是**严格的隔离二分法（Binary Isolation）**：

1. **先证硅片活着（Boot 5–13）**：不急着进 Windows 看画面，先在 UEFI 下直接读 `0x610000 = 0xC5700400`、`HW_SYS_CAP = 0x0F0F`、`SOR0..3 = 0x0B004B00`，并验证 `DispPLL` 锁定（`0xE8D0 = 0x10`）与物理 HPD 电平翻转。
2. **用 `ETW` + 静态反汇编打破黑盒（Boot 14–31）**：每当 Windows 出现 Code 43、Xid 62、DP++ 误判、或 `I2C` 静默失败，直接抓 NVIDIA RM ETW（Provider `{10de00f0-50fe-4d0e-a83d-bae3f58c94aa}`）配合 `nvlddmkm.sys` 静态反汇编，精确定位到具体 RVA 与指令。
3. **用 `D3DKMTGetScanLine` + 片内模拟终端校准切开前端与后端（Boot 31–33）**：
   - `D3DKMTGetScanLine` 证明 `HEAD0`/`VPLL0` 已经在以精准的 `48.363 kHz / 60.004 Hz` 扫描；
   - UEFI 主动上电 `SOR2 → XBAR → IFPA` 运行 16 阶 `TMDS_TERMADJ` 扫描，拿到完美的单调翻转 `mask = 0xFFC0, bs_adj = 5`，证明 GPU 模拟发射端与片外 `R533`（`IFPAB_RSET`）100% 活着。
4. **用 Linux `nouveau` 两次“照妖镜”一刀切开硬件/VBIOS 与 Windows 驱动（Boot 37 & Boot 41）**：
   - **Boot 37（`J5` HDMI）**：同样的硬件与 `V17` VBIOS，Linux `nouveau` 秒亮 1080p60 彩条 → 静态比对黄金 BAR0 立刻揪出 Windows `0x0000e808`（`RMDisableOptimalPowerForPadlinkPll = 1`），Boot 38 Windows 首战点亮；
   - **Boot 41（`J1` DP）**：清理 Pin 15 并补齐 `V19` DP 参数后，Linux `nouveau` 以 `4×8.10 Gbps` HBR3 一次训练通过（`DPCD 77 77 81`）并点亮彩条 → 直接证明 `J1` 物理链路、UEFI 与 `V19` 全完好，把剩余的 `4K@120/144Hz` 掉线问题精准收敛到 Windows 高刷/DSC/DISPCLK 边界。
5. **用 15 μs ETW 耗时异常秒破 Windows `J5` EDID 读取（Boot 39）**：
   - 清理重插后 UEFI 在 `I2C3` 读出真实 `M27P20` EDID，但 Windows `NvAPI_I2CRead` 在 `15 μs` 内返回失败（远小于 100 kHz I2C 传输耗时），直指软件前置拦截；反汇编 `NV402C_CTRL_CMD_I2C_GET_PORT_INFO (0x402c0102)` 立刻找到 `RMI2cValidatedPortMask`，热重启驱动直接拉起原生 4K@60Hz。
6. **敢于用万用表复测并修正自己的前期推断（Boot 40）**：
   - 当 `J5` 硬件完好后，对之前“板级 `0x27` 旁路导致 `J1` 坏掉”的推断保持怀疑，直接上万用表量通断，揪出 Pin 15 氧化虚接，不仅打通了 `J1` 原生 DP，还用铁证修正了对 `I2C6_OVR = 0x27` 的错误归因（详见 [06-displayport-j1-forensics.md](06-displayport-j1-forensics.md)）。

---

## 四、技术原理解析：为什么“DVI 转 HDMI”能直通原生 4K@60Hz？以及双口带宽边界

1. **物理层本质**：无源 `DVI-D → HDMI` 转接头内部**没有转换芯片**，它纯粹把 `J5` 的 4 对高速 TMDS 差分线（`IFPA_L3` Clock + `IFPA_L2/L1/L0` Data 0~2）、DDC（`I2C3`）、`+5V` 与 `HPD`（`GPIO[14]`）纯铜直连到 HDMI 座子。
2. **硅片层本质**：`TU106` 硅片内并没有独立的“低速 DVI 发射器”和“高速 HDMI 发射器”——接在 `IFPA` 上的本来就是完整的 **HDMI 2.0b（`600 MHz` / `18 Gbps`）TMDS PHY**。
3. **协议层突破**：当 VBIOS 把 `J5` 声明为传统 DVI 时，驱动会按 1999 年 DVI 1.0 规范将单链路时钟卡死在 `165 MHz`；而在 `V17`/`V19` VBIOS 中把 `J5` 声明为原生 **`HDMI-A`（`0x1361`，开启 HDMI Enable）** 后，驱动读到 `M27P20` 的 HDMI 2.0 EDID，直接按 **HDMI 2.0b 协议**（启用 SCDC、1/40 时钟分频与加扰）往 `IFPA` 这 4 对铜线上发射 **`594.000 MHz`（6 Gbps/lane）** 信号。
4. **双口带宽上限对照**：
   - **`J5`（TMDS / HDMI 2.0b）**：上限 `600 MHz`（18 Gbps），稳定实测 **`3840×2160 @ 60Hz`**（RGB 8-bit）、**`2560×1440 @ 120Hz`**、**`1920×1080 @ 120Hz`**。
   - **`J1`（原生 DisplayPort 1.4a）**：物理链路已实测通过 **`4 × 8.10 Gbps`（HBR3 = 32.4 Gbps）**，Windows 稳定实测非压缩 **`4K@60Hz (594 MHz)`** 与 **`4K@95Hz (858.25 MHz)`**；需要 DSC 且超 `1080 MHz` 像素时钟的 **`4K@120Hz / 144Hz`** 目前正在排查中（详见 [06-displayport-j1-forensics.md](06-displayport-j1-forensics.md)）。
