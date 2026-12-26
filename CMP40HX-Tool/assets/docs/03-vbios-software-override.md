# 03 · Layer 2：零刷写 VBIOS 软件覆盖（`V17` → `V19` 完整补丁详解）

在打通 `PDISP` 硬件后，不能直接把原版矿卡 VBIOS 交给显卡驱动——矿卡 ROM 里删空了显示设备表、压死了显示时钟、还同时阉割了 **TMDS（`BIT 'U'`）** 和 **DisplayPort（`BIT 'd'`）** 两套模拟 PLL 与驱动电平脚本。

本项目全程采用 **纯软件 VBIOS 覆盖**（**从头到尾 0 次刷写物理 SPI Flash**）：
- **Windows**：将补丁后的完整 327,168 字节 ROM 写入显卡注册表项 `HKLM\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\000X` 下的 **`vbios`（`REG_BINARY`）** 键值（Boot 8 已通过 `NvAPI_GPU_GetVbiosImage` 逐字节验证 `nvlddmkm.sys` 原封不动运行注册表里的补丁 VBIOS）。
- **Linux**：直接通过 `nouveau` 内核模块参数 `config=NvGspRm=0,NvBios=cmp40hx_v19.bin` 从 `/lib/firmware/` 加载。

可复现的完整 Python 补丁脚本见 [poc/vbios/patch_vbios.py](../poc/vbios/patch_vbios.py)（默认生成 `V19`，同时支持 `--profile v17` / `--profile v16`）。

---

## 一、基准原版 VBIOS 与已验证补丁指纹

- 基准 ROM：华硕 CMP 40HX 实时导出的原版镜像（长度 `0x4FE00` = `327,168` 字节，含 5 个 ROM 分段）
- 原版参考 SHA-256：`980B52F4220B63ACAB1F8D34EF018157C16A293402711A6A98CEBF215EA9A7B4`
- **`V17`** 参考 SHA-256（`J5` HDMI 2.0b 稳定基线）：`6CF7C283CC58FCD564076A9F3056D0814D0E6F75C3431AB71FF6CD76FF32643A`
- **`V19`** 参考 SHA-256（`V17` 超集：`J5` HDMI 2.0b + **`J1` 原生 DP 1.4a 完整 PHY/PLL/LEVELS 修复**）：`DFE7ED94AF32BA160C79CA43CBBFD66D9CB77DBB5741D1772B27299B0F838E84`

所有修改均严格落在原版预留结构内，**不改变任何表长、不破坏任何 16-bit 内部脚本指针、不改动显存/功耗/风扇/电压核心表**，并重算受影响分段的 `sum8` 校验和（`ROM[0]`、`ROM[2]`、`ROM[3]`）。

---

## 二、补丁的五大组成部分

### Part A：恢复显示拓扑表（BIT 指针、GPIO v4.1、DCB 4.1、Connector 表）

1. **恢复 BIT 显示脚本根指针（`ROM[0]`）**：
   - 矿卡 VBIOS 里这些脚本实体其实还在 ROM 中，只是 BIT 表头指针被清空了！
   - `0x03CC` → `0x5231`（`BIT 'd'` DP Info 表）
   - `0x03CE` → `0x4F35`（`BIT 'U'` IED 显示脚本表，自带 `IFPA`/`IFPB` 条目）
   - `0x03E1` → `0x6819`（Display Scripting 表）

2. **恢复 4 路 HPD 热插拔引脚（GPIO v4.1 表，`0x4BAA`）**：
   - 原版矿卡 ROM 的 GPIO 表里已经保留了正确的 `input_hw_enum`（`0x41/43/44/45`），只是把功能号改成了 `0xFF`（未用）：
   - `GPIO[14]`（`@ 0x4C04`）：`0eff0041ef00` → **`0e070041bf01`**（`func=0x07 HOTPLUG_A`，低电平有效，对应 **`J5` DVI-D**）
   - `GPIO[17]`（`@ 0x4C16`）：`11ff0044ef00` → **`11520044bf01`**（`func=0x52 HOTPLUG_D`，对应 **`J1` DP**）
   - `GPIO[18]`（`@ 0x4C1C`）：`12ff0045bf01` → **`125e0045bf01`**（`func=0x5E HOTPLUG_E`）
   - `GPIO[27]`（`@ 0x4C52`）：`1bff0043ef00` → **`1b510043bf01`**（`func=0x51 HOTPLUG_C`）

