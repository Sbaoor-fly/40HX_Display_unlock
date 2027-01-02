# 小小怪40HX一键解锁工具

面向 **ASUS CMP 40HX**（TU106，`10DE:1F0B`，J5 DVI-D + J1 原生 DisplayPort）的纯软件显示输出解锁与 Gen3 调优工具集：
不刷写显卡 SPI、不改驱动文件，基于上游官方 **v3.3.0** 工具链（官方 FULL EFI 内置 HDA 音频 / NOLOG.CFG + `40HXInstaller.exe` 显示栈 + RTX 2070 软件 VBIOS 自动 PCIe 调速 + `40HXCheck.exe -benchmark` PCIe 基准测试 + V19 内置生成）完成解锁出图，并可选高刷显存恒频修复、电源保护、三级校验与一键续跑/自动回滚。当前版本 **v1.7.0**（单文件 exe：内嵌全部组件，启动时解压到临时目录，下载一个 exe 即可运行；启动前校验关键组件并弹窗兜底；未找到 NVIDIA 官方驱动时启动后弹窗选择运行模式（2070 / 2060S 模式 或 原生 1F0B），选 2070 / 2060S 模式会询问是否自动下载驱动（下载前先查询 NVIDIA 官网最新版链接，失败回退内置 621.40 / 621.47 镜像）并实时显示下载速度；新增仅 Gen2（Gen2-only）模式、V19 启用 GSP、J1 DP++（被动 DP→HDMI 转接线，可与 GSP 同勾）、解锁音频输出（HDA 暴露，实验性，默认不勾：v3.3.0 FULL EFI 内置音频，写 AUDIO.CFG=1，重启后显示器 / 电视可出声）、“只升级 EFI”（旧版部署只换 ESP 上的 EFI 文件 + AUDIO.CFG=1 升到 v3.3.0，不动启动项 / 其它设置）、按是否已安装解锁 EFI 自动切换第一页界面（未安装 = 安装界面：一键安装 + 手动步骤；已安装 = 修改界面：当前部署状态 + 功能开关 + 还原与清理；顶部可重新检测 / 手动切换）、功能重设（不重装驱动：勾选音频 / J1 DP++ / GSP / SM / ReBAR 只改有差异的 EFI / 策略 / 显示配置，不重装驱动）、原始 VBIOS 生成 V19、PCIe 暂停清除与手动 Gen2/Gen3；实用工具：OpenCL 注册表修复（魔改 / 精简驱动下让 OpenCL 识别显卡）、显卡功耗上限 220W（nvidia-smi -pl，含开机自动保持任务）与恢复默认功耗；可切换 SM 解锁（开启 = 官方 EFI 36 SM；关闭 = 内置自编译 FULL EFI + SM.CFG=0 保持 34 SM）；方案 A 装官方驱动前可清理旧 NVIDIA 驱动残留；一键卡片右侧“回滚全部改动”下方新增“卸载显卡驱动”按钮（移植第三方加强版：停服务 / 删全部 NVIDIA 驱动包 / 清显示类键与安装缓存）；v3.3.0 旧 Gen3 登录任务 / RMPcieLinkSpeed 改为清理（-gen3-disable；自动 PCIe 调速用 RTX 2070 软件 VBIOS 配置或手动 Gen3），新增 NOLOG.CFG EFI 日志开关与 PCIe 基准测试；第一次重启不再重复弹“请不要关闭电脑”，第二次重启弹出带动画进度条与当前步骤的置顶提示（不显示百分比数字）；第二次重启回到桌面后弹窗逐项显示各部分是否修改成功；每次安装日志自动保存到桌面；顶栏仅保留标题、设备徽标与“风险说明”；默认勾选“2070 / 2060S 模式”即方案 A；界面为 3 页（第 1 页改名“一键运行”）；详见工具 README 与 [CHANGELOG.md](CHANGELOG.md)）。

> 详细原理、使用步骤、命令行参数与完整变更记录见 **[CMP40HX-Tool/README.md](CMP40HX-Tool/README.md)** 与 **[CHANGELOG.md](CHANGELOG.md)**；
> 面向最终用户的快速版说明见 [`CMP40HX-Tool/assets/使用说明.txt`](CMP40HX-Tool/assets/使用说明.txt)（一页快速流程 + 注意事项）。

## 仓库结构

