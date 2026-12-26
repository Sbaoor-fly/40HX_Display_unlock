# CMP40HX 显示解锁一键工具（源码与构建说明）

面向 ASUS CMP 40HX（TU106，`10DE:1F0B`，`CG161P REV. 2.00`，J5 DVI-D + J1 原生 DisplayPort）的
图形化封装工具，把 [cat3399/cmp40hx-display-unlock](https://github.com/cat3399/cmp40hx-display-unlock)
的官方 PoC 脚本串成一键流程并打包为单文件 exe。当前工具版本 `v1.3.17`，同步上游提交 `4312b98`（V19 双口解锁），
并吸收社区包 `40HX-Silent-Boot-v3.1.0`（基于 Cyridd/cmpunlocker v3.1.0）与第三方整合包
`40hx解锁整合(2070,DP,官驱)测试版v2`（基于官方 40HX-Windows-v3.1.5 r2）的可改进项：
v3.1.0 源码自动打 0001/0002/0003 补丁并构建**默认静默**的显示解锁 EFI、Windows 侧 PCIe Gen3 / 电源优化
（`RMPcieLinkSpeed=0x5`、`GEN3.CFG`/`REBAR.CFG`、关闭快速启动、高性能电源、关闭 PCIe ASPM）与备份还原；
v1.3.0 进一步合并 v3.1.5 版 EFI 能力（7-Gate + TPC +2 SM + DEVID 切换）、2070 / 2060 SUPER 模式、
1F0B/1F07/1F06 注册表自适应、Gen3 登录任务直写与自动重试、**启动风险提示弹窗**；
v1.3.1 恢复经典浅色扁平配色（蓝灰底 + 白色卡片 + 蓝色主按钮）；v1.3.2 精简启动弹窗底部提示段；
v1.3.3 新增 **v3.1.5 全功能静默版 EFI**（J5+J1 显示 + J5 交权 + TPC +2 SM + DEVID 2070/2060S + 静默）
并修复“一键执行”按钮被挤出窗口的问题；v1.3.4 内置 EFI 只保留本工具自己构建的三个（全功能 /
v3.1.0 静默 / v3.0.0 旧版，与 release 三个 .efi 相同），移除第三方整合包原版 EFI，并改为平实的注意事项表述；
v1.3.5 针对“`RMPcieLinkSpeed=0x5` 重启后失效”：写入全部匹配的 CMP 候选键（1F0B/1F07/1F06）、
安装 `40HX RMPcieLinkSpeed Guard` 登录守护任务（每次登录 5 秒后写回被重置的 0x5）、
Gen3 自动重试每轮先写回 0x5、`--gen3-report` 逐键检查与守护状态；
v1.3.6 识别“旧版官方安装器（只认 1F0B，切到 1F07/1F06 后 `-gen3` 报 No NVIDIA CMP 40HX found）”
并拦截不兼容的 Gen3 任务注册，只读报告新增已部署安装器与 `gen3_status.txt` 结果；
v1.3.7 直接内置官方 `40HXInstaller.exe` v3.1.5（SHA256 `78e9b034…`，支持 DEVID 切换），
安装器栏留空即自动部署并注册 Gen3 登录任务，开箱修复 Gen1 掉速；
v1.3.8 修复 `linkspeed_guard_install.ps1` 中 `$action` 局部变量与 `param()` 的
`[ValidateSet(...)][string]$Action` 同名冲突（PowerShell 不区分大小写），
该冲突会让“RMPcieLinkSpeed 登录守护”在赋值计划任务动作时直接抛
`MSFT_TaskExecAction 不是变量 Action 的有效值`，现已改用 `$taskAction`；
v1.3.9 修复本机 DSH 工作区给新打包 exe 继承 Low Mandatory Level 后，
非管理员双击时 PyInstaller 引导器在进入 Python 提权代码前无法在 `%TEMP%`
创建 `_MEI` 临时目录、报“无法创建临时文件夹”的问题：`build.py` 打完后对
dist/release 的最终 exe 执行 `icacls /setintegritylevel Medium`（仅校正成品标签，
不改工作区权限），并验证默认 `%TEMP%` 下非管理员 `--selftest` 可以正常启动。
v1.3.10 修复 `rollback_registry_overrides.ps1` 在 RTX 2070 模式下找不到目标导致回滚失败：
DEVID 切换后显示类键可能没有 `PNPDeviceID`/SUBSYS 字段，旧回滚只认描述/子系统会直接 throw；
现按 `Enum\PCI` 的实机 SUBSYS+Driver 反查实际绑定的显示类键（等同 `core._live_cmp_device_map`），
并用真实备份导入恢复；一键还原脚本也改为 Python 直接按 `last-apply.json` 精确回滚。
v1.3.11 把 `allinone` EFI 和“强制连接 J5”（`DevicesConnected=0x100`）改为**默认选择**：
首次启动（无 `config.json`）自动选中内置 v3.1.5 全功能静默版 EFI 并勾选强制连接 J5；
用户之前明确保存的 `force_j5=false`、`v310/v300` 或自定义 EFI 仍优先，不会被覆盖。
v1.3.15 把 Gen3 与“高性能电源计划”拆开：`DEFAULT_GEN3_IN_ONECLICK = True`（一键执行重新默认勾选
“同时应用 Gen3 优化”：写 RMPcieLinkSpeed=0x5 / GEN3.CFG / 关快速启动与 ASPM / Gen3 登录任务与守护），
新增独立复选框 `apply_power_plan`（`DEFAULT_POWER_PLAN = False`，默认不勾选，只控制是否切换高性能电源计划）；
`apply_gen3_environment(apply_power_plan=False)` 不改也不校验电源计划；⑥ 页新增“仅切换高性能电源计划”按钮与
`core.apply_power_plan_high_perf()`；`config.json` 增加 `cfg_version: 2`，旧配置（v1.3.14 及更早的
`gen3_in_oneclick:false`）首次读取时自动迁移为新默认（Gen3 勾选、电源计划不勾选），v2 配置后的显式选择仍保留。
v1.3.16 界面布局与交互重构（仅 `src/app.py`，保持控件名/主题常量/自检断言兼容）：
  - 顶部警告条精简为单行硬门槛（芯片型号 / 管理员 / UEFI 与 Secure Boot）+“风险说明”按钮，长风险说明只留在启动弹窗；
  - “环境检测”默认折叠为摘要条（管理员 / 固件 / 设备 / 异常计数 + 异常按钮“展开异常 N 项 ▾”+“重新检测”），
    异常项高亮边框；展开后显示 12 项网格；
  - 底部“运行日志”改为 `ttk.Panedwindow` 可拖拽分隔条，并新增“收起/展开”切换（记忆上次高度）；
  - 卡片标题只保留短标签，长解释移入折叠“详情”与 Tooltip；危险操作确认弹窗统一为“摘要 + 影响项列表”（`_confirm_impacts`）；
  - Tab 1 补丁 VBIOS 输出路径改为可编辑 `Entry`（浏览按钮 / 非法字符 / 目录 / 后缀 / 与原始 VBIOS 重名校验 / 自动保存），
    内置三个 EFI 快捷按钮增加选中态高亮，并同步显示版本 / DEVID 支持 / SHA256 校验状态；
  - Tab 2 第 ⑥ 块拆分为“⑥ 常用调优”（安装器、Gen3、电源计划、ReBAR、DEVID、恢复原生 1F0B）与
    可折叠“任务与维护”（自动重试安装 / 还原、只读检测、按备份还原）；旧“⑥ 页”编号文案同步修正；
  - Tab 3 显示验证新增结构化摘要格（设备 / 分辨率 / 刷新率 / 扫描行），下方保留完整输出；
  - 移除写死的 `wraplength`，改用 `<Configure>` 按容器宽度动态换行；统一按钮 hover/disabled/active 颜色令牌；
    按 Tab 记忆各自滚动位置，新增“↑ 回到顶部”按钮。
v1.3.17 新增“4 · 关于作者”页（`src/app.py` + `src/main.py` 自检）：
  - 作者卡片：sbaoor 的 GitHub 主页（`https://github.com/Sbaoor-fly`）、项目仓库、Releases 下载与 Issues 反馈按钮；
  - 项目链接：仓库 `Sbaoor-fly/40HX_Display_unlock`、Releases、Issues、Actions 流水线均为可点击链接（悬停加下划线），
    并附本地文档入口（使用说明 / 实验编年史 / 解锁原理）；
  - 引用项目与开源致谢：`cat3399/cmp40hx-display-unlock`（MIT）、`Cyridd/cmpunlocker`（MIT）链接与说明，
    上游许可文本按钮、官方 `40HXInstaller.exe` / EFI 镜像版权说明与社区整合包参考；
  - 声明与免责 + “去 GitHub 点 Star”按钮；顶部标题栏新增“关于作者”快捷按钮；
    `--gui-selftest` 增加作者页断言（`author_tab`、链接文本）。
v1.3.14 取消“同时应用 Gen3 与电源优化”的一键默认勾选：`DEFAULT_GEN3_IN_ONECLICK = False`，
新配置一键执行默认不再改高性能电源 / 快速启动 / PCIe ASPM / `GEN3.CFG`（也不顺带写 DEVID）；
需要时在卡片上手动勾选，或到 ⑥ 单独点“应用 Gen3 与电源优化”；旧配置显式 `gen3_in_oneclick:true` 仍保留。
v1.3.13 取消“强制连接 J5”的默认勾选：`DEFAULT_FORCE_J5 = False`，新配置默认不写
`DevicesConnected=0x100`（该值只对 J5 降级出图有用，会干扰 J1 原生 DP / 2070 模式输出）；
界面复选框文案改为“默认不勾选”，仅在 J5 DDC/EDID 读不到且 conn=0 无信号时手动勾选。
旧配置里显式保存的 `force_j5:true` 仍尊重用户原值。
v1.3.12 修复“开启 2070 / 2060 SUPER 模式（DEVID 切换）后不认卡”：
  - 根因：本机原厂驱动 `oem11.inf` 只声明 `PCI\VEN_10DE&DEV_1F0B`，不含 `1F07/1F06`；
    开启 DEVID 模式后 EFI 把设备改成 1F07，Windows 升级成“3D 视频控制器（错误 28）”，
    nvlddmkm 不启动，nvidia-smi / Gen3 任务全失败（Gen3 状态 FAILED: nvlddmkm not running）；
  - 环境检测新增 SetupAPI 设备节点状态（在位/已启动/问题码）与 NVIDIA 驱动 INF 扫描
    （`C:\Windows\INF\oem*.inf` / `nv*.inf` 是否声明 `DEV_1F07` / `DEV_1F06`）；
    出现“1F07/1F06 在位但未接管”时，界面芯片与摘要红字提示，并记录日志；
  - 开启 DEVID 的 4 个入口（一键执行 / 应用 Gen3 与电源优化 / 只开启 DEVID 模式 / 勾选确认）
    增加驱动预检：当前驱动不支持 1F07/1F06 时弹窗明确警告后果并要求确认（默认“否”）；
  - ⑥ 页新增“一键恢复原生 1F0B（关 DEVID + ReBAR）”按钮（`core.recover_native_mode()`）：
    只写 ESP 策略 `GEN3.CFG=1 / REBAR.CFG=0 / DEVID.CFG=0`，不写注册表、不依赖 nvlddmkm，
    重启后即恢复原生 1F0B 让原驱动重新接管；同时取消界面勾选并保存配置；
  - 自检新增 installed driver DEVID support probe 与环境检测新字段断言。

## 目录结构

```
CMP40HX-Tool/
├─ build.py                    一键重新打包（PyInstaller → release/）
├─ release/
│   ├─ CMP40HX_DisplayUnlock_Tool.exe   交付物（单文件、无控制台，内置三个自有 EFI + 官方 40HXInstaller v3.1.5）
│   ├─ 40HXInstaller.exe                v3.1.5 官方安装器独立副本（与 exe 内置同份，SHA256 78e9b034…）
│   ├─ cmp40-unlock-full-v3.1.5-allinone-silent-display.efi  全功能静默版 EFI（推荐，J5+J1 + 2070/2060S）
│   ├─ cmp40-unlock-full-v3.1.0-silent-display.efi  自编译 v3.1.0 静默显示解锁 EFI（可选使用）
│   ├─ cmp40-unlock-full.efi            旧版 v3.0.0 + 7-Gate 构建（自备/对照）
│   └─ 使用说明.txt                     交付物（随附说明）
├─ src/
│   ├─ main.py                 入口：GUI / --selftest / --gui-selftest / --gen3-report / --patch-vbios
│   ├─ core.py                 非界面逻辑：环境检测（1F0B/1F07/1F06）、VBIOS 补丁（V19/V17/V16）、
│   │                          注册表、ESP 策略（GEN3/REBAR/DEVID）、BootNext、Gen3/电源优化、
│   │                          Gen3 任务注册/重试、验证、EFI 校验/内置 EFI、v3.0.0/v3.1.0 自动构建
│   └─ app.py                  Tkinter 界面（浅色扁平主题 + 启动风险弹窗 + 三标签页 + 12 格环境检测）
└─ assets/
    ├─ 使用说明.txt             随 exe 打包的说明文档（与 release 中一致）
    ├─ icon.ico                 软件图标（16/24/32/48/64/128/256 多尺寸，透明底）
    ├─ icon.png                 256×256 图标 PNG（备用）
    ├─ vendor/                 官方脚本（MIT）+ 补丁 + 来源说明；
    │                          efi/ 下内置自有三个 EFI：v3.1.5 全功能静默 / v3.1.0 静默 / v3.0.0 旧版
    └─ docs/                   上游 01–07 技术文档（含 06 J1 DP 取证、03 V19 补丁详解）
```

## 界面功能

> 图标：`assets/icon.ico` 同时作为 exe 内嵌图标（PyInstaller `--icon`）与窗口/任务栏图标
> （Tk `iconbitmap`）；源图为工作区根目录的 `卡通显卡显示器图标设计-1024x1024.png`，已去白底并缩至多档尺寸。

1. **启动风险弹窗（每次启动）**：扁平化自定义模态窗口，提示操作有风险（注册表 / ESP /
   UEFI 启动项 / 电源与 PCIe 设置；需备份 ESP、准备核显/远程桌面/恢复 U 盘、关闭 Secure Boot），
   并重点说明**接口点不亮有很多原因**：接口氧化锈死（J5、J1 的 DP AUX Pin 15/17）、积灰不干净、
   接触不良、线材/转接头（J1 DP 需 DP 直连线）、显示器 EDID/输入源，以及易失性解锁/睡眠 S3 等，
   点“我已知晓，继续”进入（`--gui-selftest` 模式通过 `App(startup_popup=False)` 不阻塞自检）。
2. **浅色扁平界面**：经典浅色配色（`BG=#eef2f7`、`CARD=#ffffff`、`TEXT=#0f172a`、
   `ACCENT=#1d4ed8`、`NAVY=#0f172a`）；深蓝灰页眉 + 白底卡片 + 蓝色主按钮 + 浅蓝一键卡片 +
   浅黄安全提示条 + 黑底彩色日志；状态点用绿 / 橙 / 红 / 灰区分。
3. **环境检测（只读，12 格）**：管理员权限、系统版本、UEFI/BIOS、Secure Boot、快速启动、
   是否枚举到 `10DE:1F0B / 1F07 / 1F06`（并标注 2070 / 2060S 模式）、显示类注册表键、其他显示适配器，
   以及 `RMPcieLinkSpeed`（应为 0x5）、当前电源计划、PCIe ASPM 交流/直流、Gen3 登录任务
   （`40HX PCIe Gen3 Bring-up`，后台查询 PowerShell，区分官方 -gen3 / 自动重试 / 未注册 / 动作异常）。
4. **1 · 准备**：
   - 校验 GPU-Z 导出的原版 VBIOS（327,168 B、55AA、PCIR、10DE:1F0B）；也支持约 1 MB 带
     NVGI/IFR 头的整卡转储：按 512 字节边界定位内嵌的 327,168 B PCI ROM（5 段校验和全 0）并自动提取；
   - 调用 `patch_vbios.py` 生成补丁镜像并校验 SHA256，三档可选：
     - **V19（默认，推荐）**：J5 单链路 HDMI 2.0b（4K60/2K120）+ **J1 原生 DP 1.4a**
       （TU106 DP PHY/PLL/LEVELS 补全，4×8.10 Gbps HBR3）；
     - **V17**：仅 J5 HDMI 2.0b（不含 J1 DP 修复）；
     - **V16**：仅 J5 纯 DVI-D 基线（上限 1080p60，对照用）。
     输出默认命名 `xxx_V19.bin`（V17/V16 类推）；三档均逐字节严格校验后才会生成；
   - **内置 EFI 一键填入**（三个，与 release 目录三个 .efi 同一份，均为本工具构建）：
     - `内置 v3.1.5 全功能版`（推荐，全部都能用：7-Gate 显示 + J5 GPIO/AUX0/I2C3 交权 +
       TPC +2 SM + DEVID 切换 2070/2060S + 默认静默，SHA256 `7b33f339…`）；
     - `内置 v3.1.0 静默版`（7-Gate + J5 交权，无 DEVID，SHA256 `9001e272…`）；
     - `内置 v3.0.0 旧版（7-Gate）`（带控制台状态输出，对照 / 排障用，SHA256 `769e5665…`）；
     选择时校验 SHA256（v3.1.5 原生整合包版已不再内置）；
   - 校验 EFI：PE32+ / x86-64 / Subsystem=10、拒绝 ZERO/测试镜像，识别 `GEN3.CFG` / `REBAR.CFG`
     策略读取标记，并识别 v3.1.5 全功能静默版（DEVID 策略读取、`tpc_unlk=`、7-Gate 摘要）、
     v3.1.0 静默版（7-Gate + 静默）与 v3.0.0 旧版（7-Gate、带控制台输出）；全功能版以
     “含 DEVID 策略读取且无 `UNLOCKED (SS0` 控制台字符串”识别为 `allinone + silent`；
   - 可选：自动打补丁并构建 EFI（需用户自备 Rust、Git Bash、Python 3、源码及上游固件资产）：
     - **v3.1.0**：依次 `git apply` `0001` 资产暂存容错、`0002` 静默控制台特性、`0003` 7-Gate+J5 交权，
       用临时脚本追加 `--features unlock,silent-console` 构建**默认静默**的显示解锁 EFI
       （开机无 CMPUNLOCKER 状态滚动输出，文件日志仍保留在 `\EFI\40HX\LOGS`）；
     - **v3.0.0**：应用旧版 7-Gate 补丁后按上游脚本构建。
5. **2 · 写入并试跑**：
   - ▶ 一键执行（含永久解锁）：补丁（按所选档位）→ 注册表备份 →
     `apply_registry_overrides.ps1 -DevId auto`（自动匹配 1F0B/1F07/1F06）→ 部署 EFI 到 ESP
     `\EFI\40HX-DIAG\40HX-DISP.EFI`（暂存 SHA256 回读 + 原子替换）→
     **写入 `BootOrder` 永久解锁**（`--install-daily`，只写 `BootOrder` 不写一次性
     `BootNext`，重启及以后每次开机都自动解锁）→ **（默认勾选）应用 Gen3 优化 / DEVID** →
     询问重启；一键卡片上“永久解锁”复选框默认勾选，取消勾选才退化为一次性 `BootNext`
     （仅本次重启生效）；“同时应用 Gen3 优化”复选框自 v1.3.15 起默认勾选（写 `RMPcieLinkSpeed=0x5` /
     关快速启动 / 关 ASPM / `GEN3.CFG` / 登录任务，不再附带切换电源计划）；“同时切换电源计划为高性能”
     是单独复选框、自 v1.3.15 起默认不勾选（不勾选则保持当前电源计划）；Gen3 步骤失败不会中断
     显示解锁（弹窗中单独说明）；
   - “强制连接 J5”（`-ForceConnectJ5` → 写 `DevicesConnected=0x100`）**自 v1.3.13 起默认不勾选**：
     该选项只用于 J5（DVI-D→HDMI）DDC/EDID 读不到、`conn=0` 且完全无信号时的降级出图（可能只有
     1024×768 匿名屏）；**使用 J1 原生 DP（V19 双口默认路线）或 2070 模式时保持不勾选**，
     勾上会干扰 DP 输出；
   - 单步按钮：写入/回滚注册表、仅部署 EFI、部署并一次性试跑、设为日常自动解锁、
     取消 BootNext、回滚全部改动；
   - **⑥ PCIe Gen3 · 电源计划（可选）· 2070 / 2060 SUPER 模式（DEVID 切换）**：
     - 应用（“应用 Gen3 优化”）：写 `RMPcieLinkSpeed=0x5` 到**全部匹配的 CMP 候选键**（1F0B / 1F07 / 1F06；v1.3.5 起，
       避免 DEVID 切换后只写了旧键）、`HiberbootEnabled=0`、关闭 PCIe ASPM 交流/直流、
       写 ESP `\EFI\40HX\GEN3.CFG=1`、`REBAR.CFG=0/1`（勾选“开启实验性 ReBAR”则 =1）
       与 `DEVID.CFG=0/1`（勾选 2070/2060S 模式则 =1），逐键逐项回读校验；
       **高性能电源计划自 v1.3.15 起单独一项、默认不勾选**：勾选“同时切换电源计划为高性能”才会切换并校验，
       不勾选则保持当前电源计划（也可点“仅切换高性能电源计划”单独执行）；
     - **RMPcieLinkSpeed 登录守护（v1.3.5）**：应用时自动安装/更新 SYSTEM 登录任务
       `40HX RMPcieLinkSpeed Guard`（AtLogOn + 5s → `powershell -File ...\Agent\linkspeed_guard_run.ps1`），
       每次登录检查所有匹配 CMP 键，把缺失或被重置（驱动更新/重装、DEVID 键切换、系统重置）
       的 `RMPcieLinkSpeed` 写回 5；不依赖官方安装器，日志
       `C:\ProgramData\CMP40HX-Unlock\logs\linkspeed_guard.log`；“还原 Gen3/电源设置”/“回滚全部改动”
       会移除该守护任务，并按备份 `all_links` 还原全部候选键原值；
     - 说明：`RMPcieLinkSpeed=5` 只让驱动保留 Gen3 能力，并非自动开 Gen3 的开关；每次重启后仍需
       Gen3 登录任务（`40HXInstaller.exe -gen3`）重训链路；
     - 2070 / 2060 SUPER 模式：`只开启 DEVID 模式` / `只关闭 DEVID 模式` 仅写
       `\EFI\40HX\DEVID.CFG=1/0`；重启选解锁项后 36 SM→1F07（RTX 2070）/ 34 SM→1F06
       （RTX 2060 SUPER），需官方未修改驱动 621.40 / 621.47；不支持的 EFI（v3.1.0）勾选时给出警示；
     - **官方 `40HXInstaller.exe`（v1.3.7 起内置 v3.1.5）**：`assets/vendor/40HXInstaller-v3.1.5.exe`
       （7,675,392 B，SHA256 `78e9b034…`，支持 `-gen3-enable/-devid-swap/DEVID.CFG`，可识别
       1F0B/1F07/1F06）经大小 + SHA256 + 版本校验后随 exe 打包；⑥ 页安装器栏留空即自动使用内置版，
       复制到 `C:\ProgramData\CMP40HX-Unlock\Agent\40HXInstaller.exe` 并以 PowerShell 直接注册
       SYSTEM 登录任务 `40HX PCIe Gen3 Bring-up`（登录 +15 秒执行 `40HXInstaller.exe -gen3 -silent`，
       必要时回退 `-gen3-enable` / `-task -y`）。也可选择自定义安装器覆盖（自动识别 v3.1.0 / v3.1.5，
       旧版 legacy 在 1F07/1F06 上会被红字拦截）；`register_gen3_task()` / `apply_gen3_environment()`
       在未指定时自动解析内置安装器；
     - **Gen3 自动重试**：把任务动作替换为 `gen3_retry_run.ps1`（每轮先把 `RMPcieLinkSpeed=5`
       写回全部 CMP 候选键，再每 ~5 秒调用 `-gen3 -silent`，最多 20 分钟；读到
       `C:\ProgramData\40HXUnlock\gen3_status.txt` 的 `SUCCESS:` 或日志 `cur=Gen3` 立即停；
       日志 `C:\ProgramData\CMP40HX-Unlock\logs\gen3_retry.log`），支持一键还原官方
       `-gen3 -silent` 动作；保留原触发器与 SYSTEM 账户；
     - 首次应用前把原始状态保存到 `backups\gen3-env-*.json`（含全部候选键 RMPcieLinkSpeed
       `all_links` 与 GEN3/REBAR/DEVID 策略文件名），支持“只读检测 Gen3/电源/模式（含 ESP 策略）”
       与“还原 Gen3/电源设置（按备份）”；“回滚全部改动”也会顺带还原（不删除官方任务）；
   - 回滚：注册表先移除实验键，再用写入前自动备份 `reg import` 还原原始值（包括原
     `vbios` 与 `RMI2cValidatedPortMask`）；多候选键批次由 `last-apply.json` 精确还原；“回滚全部改动”
     还会清除 BootNext、从 BootOrder 移除并删除 `40HX Display Unlock Test` 启动项、删除 ESP 的
     `\EFI\40HX-DIAG` 目录（保留 `\EFI\40HX\LOGS`），并还原 Gen3/电源/DEVID 设置与策略文件。
6. **3 · 验证与文档**：
   - 只读运行 `verify_display_state.py` 并解析显示器名 / 像素时钟 / 扫描行摘要；
     QDC 行会带接口标识（`tech=5(HDMI)`、`tech=10(DP_EXT)` 等）；`conn/active` 含
     `0x100` 为 J5、含 `0x400` 为 J1 原生 DP；
   - 只读查看 `BootOrder` / `BootNext` / `BootXXXX`；
   - 打开 `使用说明.txt` 与随附上游文档（02 UEFI 原理、06 J1 DP 取证、07 实验编年史）。
7. **单实例保护**：GUI 启动时创建 `Local\CMP40HX_DisplayUnlock_Tool_SingleInstance` 互斥量，
   重复启动只提示已运行，不会出现两个向导同时改注册表 / ESP / 启动项。

## 构建

要求：Windows x64，Python 3.10+（带 tkinter，建议 3.14），已安装 PyInstaller。

```bat
python build.py
```

等价命令：

```bat
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name CMP40HX_DisplayUnlock_Tool ^
  --icon "<绝对路径>\assets\icon.ico" ^
  --hidden-import ctypes.wintypes ^
  --add-data "<绝对路径>\assets;assets" ^
  --distpath dist --workpath build\work --specpath build ^
  src\main.py
```

`--hidden-import ctypes.wintypes` 必须保留（vendor 脚本是运行时动态导入的）。

### 独立还原 exe（CMP40HX_Reset_All.exe）

在工具目录执行：

```bat
python build_reset.py
```

会把工作区根目录的 `CMP40HX-Reset-All.py`、`core` 与整个 `assets`（含 `assets/vendor` 脚本）
打成独立 console exe `CMP40HX_Reset_All.exe` 放到工作区根目录；不需要目标机另装 Python。
普通双击由 exe 自身用 `ShellExecuteW(..., "runas", ...)` 请求管理员权限，结束停在
“按回车键退出”；`--dry-run` / `--help` 不提权，`--no-pause` 可不等待。
冻结时 `ROOT=exe 所在目录`，备份在其旁 `reset-backups\`；`core.resource_path` 从
`_MEIPASS/assets` 读内嵌 vendor。构建脚本同样会对产物执行
`icacls <exe> /setintegritylevel Medium`，避免本机 DSH 工作区 Low 标签导致 PyInstaller
启动时无法在 `%TEMP%` 解包。验证：`CMP40HX_Reset_All.exe --dry-run` 返回 0 且
`打包资源: vendor assets OK; uefi_boot_helper import OK`。

## 自检

```bat
python src\main.py --selftest                       :: 核心逻辑（非破坏性）
python src\main.py --gui-selftest 2 gui.txt 0       :: 构建界面并停留 2 秒，写 gui.txt
release\CMP40HX_DisplayUnlock_Tool.exe --selftest st.txt       :: 打包后自检
release\CMP40HX_DisplayUnlock_Tool.exe --gui-selftest 3 st.txt :: 打包后界面自检
```

`--gui-selftest <秒> <输出文件> [标签页索引0-2]`。

只读检查 / 命令行打补丁（同样支持 NVGI(IFR) 整卡转储自动提取）：

```bat
CMP40HX_DisplayUnlock_Tool.exe --check-vbios "D:\path\TU106(40hx).rom" check.txt
CMP40HX_DisplayUnlock_Tool.exe --patch-vbios "D:\path\TU106(40hx).rom" "D:\path\out_V19.bin" patch.txt
CMP40HX_DisplayUnlock_Tool.exe --patch-vbios "D:\path\TU106(40hx).rom" "D:\path\out_V17.bin" patch.txt --profile v17
```

`--profile v19|v17|v16` 默认 `v19`；`--pure-dvid` 等价 `--profile v16`（兼容旧脚本）。

只读检测 Windows 侧 PCIe Gen3 / 电源环境（含 ESP 上的 `GEN3.CFG` / `REBAR.CFG`）：

```bat
CMP40HX_DisplayUnlock_Tool.exe --gen3-report gen3.txt
```

## 与社区包 40HX-Silent-Boot-v3.1.0 的差异与已吸收改进

对比对象：`40HX-Silent-Boot-v3.1.0`（基于 Cyridd/cmpunlocker v3.1.0 的纯 PowerShell 静默引导包，
自带官方 `40HXInstaller.exe`、静默 EFI 与 `TU106.rom`）。本工具不重新分发任何 NVIDIA/ASUS
专有二进制或社区包 exe；v1.3.7 起仅内置 MIT 许可源码构建的 v3.1.5 `40HXInstaller.exe`
（SHA256 `78e9b034…`）用于 Gen3 登录任务，社区包中可直接借鉴的设计已在本工具内以原生实现吸收：

| 项 | 社区包 | 本工具 v1.2.0 |
| --- | --- | --- |
| 静默显示 EFI | 自带预编译 `40HXUNLK-DISPLAY-v3.1.0.efi`（v3.1.0 + 7-Gate + J5 交权 + silent-console） | 源码构建升级：支持 v3.1.0 自动应用 `0001/0002/0003` 并追加 `--features unlock,silent-console` 构建静默版；`release/` 随附本机自编译的 `cmp40-unlock-full-v3.1.0-silent-display.efi` 供选用 |
| v3.1.0 构建兼容 | 0001 资产暂存补丁（受限令牌下 tempfile DACL） | 已内置同一补丁，构建更稳 |
| Windows Gen3 / 电源 | 官方安装器 + 脚本强制修复 `RMPcieLinkSpeed=0x5`、`HiberbootEnabled=0`、高性能电源、ASPM 交流/直流=0、`GEN3.CFG`/`REBAR.CFG`、任务固定到 ProgramData | 原生实现同套写入与逐项回读校验（⑥ 卡片与一键执行可选步骤），首次修改前备份 `gen3-env-*.json` 并支持还原；ESP 策略文件直接写入 `\EFI\40HX\GEN3.CFG` / `REBAR.CFG` |
| Gen3 登录任务 | 复制官方 `40HXInstaller.exe` 到 `ProgramData\...\Agent` 并调用 `-task -y` 指向固定组件 | v1.3.7 内置官方 v3.1.5 安装器，留空自动部署（SHA256 校验）+ PowerShell 直写任务 + 计划任务回读验证；支持自定义 v3.1.0/v3.1.5 覆盖并拦截旧版 |
| ReBAR | 菜单 `[2]` 调官方 `-rebar`；默认关闭 | ⑥ 卡片“开启实验性 ReBAR” → 写 `REBAR.CFG=1`（默认 0），并在确认框提示风险 |
| 启动项置顶 | 调用官方安装器后 `bcdedit /set {fwbootmgr} displayorder <GUID> /addfirst` | `uefi_boot_helper.py --install-daily` 直接把槽位插到 BootOrder 第一位（且不写 BootNext，规避部分主板重置） |
| 恢复 Windows 默认启动 | `-RestoreWindowsBoot`（保留 EFI，仅调整顺序） | 提供“取消 BootNext / 移除日常启动项 / 回滚全部改动”，回滚注册表时按备份精确还原（社区版仅删除） |
| 单实例 / 完整性 | 命名互斥量 + 载荷 SHA256 校验 | GUI 增加单实例互斥量；EFI 校验增加 PE32+/x86-64/Subsystem=10 与策略标记检测 |
| VBIOS / 注册表 / 验证脚本 | 纯 PowerShell 版 `patch_vbios.ps1`、`apply/rollback/verify ps1` | 使用上游官方 Python 脚本（与本工具同源）；脚本来源与改动见 `assets/vendor/README-来源.txt` |

未照搬的部分：`40HXCheck.exe` / `40HXUninstaller.exe` 与 `TU106.rom` 二进制（体积/必要性原因，
本工具不附带）；社区包的纯 PowerShell 图形向导（本工具已有 Tkinter GUI）。

## 重要说明

- 本工具**不包含**任何 NVIDIA/ASUS 专有二进制（VBIOS、微码、驱动）；唯一内置的可执行文件是
  v1.3.7 起的官方 `40HXInstaller.exe` v3.1.5（7,675,392 B，SHA256 `78e9b034…`，上游
  Cyridd/cmpunlocker v3.1.5 Windows 工具 MIT 许可源码构建），仅用于部署固定运行组件与注册
  Gen3 登录任务（`assets/vendor/40HXInstaller-v3.1.5.exe`；`release/40HXInstaller.exe` 为独立副本）。
  自 v1.3.0 起 exe 资源内打包三个可选解锁 EFI（`assets/vendor/efi/`），v1.3.4 起只保留本工具
  自己构建、与 release 三个 .efi 完全相同的文件：
  `40HXUNLK-v3.1.5-allinone-silent-display.efi`（477,184 B，SHA256 `7b33f339…`，v3.1.5 + 7-Gate +
  J5 交权 + TPC +2 SM + DEVID 2070/2060S + 静默，推荐全部都能用）、
  `40HXUNLK-v3.1.0-silent-display.efi`（469,504 B，`9001e272…`，v3.1.0 静默版）与
  `40HXUNLK-v3.0.0-7gate-display.efi`（480,256 B，`769e5665…`，v3.0.0 + 7-Gate 旧版）；
  `release/` 中对应 `cmp40-unlock-full-v3.1.5-allinone-silent-display.efi`、
  `cmp40-unlock-full-v3.1.0-silent-display.efi`、`cmp40-unlock-full.efi`。
  第三方整合包原版 EFI（485,376 B，`147bcb03…`）已移除，不再内置。内置文件均可通过 ③ 页“内置”按钮一键填入。
- **全功能静默版 EFI 构建（v1.3.3）**：上游 Cyridd/cmpunlocker v3.1.5 源码 +
  整合包 7-Gate 合并版 `core/src/gen3.rs` + `app/src/gen3.rs` 追加 J5 交权 4 写
  （`0x0000_d740=0x10e`、`sp0=d97c`、`d97c=sp0&!1`、`d970=0xe3a1`、`d074=3`）+
  `app/src/console.rs` 默认 `DISABLED=true` 并以 `#[used]` 保留 GEN3 / REBAR / DEVID 三个
  `POLICY file=` 探测标记（`--features unlock` 构建）。产物含 7-Gate 摘要 `15e72e1a…`、
  `tpc_unlk=` / `sms=` 与 DEVID 策略读写，无 `UNLOCKED (SS0` 控制台字符串。
- **与第三方整合包 `40hx解锁整合(2070,DP,官驱)测试版v2`（基于官方 40HX-Windows-v3.1.5 r2）
  的合并要点（v1.3.0）**：
  - 11 个注册表 RM 键扩容为 17 键（含 `RMPcieLinkSpeed=5`、`EnableGpuFirmware=0`），删除
    `RmDisableGsp / RmDisableDisplay / EdidLock` 风险键；`apply_registry_overrides.ps1`
    新增 `-DevId auto`，按在位设备自动匹配 1F0B / 1F07 / 1F06（非 1F0B 需带
    `SUBSYS_88041043` 或 CMP 40HX 描述）；回滚脚本与多键批次备份（`last-apply.json`）同步适配；
  - 环境检测、注册表覆盖、Gen3/电源优化均自适应 1F0B / 1F07 / 1F06；EFI 校验识别 v3.1.5
    的 DEVID 策略标记、`tpc_unlk=` 与 7-Gate 摘要，新增 `bundled_efi_path()`；
  - 新增 ESP `\EFI\40HX\DEVID.CFG` 策略读写与 `parse_devid_cfg()`；一键/Gen3 应用可写
    DEVID.CFG=1/0，⑥ 页提供“只开启/只关闭 DEVID 模式”与状态提示；
  - 新增 `register_gen3_task.ps1`（PowerShell 直写 SYSTEM 登录任务，兼容 v3.1.5 与 v3.1.0
    安装器版本识别 `detect_installer_kind()`）、`gen3_retry_run.ps1` / `gen3_retry_install.ps1`
    （Gen3 自动重试安装/还原，回读校验任务模式 `gen3_task_mode()`）；
  - 只读报告 `--gen3-report` 增加 `task_mode` 与 `devid_cfg`；UI 增加启动风险弹窗并在
    每次启动弹出风险提示（含接口锈死/不干净/接触不良等点不亮原因）；
  - 整合包自带的 `40HXCheck.exe` / `40HXUninstaller.exe` 等 exe 与 VBIOS/驱动二进制不随本工具分发；
    v1.3.7 起仅内置同款 `40HXInstaller.exe` v3.1.5 用于部署固定运行组件与注册 SYSTEM 登录任务，
    不混用其 “40HX Unlock” 启动项流程。
- 没有 `10DE:1F0B` 显卡时无法端到端实测写注册表 / 挂 ESP / 写 BootNext / Gen3 优化的实机流程；
  上述分支依赖官方脚本与 Windows 原生命令的正确性，其余（校验、三档补丁调用、打包、界面、
  环境探测、Gen3 解析器与只读报告）均已在本机自检通过。
- 操作系统数据目录：`%LOCALAPPDATA%\CMP40HX-Unlock\`
  （`logs\`、`backups\`、`config.json`；Gen3/电源备份为 `backups\gen3-env-*.json`）。
- 注意事项见 `assets/使用说明.txt` 第 7 节与 `assets/docs/07-experiment-chronicle.md`。
- 底层脚本版权与许可见 `assets/vendor/LICENSE-upstream-cat3399.txt` 与
  `assets/vendor/README-来源.txt`（该文件记录了本工具对官方脚本的全部本地改动）。
- 真机实测记录（2026-12-24）：7-Gate EFI 解锁成功（`UNLOCKED`，7 道门控全部恢复）；
  该卡 J5 的 DDC/EDID 读不到（`EDID rc=-121`），v1.3.11 之前默认不强制连接时 `conn=0x0` 不出图；
  勾选“强制连接 J5”写入 `DevicesConnected=0x100` 后重启首次出图（1024×768 匿名屏）；
  v1.3.11 曾将其默认勾选，v1.3.13 起改回默认不勾选（避免干扰 J1 原生 DP / 2070 输出），需要时手动勾选。
  原生 4K60 仍需先恢复 EDID（清理重插 J5/转接头）。
- **v1.2.0（2026-12-25）对比 40HX-Silent-Boot-v3.1.0 吸收改进**：
  - 源码构建支持上游 v3.1.0：内置社区包 `0001` 资产暂存 / `0002` silent-console / `0003`
    新版 7-Gate+J5 交权三补丁，识别已打补丁的源码（幂等）并生成临时脚本以
    `--features unlock,silent-console` 构建默认静默 EFI；v3.0.0 路径保持兼容；
  - 自编译 v3.1.0 静默显示 EFI 已随 `release/` 提供：469,504 字节，
    SHA256 `9001e272ed6527b245bb00f7ab9f6eab06a060c3265d4b2333080e11b2ee784f`，含
    `CMPUNLOCKER-GEN3/REBAR: POLICY file=` 探测标记与 J5 交权常量；
  - 新增 ⑥ PCIe Gen3 与电源优化卡片：`RMPcieLinkSpeed=0x5`、`HiberbootEnabled=0`、高性能电源、
    PCIe ASPM 交流/直流=0、ESP `\EFI\40HX\GEN3.CFG=1` / `REBAR.CFG=0/1`，全部回读校验；
    首次修改前保存 `backups\gen3-env-*.json` 并支持还原（“回滚全部改动”亦调用）；
    可选指定官方 `40HXInstaller.exe` → 复制到 `C:\ProgramData\CMP40HX-Unlock\Agent` 并
    `-task -y` 注册/修复 SYSTEM 登录任务 `40HX PCIe Gen3 Bring-up`（回读指向与参数）；
  - 一键执行默认追加 Gen3/电源步骤（卡片复选框可取消）；Gen3 失败只在弹窗/标签/日志中单独
    说明，不把显示解锁判为失败；
  - 环境检测扩为 12 格（新增 RMPcieLinkSpeed / 电源计划 / PCIe ASPM / Gen3 登录任务，后者后台
    查询 PowerShell Get-ScheduledTask 不卡界面）；EFI 校验新增 PE32+/x86-64/Subsystem=10 与策略
    读取标记检测，并新增单实例互斥量与 `--gen3-report` 只读报告命令；
  - 自检新增 GEN3/REBAR/ASPM/计划任务解析、PE 校验与 Gen3 只读报告冒烟项；GUI 自检输出新增
    `gen3_in_oneclick` / `gen3_button` / `rebar_default` 并纳入 `GUI_OK` 条件。
- **v1.1.2（2026-12-25）一键执行加入“永久解锁”**：
  - `⚡ 一键执行（含永久解锁）` 第④步默认调用 `--install-daily` 写 `BootOrder`（解锁项置第一，
    每次开机自动解锁），不再写一次性 `BootNext`，解决“一键执行后重启一次就不亮”的默认路径；
  - 一键卡片新增“永久解锁（设为日常自动解锁）”复选框（默认勾选，写入 `config.json` 的
    `persist_unlock`；旧配置无此键时按默认开启）；取消勾选则退回一次性 `BootNext` 并保留
    原来的黑屏警告；
  - 确认框、完成弹窗、日志/标签、`使用说明.txt`（步骤 4/5/7、按钮速查、Q9/Q13、一页版流程）
    与 `README.md` 同步；GUI 自检新增 `persist_unlock` / `oneclick_button` 输出并校验。
- **v1.1.1（2026-12-25）“重启一次后不亮”排查与修复**：
  1) 根因一（最常见）：解锁是**易失性**的，`一键执行` 只写一次性 `BootNext`，只对紧接着的
     那一次重启有效；出图后若未点“设为日常自动解锁”就再次重启，固件不再运行解锁 EFI，
     画面必然再次变黑。已在一次性重启弹窗、使用说明步骤 5/7/Q13 中加红字警告，并将按钮
     改为“设为日常自动解锁（必须，防重启黑屏）”。
  2) 根因二（工具缺陷）：旧版 `--install-daily` 在把解锁项放到 `BootOrder` 第一位后**还写了
     一次性 `BootNext`**。上游 Boot 40 已记录部分主板固件会在 `BootNext` 链式启动后把
     `Windows Boot Manager` 重置回 `BootOrder` 第一 → 装了日常项仍会出现第二次重启黑屏。
     现 `--install-daily` 只写 `BootOrder`（并清掉指向本槽位的残留 `BootNext`、回读校验），
     不再触发该重置；若主板仍重置，按 Q13/步骤 7 进 BIOS Setup 将 “40HX Display Unlock
     Test” 设为 Boot Option #1。
  3) 排查路径（Q13）：核对是否做过日常解锁 → 看 `BootOrder` 第一项 → 看 ESP
     `\EFI\40HX\LOGS\L*.LOG` 是否有本次开机新日志与 `UNLOCKED`/`RESULT Ok(())` → 排除
     Secure Boot 被开回、快速启动、4K@120/144 WIP 模式。
- 上游 2026-12-24 更新（`4312b98`）：`V19` 补齐矿卡被阉割的 DP `BIT 'd'` 后，J1 原生 DP 1.4a
  在作者卡上已点亮（Windows 4K60 / 4K95Hz；Linux nouveau 4×HBR3 彩条）；4K120/144Hz 仍需
  DSC 且超过 1080 MHz DISPCLK，上游标注 WIP。矿卡 J1 的关键前提是清理座子 Pin 15(AUX+)/
  Pin 17(AUX-) 氧化。本机（当前这张卡）尚未实测 J1 DP，建议清理氧化后用 V19 验证。
- **v1.3.11（2026-12-25）默认选 allinone EFI + 默认勾选强制连接 J5**：
  - `app.DEFAULT_EFI_BUILTIN = "allinone"`、`app.DEFAULT_FORCE_J5 = True`；
    App 初始化在读取 `config.json` 前先装入 allinone 内置 EFI（SHA256 校验通过）并勾选 J5；
  - 没有 `config.json` / 旧配置没记录这两项 → 用新默认值；配置里显式保存的
    `force_j5:false` 或其它 EFI 选择仍优先；
  - ④ 页复选框说明、README / 使用说明同步改为“默认勾选”；J1 原生 DP 路线仍提示手动取消勾选；
  - `--selftest` 新增 `default choices (allinone EFI + force J5)`（共 15 项）；
    `--gui-selftest` 报告新增 `force_j5` / `efi_builtin`，用全新 `LOCALAPPDATA` 验证默认选中；
    重新打包并保留 Medium 完整性标签。
- **v1.3.10（2026-12-25）修复注册表回滚在 RTX 2070 模式下找不到目标**：
  - 真机现象：`一键还原所有设定.cmd` 在 `rollback_registry_overrides.ps1` 退出码 1，
    日志 `No display class key matching CMP 40HX ... found`；此时显示类键
    `0004` 已变为 `MatchingDeviceId=pci\ven_10de&dev_1f07`、`DriverDesc=NVIDIA GeForce RTX 2070`，
    且 `PNPDeviceID` 为空。厂商回滚脚本只按 `SUBSYS_88041043` / `CMP 40HX` 识别，漏掉当前键，
    因而没有删除任何实验值就 throw，连带跳过随后的写前备份 `reg import`。
  - `rollback_registry_overrides.ps1` 新增实机索引发现：枚举
    `HKLM\SYSTEM\CurrentControlSet\Enum\PCI` 的 `VEN_10DE&DEV_1F0B/1F07/1F06`（非 1F0B 需
    `SUBSYS_88041043`），沿实例的 `Driver` 指针解析 `{4d36e968-...}\0004` 显示类键并加入回滚目标；
    与 `core._live_cmp_device_map` 的 live 判据一致，不误伤真正的 RTX 2070。
  - `CMP40HX-Reset-All.py` 的注册表回滚改为 Python 直接按 `last-apply.json` 的
    `indices`/`.reg` 批次删除 22 个实验值、设 `AdapterType=1/EnableMsHybrid=1` 基线并 `reg import`
    写前备份，不再依赖厂商 PowerShell 的 strict 匹配；失败日志保留、数据目录不删，可原样重跑。
  - v1.3.10 源码自检与打包 exe `--selftest` 14 项 PASS；回滚 PowerScript AST 0 错误；
    具体重置后状态以用户管理员实跑的 `reset-result.json` 为准。
- **v1.3.9（2026-12-25）修复新打包 exe 非管理员启动时报“无法创建临时文件夹”**：
  - 根因不在 v1.3.8 的 PowerShell 修复：本机 DSH 把桌面工作区标记为 Low Mandatory Level；
    v1.3.8 重新打包生成的 `release\CMP40HX_DisplayUnlock_Tool.exe` 继承了 Low 标签。
    低完整性进程的 PyInstaller 单文件引导器不能在 Medium 的 `%TEMP%` 创建 `_MEI*`
    解压目录，直接退出（`Could not create temporary directory!`），根本进不到 Python 的
    `_maybe_elevate()`；
  - `build.py` 新增 `restore_medium_integrity()`：在复制到 release 后对 dist/release 的
    交付 exe 执行 `icacls <exe> /setintegritylevel Medium`。只校正成品文件标签，不修改
    工作区 ACL，不修改系统服务或计划任务；
  - 实测：同一 workspace 内 exe 设置 Medium 后，非管理员在默认 `%TEMP%` 下
    `--selftest` 从 `rc=-1 / Could not create temporary directory!` 变为 `rc=0 / SELFTEST RESULT: PASS`；
    控制组位于工作区外（继承正常 Medium 标签）的副本直接通过；
  - 验证记录见 [复核报告](../PCIe链路1.1根因与修复.md) 文末；v1.3.9 打包 exe 的
    SHA256 以交付时实际值为准（详见报告）。
- **v1.3.8（2026-12-25）修复 RMPcieLinkSpeed 登录守护注册失败**：
  - 真机日志：13:31 / 13:44 两次“应用 Gen3 与电源优化”均显示 `Gen3/电源优化已应用并回读通过`，
    但随后 `linkspeed_guard_install.ps1:21` 报 `无法验证此变量，因为值 MSFT_TaskExecAction 不是变量 Action 的有效值`，
    `40HX RMPcieLinkSpeed Guard` 未注册；
  - 根因：脚本同时声明了 `[ValidateSet('Install','Remove')][string]$Action` 和使用
    `$action = New-ScheduledTaskAction ...`。PowerShell 变量名不区分大小写，给带 ValidateSet
    约束的参数字变量赋 CIM 对象必然失败，还没执行到 `Register-ScheduledTask`；
  - 修复：局部变量改为 `$taskAction`，传给 `Register-ScheduledTask -Action $taskAction`；
  - 自检新增 `PowerShell task-action variable scope`，静态拦截计划任务脚本中参数与局部变量同名，
    并重新打包。Gen3 登录任务本身由 `register_gen3_task.ps1` 注册，13:33 重启后已在 13:34:36
    显示 `SUCCESS: 1/1 CMP 40HX GPU(s) trained to PCIe Gen3 (8.0 GT/s)`；守护只负责在登录后
    把被重置的 `RMPcieLinkSpeed=5` 写回，注册失败不等于 Gen3 重训失败。
- **v1.3.7（2026-12-25）内置官方 40HXInstaller.exe v3.1.5，开箱自动注册 Gen3 登录任务**：
  - 新增 `assets/vendor/40HXInstaller-v3.1.5.exe`（7,675,392 B，SHA256
    `78e9b034c134d99f434c4f802e3ff82f6e76d6a451a4985995ce90ac52fe6295`，`-gen3-enable/-devid-swap/DEVID.CFG`，
    可识别 1F0B/1F07/1F06），随 PyInstaller `--add-data assets;assets` 打包进 exe；
  - `core.BUNDLED_INSTALLERS` + `bundled_installer_path()`（校验大小/SHA256/版本/`devid_aware`）+
    `bundled_installer_info()`；`register_gen3_task(installer_exe=None)`、`apply_gen3_environment()`
    与 `_deploy_agent_installer(None)` 在未指定时自动使用内置 v3.1.5 安装器，`install_gen3_retry()`
    在固定组件缺失时先部署内置版；
  - `gen3_report()` 新增 `bundled_installer` 字段；已部署安装器缺失或不兼容时在 issue 中提示
    “工具已内置 v3.1.5，重新应用即可覆盖”；`--gen3-report` 输出 `bundled_inst` 行；
  - `app.py`：⑥ 页安装器栏改为“留空 = 内置 v3.1.5”，默认绿色显示内置版大小/SHA256/版本；
    确认框与日志显示“内置 v3.1.5（SHA256 校验通过）”；旧配置里已不存在的安装器路径启动时忽略；
  - 自检 `t_assets`（19 个 vendor 文件 + 内置安装器哈希）、`t_installer_kind`（内置 v3.1.5 大小/SHA256/
    `devid_aware`）、`t_gen3_report_smoke`（`bundled_installer`）与 GUI 自检 `bundled_installer_ok`
    全部通过；`使用说明.txt`/README 同步至 v1.3.7。
- **v1.3.6（2026-12-25）拦截不兼容的旧版 Gen3 安装器 + 只读报告新增部署安装器/重训结果**：
  - 根因（2026-12-25 真机排查）：显卡 EFI 已切到 `1F07`（RTX 2070 模式，官方驱动 621.47，
    Gen3 能力 `max=Gen3 / genInfo cap=Gen3 / speedChangesDisabled=false`），但
    `C:\ProgramData\CMP40HX-Unlock\Agent\40HXInstaller.exe` 是旧版（7,595,520 B，文件版本 3.0.0.0，
    SHA256 `7c1d00e040a3ac7a549aeac75ea3316fd245de26c4e514a93b2bee032453960c`，只有 `-gen3-enable`
    无 `-devid-swap`），其源码只匹配 `10DE:1F0B`，对 1F07 报
    `No NVIDIA CMP 40HX found via nvlddmkm RM escapes`，从未调用 `SET_PCIE_SPEED`；
    且 `40HX PCIe Gen3 Bring-up` 登录任务未注册，重启后无任何重训 → 链路停在 Gen1
    （CUDA H2D/D2H 3.3 GB/s）。`RMPcieLinkSpeed=5` 只保留能力，不能自行开 Gen3；
    非管理员调用 RM 返回 `0x1B`（INSUFFICIENT_PERMISSIONS），修复须管理员身份。
  - `detect_installer_kind()` 新增 `has_gen3_enable / has_devid_swap / devid_cfg / devid_aware` 字段与
    `legacy` 类型（有 `-gen3-enable` 但无 `-devid-swap`）；`INSTALLER_LEGACY_NOTE` 说明；
  - 新增 `installer_devid_problem(kind, live_dev)`：当前显卡为 `1f07/1f06` 且安装器不 `devid_aware`
    （v3.1.0 / legacy / unknown）时返回不兼容原因；`register_gen3_task()` 对该情况直接抛错拒绝注册，
    在 1F0B 上遇到非 DEVID 安装器仅警告（即使 `DEVID.CFG=enabled` 也会在报告里列为问题）；
  - 新增 `deployed_installer_info()`（任务实际指向的 exe 或 `Agent\40HXInstaller.exe`，含路径）与
    `read_gen3_status()`（解析 `C:\ProgramData\40HXUnlock\gen3_status.txt`：success/failed/empty/other）；
    `gen3_report()` 增加 `deployed_installer` / `gen3_status` 字段，安装器不兼容或上次重训失败均列为
    issue（“No NVIDIA CMP 40HX found” 附旧版安装器提示）；
  - `src/main.py --gen3-report` 输出 `installer : …` 与 `gen3_status : …` 行；自检 `t_installer_kind`
    增加 v3.1.5 / v3.1.0 / legacy 兼容性断言，`t_gen3_report_smoke` 校验新字段（共 13 项 PASS）；
  - `src/app.py` ⑥ 页安装器校验：对当前 `1f07/1f06` 显示红色“与当前 dev 不兼容（只认 1F0B，需换 v3.1.5）”，
    v3.1.0 / legacy 以橙色提示；
  - `使用说明.txt` Q14 增加 `gen3_status.txt FAILED + No NVIDIA CMP 40HX found` 的排查与修复说明。
- **v1.3.5（2026-12-25）修复 `RMPcieLinkSpeed=0x5` 重启后失效**：
  - 多键写入：`_sync_linkspeed_keys()` 对 `cmp_display_keys` 中全部 `cmp=True` 的键（1F0B / 1F07 / 1F06，
    非 1F0B 需带 `SUBSYS_88041043` / `CMP 40HX`）写入 `RMPcieLinkSpeed=5` 并逐键回读；
    `apply_gen3_environment` 回读校验改为检查全部候选键；`gen3_report` 逐键列出
    `candidate_links` 并报告缺失/非 5 的键；
  - 备份/还原：`gen3-env-*.json` 新增 `all_links`（全部候选键原值/是否存在）；
    `restore_gen3_settings` 优先按 `all_links` 还原全部键（兼容旧备份的 `key_index`）；
  - 登录守护：新增 `linkspeed_guard_run.ps1`（SYSTEM 登录后扫描匹配 CMP 显示类键，把缺失/
    被重置的 `RMPcieLinkSpeed` 写回 5，日志 `C:\ProgramData\CMP40HX-Unlock\logs\linkspeed_guard.log`）
    与 `linkspeed_guard_install.ps1`（注册/移除计划任务 `40HX RMPcieLinkSpeed Guard`，AtLogOn+5s）；
    `core.install_linkspeed_guard()` / `remove_linkspeed_guard()` / `linkspeed_guard_mode()`；
    `apply_gen3_environment(guard=True)` 默认安装/更新守护；还原/回滚时移除守护；守护失败只警告
    不阻断主流程（返回值含 `guard` / `guard_error` / `links`）；
  - `gen3_retry_run.ps1` 每轮先执行 `Sync-CmpLinkSpeed` 写回 `RMPcieLinkSpeed=5` 再做 `-gen3 -silent`；
  - `gen3_report` 增加 `candidate_links` / `guard` / `guard_mode`，未安装守护列为问题；
    `--gen3-report` 输出逐键 `candidate_links` 与 `linkspeed_guard` 状态；
  - 自检：`t_assets` 增加两个守护脚本；`t_cfg_and_power_parsers` 断言 `linkspeed_guard_mode`；
    `t_gen3_report_smoke` 校验新字段。UI ⑥ 卡片说明、确认框、完成标签/弹窗与还原文案同步更新。
- **v1.3.4（2026-12-25）内置 EFI 改为自有三个 + 警示措辞平实化**：
  - `BUNDLED_EFIS` 只保留 `allinone`（v3.1.5 全功能静默版，`7b33f339…`）、`v310`（v3.1.0 静默版，
    `9001e272…`）与 `v300`（v3.0.0 + 7-Gate 旧版，`769e5665…`），与 `release/` 三个 `.efi` 一一对应；
    删除第三方整合包原版 `40HXUNLK-v3.1.5-2070-display.efi`（`147bcb03…`），`v315` 键移除；
    `validate_efi_file()` 的 variant 区分为 v3.1.5 全功能静默版 / v3.1.0 静默版 / v3.0.0 旧版；
    旧配置中的 `efi_builtin="v315"` 自动迁移到 `allinone`；
  - ③ 页按钮改为：内置 v3.1.5 全功能版 / 内置 v3.1.0 静默版 / 内置 v3.0.0 旧版（7-Gate）；
    界面与文档中的警示用语改为普通注意事项，验证页按钮改为“07 实验编年史”；
  - 自检改为断言第三方原版 EFI 不再内置，并校验三个自有内置 EFI 哈希与标记；
    GUI 自检新增 `btn_bundled_v300` 检查。
- **v1.3.3（2026-12-25）全功能静默 EFI + 修复一键执行按钮不可见**：
  - 一键执行按钮消失的原因：一键卡片中左侧说明框先 `pack(side=left, expand=True)`，把右侧按钮列挤到
    窗口外（`btn rootx=1406 > 窗口宽 1060`）；改为先 `pack` 右侧按钮列再 `pack` 左侧说明，按钮回到窗口内
    （实测按钮 x=852–1042，窗口 34–1094）；GUI 自检新增 `oneclick_visible` 几何校验并纳入 `GUI_OK`；
  - 新建“全部都能用”EFI：基于上游 Cyridd/cmpunlocker v3.1.5 源码（codeload 下载 `v3.1.5` tar.gz）+
    整合包 7-Gate 合并版 `core/src/gen3.rs`；在 `app/src/gen3.rs` 的 `retain_trace` 后加入 v3.1.0 0003
    的 J5 GPIO/AUX0/I2C3 交权 4 写；`console.rs` 设 `DISABLED=true` 静默并用 `#[used]` 保留
    GEN3/REBAR/DEVID 三个策略标记；`cargo build --locked --offline --release --target
    x86_64-unknown-uefi -p cmp40-efi --bin cmp40-unlock-full --features unlock` 构建；
    产物 477,184 B，SHA256 `7b33f33992cd7671bd578275375cfc810e845e35eb6e9f3087114e7f8ea2e8c9`，
    存 `assets/vendor/efi/40HXUNLK-v3.1.5-allinone-silent-display.efi` 并另附
    `release/cmp40-unlock-full-v3.1.5-allinone-silent-display.efi`；
  - `BUNDLED_EFIS` 新增 `allinone`（默认 `bundled_efi_path()` 类型），`validate_efi_file()` 新增
    `silent` / `allinone` 识别，variant 为“v3.1.5 全功能静默版”；UI ③ 页新增
    `btn_bundled_allinone`（推荐按钮），当时还保留了第三方原版整合 / v3.1.0 静默版按钮
    （v1.3.4 已把第三方原版移除，改为 v3.1.0 静默版 / v3.0.0 旧版两个按钮）；
  - 自检新增全功能 EFI 资产/哈希/标记与 `silent`、`allinone` 断言，GUI 自检新增
    `oneclick_visible` 与 `allinone_button` 检查。
- **v1.3.2（2026-12-25）启动弹窗精简**：
  - `STARTUP_RISK_SECTIONS` 删除第三段（安全提示段），启动弹窗仅保留「操作有风险」与「接口点不亮，
    原因有很多」两段（完整注意事项保留在 `使用说明.txt` 第 7 节与 ⑥ 页底部浅黄提示条）；
  - GUI 自检 `risk_text_ok` 同步校验弹窗不含该段；
  - 版本号升至 `1.3.2`，`使用说明.txt` / `README.md` 同步。
- **v1.3.1（2026-12-25）恢复经典浅色扁平配色**：
  - `src/app.py` 配色改回浅色扁平主题：`BG=#eef2f7`、`CARD=#ffffff`、`TEXT=#0f172a`、
    `ACCENT=#1d4ed8`、`NAVY=#0f172a`；恢复深蓝灰页眉、蓝色主按钮、浅蓝一键卡片、浅黄安全提示条、
    黑底彩色日志；状态点改回绿/橙/红/灰语义色；启动风险弹窗保留，头部/小标题改为浅色主题配色；
  - `core.APP_VERSION` 升至 `1.3.1`；GUI 自检 `theme_ok` 改为校验浅色配色并输出 `theme=color`；
  - 后续构建/产物不再同步到桌面副本（按用户要求）；
  - `使用说明.txt` / `README.md` 同步更新配色与版本说明。
- **v1.3.0（2026-12-25）合并整合包能力 + 启动风险弹窗（界面配色已在 v1.3.1 恢复浅色）**：
  - 界面：`src/app.py` 加入启动风险弹窗（v1.3.0 初版曾改为黑白灰阶，v1.3.1 已恢复浅色扁平配色）；
  - 启动风险弹窗：`App(startup_popup=True)` 默认每次启动弹出 `_show_startup_risk()` 模态窗口
    （`STARTUP_RISK_SECTIONS`），说明操作风险、备份/恢复要求，并列出接口氧化锈死、不干净、
    接触不良、线材/转接头、EDID、睡眠 S3/易失性等点不亮原因；
    `--gui-selftest` 使用 `App(startup_popup=False)` 并在 finish 中验证弹窗可创建/关闭；
  - EFI：`assets/vendor/efi/` 自 v1.3.0 起开始内置可选 EFI（v1.3.4 起只保留本工具自己构建的三个，
    见上方 v1.3.4 条目），SHA256 写死在 `core.BUNDLED_EFIS`，③ 页提供“内置”按钮一键填入；
  - DEVID：`core.parse_devid_cfg` / `set_devid_swap` / `write_esp_policy_files(devid_swap=...)`，
    UI 新增 `devid_swap` 复选框、只开启/关闭按钮、状态提示、Gen3/一键执行传参及回读显示；
  - Gen3 任务：`register_gen3_task` 改为 PowerShell 直写 + 安装器 CLI 回退 + 强制重写三段式，
    新增版本识别 `detect_installer_kind()`、`install_gen3_retry()` / `restore_gen3_retry()`、
    `gen3_task_mode()` 与 ⑥ 页“安装 Gen3 自动重试 / 还原 Gen3 任务动作”按钮；
  - 自检：新增 vendor 文件（3 个 ps1、swapfix 补丁、2 个内置 EFI）检查、bundled EFI 标记校验、
    DEVID/任务模式解析、安装器版本识别测试；GUI 自检输出与 `GUI_OK` 条件加入 `devid_swap`、
    `devid_hint`、`retry_button`、`theme=monochrome`、`risk_text_ok`、`popup_ok`。