3. **重建 DCB 4.1（`@ 0x53CF`）与 Connector 表（`@ 0x55CA`）**：
   - **`DCB[0]` / `Conn[0]`（对应物理接口 `J1` 原生 DP）**：
     - `DCB[0]`：`w0 = 0x02800F66`（`type=DP, i2c=6/AUX3, heads=0xF, conn=0, bus=6, or=2`），`w1 = 0x04600020`（纯原生 DP，**刻意不声明成对的 DP++ TMDS 条目**，借此绕开本卡 `I2C6_OVR=0x27` 触发的 `dpAuxHybridDetectDongle_TU102` 误判！）。
     - `Conn[0]`：`0x00020046`（`type=0x46 DP_EXT`, `loc=0`, `HPD_D / GPIO[17]`）。
   - **`DCB[3]` / `Conn[3]`（对应物理接口 `J5`）**：
     - `J5` 的单链路走线在 `CG161P` 主板上直连 `IFPA`（Pad Macro 0，`or=1`，`sublink=1`），DDC 总线直连 `CCB[3]`（`0x10000003` → `I2C3 / AUX0`）。
     - `DCB[3]`：`w0 = 0x01033F32`，`w1 = 0x00020010`（`Single-Link A` + `bit 17 HDMI Enable = 1`）。
     - `Conn[3]`：**`0x00001361`**（`type=0x61 HDMI-A`, `loc=3`, `bit 12 = Hotplug A`）。
     - 正是这个改动，解除了传统 DVI 1.0 对单链路 `165 MHz` 的协议封顶，让 `TU106` 通过 `J5` 的 4 对高速差分线直出原生 **HDMI 2.0b（`594 MHz` / 4K@60Hz）**！

---

### Part B：修复 PMU 安全的 `HUBCLK` / `DISPCLK` 时钟曲线（彻底消灭 Code 43 与 Xid 62）

- **问题根源（Boot 6–12）**：原版矿卡 VBIOS 在 Clock Domain / Clock Programming / P-State 3.5 表中把 `HUBCLK` 与 `DISPCLK` 全部锁死在 `27 MHz` 静态值，导致开启 `OBJDISP` 时驱动报错 `STATUS_INSUFFICIENT_RESOURCES`（Code 43）；而在 Boot 11 若错误配置重复频点，会触发 PMU 致命报错 **Xid 62（`FLCN_ERR_MUTEX_ID_NOT_AVAILABLE`）**。
- **解法（对照同芯 `TU106` RTX 2070）**：
  1. 恢复 Clock Domain 表中 `HUBCLK`（`0x75B5`）与 `DISPCLK`（`0x75D6`）的可编程索引；
  2. 将 Clock Programming 表（`0x2095C`）中 `PROG[1..4]`（`HUBCLK`）与 `PROG[12..15]`（`DISPCLK`）的频率源类型恢复为正常 PLL 曲线（无重复 `810 MHz` 槽位）；
  3. 恢复 P-State 3.5（`0x2BB55`）中 `PS[0]`、`PS[3]`、`PS[6]` 的 `HUBCLK`（`405–810 MHz`）与 `DISPCLK`（`PS[0]: nom=1080, min=810, max=1080 MHz`；`PS[3/6]: nom=1080, min=810, max=1330 MHz`）范围。
- **验证**：从 Boot 12 到 Boot 41 连续 30 次启动，**0 次 Xid 62，0 次时钟/PMU 报错**，空闲功耗正常回落至 `P8 / ~21W`。
- *(WIP 观察线索：在当前 `RMEnableIMP = 0` 下，DP 模式实测工作良好的 `4K@60Hz (594 MHz)` 与 `4K@95Hz (858.25 MHz)` 均低于 `1080 MHz` 标称 `DISPCLK`，而出现异常的 `4K@120Hz (1188 MHz)` 与 `4K@144Hz (1273.5 MHz)` 均高于 `1080 MHz`——这是后续排查高刷掉线的重要切入点之一。)*

---

### Part C：修复矿卡被阉割的 TMDS `BIT 'U'` `SOR_PLL` 与模拟 PHY 脚本（`V15` / `V17` 突破）

在 Boot 30 首次从 `J5` 输出载波后，我们将 3 份不同的 CMP 40HX 矿卡 ROM 与同芯 `TU106` RTX 2070 以及 `nvlddmkm.sys`（`@ 0x761856 / 0x761d93 / 0x7622f3`）逐字节比对，发现 **所有矿卡 ROM 的 TMDS `SOR_PLL` 与驱动电流脚本都被大面积改残了**：