| 路径 | 说明 |
| --- | --- |
| `CMP40HX-Tool/src/` | 工具源码：`core.py` 核心逻辑、`app.py` Tkinter 界面、`main.py` 入口/命令行/自检、`reset_all.py` 清除所有改动 / 一键还原共享实现 |
| `CMP40HX-Tool/assets/` | 内置上游官方 v3.3.0 组件（`40HXInstaller.exe` / `40HXCheck.exe` / `40HXUninstaller.exe`、官方 v3.3.0 FULL EFI、V19 VBIOS、显示工具）、自编译 SM 可切换 v3.3.0 FULL EFI（`40HXUNLK-v3.3.0-sm.efi`，附源码补丁与 MIT 许可）、本地脚本、取证文档、图标与快速版使用说明 |
| `CMP40HX-Tool/build.py` | 打包单文件 `CMP40HX_DisplayUnlock_Tool.exe`（PyInstaller onefile，`--add-data` 内嵌 `assets/`） |
| `CHANGELOG.md` | 各版本更新日志（只保留对使用者有用的变更） |
| `CMP40HX-Reset-All.py` + `一键还原所有设定.cmd` | 独立的一键还原脚本（回滚注册表 / ESP / 启动项 / Gen3 调优；与主界面「清除所有改动」按钮共用 `src/reset_all.py`） |
| `CMP40HX-Tool/build_reset.py` | 把一键还原脚本打包为独立 `CMP40HX_Reset_All.exe` |
| `一键还原使用说明.md` | 一键还原工具的使用与回滚范围说明 |
| `PCIe链路1.1根因与修复.md` | 本机 PCIe 链路停在 Gen1（1.1）问题的根因分析与修复记录 |
| `issue_en.md` | 上游问题的英文复现与排查记录 |

## 快速开始

1. 从 GitHub **Releases** 下载单文件 `CMP40HX_DisplayUnlock_Tool.exe`（约 18 MB，组件已内嵌，启动时自动解压到临时目录，放到任意固定目录即可），右键 **以管理员身份运行**。
   阅读风险提示后点“我已知晓，继续”。若未找到 NVIDIA 官方驱动安装包，会弹窗让你选择运行模式：
   **2070 / 2060S 模式（方案 A）** 或 **保持原生 1F0B（方案 B）**；选 2070 / 2060S 模式后会询问是否
   **自动下载 NVIDIA 官方驱动**（下载前先查 NVIDIA 官网的当前最新版链接，再保存到系统“下载”文件夹；窗口实时显示已下载量、速度、百分比与剩余时间，可随时取消）。
   也可以不下载，稍后手动把 621.40 及以上（如 621.47）的官方 WHQL 安装包放到系统“下载”文件夹、`C:\ProgramData\40HXUnlock\driver\` 或程序目录的 `drivers\`。
2. 在“**1 · 一键运行**”页的一键卡片默认已选 **2070 / 2060S 模式**（方案 A，切官方驱动 1F07/1F06；也可改为方案 B 保留现有魔改驱动 1F0B），
   按需勾选“高刷闪屏修复（显存恒频）”与“重启后自动续跑”；
   再点“**▶ 一键执行（含永久解锁）**”，按提示重启并在登录后等待续跑完成
   （命令行仍可用 `--dry-run A` 只读查看将执行的步骤）。
   > 下方“手动安装”分区的分步操作仅用于排查 / 修复，**无特殊情况不需要手动安装**。
   > 方案 A 需要 NVIDIA 官方驱动安装包（Win10/11 64bit DCH WHQL，621.40 及以上）：启动时可选自动下载（先查官网最新版链接，保存到系统“下载”文件夹）并实时显示速度，
   > 或手动放到系统“下载”文件夹 / `C:\ProgramData\40HXUnlock\driver\` / 程序目录的 `drivers\`；未放入时切换 / 执行一键会弹窗提醒。
   > EFI 与 VBIOS 无需手动准备：一键流程固定使用内置官方 v3.3.0 FULL EFI 与原版 V19
   > （也可在“原始 VBIOS（可选）”指定自己显卡导出的 ROM，由内置安装器自动生成对应 V19）。
   > 第一次重启只弹系统“即将重启”通知（不再重复弹“请不要关闭电脑”）；重启后自动续跑安装 NVIDIA 官方驱动与第 2 次重启时，会弹出带动画进度条和当前步骤的置顶提示 **“请不要关闭电脑”**（不显示百分比数字），请勿关机或断电。
   > 第 2 次重启回到桌面后会自动校验并弹窗显示各部分是否修改成功；本次安装日志会保存到桌面 `40HX安装日志-日期-时间.log`。
3. 在“**2 · 验证与文档**”页运行“**显示状态验证 · 三级校验**”，可“**导出 JSON**”
   （默认保存 `C:\ProgramData\40HXUnlock\oneclick\last-verify.json`）。
4. 需要完全恢复时点“**清除所有改动**”（等同独立的一键还原工具，会清除显示配置 / 解锁 EFI / 启动项 / Gen3 / 电源 / 任务 / 工具数据，
   清除前自动完整备份，完成后需手动重启）；只想回滚本工具改动、保留已部署的官方 EFI 与启动项时点“**回滚全部改动**”。

> ⚠ 解锁基于 UEFI 启动期的易失性状态，首次操作前请备份 ESP，并准备核显 / 远程桌面 / Windows 恢复 U 盘；
> 详细风险提示见程序启动时的“风险提示 · 操作前必读”弹窗。

> **杀毒软件误报（Windows Defender）**：内置的 `40HXInstaller.exe`（上游 v3.3.0 官方，SHA256 `e079df60…`）可能被 Defender 的
> 机器学习启发式误报为 `Trojan:Script/Wacatac.B!ml` 并隔离。单文件 exe 启动时会把内嵌组件解压到
> `%TEMP%\_MEI*`，被隔离后会缺文件；启动前会先校验关键组件，缺失/哈希不符会弹窗提示
> “关闭杀毒软件 / 添加排除 / 从保护历史记录还原”。
> 建议将程序所在目录、`C:\ProgramData\40HXUnlock`、`C:\ProgramData\CMP40HX-Unlock` 加入排除项，
> 并可向 [微软提交误报](https://www.microsoft.com/en-us/wdsi/filesubmission)；详见工具 README。

## 自行构建

环境：Windows 10/11 x64、Python 3.12（需带 tkinter）、PyInstaller。

```bash
# 打包图形界面工具 → CMP40HX-Tool/release/CMP40HX_DisplayUnlock_Tool.exe（单文件，内嵌 assets）
python CMP40HX-Tool/build.py

