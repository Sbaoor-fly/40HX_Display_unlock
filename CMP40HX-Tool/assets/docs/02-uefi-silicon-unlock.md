# 02 · Layer 1：UEFI 硅片级易失性解锁（7-Gate `PDISP` + `DispPLL` + `UPHY`）

本阶段代码基于 MIT 开源项目 [Cyridd/cmpunlocker](https://github.com/Cyridd/cmpunlocker) v3.0.0（commit `00051c8`）扩展，对应参考补丁见 [poc/uefi/cmpunlocker-v3.0.0-pdisp-7gate.patch](../poc/uefi/cmpunlocker-v3.0.0-pdisp-7gate.patch)。

> **硬性安全不变式**：
> - **绝不写入 `FUSE_WDATA (0x0002100c)`**，且执行前/后强制断言 `FUSE_WDATA == 0`；
> - **绝不触发 `FUSE_CTRL.CMD_WRITE`**（只执行易失性影子寄存器重感测 `CMD_SENSE_CTRL = 3` 与内存级覆写，断电即恢复出厂态）；
> - 所有被打开的 PLM 门控在交权给 OS 之前**全部恢复关闭**。

---

## 一、7 道 PLM 门控设计（3 道原版 Gen3 + 4 道显示/PMGR 新增）

原版 `cmpunlocker` 的 Booter payload 打开了 3 道 PLM 门控用于解锁 PCIe Gen3。为了同时解锁 `PDISP` 地板清扫（Floorsweep）与缺失的 `PMGR` DEVINIT 寄存器，我们将门控表从 3 道扩展为 **7 道**（完整保留原版 Gen3 功能）：

| # | 寄存器名 | BAR0 地址 | 关闭态规范值 | 作用 |
|---|---|---:|---:|---|
| 0 | `DEBUGCTRL_PLM` | `0x000210e0` | `0xFFFFFF8F` | 允许 `FUSE_DEBUGCTRL` 易失性影子重感测（原版 Gen3） |
| 1 | `XVE_B_PLM` | `0x00088ab4` | `0xFFFFFF8F` | PCIe XVE Gen3 能力解锁（原版 Gen3） |
| 2 | `XP3G_PLM0` | `0x0008e1b0` | `0xFFFFFF8F` | PCIe XP3G 链路速率解锁（原版 Gen3） |
| 3 | **`FLOORSWEEP_PLM`** | **`0x000210dc`** | **`0xFFFFFF8F`** | **核心显示门控**：允许改写 `OPT_DISPLAY_*` / `CTRL_OPT_DISPLAY*` 易失性影子 |
| 4 | **`PMGR_E5C8_PLM`** | **`0x0000e5c4`** | **`0xFFFFFFCF`** | 允许写入 `0x0000e5c8 = 1`（同芯 RTX 2070 DEVINIT 关键差分项） |
| 5 | **`PMGR_E2B0_PLM`** | **`0x0000e2b0`** | **`0xFFFFFFCC`** | 允许写入 `0x0000e2e0 = 0xFFFFFFFF`（对齐 RTX 2070 `ZM_REG_SEQUENCE`） |
| 6 | **`PMGR_E2B4_PLM`** | **`0x0000e2b4`** | **`0xFFFFFFCF`** | 允许写入 `0x0000e2e4 = 0xFFFFFFFF`（对齐 RTX 2070 `ZM_REG_SEQUENCE`） |

> 由标准 FULL payload 经 `apply_gate_payload()` 原位推导出的 7-Gate payload 具有确定性 SHA-256：  
> `15e72e1acb212e7cab73b1dbaa681fe7f86197d6eb93df9a1cf34208e1dab3d1`

---

## 二、逐步解锁流程与寄存器实测变化

在原版 `cmpunlocker` 完成 Row 0/1 易失性重感测（`FUSE_EN_SW_OVERRIDE = 1`）并恢复安全影子（`PRIV_SEC_EN = 1`、`GSP_DEBUG_DIS = 1`、`SCP_CTL_STAT.DEBUG_MODE = 0`）后，执行 `run_display_probe()`：

### 步骤 1~4：清除显示引擎 Floorsweep 易失性影子
在 `FLOORSWEEP_PLM = 0xFFFFFFFF` 且 `EN_SW_OVERRIDE = 1` 条件下依次清零：
1. `0x000215d8`（`FUSE_OPT_DISPLAY_DEFECTIVE`）`1 → 0`
2. `0x0002124c`（`FUSE_OPT_DISPLAY_DISABLE_CP`）`1 → 0`
3. `0x0002137c`（`FUSE_OPT_DISPLAY_DISABLE`）`1 → 0`
4. `0x00021804`（`FUSE_CTRL_OPT_DISPLAY`）`1 → 0` 与 `0x00021808`（`FUSE_CTRL_OPT_DISP_HEAD`）`0 → 0`

实测结果：清完第 4 步瞬间，`FUSE_STATUS_OPT_DISPLAY (0x21c04)` 与 `FUSE_STATUS_OPT_DISP_HEAD (0x21c08)` 立刻从 `1 / 0xF` 变为 **`0 / 0`**；此时 `PDISP` 仍处于复位态（`0x610000` 从 `0xBADF1301` 变为 `0xBADF1201`）。

### 步骤 4B & 4C：UPHY 写保护临时开放 + PMGR DEVINIT 补齐
- 临时清零 `0x000211a4`（`FUSE_OPT_SEC_UPHY_WR_SECURE`：`1 → 0`），使得 `PDISP_CMGR_UPHY_SEC_PLM (0x611744)` 变为 `0x000000FF`（允许后续写入 66 步 UPHY 校准序列；校准结束后恢复原值 `1`）。
- 补写矿卡 DEVINIT 跳过的 4 个安全寄存器：
  - `0x0000e5c8 = 0x00000001`
  - `0x0000e2e0 = 0xFFFFFFFF`
  - `0x0000e2e4 = 0xFFFFFFFF`
  - `0x00118fbc = 0x00000000`

### 步骤 5：脉冲复位 `NV_PMC_ENABLE.PDISP`（Bit 30）
```text
0x00000200 (NV_PMC_ENABLE): 0x00000101 -> clear bit 30 (delay 1ms) -> set bit 30 (delay 2ms) -> 0x40000101
```
**历史性实测验证（Boot 5 ~ Boot 39 一致）**：
- `0x00610000` (`PDISP_FE_CLASSES`)：`0xBADF1301` → **`0xC5700400`**（Turing `NVC570_DISPLAY`）
- `0x00610018` (`PDISP_FE_IP_VER`)：**`0x04000000`**（NVDISP 4.0）
- `0x00610060` (`HW_SYS_CAP`)：**`0x00000F0F`**（4 个完整 HEAD + 4 个完整 SOR！）
- `0x00610064` (`HW_SYS_CAPB`)：**`0x000000FF`**（8 个完整显示 Window）
- `0x0061c000/c800/d000/d800` (`SOR0..3 CAP`)：全部 **`0x0B004B00`**（完整支持 Single/Dual TMDS + DP！）

### 步骤 5B：完整重放同芯 `TU106`（ASUS RTX 2070）的 `DispPLL`、`SW_SYS_CAP` 与 `UPHY` 初始化
通过对 `Asus.RTX2070` ROM `BIT 'I'` DEVINIT 进行完整反编译，我们确认受 `cond[0x4f] (FUSE_STATUS_OPT_DISPLAY == 0)` 门控的显示子程序**仅有两段**（`0x745f` 与 `0x7553`），且 Windows `nvlddmkm.sys` **不会自己重写这 66 步 UPHY 校准**，必须在 UEFI 阶段补全：

1. **DispPLL 与显示时钟树初始化**（`0x137270`, `0x137180`, `0xE9C0..CC`, `0xE900..0C`, `0xEBC4`, `0xE940..4C`, `0xE9A0`, `0xEAC4`, `0xEAC0`, `0xEB80..98`, `0xE8C0`），轮询 `0x0000e8d0` 直至 `(val & 0x10) == 0x10`（实测稳定锁定 `0x00000010`）。
2. **GOP 级 `SW_SYS_CAP` / `SOR` / `HEAD` / `WIN` 能力镜像同步**（将 `0x610060/64/68/70` 镜像到 `0x640000..0C`，同步 `SOR0..3`、`HEAD0..3`、`WIN0..7` 能力，并释放 `0x6254e8` VGA claim 位）。
3. **66 步 `RTX_UPHY_CFG_SEQ` 显示 PHY 校准**：
   - 使能 `PDISP_CMGR_UPHY_CTL (0x61171c)` 低 7 位 `= 0x7F`；
   - 写 `PDISP_CMGR_UPHY_SEC_DATA (0x611750)` 开启序列（`bit 29 = 1`），依次写入 66 个校准字，置 `bit 30 = 1` 提交；
   - 校准后立刻恢复 `FUSE_OPT_SEC_UPHY_WR_SECURE (0x211a4)` 原值。

### 步骤 5C：`GPIO` HPD 路由与 `J5` `AUX0` I2C 准备
- 编程 `NV_PMGR_GPIO_INPUT_CNTL_1/3/4/5`（`0xD740/D748/D74C/D750`）：
  - `0xD740 = 0x0000010e` → `GPIO[14]`（`INV=1` 映射到 `AUX0 / J5 DVI-D` HPD）
  - `0xD748 = 0x0000011b` → `GPIO[27]`（`INV=1` 映射到 `AUX2 / IFP_C`）
  - `0xD74C = 0x00000111` → `GPIO[17]`（`INV=1` 映射到 `AUX3 / J1 DP`）
  - `0xD750 = 0x00000112` → `GPIO[18]`（`INV=1` 映射到 `AUX4 / IFP_E`）
- 对 `J5` 对应的混合垫 `AUX0`（`0xD970`）切换至 `MODE=I2C`（`0x0000e3a1`），确保交权前 `I2C3_OVR (0xD074)` 释放为干净空闲态 `0x03`。

---

## 三、已实测的危险寄存器禁区（绝对不要写！）

在 Boot 23 与 Boot 34 的试错中，我们踩出了两处会直接挂死硬件通道（需彻底断电冷重启恢复）的禁区，务必避开：

| 危险操作 | 现象 | 实测来源 |
|---|---|---|
| 在开 PLM 状态下写入 `0x0000e1b8` / `0x0000e288` / `0x00132a00` | **立刻卡死 GPU PRI 总线环**（所有 MMIO 返回 `0xBADF1020`），必须彻底关机断电恢复 | Boot 23 (`L0000033.LOG`) |
| 在 UEFI 中直接向 `0x00610800`（`FE_DEBUG_CTL`）灌 Core 通道方法 | 卡死 `PDISP_FE`（`CHNSTATUS_CORE = 0xBADF1002 FECS_PRI_TIMEOUT`），随后 Windows 启动挂死 | Boot 34 (`L0000044.LOG`) |