| 寄存器 / 表项 | 原版 CMP 40HX 矿卡值 | 正确 `TU106` 值（与驱动一致） | 影响 |
|---|---|---|---|
| `SOR_PLL0 (0x61c00c)` | 全频段 `0x01000000` | `0x05050000`（≤340MHz）/`0x03050300`（>340MHz） | PLL 电荷泵/环路滤波参数错误 |
| `SOR_PLL4 (0x61c1b8)` | 全频段 `0x00000500` | `0x58000500` / `0x48000500` / `0x38000500` | 缺失 bit 27 使能与 VCO 频段选择 `[30:28]` |
| `SOR_PLL2 (0x61c014)` | 全频段 **`0x00020001`（Bit 0 = 1！）** | **`0x00020000`（Bit 0 = 0！）** | `nvlddmkm.sys` 明确要求清零 Bit 0 |
| `0x61c138`（`subA @ 0x5391`） | `mask=0xFFFFFFFC, data=0x1` | `mask=0xFFFFF00C, data=0x442` | 缺失模拟子通道配置 |
| `IED[0]`（`IFPA` 驱动电流/预加重/`PADCTL TX_PU`） | `TXC=0x3A`, `TX_PU=0x4000` 等 | `TXC=0x33`, `TX_PU=0x2000` 及四频段标准预加重 | 高频眼图与摆幅偏离 `TU106` 规范 |
| `SOR_SEQ_INST[0..15]` | `0x1F / 0x06` | `0x03 / 0x02` | SOR 上电时序指令异常 |

总计修补 **56 字节**（含校验和），使 `J5` 在 Linux `nouveau` 与 Windows `nvlddmkm.sys` 下均能完美锁相直至 **594.000 MHz（4K@60Hz）**。

---

### Part D：重大延续 —— 修复矿卡同样被阉割的 DisplayPort `BIT 'd'` 模拟脚本与电平表（`V19` 突破）

Boot 40 清理 `J1` Pin 15（`AUX+`）后，原生 DP 立刻读出了完整 DPCD 和 `M27P20` 真实 EDID，Windows 甚至直接把输出拉到了 `4K@144Hz`，但实体显示器只亮蓝灯却无法锁出画面。顺着 `V15` 修 TMDS 的思路，我们逐字节对比了 `V17` 与同芯 `TU106` RTX 2070 的 **DisplayPort 专用表（`BIT 'd'`）**，果然发现矿卡厂商对 DP 动了**一模一样的手脚**：

| ROM 偏移 / 目标寄存器 | 原版 CMP 40HX / `V17` 值 | 正确 `TU106` 值（`V19`） | 作用与影响 |
|---|---|---|---|
| `@ 0x5D3C` (`before_lt` `0x4061c138`) | `mask=0xFFFFFFFC, data=0x00000001` | **`mask=0xFFFFF00C, data=0x00000442`** | 补齐 DP 链路训练前模拟 PLL 控制位 |
| `@ 0x5D49` (`before_lt` `SOR_PLL0 0x4061c00c`) | `0x01000310`（被阉割） | **`0x05050310`** | 恢复 DP PLL 电荷泵与环路滤波配置 |
| `@ 0x5D5B` (`before_lt` `SOR_PLL4 0x4061c1b8`) | `0x00000500`（VCO/使能清零） | **`0x38000500`** | 恢复 DP PLL VCO 频段与使能位 |
| `@ 0x623B/4C/5D/6E` (`ENT[3] IFP_D` `before_spd` `0x6061c130`) | `TX_PU = 0x5000 / 5000 / 4000 / 3000` | **四档统一修正为 `0x2000`** | 修复 `J1`（`IFP_D`）四速率档上拉终端 |
| `@ 0x6824` (`DP_INFO header[11]`) | `0x19` | **`0x28`** | 对齐 `TU106` DP 表头默认驱动基准 |
| `@ 0x6834..0x68AC`（120 字节 `DP_INFO LEVELS` 表） | 重复三段的占位假数据（`22 / 33 / 44 / 66`） | **完整 120 字节 `TU106` 标定摆幅/预加重表** | 修复 DP 链路训练（RBR/HBR/HBR2/HBR3）实际发射电流与预加重 |

- 相对 `V17` 仅新增修改 **96 字节**（含 `ROM[0]` 校验和），**完整保留 `V17` 全部 `J5` HDMI 2.0b 补丁且不挪动任何内部指针**。
- 实测效果：升级 `V19` 后，Windows 与 Linux `nouveau`（Boot 41）均在 `J1` 上以 **`4 × 8.10 Gbps`（HBR3，32.4 Gbps）** 一次通过 CR+EQ 链路训练（`DPCD 77 77 81`），**双双成功点亮实体画面！**