# 打包独立一键还原 exe → CMP40HX_Reset_All.exe
python CMP40HX-Tool/build_reset.py
```

运行自检（不修改系统设置）：

```bash
python CMP40HX-Tool/src/main.py --selftest
python CMP40HX-Tool/src/main.py --gui-selftest 2.5
python CMP40HX-Tool/src/main.py --dry-run B dry-b.txt
```

## 发布新版本（GitHub Actions）

推送到 `main` 不会触发构建；**推送任意 tag 会自动构建并发布 Release**（[`.github/workflows/release.yml`](.github/workflows/release.yml)）：

```bash
git tag -a v1.4.0 -m "v1.4.0"
git push origin v1.4.0
```

工作流在 `windows-latest` 上执行：源码编译检查 → 源码自检 → 打包单文件 `CMP40HX_DisplayUnlock_Tool.exe`（内嵌 `assets/`）→ 打包 `CMP40HX_Reset_All.exe` → 成品 exe 自检 → 生成 `SHA256SUMS.txt` → 发布到该 tag 对应的 GitHub Release（附带产物 Artifact，也可在 Actions 里手动 `workflow_dispatch` 只构建不发布）。

## 致谢与许可

- 解锁脚本与 UEFI 补丁思路来自 [cat3399/cmp40hx-display-unlock](https://github.com/cat3399/cmp40hx-display-unlock)（MIT）
  与 [Cyridd/cmpunlocker](https://github.com/Cyridd/cmpunlocker)（MIT），
  随附脚本的许可文本见 `CMP40HX-Tool/assets/vendor/LICENSE-upstream-cat3399.txt`。
- 上游官方 v3.3.0 组件（`40HXInstaller.exe` / `40HXCheck.exe` / `40HXUninstaller.exe`、官方 FULL EFI、
  V19 VBIOS 镜像与显示工具）仅用于本工具的一键流程，版权归其原作者所有；来源与 SHA256 见
  `CMP40HX-Tool/assets/vendor/README-来源.txt`。社区整合包参考：`40HX-oneclick-v3.2.0-v3`。
- 本仓库中的原始 VBIOS 转储、驱动安装包与个人备份不随仓库分发，请使用自己显卡导出的文件。
