# CMP40HX 显示输出解锁工具

面向 **ASUS CMP 40HX**（TU106，`10DE:1F0B`，J5 DVI-D + J1 原生 DisplayPort）的纯软件显示输出解锁与 Gen3 调优工具集：
不刷写显卡 SPI、不改驱动文件，使用上游官方 **v3.2.0** 工具链（官方 FULL EFI + `40HXInstaller.exe` 显示栈 + V19）
完成解锁出图，并可选高刷显存恒频修复、电源保护、三级校验与一键续跑/自动回滚。当前版本 **v1.4.5**（资产外置：exe 与同级 `assets` 目录一起分发，避免上游 `40HXInstaller.exe` 被 Defender 误报隔离；启动前校验关键组件并弹窗兜底；默认勾选“2070 / 2060S 模式”即方案 A；界面为 3 页；详见工具 README）。

> 详细原理、使用步骤、命令行参数与完整变更记录见 **[CMP40HX-Tool/README.md](CMP40HX-Tool/README.md)**；
> 面向最终用户的图文式说明见 [`CMP40HX-Tool/assets/使用说明.txt`](CMP40HX-Tool/assets/使用说明.txt)。

## 仓库结构

| 路径 | 说明 |
| --- | --- |
| `CMP40HX-Tool/src/` | 工具源码：`core.py` 核心逻辑、`app.py` Tkinter 界面、`main.py` 入口/命令行/自检 |
| `CMP40HX-Tool/assets/` | 内置上游官方 v3.2.0 组件（`40HXInstaller.exe` / `40HXCheck.exe` / `40HXUninstaller.exe`、官方 FULL EFI、V19 VBIOS、显示工具）、本地脚本、取证文档、图标与使用说明 |
| `CMP40HX-Tool/build.py` | 打包 `CMP40HX_DisplayUnlock_Tool.exe` + 外置 `assets/`（PyInstaller，生成发布 zip） |
| `CMP40HX-Reset-All.py` + `一键还原所有设定.cmd` | 独立的一键还原脚本（回滚注册表 / ESP / 启动项 / Gen3 调优） |
| `CMP40HX-Tool/build_reset.py` | 把一键还原脚本打包为独立 `CMP40HX_Reset_All.exe` |
| `一键还原使用说明.md` | 一键还原工具的使用与回滚范围说明 |
| `PCIe链路1.1根因与修复.md` | 本机 PCIe 链路停在 Gen1（1.1）问题的根因分析与修复记录 |
| `issue_en.md` | 上游问题的英文复现与排查记录 |

## 快速开始

1. 从 GitHub **Releases** 下载 `CMP40HX_DisplayUnlock_Tool.zip`，**解压到固定目录**（解压后必须保留 `CMP40HX_DisplayUnlock_Tool.exe` 与同级 `assets\` 文件夹，v1.4.5 起不能只保留 exe），右键 `CMP40HX_DisplayUnlock_Tool.exe` **以管理员身份运行**。
2. 在“**1 · 写入并试跑**”页的一键卡片默认已选 **2070 / 2060S 模式**（方案 A，切官方驱动 1F07/1F06；也可改为方案 B 保留现有魔改驱动 1F0B），
   按需勾选“高刷闪屏修复（显存恒频）”与“重启后自动续跑”；
   可先点“**预演（只读，不写入）**”查看将执行的步骤（命令行 `--dry-run A`）；
   再点“**▶ 一键执行（含永久解锁）**”，按提示重启并在登录后等待续跑完成。
   > 方案 A 需要 NVIDIA 官方 621.40 / 621.47 驱动安装包；本工具**不会自动下载**，请手动放到
   > `C:\ProgramData\40HXUnlock\driver\` 或程序目录的 `drivers\`；未放入时启动 / 切换 / 执行一键都会弹窗提醒。
   > EFI 与 VBIOS 无需手动准备：一键流程固定使用内置官方 v3.2.0 FULL EFI 与原版 V19。
3. 在“**2 · 验证与文档**”页运行“**显示状态验证 · 三级校验**”，可“**导出 JSON**”
   （默认保存 `C:\ProgramData\40HXUnlock\oneclick\last-verify.json`）。
4. 需要完全恢复时使用“**回滚全部改动**”，或使用独立的一键还原工具。

> ⚠ 解锁基于 UEFI 启动期的易失性状态，首次操作前请备份 ESP，并准备核显 / 远程桌面 / Windows 恢复 U 盘；
> 详细风险提示见程序启动时的“风险提示 · 操作前必读”弹窗。

> **杀毒软件误报（Windows Defender）**：上游官方 `40HXInstaller.exe`（SHA256 `333d8259…`）可能被 Defender 的
> 机器学习启发式误报为 `Trojan:Script/Wacatac.B!ml` 并隔离。v1.4.5 起资产外置到 exe 同级的 `assets\`，
> 启动时会先校验关键组件，缺失/哈希不符会弹窗提示“关闭杀毒软件 / 添加排除 / 重新解压完整 zip”。
> 建议将整个程序目录、`C:\ProgramData\40HXUnlock`、`C:\ProgramData\CMP40HX-Unlock` 加入排除项，
> 并可向 [微软提交误报](https://www.microsoft.com/en-us/wdsi/filesubmission)；详见工具 README。

## 自行构建

环境：Windows 10/11 x64、Python 3.12（需带 tkinter）、PyInstaller。

```bash
# 打包图形界面工具 → CMP40HX-Tool/release/CMP40HX_DisplayUnlock_Tool.exe + assets/ + .zip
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

工作流在 `windows-latest` 上执行：源码编译检查 → 源码自检 → 打包 `CMP40HX_DisplayUnlock_Tool.exe`（含外置 `assets/`，输出 `CMP40HX_DisplayUnlock_Tool.zip`）→ 打包 `CMP40HX_Reset_All.exe` → 成品 exe 自检 → 生成 `SHA256SUMS.txt` → 发布到该 tag 对应的 GitHub Release（附带产物 Artifact，也可在 Actions 里手动 `workflow_dispatch` 只构建不发布）。

## 致谢与许可

- 解锁脚本与 UEFI 补丁思路来自 [cat3399/cmp40hx-display-unlock](https://github.com/cat3399/cmp40hx-display-unlock)（MIT）
  与 [Cyridd/cmpunlocker](https://github.com/Cyridd/cmpunlocker)（MIT），
  随附脚本的许可文本见 `CMP40HX-Tool/assets/vendor/LICENSE-upstream-cat3399.txt`。
- 上游官方 v3.2.0 组件（`40HXInstaller.exe` / `40HXCheck.exe` / `40HXUninstaller.exe`、官方 FULL EFI、
  V19 VBIOS 镜像与显示工具）仅用于本工具的一键流程，版权归其原作者所有；来源与 SHA256 见
  `CMP40HX-Tool/assets/vendor/README-来源.txt`。社区整合包参考：`40HX-oneclick-v3.2.0-v3`。
- 本仓库中的原始 VBIOS 转储、驱动安装包与个人备份不随仓库分发，请使用自己显卡导出的文件。
