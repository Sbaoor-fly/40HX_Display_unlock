# 05 · 转折点：Linux `nouveau` 两次黄金对照实验（Boot 35–37 & Boot 41）

## 一、为什么要引入 Linux 对照实验？

在 Boot 30–34 之间（`J5` DVI→HDMI 排查期）以及 Boot 40 之后（`J1` 原生 DP 初通却蓝灯/周期掉线期），项目两次遇到高度相似的胶着局面：
- 底层扫描行或物理链路训练都显示“已经在跑”，显示器指示灯也变蓝；
- 但 Windows 闭源驱动 `nvlddmkm.sys` 下始终黑屏或不稳定。

此时怀疑面同时横跨两端：**到底是“硬件 / 线材 / VBIOS 仍有毛病”，还是“Windows 闭源驱动 `nvlddmkm.sys` 暗中漏开/配错了某个寄存器”？**  
如果不先把这两边一刀切开，无论盲买新线还是盲改 VBIOS 都是在赌运气。

因此我们从本地磁盘临时切出 `4 GB` FAT32 分区（`CMP40_LINUX`），部署了无人值守的 **Arch Linux Live（内核 `7.3.6` + 开源 `nouveau`）**，通过一次性 UEFI `BootNext` 链式加载：
```text
7-Gate UEFI 解锁 (DISP-LINUX.EFI) -> Arch Linux Live -> 自动跑脚本抓 BAR0 + 点亮彩条 -> 自动保存日志并重启回 Windows
```

---

## 二、第一次大捷：Boot 37 —— `J5`（DVI-D → HDMI）一刀破案

在排除了 Boot 35/36 的无人值守引导参数小问题后，**Boot 37 一次跑通**！

关键运行参数：
```bash
modprobe nouveau modeset=1 noaccel=1 runpm=0 \
  config=NvGspRm=0,NvBios=cmp40hx_v17.bin \
  debug=disp=trace,bios=debug,i2c=debug
```
同时在 `/lib/firmware/edid/` 放置临时 EDID 并在 DRM KMS 层直接下发模式测试（输出标准 SMPTE 彩条）与完整 BAR0 快照抓取：

| 测试组合 | VBIOS | 模式 | 实体显示器 `M27P20` 表现 |
|---|---|---|---|
| Round 1 | `cmp40hx_v17.bin`（Single-Link HDMI-A） | `1280×720 @ 60Hz` | **清晰彩色 SMPTE 彩条秒亮！** |
| Round 2 | `cmp40hx_v17.bin`（Single-Link HDMI-A） | `1920×1080 @ 60Hz` | **清晰彩色 1080p60 画面秒亮！** |
| Round 3 | `cmp40hx_v17.bin`（Single-Link HDMI-A） | `1024×768 @ 60Hz` | **清晰点亮！** |
| Round 4 | `cmp40hx_v16.bin`（Pure DVI-D, `HDMI=0`） | `1280×720 @ 60Hz` | **清晰点亮！** |

**Boot 37 带来的决定性价值**：
1. 100% 排除了 `J5` PCB、6 元被动转接头、线材、显示器、UEFI 7-Gate 和 `V17` VBIOS 的全部嫌疑；
2. 产出的黄金 BAR0 快照让静态反汇编在一轮内直接揪出 `nvlddmkm.sys` 独有的 **`0x0000e808`（`RMDisableOptimalPowerForPadlinkPll = 1`）** 断电缺陷，催生了 Boot 38 的 Windows 首战点亮。

---

## 三、第二次大捷：Boot 41 —— `J1` 原生 DisplayPort 1.4a（`V19`）满血 HBR3 点亮

Boot 40 用万用表修好 `J1` Pin 15 氧化并升级 **`V19`** VBIOS 后，在 Windows 下尝试恢复 `RMEnableIMP = 1` 触发了一次 Code 43 需要重启。我们顺势复用现成 Linux 分区，将探针升级为原生 **DP-1 专项照妖镜**：

```bash
modprobe nouveau modeset=1 noaccel=1 runpm=0 \
  config=NvGspRm=0,NvBios=cmp40hx_v19.bin \
  debug=disp=trace,bios=debug,i2c=debug,aux=trace
```

**Boot 41 实测黄金日志结果**：

| 检查项 | 实测值（`nouveau` + `V19`） | 结论 |
|---|---|---|
| **真实硬件 EDID** | 通过 `AUX3` 原生读取 **`384 字节`** `M27P20` DP EDID（10 bpc，40 种模式） | 原生 DP AUX 与 EDID 全通 |
| **DPCD 能力协商** | `Base DPCD: 12 14 c4 81 01 00 01 c1 ...`<br/>`Extended DPCD: 14 1e c4 81 01 00 01 c1 ...` | 识别完整 **DP 1.4 HBR3（`0x1e` = 8.10 Gbps）** |
| **物理链路训练** | `programming link for 4x1e` → `TP1` → `TP4` → **`status 77 77 81`**（约 43 ms 完成） | **4 通道 × 8.10 Gbps（32.4 Gbps 满血 HBR3）一次锁通！** |
| **关键 BAR0 快照** | `CLK_LINK_CTRL[3] = 0x00000431`（`SOR0` Link B → `IFP_D`）<br/>`SOR0 pll0..4 = 05050310 / 0000012f / 00020000 / 0001c800 / b8000500`<br/>`drv1 = 0x28282828`, `pad1 = 0x00c0240f`, `lctl1 = 0x000f4001` | 证明 `V19` 的 `DP_INFO` `SOR_PLL0/4`、`PADCTL` 与 `LEVELS` 100% 生效 |
| **实体屏幕表现** | **`1920×1080 @ 60Hz`（`148.500 MHz`）动态彩条清晰点亮！** | 100% 实锤 `J1` 原生 DP 硬件、UEFI 7-Gate 与 `V19` 全链条完好 |

*(注：Boot 41 脚本在 `1080p60` 保持 18 秒并保存完整 `dmesg` / BAR0 后，在下一档 `3840×2160@60` 帧缓冲映射阶段触发了用户态脚本 `SIGBUS (exit 135)`，随即按设计自动写入 `BootNext = Boot0005` 干净重启回已解锁的 Windows——随后 Windows 也紧接着点亮了原生 DP 桌面！)*

---

> **方法论启示**：研究闭源 Windows 显卡驱动的硬件解锁时，把开源 Linux `nouveau`（可完整控制 `NvGspRm=0`、`NvBios=` 并直接 `mmap` `/sys/bus/pci/devices/.../resource0` 抓 BAR0）当作“黄金对照实验台”，先后两次一锤定音，是整个项目性价比最高的排障核武器。
